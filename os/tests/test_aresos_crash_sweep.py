"""Gate 2 crash sweep. Replay section 5 with the switch absent and with Picture chosen."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import hashlib
import json
import logging
import os
import runpy
from pathlib import Path
import unittest
from unittest import mock

import crash_sweep as sweep
import test_aresos_guardian as guardian


STOPS = ('stop', 'restart', 'logout', 'shutdown')
STARTS = ('world', 'internet', 'loading', 'handoff', 'due', 'quit', 'auth', 'setup', 'latch')
JOINS = (('stop', 'shutdown'), ('restart', 'shutdown'), ('logout', 'shutdown'), ('shutdown', 'shutdown'),
         ('restart', 'stop'), ('restart', 'logout'), ('stop', 'restart'), ('stop', 'logout'), ('stop', 'stop'))
CASES = (
    *(sweep.Case(op, start) for op in STOPS for start in STARTS),
    *(sweep.Case(op, start) for op in ('quit', 'crash') for start in ('world', 'loading', 'handoff', 'due')),
    *(sweep.Case(op, join=join, when=when) for op, join in JOINS
      for when in ('before-save', 'after-signal', 'overrun')),
    sweep.Case('crash', 'almost-latched'),
    sweep.Case('quit', variant='late-report'),
    sweep.Case('crash', variant='late-report'),
    sweep.Case('quit', variant='after-stop'),
    sweep.Case('crash', variant='after-stop'),
    sweep.Case('stop', 'loading', variant='late-wrapper'),
    sweep.Case('idle', 'quit'),
    sweep.Case('crash', 'loading', variant='third-handoff'),
    sweep.Case('crash', 'quit', variant='prism-click'),
)
SHUTDOWN_SAVE_CASES = tuple(
    (sweep.Case('shutdown', variant=f'{login.name}-{save}'), login, save)
    for login in (sweep.SAME, sweep.UNKNOWN) for save in ('refused', 'silent')
)
SHUTDOWN_RETRY_CASES = tuple(
    (sweep.Case('shutdown', 'quit', variant=f'retry-{login.name}'), login)
    for login in (sweep.STOPPING, sweep.SAME, sweep.UNKNOWN)
)
STUCK_RETRY = sweep.Case('restart', join='stop', when='overrun', variant='retry-stuck')
NAMED_ONLY = {STUCK_RETRY.name, *(case.name for case, *_ in (*SHUTDOWN_SAVE_CASES, *SHUTDOWN_RETRY_CASES))}


@dataclass(frozen=True)
class Want:
    state: str
    reason: str | None = None
    starts: int = 0
    game: bool = False
    latch: str | None = None
    count: int = 0
    blocked: bool = False
    before_guard: tuple | None = None
    save_requests: int | None = None
    called_off: bool | None = None
    signals: int | None = None
    admissions: int = 0
    judge_reason: bool = True
    waited_for_restart: bool | None = None
    guard_answer: tuple | None = None

    @property
    def view(self):
        return self.state in ('RECOVERY', 'AUTH_REQUIRED', 'SETUP')


def replay_inputs(cut, login, save='saved'):
    if login.reboot or sweep.JAVA not in dict(cut.processes) or cut.wrapper.status is not None:
        return sweep.Replay()
    if not cut.wrapper.reported or cut.facts.save_marked:
        return sweep.Replay()
    if cut.facts.stop_kind == 'shutdown':
        return sweep.Replay(save=save)
    if login.system is True:
        return sweep.Replay(guard=True, save='saved')
    return sweep.Replay()


def resumed_group(cut, login, durable=False):
    wrapper = cut.wrapper
    facts = cut.durable_facts if durable else cut.facts
    if login.reboot:
        if (wrapper and (wrapper.exit_durable if durable else wrapper.exit_published)
                and not (facts.exit_accounted or facts.unexplained or facts.stop_opened)):
            return 'standalone reboot exit'
    elif cut.asking_wrapper or (wrapper and wrapper.pid is not None and not wrapper.reported):
        return 'wrapper reply lost'
    elif wrapper and sweep.JAVA in dict(cut.processes) and wrapper.status is None:
        if login.system is True:
            return 'stopping with Java and no signal'
        if facts.stop_kind == 'shutdown' and not facts.save_marked:
            return 'shutdown before save, no evidence'
    return None


def expected(case, cut, login, *, durable=False, save='saved'):
    """Section 5's table, using the request and facts of the live game as inputs."""
    facts = cut.durable_facts if durable else cut.facts
    processes = dict(cut.processes)
    wrapper = cut.wrapper
    lost_pid_reply = wrapper is not None and wrapper.pid is not None and not wrapper.reported
    game = sweep.JAVA in processes and not login.reboot
    old_login = login.new
    count = 2 if case.variant == 'third-handoff' else {'due': 1, 'latch': 3, 'almost-latched': 2}.get(case.start, 0)
    latch = 'crashes' if case.start == 'latch' else None
    has_exit = wrapper is not None and wrapper.status is not None
    shutting_down = login.system is True or (not old_login and (
        login.labwc not in processes or cut.labwc_exit_at is not None))
    if login.reboot:
        # Section 4. A standalone report cannot establish a launch after runtime is gone.
        if facts.stop_opened and not facts.save_marked:
            latch = 'unsaved'
        if facts.unexplained:
            if wrapper and (wrapper.exit_durable if durable else wrapper.exit_published):
                # The unresolved end supplies the identity for the durable wrapper report.
                count += int(case.operation == 'crash')
            else:
                latch = 'killed'
        if facts.exit_accounted and case.operation == 'crash':
            count += 1
    elif cut.asking_wrapper:
        if facts.launch_accepted:
            latch = 'killed'  # the wrapper never received its launch ID and cannot leave an exit record
    elif lost_pid_reply:
        count += 1  # the wrapper stops its Java and reports the failed start
    else:
        if wrapper and wrapper.pid is None:
            if not facts.stop_opened:
                count += 1  # the wrapper's failed hand-off is one failed start (row 3)
        elif case.operation == 'crash' and has_exit:
            count += 1  # row 7, even if the exit report arrives after a replacement
        if game and not has_exit:
            if facts.save_marked:
                # Limit 5. The supervisor must not deliver the marked signal a second time.
                if shutting_down:
                    return Want('STOPPING', game=True, count=count, signals=cut.signals, judge_reason=False)
                return Want('RECOVERY', 'stuck', game=True, count=count, signals=cut.signals)
            if login.system is True:
                interim = None if facts.stop_kind == 'shutdown' else ('IN_WORLD', None, False, True, 'world', False)
                guard_answer = (True, 'saved', 'exited') if interim else None
                return Want('STOPPING', 'session', before_guard=interim, save_requests=1, signals=cut.signals + 1,
                            guard_answer=guard_answer)
            if facts.stop_kind == 'shutdown':
                # Row 17. An unconfirmed shutdown must try the save as a plain stop.
                if save != 'saved':
                    return Want('RECOVERY', 'save_failed', game=True, save_requests=1, called_off=True,
                                signals=cut.signals)
                if not old_login:
                    return Want('RECOVERY', 'quit', save_requests=1, signals=cut.signals + 1)
                return Want('STARTING', starts=1, save_requests=1, signals=cut.signals + 1)
            if not shutting_down:
                # Rows 4 and 5, followed by the healthy reset.
                return Want('IN_WORLD', game=True, called_off=True if facts.stop_opened else None)
    if count == 3 and latch is None:
        latch = 'crashes'
    if shutting_down:
        return Want('STOPPING', 'session', latch=latch, count=count)
    if latch:
        return Want('RECOVERY', latch, latch=latch, count=count)
    if not old_login:
        if case.start in ('auth', 'setup') and not facts.restart_accepted:
            return Want('AUTH_REQUIRED', 'auth', count=count) if case.start == 'auth' else Want(
                'SETUP', 'setup_closed', count=count)
        if not facts.restart_accepted and (
                (case.start == 'quit' and not facts.launch_accepted) or (case.operation == 'quit' and has_exit)
                or facts.newer_closed or (facts.accepted and (facts.stop_opened or case.operation in (
                    'stop', 'logout', 'shutdown')))):
            return Want('RECOVERY', 'quit', count=count)  # rows 8, 10, 11, 12, 17, 29 and 30
    if case.start == 'setup':
        return Want('SETUP', 'setup', starts=1, count=count)
    return Want('STARTING', starts=1, count=count,
                waited_for_restart=(not old_login) if lost_pid_reply and not login.reboot else None)


def differences(want, end, *, case=None, cut=None, login=None, live=False):
    search = {'STOPPING': 'none', 'IN_WORLD': 'world'}.get(want.state, 'view')
    fields = dict(state=want.state, reason=want.reason, window=want.view, search=search,
                  home=want.state != 'STOPPING', starts=want.starts, game=want.game, latch=want.latch,
                  consecutive=want.count, failures=want.count, lock=want.game, unsafe_starts=0)
    if not live:
        fields['admissions'] = 0
    else:
        fields['admissions'] = want.admissions
    if not want.judge_reason:
        del fields['reason']
    if want.before_guard is not None:
        fields['before_guard'] = want.before_guard
    if want.save_requests is not None:
        fields['save_requests'] = want.save_requests
    if want.called_off is not None:
        fields['stop_called_off'] = want.called_off
        fields['has_closed_choice'] = False
    if want.waited_for_restart is not None:
        fields['waited_for_restart'] = want.waited_for_restart
    if want.guard_answer is not None:
        fields['guard_answer'] = want.guard_answer
    if case is not None and end.before_labwc_exit is not None:
        interim = expected(case, replace(cut, labwc_exit_at=None), login)
        fields['before_labwc_exit'] = (interim.state, interim.reason, interim.view, True, 'view')
    if want.signals is not None:
        fields['signals'] = want.signals
    if login is not None and login.new and want.starts:
        fields['deferred_start'] = False
    if want.state in ('IN_WORLD', 'RECOVERY'):
        fields['blocked'] = want.blocked
    return tuple((key, getattr(end, key), value) for key, value in fields.items() if getattr(end, key) != value)


def expected_live(case, cut):
    if case.variant == 'late-wrapper':
        return Want('RECOVERY', 'quit')
    if case.operation == 'idle' or case.operation in ('quit', 'crash'):
        want = expected(case, cut, sweep.SAME)
        return replace(want, starts=want.starts + (case.start == 'due'),
                       admissions=int(case.operation != 'idle' and case.start in ('due', 'loading', 'quit')))
    if 'shutdown' in case.callers or case.operation == 'logout':
        return expected(case, cut, sweep.Login('original', system=True))
    if case.operation == 'restart' and not (case.join or case.start == 'latch'):
        if case.start in ('internet', 'loading'):
            return Want('STARTING')  # continues the Prism the owner was already waiting for
        if case.start == 'setup':
            return Want('SETUP', 'setup', starts=1)
        return Want('STARTING', starts=1, count=int(case.start == 'due'))
    return expected(case, cut, sweep.SAME)


def after_replacement_cut(origin, cut, login, inputs, want):
    if inputs.save is None:
        return inputs, replace(want, waited_for_restart=None) if want.waited_for_restart is not None else want
    want = replace(want, before_guard=None, save_requests=None,
                   guard_answer=want.guard_answer if cut.guard_answer is not None else None)
    if cut.signals > origin.signals:
        return sweep.Replay(), want
    if cut.replacement_save_marked:
        # A second death can land between the replacement's own mark and send.
        if login.system is True:
            return sweep.Replay(), Want('STOPPING', game=True, judge_reason=False, signals=cut.signals)
        return sweep.Replay(), Want('RECOVERY', 'stuck', game=True, signals=cut.signals)
    if sweep.JAVA not in dict(cut.processes):
        return sweep.Replay(), want
    return inputs, want


def reply_differences(case, ending, *, interrupted):
    """Judge answers sent to the original callers, including before a late close."""
    if case.callers[0] not in STOPS:
        return ()
    wrong = []
    replies = [(index, dict(pairs)) for index, pairs in ending.answers]
    for index, reply in replies:
        operation = case.callers[index]
        label = f'caller {index + 1} ({operation})'
        message = reply.get('message', '').lower()
        dropped = case.operation == 'restart' and (case.join in ('stop', 'logout', 'shutdown')
                                                    or reply.get('close') == 'overrun')
        if dropped and reply.get('restart') != 'dropped' and not any(text in message for text in (
                'not started again', 'restart was dropped', 'restart was cancelled')):
            wrong.append((label, 'restart drop absent', 'restart explicitly dropped'))
        if operation == 'logout' and reply.get('ok') and reply.get('logout') not in ('exited', 'ending'):
            wrong.append((label, 'success without logout', 'accurate logout outcome'))
        if reply.get('restart') in ('started', 'starting') and dropped:
            wrong.append((label, 'restart promised', 'restart dropped'))
        if reply.get('close') == 'none' and case.variant == 'late-wrapper' and ending.game:
            wrong.append((label, 'nothing to stop, then Java ran', 'world closed'))
        if reply.get('ok') and reply.get('close') in ('overrun', 'called_off', 'failed'):
            wrong.append((label, f'success with {reply["close"]}', 'unsuccessful close reported'))
        if reply.get('close') == 'exited' and reply.get('save') != 'saved':
            wrong.append((label, 'lost the completed save', 'saved before close'))
        if reply.get('close') == 'exited' and ending.game:
            wrong.append((label, 'said closed while Java still runs', 'Java exited'))
        if reply.get('restart') in ('started', 'starting') and not interrupted and ending.state not in (
                'STARTING', 'SETUP'):
            wrong.append((label, 'said starting without a start', 'Prism starting'))
    if not interrupted and Counter(index for index, _ in replies) != Counter(range(len(case.callers))):
        wrong.append(('answers', tuple(index for index, _ in replies), tuple(range(len(case.callers)))))
    return tuple(wrong)


# Gate 2 rows, plus the four numbered defects in section 2. Only limit 6 should survive the fix
# on a switchless image.
RULES = {
    'D1': 'inherited logout left the session black (rows 10–12)',
    'D2': 'a completed close was lost between accounting and publishing quit (row 8)',
    'D3': 'an older Prism request was admitted after “Nothing to stop” (section 13, limit 6)',
    'D4': 'a kept choice or window belonged to the old labwc (rows 24 and 28)',
    'R2': 'an unaccepted launch was counted or changed an owed start (row 2)',
    'R3': 'wrapper hand-off or lock held while settling an end (rows 3, 7 and 8)',
    'R4': 'an adopted game did not run until the guard asked for the shutdown (row 4 and section 5)',
    'R5': 'a cancellable stop was not called off (row 5)',
    'R7': 'launch exit or crash accounting differed (row 7)',
    'R8': 'the accepted stop or restart was lost (rows 8 and 11)',
    'R9': 'a late report overrode a newer stop (row 9)',
    'R17': 'current shutdown evidence and the resting session disagreed (row 17)',
    'R17-save': 'an unconfirmed shutdown did not try or finish the save as a plain stop (row 17)',
    'R17-retry': 'retry did not check the current evidence for a shutdown (section 5)',
    'R24': 'a reboot matched a wrapper exit without its launch identity (section 4 and row 24)',
    'R28': 'settling an old stop or end affected the new login (row 28)',
    'R29': 'a join after the overrun lost the saved close (row 29 and section 6)',
    'R29-retry': 'retry changed more or less than the stuck window (row 29 and section 6)',
    'R30': 'the join or its reply retained a restart or misstated logout (row 30 and section 6)',
    'S7-click': 'a switchless Prism click after quit did not consume the choice or keep its crash deadline (section 7)',
    'L5': 'a recorded signal was sent again or the live game hid the wrong session (section 13, limit 5)',
}


def rule(case, mode, diff, *, origin=None, want=None):
    changes = {field: (seen, want) for field, seen, want in diff}
    state = changes.get('state', ())
    reason = changes.get('reason', ())
    if case.variant == 'late-wrapper' and (mode == 'live' or 'game' in changes or any(
            seen == 'nothing to stop, then Java ran' for _, seen, _ in diff)):
        return 'D3'
    if origin is not None and not mode.startswith('reboot'):
        handoff = origin.wrapper and origin.wrapper.pid is not None and not origin.wrapper.reported
        if origin.asking_wrapper or handoff:
            if set(changes) == {'waited_for_restart'} and mode == 'next':
                return 'D4'
            return 'R2' if origin.asking_wrapper and not origin.facts.launch_accepted else 'R3'
    if mode in ('same', 'unknown') and state[:1] == ('STOPPING',) and case.operation == 'logout' and not case.join:
        return 'D1'
    if 'before_labwc_exit' in changes and case.operation == 'logout' and not case.join:
        return 'D1'
    if case.when == 'overrun' and ('unsaved' in reason or changes.get('latch', ())[:1] == ('unsaved',)
                                   or origin and origin.facts.joined and 'failures' in changes):
        return 'R29'
    if mode == 'next' and ('deferred_start' in changes or
                           reason[:1] in (('quit',), ('auth',), ('setup_closed',)) and state != ('RECOVERY', 'STOPPING')):
        return 'D4'
    if case.variant == 'after-stop' and state == ('STARTING', 'RECOVERY'):
        return 'R9'
    if origin is not None:
        if mode.startswith('reboot'):
            if resumed_group(origin, sweep.REBOOT, mode == 'reboot-old') == 'standalone reboot exit':
                return 'R24'
        if 'before_guard' in changes:
            return 'R5' if origin.facts.stop_opened else 'R4'
        if want.game and 'signals' in changes and (not want.judge_reason or want.reason == 'stuck'):
            return 'L5'
        if mode == 'next' and reason[:1] == ('locked',):
            return 'R28'
        if (mode in ('same', 'unknown', 'next') and want.state in ('RECOVERY', 'STARTING')
                and want.reason != 'stuck' and origin.facts.stop_kind == 'shutdown'
                and not origin.facts.save_marked and origin.wrapper and origin.wrapper.reported
                and sweep.JAVA in dict(origin.processes) and origin.wrapper.status is None):
            return 'R17-save'
        if 'blocked' in changes and (case.operation == 'shutdown' or
                                     case.join == 'shutdown' and origin.facts.joined):
            return 'R17'
        if 'stop_called_off' in changes or ('blocked' in changes and want.state == 'IN_WORLD'
                                            and case.operation == 'logout'):
            return 'R5'
    if mode == 'stopping' or 'STOPPING' in state or 'overrun' in reason:
        return 'R17'
    if mode in ('same', 'unknown') and case.operation in ('stop', 'restart') and case.start in ('world', 'handoff') \
            and reason[-1:] == ('quit',) and reason[:1] in ((None,), ('locked',)) and not case.join:
        return 'D2'
    if any(field.startswith('caller ') for field in changes) or (case.join and mode == 'live'):
        return 'R30'
    if mode == 'next':
        return 'R28'
    if 'locked' in reason or 'unsafe_starts' in changes or case.start == 'handoff':
        return 'R3'
    return 'R7' if case.operation in ('crash', 'quit') else 'R8'



def known_rows():
    rows = {}
    for line in BASELINE.strip().splitlines():
        case, mode, depth, code, cuts, digest, witness = line.split('|')
        rows[case, mode, int(depth), code] = cuts, digest, witness
    return rows


def ranges(numbers):
    chunks = []
    begin = end = numbers[0]
    for number in numbers[1:]:
        if number == end + 1:
            end = number
        else:
            chunks.append(str(begin) if begin == end else f'{begin}-{end}')
            begin = end = number
    chunks.append(str(begin) if begin == end else f'{begin}-{end}')
    return ','.join(chunks)


class Results:
    def __init__(self):
        self.failures = defaultdict(list)
        self.cuts = Counter()
        self.selected = os.environ.get('ARESOS_SWEEP_CASE')
        self.show_cut = os.environ.get('ARESOS_SWEEP_CUT')

    def record(self, case, mode, depth, boundary, diff, code=None, *, origin=None, want=None):
        if self.selected and case.name != self.selected:
            return
        counter = case.name, mode, depth
        self.cuts[counter] += 1
        number = self.cuts[counter]
        if self.selected == case.name and (not self.show_cut or self.show_cut == f'{mode}:{depth}:{number}'):
            print(f'{case.name} {mode}:{depth}:{number} {boundary}: {diff or "as expected"}')
        if diff:
            code = code or rule(case, mode, diff, origin=origin, want=want)
            self.failures[(*counter, code)].append((number, boundary, diff))

    def check(self, test, *, select):
        expected_rows = {key: row for key, row in known_rows().items()
                         if select(key) and (not self.selected or key[0] == self.selected)}
        actual_rows = {}
        for key, failures in sorted(self.failures.items()):
            numbers = ranges([number for number, _, _ in failures])
            digest = hashlib.sha256(repr(failures).encode()).hexdigest()
            _, boundary, diff = failures[0]
            witness = f'{boundary}: {diff}'
            actual_rows[key] = numbers, digest, witness
            if os.environ.get('ARESOS_SWEEP_BASELINE'):
                print('BASE|' + '|'.join(map(str, (*key, numbers, digest, witness))), flush=True)
        changed = sorted(key for key in actual_rows.keys() | expected_rows.keys()
                         if actual_rows.get(key) != expected_rows.get(key))
        if changed:
            details = [f'{case} {mode} depth {depth}, {code} {RULES[code]}\n'
                       f'  found {actual_rows.get((case, mode, depth, code), "no failures")}\n'
                       f'  baseline {expected_rows.get((case, mode, depth, code), "no failures")} '
                       for case, mode, depth, code in changed[:8]]
            test.fail(f'{len(changed)} baseline rows changed. Re-run a case with ARESOS_SWEEP_CASE.\n' +
                      '\n'.join(details))


class CrashSweepTest(unittest.TestCase):
    def setUp(self):
        # A power loss is the sweep's own copy of what was durable, never the real disk. Waiting for that one at every
        # replay takes minutes and writes gigabytes.
        no_wait = mock.patch.object(os, 'fsync', lambda fd: None)
        no_wait.start()
        self.addCleanup(no_wait.stop)

    def run_case(self, case):
        fixture = guardian.StopBase()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return sweep.Sweep(fixture, case)

    def test_sweep(self):
        old_level = logging.root.manager.disable
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, old_level)
        results = Results()
        if results.selected in NAMED_ONLY or results.selected in ('picture', 'world off', 'world on'):
            return
        totals = Counter()
        resumed = Counter()
        endings, states = set(), set()
        for case in CASES:
            if results.selected and results.selected != case.name:
                continue
            totals['cases'] += 1
            run = self.run_case(case)
            live = run.trace()
            roots = [(cut, name, len(run.aliases[name])) for cut, name in run.cuts.items()]
            results.record(case, 'live', 0, 'at rest', differences(expected_live(case, roots[-1][0]), live, live=True))
            results.record(case, 'live', 0, 'answers', reply_differences(case, live, interrupted=False))
            endings.add(live)
            states.add((live.state, live.reason))
            second = {}
            for cut, name, aliases in roots:
                totals['cuts'] += 1
                totals['boundaries'] += aliases
                logins = [sweep.SAME, sweep.NEXT, sweep.REBOOT]
                if any(op in ('shutdown', 'logout') for op in case.callers) or case.name == 'idle/quit' \
                        or case.operation in ('stop', 'restart') and case.start == 'world':
                    logins += [sweep.UNKNOWN, sweep.STOPPING]
                for login in logins:
                    state = tuple((path, data) for path, data in cut.files if not path.is_relative_to(run.roots[1]))
                    for durable in (False, True) if login.reboot and cut.durable != state else (False,):
                        mode = login.name + ('-old' if durable else '')
                        if group := resumed_group(cut, login, durable):
                            resumed[group] += 1
                        inputs = replay_inputs(cut, login)
                        got = run.replay(cut, login, durable=durable, observe=True, inputs=inputs)
                        want = expected(case, cut, login, durable=durable)
                        totals['endings'] += 1
                        endings.add(got)
                        states.add((got.state, got.reason))
                        diff = differences(want, got, case=case, cut=cut, login=login)
                        diff += reply_differences(case, got, interrupted=True)
                        results.record(case, mode, 1, name, diff, origin=cut, want=want)
                        totals['first endings'] += 1
                        for next_cut, next_name in run.cuts.items():
                            totals['second boundaries'] += len(run.aliases[next_name])
                            next_inputs, next_want = after_replacement_cut(cut, next_cut, login, inputs, want)
                            second.setdefault((next_cut, login, next_inputs, next_want),
                                              (mode, name, next_name, cut))
            for (cut, login, inputs, want), (mode, first_name, name, origin) in second.items():
                totals['second cuts'] += 1
                got = run.replay(cut, login, same_context=True, inputs=inputs)
                totals['endings'] += 1
                endings.add(got)
                states.add((got.state, got.reason))
                diff = differences(want, got, case=case, cut=cut, login=login)
                diff += reply_differences(case, got, interrupted=True)
                results.record(case, mode, 2, f'{first_name} > {name}', diff, origin=origin, want=want)
        self.assertGreater(totals['cases'], 0, 'unknown ARESOS_SWEEP_CASE')
        counts = Counter()
        for (_, _, _, code), failures in results.failures.items():
            counts[code] += len(failures)
        print(f'Sweep {dict(totals)}. Distinct endings {len(endings)} across {len(states)} states/reasons. '
              f'Failures {dict(sorted(counts.items()))}.')
        print(f'First replacements in the four groups {dict(sorted(resumed.items()))}.')
        results.check(self, select=lambda key: key[1] != 'named')

    def test_world_on_crash_sweep(self):
        if os.environ.get('ARESOS_SWEEP_CASE') not in (None, '', 'world on'):
            return
        previous = logging.root.manager.disable
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, previous)
        folder = Path(__file__).parent / 'fixtures/release29-readers'
        self.r29_state = runpy.run_path(str(folder / 'state.py'))['Persisted']
        self.r29_settings = runpy.run_path(str(folder / 'settings.py'))
        counts = Counter()
        for start in ('picture', 'quit', 'waits'):
            for sample in (None, 99, 10):
                for anyway in (False, True):
                    self.check_world_on_cuts(start, sample, anyway, None, counts)
            for follow in ('world off', 'stop', 'logout', 'shutdown', 'retry', 'restart', 'sampler', 'anyway'):
                self.check_world_on_cuts(start, 99, False, follow, counts)
        print(f'World on sweep {counts["cases"]} cases, {counts["first"]} first and {counts["second"]} second replays, '
              f'{counts["rollback"]} distinct release 29 round trips.')

    def check_world_on_cuts(self, start, sample, anyway, follow, counts):
        # The oracle advances at the writes owed by the live request. It never uses the contents
        # of desktop.json to decide whether this login owes a start.
        with self.subTest(start=start, sample=sample, anyway=anyway, follow=follow):
            case = sweep.Case('world on', 'picture' if start == 'waits' else start, join=follow or '')
            run = self.run_case(case)
            (run.fixture.root / 'world-switch').touch()
            run.seed()
            if start == 'waits':
                run.runner.pressure = None
                run.sup.request_world('on', None, lambda reply: None)
                run.files = run.read_files()
                run.durable.update((p, data) for p, data in run.files.items() if not p.is_relative_to(run.roots[1]))
            run.runner.pressure = sample
            run.live = True
            settings = run.roots[2] / 'aresos/settings.json'
            state = Path(run.paths.state_file)
            will_start = anyway or (start != 'waits' and sample == 10)
            writes = []
            if start != 'waits':
                writes.extend([(state, 'waits'), (settings, 'minecraft')])
            if will_start:
                writes.append((state, 'start'))
            elif follow in ('retry', 'restart', 'anyway', 'sampler'):
                writes.append((state, 'start'))
            elif follow:
                writes.append((state, 'quit'))
                if follow == 'world off':
                    writes.extend([(settings, 'picture'), (state, 'picture')])
            # A normal pick clears the remaining closed choice after the settings sync.
            initial = 'off' if start == 'picture' else start
            run.facts = replace(run.facts, on_rest=initial)
            run.durable_facts = run.facts
            budget = list(writes)
            def milestone(filename):
                path = Path(filename)
                if path not in (state, settings):
                    return
                self.assertTrue(budget, 'unexpected extra state/settings write')
                expected, effect = budget.pop(0)
                self.assertEqual(path, expected)
                if effect == 'waits' and initial == 'off':
                    effect = 'off'
                if path == settings:
                    effect = 'waits' if effect == 'minecraft' else 'off'
                if effect == 'picture':
                    effect = 'off'
                run.facts = replace(run.facts, on_rest=effect)

            def done(index):
                return lambda reply: run.answer(index, reply)
            with mock.patch.object(run, 'record_milestone', milestone), run.observe():
                run.cut('before world on')
                run.sup.request_world('on', None, done(0), anyway=anyway)
                # A repeat with a clear reading available still waits for the scheduled sample.
                if start == 'waits' and not anyway:
                    run.runner.pressure = 99
                if follow == 'world off':
                    run.sup.request_world('off', 'picture', done(1))
                elif follow == 'anyway':
                    run.sup.request_world('on', None, done(1), anyway=True)
                elif follow == 'retry':
                    ok, message = run.sup.retry()
                    done(1)(dict(ok=ok, message=message))
                elif follow == 'sampler':
                    run.runner.pressure = 10
                elif follow:
                    run.sup.request_stop(follow, done(1))
                run.run_until(run.now + 6, live=True)
                run.cut('after answer and sampler')
            self.assertEqual(budget, [])
            self.assertEqual(len(run.prisms), int(will_start or follow in ('anyway', 'retry', 'restart', 'sampler')))
            answers = [dict(reply) for _, reply in run.answers]
            self.assertEqual(len(answers), 1 + int(bool(follow and follow != 'sampler')))
            self.assertTrue(answers[0]['ok'])
            if not will_start:
                if start == 'waits' or sample is None:
                    self.assertIn('cannot read the memory pressure', answers[0]['message'])
                    self.assertIn('world on --anyway', answers[0]['message'])
                else:
                    self.assertIn('when there is room', answers[0]['message'])
            if follow in ('world off', 'stop', 'logout', 'shutdown'):
                self.assertIn('The waiting start was cancelled.', answers[-1]['message'])
            counts['cases'] += 1

            round_trips = {}
            def replay(cut, login, durable, first, context=False):
                # The two power-loss images may differ at the settings rename. Reboot expires
                # every login choice. The original process and its successors share no sample.
                files = dict(cut.durable if durable else cut.files)
                round_trips.setdefault((files.get(state), files.get(settings)), cut)
                picture = json.loads(files.get(settings, b'{}')).get('home') == 'picture'
                expected = 'off' if picture else ('start' if login.new else cut.facts.on_rest)
                ending = run.replay(cut, login, durable=durable, observe=first, same_context=context, horizon=6)
                if ending.state == 'STOPPING':
                    self.assertFalse(login.new)
                    self.assertTrue(cut.labwc_exit_at is not None or login.labwc not in dict(cut.processes))
                    self.assertEqual(ending.starts, 0)
                elif expected == 'start':
                    self.assertEqual((ending.state, ending.starts), ('STARTING', 1))
                else:
                    self.assertEqual((ending.state, ending.reason, ending.starts), ('OFF', expected, 0))
                self.assertEqual(ending.unsafe_starts, 0)
                if login.new:
                    self.assertIsNone(run.sup.chosen())
                counts['first' if first else 'second'] += 1

            children = set()
            for cut, name in tuple(run.cuts.items()):
                visible = dict(cut.files)
                self.assertEqual(json.loads(visible.get(settings, b'{}')).get('home') == 'picture',
                                 cut.facts.on_rest == 'off', name)
                self.assertFalse(any(b'anyway' in blob for blob in visible.values()), name)
                for login, durable in ((sweep.SAME, False), (sweep.NEXT, False),
                                       (sweep.REBOOT, True), (sweep.REBOOT, False)):
                    with self.subTest(cut=name, login=login.name, durable=durable):
                        replay(cut, login, durable, True)
                        for child in run.cuts:
                            children.add((child, login, False, True))
                            next_login = sweep.Login('another labwc', new=True, labwc=login.labwc + 1)
                            children.add((child, next_login, False, False))
                            children.add((child, sweep.REBOOT, True, False))
                            children.add((child, sweep.REBOOT, False, False))
            for child, login, durable, context in children:
                with self.subTest(successor=login.name, durable=durable, context=context):
                    replay(child, login, durable, False, context)

            # Image changes happen at reboot. Identical state/settings pairs exercise the
            # same historical reader even if the original runner calls and clocks differ.
            scratch = run.fixture.root / 'rollback'
            scratch.mkdir()
            old_state, old_settings = scratch / state.name, scratch / settings.name
            for (record, style), cut in round_trips.items():
                for path, data in ((old_state, record), (old_settings, style)):
                    if data is None:
                        path.unlink(missing_ok=True)
                    else:
                        path.write_bytes(data)
                self.r29_state.load(old_state).save(old_state)
                self.assertNotIn('choice', json.loads(old_state.read_bytes()))
                self.assertNotIn('home', self.r29_settings['load'](old_settings, report=False))
                for rewrite in (False, True):
                    if rewrite:
                        self.r29_settings['set_value']('look', 'A', old_settings)
                    files = {state: old_state.read_bytes()}
                    if old_settings.exists():
                        files[settings] = old_settings.read_bytes()
                    returned = replace(cut, files=tuple(files.items()), durable=tuple(files.items()))
                    end = run.replay(returned, sweep.REBOOT, horizon=6)
                    picture = not rewrite and style and json.loads(style).get('home') == 'picture'
                    self.assertEqual((end.state, end.reason, end.starts),
                                     ('OFF', 'off', 0) if picture else ('STARTING', None, 1))
                    counts['rollback'] += 1

    def test_world_off_crash_sweep(self):
        if os.environ.get('ARESOS_SWEEP_CASE') not in (None, '', 'world off'):
            return
        previous = logging.root.manager.disable
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, previous)
        cases = [sweep.Case('world off', start) for start in ('world', 'loading', 'quit', 'due')]
        cases += [sweep.Case('world off', join=join, when=when)
                  for join in ('stop', 'logout', 'restart', 'shutdown')
                  for when in ('before-save', 'after-signal', 'overrun')]
        cases.append(sweep.Case('world off', join='shutdown', when='before-save', variant='save-refused'))
        counts = Counter()

        def picture_in(files):
            return json.loads(files.get(settings, b'{}')).get('home', 'minecraft') == 'picture'

        def check(end, picture, *, unsaved=False):
            self.assertEqual(picture_in(run.files), picture)
            self.assertEqual((end.consecutive, end.failures), (int(case.start == 'due'),) * 2)
            self.assertEqual(end.latch, 'unsaved' if unsaved else None)
            self.assertEqual(end.unsafe_starts, 0)
            if picture:
                self.assertEqual((end.starts, end.game, end.lock, end.window), (0, False, False, False))
                if end.state != 'STOPPING':
                    self.assertEqual((end.state, end.reason, end.home, end.search), ('OFF', 'off', True, 'view'))
            elif unsaved and end.state != 'STOPPING':
                self.assertEqual((end.state, end.reason, end.starts), ('RECOVERY', 'unsaved', 0))
            for index, pairs in end.answers:
                reply = dict(pairs)
                message = reply['message']
                if any(promise in message for promise in (
                        'Picture is now your home.', 'Your home changes when Minecraft has closed.',
                        'Your home changes as soon as Minecraft has let go of its files.')):
                    self.assertTrue(picture)
                    self.assertEqual(end.starts, 0)
                if case.callers[index] == 'restart':
                    self.assertFalse(reply['ok'])
                    self.assertIn('not started again', message)
                if case.callers[index] == 'logout':
                    self.assertFalse(reply['ok'])
                    self.assertIn('Not logged out', message)

        def replay(cut, login, durable, *, observe, context=False):
            # For a successor cut, use the power-loss pairs to distinguish a cancellation
            # already written by the first adopter from one it was just about to write.
            files = dict(cut.durable if durable else cut.files)
            state = json.loads(files.get(state_file, b'{}'))
            record = state.get('stop') or {}
            open_pick = record.get('open') and record.get('style') == 'picture'
            marked = open_pick and record.get('sigterm') is True
            saved = record.get('save') in ('saved', 'nothing')
            dead = (login.reboot and not context or sweep.JAVA not in dict(cut.processes))
            exits = cut.wrapper and cut.wrapper.exit_at is not None
            resumes = open_pick and record.get('kind') == 'shutdown' and not marked
            picture = picture_in(files) or bool(open_pick and (
                saved and (dead or exits) or not dead and resumes))
            unsaved = state.get('reason') == 'unsaved' or bool(
                open_pick and not saved and (dead or exits and not resumes))
            end = run.replay(cut, login, durable=durable, observe=observe, same_context=context,
                             inputs=sweep.Replay(save='saved'))
            check(end, picture, unsaved=unsaved)
            if not dead and not exits and not resumes:
                self.assertEqual((end.game, end.starts), (True, 0))
            if marked and not dead and not exits:
                self.assertTrue(end.game)
                self.assertEqual(end.signals, cut.signals)
            if dead and not picture and not unsaved and login.reboot and not context:
                self.assertEqual(end.starts, 1)
            return end

        for case in cases:
            with self.subTest(case=case.name):
                run = self.run_case(case)
                (run.fixture.root / 'world-switch').touch()
                settings = run.roots[2] / 'aresos/settings.json'
                state_file = sweep.Path(run.paths.state_file)
                # Reuse the installed program's code, never a read or a write result.
                program = sweep.desktop.runpy.run_path(run.fixture.settings_program)
                with mock.patch.object(sweep.desktop.runpy, 'run_path', return_value=program):
                    live = run.trace()
                    self.assertEqual(len(live.answers), len(case.callers))
                    first = dict(live.answers[0][1])
                    promise = ('Your home changes when Minecraft has closed.' if case.when == 'overrun'
                               else 'Picture is now your home.')
                    if case.variant == 'save-refused':
                        self.assertIn('home style was not changed', first['message'])
                        check(live, False, unsaved=True)
                    else:
                        self.assertIn(promise, first['message'])
                        check(live, True)
                    second = {}
                    for cut, boundary in tuple(run.cuts.items()):
                        logins = [sweep.SAME, sweep.NEXT, sweep.REBOOT]
                        if case.join == 'shutdown':
                            logins += [sweep.UNKNOWN, sweep.STOPPING]
                        for login in logins:
                            for durable in (False, True) if login.reboot else (False,):
                                with self.subTest(cut=boundary, login=login.name, durable=durable):
                                    facts = cut.durable_facts if durable else cut.facts
                                    files = dict(cut.durable if durable else cut.files)
                                    # This expectation comes from the live request and its save event.
                                    if facts.stop_opened:
                                        record = json.loads(files[state_file])['stop']
                                        self.assertEqual(record['style'], 'picture')
                                        if facts.save_marked:
                                            self.assertEqual(record['save'], 'error' if case.variant == 'save-refused' else 'saved')
                                        if not record['open'] and case.variant != 'save-refused':
                                            self.assertTrue(picture_in(dict(cut.durable)))
                                    end = replay(cut, login, durable, observe=True)
                                    if (case.start != 'world' and not login.new and facts.accepted
                                            and not picture_in(files)):
                                        self.assertEqual((end.state, end.reason, end.starts), ('OFF', 'quit', 0))
                                    if case.start != 'world' and not picture_in(files):
                                        owes_start = login.new or (not facts.accepted and case.start != 'quit')
                                        self.assertEqual(end.starts, int(owes_start))
                                    counts['first'] += 1
                                    for child, name in run.cuts.items():
                                        second.setdefault((child, login, True, False), (boundary, name))
                                        for old in (True, False):
                                            second.setdefault((child, sweep.REBOOT, False, old), (boundary, name))
                    for (child, login, context, durable), (first, name) in second.items():
                        with self.subTest(first=first, second=name, login=login.name, durable=durable):
                            replay(child, login, durable, observe=False, context=context)
                            counts['second'] += 1
        self.assertGreater(counts['second'], counts['first'])
        print(f'World off sweep {len(cases)} cases, {counts["first"]} first and {counts["second"]} second replays.')

    def test_picture_crash_sweep(self):
        if os.environ.get('ARESOS_SWEEP_CASE') not in (None, '', 'picture'):
            return
        previous = logging.root.manager.disable
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, previous)
        cases = [sweep.Case(op, start) for start in ('picture', 'picture-adopted')
                 for op in ('idle', 'stop', 'restart', 'logout', 'shutdown')]
        cases += [sweep.Case(op, 'picture-adopted', variant='late-report') for op in ('quit', 'crash')]
        cases.append(sweep.Case('stop', 'picture', variant='late-wrapper'))
        cases.append(sweep.Case('stop', 'picture-adopted', join='shutdown', when='after-signal'))
        totals = Counter()

        def check(run, end):
            self.assertEqual((end.starts, end.admissions, end.unsafe_starts, end.waited_for_restart), (0, 0, 0, False))
            if not (end.game or end.lock or end.state == 'STOPPING'):
                self.assertEqual((end.state, end.reason, end.window, end.home, end.search, run.sup.chosen() is not None),
                                 ('OFF', 'off', False, True, 'view', False))

        for case in cases:
            with self.subTest(case=case.name):
                run = self.run_case(case)
                switch = run.fixture.root / 'world-switch'
                switch.touch()
                live = run.trace()
                check(run, live)
                if case.operation == 'restart':
                    _, answer = live.answers[0]
                    self.assertFalse(dict(answer)['ok'])
                    self.assertIn('Picture', dict(answer)['message'])
                if case.operation in ('quit', 'crash'):
                    self.assertEqual((live.state, live.consecutive), ('OFF', int(case.operation == 'crash')))
                for cut, boundary in tuple(run.cuts.items()):
                    for login in (sweep.SAME, sweep.NEXT, sweep.REBOOT):
                        with self.subTest(boundary=boundary, login=login.name):
                            inputs = sweep.Replay(save='saved')
                            check(run, run.replay(cut, login, durable=login.reboot, observe=True, inputs=inputs))
                            totals['first'] += 1
                            for second in tuple(run.cuts):
                                check(run, run.replay(second, login, same_context=True, inputs=inputs))
                                totals['second'] += 1
        self.assertGreater(totals['first'], len(cases))
        self.assertGreater(totals['second'], totals['first'])
        print(f'Picture sweep {len(cases)} cases, {totals["first"]} first and {totals["second"]} second replays.')

    @staticmethod
    def find_cut(run, boundary):
        return next(cut for cut, name in run.cuts.items() if boundary in run.aliases[name])

    def named_cut(self, case, boundary, login, want, code, results, *, horizon=None):
        run = self.run_case(case)
        run.trace()
        cut = self.find_cut(run, boundary)
        if code == 'D1':
            self.assertIsNone(cut.labwc_exit_at, 'the compositor had already been signalled')
        ending = run.replay(cut, login, horizon=horizon)
        results.record(case, 'named', 1, boundary, differences(want, ending, cut=cut), code)

    def test_t645_interrupted_logout_strands_the_session(self):
        results = Results()
        for start in ('world', 'quit'):
            self.named_cut(sweep.Case('logout', start), 'runner after request_windows#1', sweep.SAME,
                           Want('RECOVERY', 'quit'), 'D1', results, horizon=600)
        results.check(self, select=lambda key: key[1] == 'named' and key[-1] == 'D1')

    def test_accounted_stop_is_undone_after_the_lock_is_free(self):
        results = Results()
        self.named_cut(sweep.Case('stop'), 'wrapper released lock#1', sweep.SAME,
                       Want('RECOVERY', 'quit'), 'D2', results)
        results.check(self, select=lambda key: key[1] == 'named' and key[-1] == 'D2')

    def test_nothing_to_stop_is_followed_by_java_while_prism_loads(self):
        results = Results()
        case = sweep.Case('stop', 'loading', variant='late-wrapper')
        end = self.run_case(case).trace()
        results.record(case, 'named', 0, 'answer and late wrapper', reply_differences(case, end, interrupted=False), 'D3')
        results.check(self, select=lambda key: key[1] == 'named' and key[-1] == 'D3')

    def test_his_quit_leaks_into_the_next_labwc_only_with_the_kept_folder(self):
        results = Results()
        case = sweep.Case('idle', 'quit')
        for login in (sweep.NEXT, sweep.REBOOT):
            self.named_cut(case, 'at rest#1', login, Want('STARTING', starts=1), 'D4', results)
        results.check(self, select=lambda key: key[1] == 'named' and key[-1] == 'D4')

    def test_unconfirmed_shutdown_can_call_off_the_plain_stop(self):
        results = Results()
        for case, login, save in SHUTDOWN_SAVE_CASES:
            run = self.run_case(case)
            run.trace()
            boundary = 'save answer received#1'
            cut = self.find_cut(run, boundary)
            want = expected(case, cut, login, save=save)
            got = run.replay(cut, login, inputs=replay_inputs(cut, login, save=save))
            results.record(case, 'named', 1, boundary, differences(want, got), 'R17-save')
        results.check(self, select=lambda key: key[1] == 'named' and key[-1] == 'R17-save')

    def test_retry_rechecks_an_unconfirmed_shutdown(self):
        results = Results()
        wants = {True: Want('STOPPING', 'session'), False: Want('STARTING', starts=1),
                 None: Want('RECOVERY', 'quit')}
        for case, login in SHUTDOWN_RETRY_CASES:
            want = wants[login.system]
            run = self.run_case(case)
            run.trace()
            cut = self.find_cut(run, 'at rest#1')
            initial = run.replay(cut, sweep.UNKNOWN)
            results.record(case, 'named', 1, 'replacement before retry',
                           differences(Want('RECOVERY', 'quit'), initial), 'R17')
            run.runner.system = login.system
            (ok, message), _, got, _ = run.continue_with_retry()
            diff = differences(want, got)
            if ok != (login.system is False):
                diff += (('retry accepted', ok, login.system is False),)
            if login.system is None:
                message = message.lower()
                if not (any(word in message for word in ('confirm', 'check', 'tell', 'verify', 'unknown',
                                                         'timed out', 'timeout', 'uncertain', 'no answer'))
                        and any(word in message for word in ('shutdown', 'session', 'system', 'stopping'))):
                    diff += (('retry explains uncertainty', message, 'why shutdown could not be confirmed'),)
            results.record(case, 'named', 1, 'after retry', diff, 'R17-retry')
        results.check(self, select=lambda key: key[1] == 'named' and key[0].startswith('shutdown/quit/retry-'))

    def test_retry_while_stuck_keeps_the_saved_close(self):
        results = Results()
        case = STUCK_RETRY
        run = self.run_case(case)
        run.trace()
        cut = self.find_cut(run, 'runner after signal_jvm#1')
        stuck = run.replay(cut, sweep.SAME, horizon=sweep.desktop.STOP_BUDGET + 1)
        results.record(case, 'named', 1, 'before retry',
                       differences(Want('RECOVERY', 'stuck', game=True, signals=cut.signals), stuck), 'R29-retry')
        record = run.sup.open_stop()
        (ok, _), immediate, settled, after_retry = run.continue_with_retry()
        # A hung JVM can keep reporting ready after SIGTERM. Retry only clears the window.
        diff = differences(Want('IN_WORLD', game=True, signals=cut.signals), immediate)
        if not ok:
            diff += (('retry accepted', ok, True),)
        if record != after_retry:
            diff += (('retry changed the open stop', True, False),)
        if stuck.has_closed_choice != immediate.has_closed_choice:
            diff += (('retry changed the closed choice', True, False),)
        results.record(case, 'named', 1, 'retry while Java lives', diff, 'R29-retry')
        diff = differences(Want('RECOVERY', 'quit', signals=cut.signals), settled)
        if not record or (record.get('save'), record.get('sigterm')) != ('saved', True):
            diff += (('record before retry', 'no confirmed close', 'confirmed close with SIGTERM recorded'),)
        results.record(case, 'named', 1, 'after Java exits', diff, 'R29-retry')
        results.check(self, select=lambda key: key[1] == 'named' and key[-1] == 'R29-retry')

    def test_prism_click_after_quit_keeps_its_crash_deadline(self):
        results = Results()
        case = sweep.Case('crash', 'quit', variant='prism-click')
        run = self.run_case(case)
        ending = run.trace()
        want = Want('STARTING', count=1, starts=1, admissions=1)
        results.record(case, 'named', 0, 'click, crash and restart', differences(want, ending, live=True), 'S7-click')
        cut = self.find_cut(run, 'wrapper released lock#1')
        waiting = run.replay(cut, sweep.SAME, horizon=0)
        diff = differences(Want('STARTING', 'restarting', count=1), waiting)
        if not waiting.deferred_start:
            diff += (('deadline', 'absent', 'kept'),)
        results.record(case, 'named', 1, 'replacement in the wait', diff, 'S7-click')
        settled = run.replay(cut, sweep.SAME)
        results.record(case, 'named', 1, 'deadline elapsed', differences(want, settled), 'S7-click')
        results.check(self, select=lambda key: key[1] == 'named' and key[-1] == 'S7-click')


# case | login | replay depth | rule | cut numbers | checksum of (number, boundary, mismatch) | first example
# Cut numbers are local to each case, login and depth, in traversal order. Ranges list *every* failing cut.
# The checksum also detects a changed boundary or ending at any of those numbers. Run with
# ARESOS_SWEEP_CASE and optionally ARESOS_SWEEP_CUT (for example same:2:18) to print the actual boundaries.
#
# What is left after step 372b:
# - stop/loading/late-wrapper, D3 and R3: GATE-2-OFF section 13, known limit 6. The wrapper that Prism sent off before
#   the stop is admitted like a click of his own. R3 is the same start, with its supervisor dying in the hand-off.
BASELINE = """
stop/loading/late-wrapper|live|0|D3|1-2|c585d9e62e5a24a53d5ab7569957689d0d4df39f7a7b4d29a65960bb3653b047|at rest: (('state', 'IN_WORLD', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('search', 'world', 'view'), ('game', True, False), ('lock', True, False), ('admissions', 1, 0))
stop/loading/late-wrapper|named|0|D3|1|c3f0ecf6d025501a0373ef525d982dfe9fbbefd7ddb13dd8b12e8fc86f9cfc3b|answer and late wrapper: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|next|1|D3|10-13|b14e064d32b2c35014bf5e442e3d3fe523f17956613a75f53bb55394f8467be4|runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|next|2|D3|68-76|a790a0b2517aaa15bb6ea44b02bed6baa5bbcf4f9b1030e0d6451f4b5701b791|runner before alive#1 > runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|same|1|D3|10-13|b14e064d32b2c35014bf5e442e3d3fe523f17956613a75f53bb55394f8467be4|runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|same|1|R3|8-9|52f86dcf72c4dd95c3cc98c28d5172ebddbf20d1722080a45cbb938e0f585f9d|wrapper reports Java PID#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/loading/late-wrapper|same|2|D3|48-53|5757b13e4841c2c3c1cdb023c6e2e17c689d6893931e7891373137ebae767fa8|runner before alive#1 > runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|same|2|R3|19-47|6df06833812db998a14f0211bf28b7cc5316fd2b6ca3c5af25b92a6809cc947a|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
"""
