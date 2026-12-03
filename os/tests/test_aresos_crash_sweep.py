"""Gate 2, step 1. Replay today's operations against the switchless rules of section 5."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import hashlib
import logging
import os
import unittest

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
        if results.selected in NAMED_ONLY:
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
BASELINE = """
crash/due|next|1|D4|1-3,10-11,16-23|b6c89986c0f034180bf16a4889747052e52a4d6838de6abfa82966f0fb5de314|entry#1: (('deferred_start', True, False),)
crash/due|next|2|D4|1-3,8-9,11,37-44,89-96,106-112,121-129,134-144,147-151,156-160,162,164-165|0133689ba6110cc3799a9423cc94f11edd597c571b3462e7d19001f381f7176d|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
crash/due|next|2|R3|54-61,71-78|4daa41a3a1d05bc4fdff9db47b9c2d82cc9cc3502bd28e1c34bdcd74e0a9480e|wrapper reports Java PID#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/handoff|next|1|D4|2-3,9-17|07ff05730065452e0e9b78cc85088a353ad8e47ff1ed417cba915ed1b03e4cda|wrapper reports Java PID#1: (('waited_for_restart', True, False),)
crash/handoff|next|2|D4|4-11,59-66,76-82,91-99,104-110,112-116,121-125,127,129-131,133|9c000898dd79d43c7ed14786e0160a23d7f2a72e15afae5bc58a8fab075ddc68|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/handoff|next|2|R3|21-28,39-46|112b796e0c01d5ca950761efb76a499c48c4e9d7e1e9b24d075955c92c3e0d4f|wrapper reports Java PID#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/loading|next|1|D4|5-6,12-20|2c5f17ed683875dddbfde06d597aef77a33b672565f54229a50430b099c417c1|wrapper reports Java PID#1: (('waited_for_restart', True, False),)
crash/loading|next|2|D4|14-21,69-76,86-92,101-109,114-120,122-126,131-135,137,139-141,143|8a9fabb79b0a7cd6a578c97a47d39af6590bc30846834dbd0afd20eeb26d3d98|wrapper accepted#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/loading|next|2|R3|31-38,49-56|0dea88a0efd4efff1490969568ff97f3291313753d902a226f31f159842bca6d|wrapper reports Java PID#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/quit/prism-click|next|1|D4|1,6-7,12-20|273bcc3adf67bcd58015cb3162dc7ad55c83e4f910efad62fbbc5f163804faba|entry#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
crash/quit/prism-click|next|1|R2|2|1bd7187d297c492c7dc1e2d89c4bc563daf5dc9ae9382676922075048ce65333|runner before guard_active#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
crash/quit/prism-click|next|2|D4|1-3,17-24,67-74,84-90,99-107,112-118,120-124,129-133,135,137-139,141|bcbfc4ee0c56fe56f9f4f3e6fa8b60ceaafa10e40de1d3511b00dd05f5714da2|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
crash/quit/prism-click|next|2|R3|34-41,51-58|5e9f6cce2e6f8ad4fd3dd6b1d8fea2f8f6bac0787fd7df0d321da0503d143535|wrapper reports Java PID#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/quit/prism-click|same|1|R2|3|638c5b43e03d63bd748dc2c1b5c512cb954d3b0728db307c77212dd0f32fdd7a|rename after desktop.json#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
crash/quit/prism-click|same|2|R2|3-6|c54b84b6eec43bbf298264e26203bea81421e98c0050f0933a5e18b2f1da40b5|rename after desktop.json#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
crash/world|next|1|D4|5-13|07ff00b96d25a569e885d61767ad5a930527ca9acc176658cc9038d20ec1c4a2|rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world|next|2|D4|8-15,25-31,40-48,53-59,61-65,70-74,76,78-80,82|c67e32167a2bd28887b7b41703973c6d65039178f7aebb6c31580aee89d74543|Java exit pending#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world/after-stop|live|0|R9|1|7ed45de0b87d89f97fdde602d4c9e55fc731bcd583a873ada9913ba68e64421c|at rest: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
crash/world/after-stop|next|1|D4|8-18|018c0a080aede312f7f1ec9fd5fd35c40ffd5aff9503605f2bbc668bb4cc2379|rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world/after-stop|next|2|D4|11-18,27-30,42-49,57-59,62-69,74-83,88-93,98-101,106-109,114-116,121-122,124|a4e69d685f2b9cfb5f589f53574a10a385d6184b3f1043c252d07ffc7a1518bd|Java exit pending#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world/after-stop|same|1|R9|14-22|c26effd1cfc585a8bc54b34836d5a4cd11635aa32a44f32ecf7a8e86be193a38|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
crash/world/after-stop|same|2|R9|79-112|f47968609969102454dbb35544b71110b37568b56fea607718c5038ddcb577bc|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
crash/world/late-report|next|1|D4|8-14|0675ef20c854cfc3b2a1e18ca362e5f55f59368005d2b436b583d8832beec760|rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world/late-report|next|2|D4|11-17,33-40,48-50,53-60,65-74,79,81-82|2e55c4aa45e12c16c82c087e424168aa8b915b413761febecad1f107360366de|Java exit pending#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
idle/quit|named|1|D4|1|4eaf163f020af821176a39a9cbf5f1e2666a3c5d62dc9481dcb01a8ffc65af47|at rest#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
idle/quit|next|1|D4|1-3|94b313d359ed29341cf0ab9602eb0b90b75bbd2e26e2cda7ac3d7451f6dc17d6|entry#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
idle/quit|next|2|D4|1-8|5ee9c65316cbf2cca119279f2b0a621507150dfa7cb17967af7895baf87420e4|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
idle/quit|stopping|1|R17|1-3|783539e67ed75ac75811e9901544a78d5ab06f809f634bb3b9dd962a432d2304|entry#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
idle/quit|stopping|2|R17|1-5|8752cc8ea295b5ec92714af90ef4e22ec676b27240917e4937c57be2dc5f9bac|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/auth|next|1|D4|1-7|e43a992ce9ed70acbba8110da3a65098036ec80256a74d32b78e8b21d7f01d91|entry#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
logout/auth|next|2|D4|1-18|3fe660170f5ca4091ef8b9fa7c54d3afc6a3cf709beaba56e5fef68fba48f31c|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
logout/auth|same|1|D1|2-3|7e5858214276ce4a99767f170934725ab00c32cb3f11379ccc7904fbc094ff8f|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/auth|same|2|D1|3-5|ff1d6bbab5d4aa87cdaabd1ef847f0d2491054df475286f51ba6ec03e318a33f|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/auth|stopping|1|R17|1|8cd51f682ffa1af63c3a9af60083e32100ca5139ea9c19514daf59f2a1f85afa|entry#1: (('state', 'AUTH_REQUIRED', 'STOPPING'), ('reason', 'auth', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/auth|stopping|2|R17|1-2|20dac08da6d9545602628ccae34c7ac8426e29256a195ae75cec32c81a060a8f|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STOPPING'), ('reason', 'auth', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/auth|unknown|1|D1|2-3|7e5858214276ce4a99767f170934725ab00c32cb3f11379ccc7904fbc094ff8f|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/auth|unknown|2|D1|3-5|ff1d6bbab5d4aa87cdaabd1ef847f0d2491054df475286f51ba6ec03e318a33f|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/due|next|1|D4|1-7|0e42c9bfb4d1a7feeb298d475ad815f8722463f78119f4943a0703f57e41c6b2|entry#1: (('deferred_start', True, False),)
logout/due|next|2|D4|1-3,8-10,15-16,18-20,25-27,32-33|2897346c5fa8057841f1d2afbc8c54dc0b81b0e3d55294f1f9c42cc12f7219ed|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
logout/due|same|1|D1|2-3|26bab3cf917879732a9c5e21abba7f201bd2f3c2ade182ba8ed1caa0df3a9c68|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/due|same|2|D1|7-9|bdc71cc11f440eaa6ae98d0e3f6735b9bdffdf7eeb073ca8a9a07666a36639ab|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/due|stopping|1|R17|1|f3d89771e7aee58a80b55cd1bd1c6ea1133075ed95c9a1c58acdae12efebf41b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/due|stopping|2|R17|1-6|076f44a46958a0ee28bd8df47c0ab1464151f7b8054b75094740706cdb34505f|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/due|unknown|1|D1|2-3|26bab3cf917879732a9c5e21abba7f201bd2f3c2ade182ba8ed1caa0df3a9c68|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/due|unknown|2|D1|7-9|bdc71cc11f440eaa6ae98d0e3f6735b9bdffdf7eeb073ca8a9a07666a36639ab|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/handoff|next|1|D4|3-4,6,12-19|1bf8267283c7ce94ca6cd2ec20315f96d35a438c20c879e7dbccd842ca4c013e|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/handoff|next|1|R28|20-27|64323f0df49d4ec53c775a69960eb6971197803dd7ad471fdd57259c1d345ca2|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/handoff|next|1|R3|5|1ed4e12a03e5d4296908e2c547fad5991c4d5de14e7a5254dcfbbfd618c046ca|wrapper reports Java PID#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
logout/handoff|next|2|D4|4-11,19-26,31-36,40-47,109-116,127-135,139-148,152-160,164-171,173,177-181|5029efc14272ede086b46b32fce92003f8b58c0ad1741e06fe4e05aa2a65a512|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
logout/handoff|next|2|R28|37-39,117-124,136-138,149-151,161-163,172,174-176,182,185,188,191,193,195,197,199|4314b5e0b330b79a670e2f0dde0db8ffd86045bb9be80cde76329a884c59c5f9|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/handoff|next|2|R3|48-61,70-77|8e81b4fb99298e4a4b889467c33b67b5a32cba6a2c2478b5122ca07ca6874126|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
logout/handoff|same|1|D1|2-4,15-30|a8f058456ccd11eae5a9348b2770403972b813015dd530d48627390e12e6d366|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/handoff|same|1|R3|5-6|4d45ae9ef02f7933f3bbe515390f8e93c51789f9759cead4ba745b655b20db8b|wrapper reports Java PID#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1), ('blocked', True, False))
logout/handoff|same|2|D1|15-39,126-190|3f32e6dfacb15bcdce3c12cd5a1692b873147c9b14ed284b4084c99e80c8dc0a|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/handoff|same|2|R3|40-72,108-117|265713bf29766640b52435d40ad64c53fcf7d983bc83642bb3950c4ff534c2f1|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1), ('blocked', True, False))
logout/handoff|stopping|1|R17|1,10-14|c0d4497e79f96b507a812a3e9970320edbbfff241aee6300f4cf3b80e0eccf82|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/handoff|stopping|1|R3|5-6|692468c878e6e75aa15c4db56f6a6d318fafe60a65e87ad4a8b0192ba491a100|wrapper reports Java PID#1: (('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
logout/handoff|stopping|2|R17|1-14,139-175|cbf71629bc08acf257e6f44f3eb3c313a991b62c9aacaa426f490c672967d652|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/handoff|stopping|2|R3|40-72|183b78964d332bf493a7092b1f435ca3460901676ed2d1489ede7b8f2da6ee32|wrapper reports Java PID#1 > runner before start_helper#1: (('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
logout/handoff|unknown|1|D1|2-4,15-30|a8f058456ccd11eae5a9348b2770403972b813015dd530d48627390e12e6d366|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/handoff|unknown|1|R3|5-6|4d45ae9ef02f7933f3bbe515390f8e93c51789f9759cead4ba745b655b20db8b|wrapper reports Java PID#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1), ('blocked', True, False))
logout/handoff|unknown|2|D1|15-39,126-190|3f32e6dfacb15bcdce3c12cd5a1692b873147c9b14ed284b4084c99e80c8dc0a|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/handoff|unknown|2|R3|40-72,108-117|265713bf29766640b52435d40ad64c53fcf7d983bc83642bb3950c4ff534c2f1|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1), ('blocked', True, False))
logout/internet|same|1|D1|2-4|a293b00351bb9ab7ba0bf0e11af71166c5f044dae42cb768ceb2ff148d9caa1e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/internet|same|2|D1|5-9|441975ea58d1903d5217ea924c87ea380a502ab0e2ac06ec42b45b934925738b|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/internet|stopping|1|R17|1|f3d89771e7aee58a80b55cd1bd1c6ea1133075ed95c9a1c58acdae12efebf41b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/internet|stopping|2|R17|1-4|6e2e503dd04f2c09c11f0c928a6a1de1c08000f6650c344437d5b1afde027948|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/internet|unknown|1|D1|2-4|a293b00351bb9ab7ba0bf0e11af71166c5f044dae42cb768ceb2ff148d9caa1e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/internet|unknown|2|D1|5-9|441975ea58d1903d5217ea924c87ea380a502ab0e2ac06ec42b45b934925738b|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/latch|same|1|D1|2-4|0d0b02f3201f3ee120bf03b09e07508c122d6c1290b1c819cfa8f45cf57fe990|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/latch|same|2|D1|3-7|ee61f1bee635508df9619fecc8e60cb1af1c89463005e4627b0ef7622d19bd1c|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/latch|stopping|1|R17|1|adec54e5700aba0fb0cda1f9af534ac4f79f34837093319df5f7a6618e5340d2|entry#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'crashes', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/latch|stopping|2|R17|1-2|02b2cd77a2eeb454d5098e46000ae94fce03a7191a04916fa7c5f69c96d3ce89|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'crashes', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/latch|unknown|1|D1|2-4|0d0b02f3201f3ee120bf03b09e07508c122d6c1290b1c819cfa8f45cf57fe990|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/latch|unknown|2|D1|3-7|ee61f1bee635508df9619fecc8e60cb1af1c89463005e4627b0ef7622d19bd1c|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/loading|same|1|D1|2-3|26bab3cf917879732a9c5e21abba7f201bd2f3c2ade182ba8ed1caa0df3a9c68|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/loading|same|2|D1|5-7|b78e28931cb7f7cc3de42ded66a1f4b04dec99973ca78f7edf88579e2f357bcb|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/loading|stopping|1|R17|1|f3d89771e7aee58a80b55cd1bd1c6ea1133075ed95c9a1c58acdae12efebf41b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/loading|stopping|2|R17|1-4|6e2e503dd04f2c09c11f0c928a6a1de1c08000f6650c344437d5b1afde027948|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/loading|unknown|1|D1|2-3|26bab3cf917879732a9c5e21abba7f201bd2f3c2ade182ba8ed1caa0df3a9c68|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/loading|unknown|2|D1|5-7|b78e28931cb7f7cc3de42ded66a1f4b04dec99973ca78f7edf88579e2f357bcb|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/quit|named|1|D1|1|6a2d512aa804cea377f2657c4a03ac723ba463cd27f62c867a5df70b5a28ec36|runner after request_windows#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/quit|next|1|D4|1-7|1c5915a4e759fc98f6a088ee88a39a6e278af9449f74695e8c7f0dd242fcbd02|entry#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/quit|next|2|D4|1-18|da51964462ff4cc1be3b7cc0181b404eec3cb632b15a602b5f1c66aeb4413bb5|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/quit|same|1|D1|2-3|26bab3cf917879732a9c5e21abba7f201bd2f3c2ade182ba8ed1caa0df3a9c68|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/quit|same|2|D1|3-5|36562454f55b5fe4683035efc3a58f67a6b476f60f47bdd058129f6d29738806|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/quit|stopping|1|R17|1|7017e805cf76f96d774579ed23f68145e0cacfee5bf87a648e2c4bd8a0fbcc19|entry#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/quit|stopping|2|R17|1-2|1d450da8af6fd05284d53a8ad1bddc438f0236d5ec03134079633722cf501eb4|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/quit|unknown|1|D1|2-3|26bab3cf917879732a9c5e21abba7f201bd2f3c2ade182ba8ed1caa0df3a9c68|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/quit|unknown|2|D1|3-5|36562454f55b5fe4683035efc3a58f67a6b476f60f47bdd058129f6d29738806|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/setup|next|1|D4|1-7|1cee0be0ae9c6c14f61f9213a4b77c00334230d252da9a700c257b0a8ae8bd85|entry#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
logout/setup|next|2|D4|1-18|3da16e32d47ce4c6c8186731a1792bbfc1221c6206cb86caeb4560008daaed2f|entry#1 > runner before start_helper#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
logout/setup|same|1|D1|2-3|24eb23594abbcd6a7213bb81ef0a292d21cb016f850a1974ac1bb0db8a5e4e69|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/setup|same|2|D1|3-5|f37a04343f692b305fc3b4175fada6237d9ff26142732574c804a63046177c29|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/setup|stopping|1|R17|1|2288f42f78573b75b4ae7228859941ec5c061e96790f916bdbba277ea0093655|entry#1: (('state', 'SETUP', 'STOPPING'), ('reason', 'setup_closed', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/setup|stopping|2|R17|1-2|601dd5bdb761ad0daf20be3c8876ff22dd58829444ee688f44e5dab2d565e343|entry#1 > runner before start_helper#1: (('state', 'SETUP', 'STOPPING'), ('reason', 'setup_closed', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/setup|unknown|1|D1|2-3|24eb23594abbcd6a7213bb81ef0a292d21cb016f850a1974ac1bb0db8a5e4e69|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/setup|unknown|2|D1|3-5|f37a04343f692b305fc3b4175fada6237d9ff26142732574c804a63046177c29|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/world|named|1|D1|1|6a2d512aa804cea377f2657c4a03ac723ba463cd27f62c867a5df70b5a28ec36|runner after request_windows#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|next|1|D4|7-13|94a7ddefc30b5340114cdc703ac950af0fd5ba9897031ac1e82c4d4e404ead84|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world|next|2|D4|25-32,43-48,52-61,65-73,77-84,86,90-94|2c3e6ab8000c0d177befe476ea60b6fb05bbd2eb1fb6bdd786824897b0d4efe7|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world|next|2|R28|33-40,49-51,62-64,74-76,85,87-89,95,98,101,104,106,108,110,112|93fe938b6fd58e0440bc041a48a1894059e6eb9312d229ce2d9b1204f13fc6e8|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world|same|1|D1|9-24|2e6f5779194ae838b838cb02b9b236c8acb8ff155bfb973cf07a6c8e976d30d7|Java exit#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|same|1|R5|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world|same|2|D1|47-111|fe26e698b406a0430082cac2e0b831c64f487e02d065acfd2a1e76a2d8e94fc3|Java exit#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|same|2|R3|32-39|b8416125e4ec5324613eb95fc64d7c2571129d59077974cee3564c65bee014fb|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
logout/world|same|2|R5|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world|same|2|R8|40-41|629626f48020577ea8ab95f18f4c4f34ff4bf45dab01f1b6567beb921e48f764|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
logout/world|stopping|1|R17|5-8|77b1bc2188e40ee811d44d10b8dbec984ed67c3a7e324e7a70d7b390de486f17|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world|stopping|2|R17|85-118|322c60a049dd3485f62b848933e24b85d03ce89719f055a128367a9e7e31563d|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world|unknown|1|D1|9-24|2e6f5779194ae838b838cb02b9b236c8acb8ff155bfb973cf07a6c8e976d30d7|Java exit#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|unknown|1|R5|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world|unknown|2|D1|47-111|fe26e698b406a0430082cac2e0b831c64f487e02d065acfd2a1e76a2d8e94fc3|Java exit#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|unknown|2|R3|32-39|b8416125e4ec5324613eb95fc64d7c2571129d59077974cee3564c65bee014fb|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
logout/world|unknown|2|R5|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world|unknown|2|R8|40-41|629626f48020577ea8ab95f18f4c4f34ff4bf45dab01f1b6567beb921e48f764|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
logout/world/shutdown/after-signal|live|0|R30|2|6e919f2c006887dfa1c02bed9092e273a2fa50293b3c1f314a13cb7d82911ade|answers: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/after-signal|next|1|D4|7-9|3d523c6a6abf58526bf8a6073a2b6562705f66db73b19cca9c9c9d251d4653fe|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/after-signal|next|1|R17|10-12|17ed0e5316d1c0d523896348a4cd0be3b35809bf41fc91ebf23584227ab84337|rename after desktop.json#3: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
logout/world/shutdown/after-signal|next|1|R28|13-25|f4967f1080400e305149ef0f48f3feca262e8121f2c85f8e95d6e41961a00c54|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/after-signal|next|1|R30|28-30|f7a3647c4a4daf70737457ef84693d51e0cee1ce1c245ebcb208e4d66b1327eb|answer 1#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/after-signal|next|2|D4|25-32,43-53,64-74,85-87|b4437d6066f4588aa672a7b35a14fd7b4d3b7e7377a271d826f11258be05b01b|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/after-signal|next|2|R17|88-90,107-109,113|25b1e38723b26d513277fd296a975713b93b4f01204f4af745b622ce2e38cf0a|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
logout/world/shutdown/after-signal|next|2|R28|33-40,54-61,75-82,91-103,110-112,115-124,127-135,138-143,146-152,155,158,160,162,164,166|8168273aeee29917fead2a7454de9e2fdfa14b96ab19038b00b3dc78fd4f4b61|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/after-signal|next|2|R30|177-191|fde1dd33df5ac222115e980ccc7fff7f8b1774b58297c4b1706612852503c0ee|answer 1#1 > runner before start_helper#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/after-signal|reboot|1|R30|28-30|f7a3647c4a4daf70737457ef84693d51e0cee1ce1c245ebcb208e4d66b1327eb|answer 1#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/after-signal|reboot|2|R30|150-173|92b7f602b22af798ff96d3b261a96e33d443dff5f441094624e42c432380cc3c|answer 1#1 > fsync before temporary file#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/after-signal|same|1|R17|9-30|546dc307bd727fb29000a808202b84467ec4a846c51fca19a773c4531711d11e|rename after desktop-stopping.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/after-signal|same|1|R5|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/after-signal|same|2|R17|66-150|e17da73877f384554e602a5b5f5180677bf67c6b1adddbee30b6cfee2b32131e|rename after desktop-stopping.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/after-signal|same|2|R3|32-39,53-60|4e5bec3af804e2bf4da92dd54df1f0cbb380c15759883ab9c3e8823a6d383afc|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
logout/world/shutdown/after-signal|same|2|R5|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/after-signal|same|2|R8|40-41,61-62|7df10ef5b430640cbfa8b2b3483add66d9d823ac30415005f0e4b5de0d4eca91|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
logout/world/shutdown/after-signal|stopping|1|R17|5-8,28-30|10eeddf15c3565e362bb7ef873132ef22a800104a3c4cd77eb269d13b8368c71|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world/shutdown/after-signal|stopping|2|R17|85-137,217-222|6c4f1f521525e7ed2e7b553ee1c451d73e418e85574d30f47fc79906183b17f8|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world/shutdown/after-signal|unknown|1|R17|9-30|546dc307bd727fb29000a808202b84467ec4a846c51fca19a773c4531711d11e|rename after desktop-stopping.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/after-signal|unknown|1|R5|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/after-signal|unknown|2|R17|66-150|e17da73877f384554e602a5b5f5180677bf67c6b1adddbee30b6cfee2b32131e|rename after desktop-stopping.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/after-signal|unknown|2|R3|32-39,53-60|4e5bec3af804e2bf4da92dd54df1f0cbb380c15759883ab9c3e8823a6d383afc|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
logout/world/shutdown/after-signal|unknown|2|R5|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/after-signal|unknown|2|R8|40-41,61-62|7df10ef5b430640cbfa8b2b3483add66d9d823ac30415005f0e4b5de0d4eca91|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
logout/world/shutdown/before-save|live|0|R30|2|6e919f2c006887dfa1c02bed9092e273a2fa50293b3c1f314a13cb7d82911ade|answers: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|next|1|R17|9-12|53201cb5df06b055efe7d6d257c38688f81b80300a14158a30fd2c6f00c7e21c|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/world/shutdown/before-save|next|1|R17-save|7-8|8e5b9ff52b8b81e1f1801ec4b00a309d92fe1c50c1fe5d7f920c35c3a0b7d1ed|rename after desktop.json#2: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
logout/world/shutdown/before-save|next|1|R28|13-25|f4967f1080400e305149ef0f48f3feca262e8121f2c85f8e95d6e41961a00c54|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/before-save|next|1|R30|28-30|f7a3647c4a4daf70737457ef84693d51e0cee1ce1c245ebcb208e4d66b1327eb|answer 1#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|next|2|R17|26-27,48-61,78|5a3ffa5bdde0d8ea2a0b49b192eebe324dd1c01dcc14e759d94bd7768b7d2324|rename after desktop.json#2 > rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/world/shutdown/before-save|next|2|R17-save|24-25,28-29,46-47|1ec2a0fb63faeb05a11973f5408967e25073567f0ac177d4cd1e14838c00e32f|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
logout/world/shutdown/before-save|next|2|R28|30-42,62-74,80-89,92-100,103-108,111-117,120,123,125,127,129,131|f3ac0ccd1246d2245135cb7238dac383af9fc72cee0f6f1316f242629ba1fa2c|rename after desktop.json#2 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/before-save|next|2|R30|142-156|f3b5719ed236abdc429dbad1b55bccac3d37104ac5c2cc79a1af397d2d38c90f|answer 1#1 > runner before start_helper#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|reboot|1|R30|28-30|f7a3647c4a4daf70737457ef84693d51e0cee1ce1c245ebcb208e4d66b1327eb|answer 1#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|reboot|2|R30|142-165|8351a28bac08685f1599eb80f9ad6de1d45cf75453e8e008284387fe33300754|answer 1#1 > fsync before temporary file#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|same|1|R17|6,9-30|6db72c03f87bcc538061e84a79c99941ebc656e34286ba07e02e503b6cec2ea5|rename after desktop-stopping.json#2: (('blocked', True, False),)
logout/world/shutdown/before-save|same|1|R17-save|7-8|573c545ee58db1844f66bf51d227314cae3af8fb7bfca559f0037e5e9b5dd4f4|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/before-save|same|1|R5|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/before-save|same|2|R17|18-21,23-24,44-114|fbe92b0e01c79117dcaaf1b657856af78f10e499b3befec16648ab1829fe1ead|rename after desktop-stopping.json#2 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/before-save|same|2|R17-save|22,25-43|6516a97086b5f4ab742b9cbb6599bb251ed75fe03ad68162a301e6f078bc6573|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/before-save|same|2|R5|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/before-save|stopping|1|R17|28-30|f7a3647c4a4daf70737457ef84693d51e0cee1ce1c245ebcb208e4d66b1327eb|answer 1#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|stopping|2|R17|228-233|39c8ccf4668db36184c3db97ef74a310ba5b1f9066b269d92c4048b4117227eb|answer 1#1 > runner before start_helper#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|unknown|1|R17|6,9-30|6db72c03f87bcc538061e84a79c99941ebc656e34286ba07e02e503b6cec2ea5|rename after desktop-stopping.json#2: (('blocked', True, False),)
logout/world/shutdown/before-save|unknown|1|R17-save|7-8|573c545ee58db1844f66bf51d227314cae3af8fb7bfca559f0037e5e9b5dd4f4|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/before-save|unknown|1|R5|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/before-save|unknown|2|R17|18-21,23-24,44-114|fbe92b0e01c79117dcaaf1b657856af78f10e499b3befec16648ab1829fe1ead|rename after desktop-stopping.json#2 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/before-save|unknown|2|R17-save|22,25-43|6516a97086b5f4ab742b9cbb6599bb251ed75fe03ad68162a301e6f078bc6573|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/before-save|unknown|2|R5|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/overrun|live|0|R29|1|9535a106737c5ac82f05462f8bf1fe2cee22f0295875002de4bdb1682f89e109|at rest: (('latch', 'unsaved', None),)
logout/world/shutdown/overrun|live|0|R30|2|16ff6d1c34956eb05367bc01f4bb0d874405b7549acd703f2bc4466393eddcc9|answers: (('caller 2 (shutdown)', 'lost the completed save', 'saved before close'),)
logout/world/shutdown/overrun|next|1|D4|7-15|a64e4224426ba5cc8a6a623fe3e90805bd512163dce4795da61c0d7dbb290175|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/overrun|next|1|R29|16-36|d78b6f9701392a2c6ec431dda75d830df22875e551566f6c5e61e7dcb2e50d41|rename after desktop.json#4: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|next|2|D4|25-36,40-59,63-76,80-93,97-110,114-117|461d56f28a91eafdfe30107e796a38cd1b3f4b650b3be47705240b26ebc728f0|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/overrun|next|2|R28|37-39,60-62,77-79,94-96,111-113|e2876d21ce96180e88f5717320e4f1d26929e24208a2b5cb1389fa5794c7d8ae|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/overrun|next|2|R29|118-213|75c19dab403b3197dc92002accaef0a004a976d6cacf6bb022832f29ae36664c|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|reboot|1|R29|16-36|3da12f6518a1289cd13f785b43062bd2733d73b95ad6e32cda40099a2e46ee50|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|reboot|2|R29|99-163|fd736a8f350add48821ee60c5e25647d41ceb757bf36b97b59b882a627aff33f|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|same|1|R17|15|1e17bdee822d31bbd2a13339655712ed7d94b909bcf30f1c31512951b6b902ed|rename after desktop-stopping.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/overrun|same|1|R29|16-36|02d4de0ada83cb22258f068a370d39752c63db3de5feb42d297ba4dfb30c4dab|rename after desktop.json#4: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
logout/world/shutdown/overrun|same|1|R5|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/overrun|same|2|R17|82-95|a74e1ff1646d4d08b0e9ea0a022043f103e21bb4f9e71e88e88684d97cae8152|rename after desktop-stopping.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/overrun|same|2|R29|96-167|b744ab60259c8d671d44b5e905d7adda1e0cf283d3923b0fb5ed7cf0a3ffc5d6|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
logout/world/shutdown/overrun|same|2|R3|36-38,59-61,75-77|88ebcc03d08cebd84c91785936e44377debf1dfea0b89c36ca3cf418c356104a|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
logout/world/shutdown/overrun|same|2|R5|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/overrun|stopping|1|R17|5-14|3042fb978233368fe8a20d65c0de7f054a94eddac0fc311af7c0d8b577683eb0|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world/shutdown/overrun|stopping|1|R29|16-36|c216a6ab92b5d274c71c98e9e0d243b09dd4e165786e2745b751214ec8e7b855|rename after desktop.json#4: (('latch', 'unsaved', None),)
logout/world/shutdown/overrun|stopping|2|R17|85-153|d45bb6c14874dde2dbef2b2b6d5ac9ddb8f19d56dcbfb8774971e557852cc24d|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world/shutdown/overrun|stopping|2|R29|168-239|b51d120947f6133dc1a116aa7a65412d5572f2fc1db1c23c0f586c9d4dbf0d3d|rename after desktop.json#4 > runner before alive#1: (('latch', 'unsaved', None),)
logout/world/shutdown/overrun|unknown|1|R17|15|1e17bdee822d31bbd2a13339655712ed7d94b909bcf30f1c31512951b6b902ed|rename after desktop-stopping.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/overrun|unknown|1|R29|16-36|02d4de0ada83cb22258f068a370d39752c63db3de5feb42d297ba4dfb30c4dab|rename after desktop.json#4: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
logout/world/shutdown/overrun|unknown|1|R5|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/overrun|unknown|2|R17|82-95|a74e1ff1646d4d08b0e9ea0a022043f103e21bb4f9e71e88e88684d97cae8152|rename after desktop-stopping.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/overrun|unknown|2|R29|96-167|b744ab60259c8d671d44b5e905d7adda1e0cf283d3923b0fb5ed7cf0a3ffc5d6|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
logout/world/shutdown/overrun|unknown|2|R3|36-38,59-61,75-77|88ebcc03d08cebd84c91785936e44377debf1dfea0b89c36ca3cf418c356104a|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
logout/world/shutdown/overrun|unknown|2|R5|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
quit/due|next|1|D4|1-3,10-11,13-23|2d4dbf8bbb3296f49b3b17778c2237d0a99c4c7475d3b60fe83b52293c9fa2eb|entry#1: (('deferred_start', True, False),)
quit/due|next|2|D4|1-3,8-9,11,37-44,85-148|4b47bf2f09b89e97ab349b9a2c9f6c59725501a532a41f848714b52faa775240|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
quit/due|next|2|R3|54-61,71-78|4daa41a3a1d05bc4fdff9db47b9c2d82cc9cc3502bd28e1c34bdcd74e0a9480e|wrapper reports Java PID#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
quit/handoff|next|1|D4|2-3,6-17|e6883aa9bfb3d6036d891f72eec4723c8a533e628a4e020f7d5320f3488cb002|wrapper reports Java PID#1: (('waited_for_restart', True, False),)
quit/handoff|next|2|D4|4-11,55-118|bf5a89230d04290ff6d4e01b0f112d448a7c858184620fc9f8793ec7f4c7a1df|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
quit/handoff|next|2|R3|21-28,39-46|112b796e0c01d5ca950761efb76a499c48c4e9d7e1e9b24d075955c92c3e0d4f|wrapper reports Java PID#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
quit/loading|next|1|D4|5-6,9-20|d84a9451e18128cd83e097abd8f6324cc570a260324e141315f53036524d2881|wrapper reports Java PID#1: (('waited_for_restart', True, False),)
quit/loading|next|2|D4|14-21,65-128|27f0f88c6ebaf4b5875c5395d0e7984f8b1491d0b1d64b0cdda9308a7ab7529c|wrapper accepted#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
quit/loading|next|2|R3|31-38,49-56|0dea88a0efd4efff1490969568ff97f3291313753d902a226f31f159842bca6d|wrapper reports Java PID#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
quit/world|next|1|D4|2-13|e06e13422f0801f5ec2d76bb57751e87c120db4d7305fe242dfa7914eae55859|Java exit pending#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world|next|2|D4|4-67|34eab1ef958ca116e8263ca18f8a7c2d33e09404408bb2c600c69db23921df90|Java exit pending#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world/after-stop|next|1|D4|2-18|d15bf2842913a042769d8484afe08580a74b953c0d47af590991f37d30f6c8d3|Java exit pending#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world/after-stop|next|2|D4|4-87|d6546383a87e4281dfbbf9fa2a086c9a5a5e1ea2f084db799106aff27dc0b58f|Java exit pending#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world/late-report|next|1|D4|2-14|67445b2ff280ce9942829486bd7dc68ea4b2ec5d58b07333b32c61716887f352|Java exit pending#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world/late-report|next|2|D4|4-68|fc3b7348419c6021be0aa1a5f8246c971421658265fc7415b64cde18bd1a2e30|Java exit pending#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/auth|next|1|D4|1|9460dcca7b34eef163570bdcdc317be9ac5ae201f7adbb24a65e34ea58ba7174|entry#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
restart/auth|next|2|D4|1-3|8dae98873c1a5a4fe249ed6a1f86c33f2d327e96ec3a932bdd7775ff18bc5371|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
restart/auth|same|1|R8|2-3|4e9d0daa828a3125e07c50ea589e983e4228d4f96c2d48f2baa8d9da6f58755c|rename after desktop.json#1: (('state', 'STARTING', 'AUTH_REQUIRED'), ('reason', None, 'auth'), ('window', False, True), ('starts', 1, 0))
restart/auth|same|2|R8|3-7|467f52b4650037b649cf10e5ec5d55eab851762b7505e069c6f43bea1ee24bd8|rename after desktop.json#1 > runner before start_helper#1: (('state', 'STARTING', 'AUTH_REQUIRED'), ('reason', None, 'auth'), ('window', False, True), ('starts', 1, 0))
restart/due|next|1|D4|1|7a8f43bc2576f07b4e58e7451643f118590b2e9958c8833770e4d37175f277b9|entry#1: (('deferred_start', True, False),)
restart/due|next|2|D4|1-3|6223d738e75bf6fc5d7ada8a6431a6980d390d6914d1eddf6167daaa4010b78c|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
restart/handoff|next|1|D4|2-3,5,11-18|9d92147f505a2c61b1c1d90330f5c165c8bfdd6a3beb44c6114d72cd6d70894c|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/handoff|next|1|R28|19-26|1a96dd84f877b13d96fb591753ee26e1e1d52455fc698047036f6a4e19801ed7|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/handoff|next|1|R3|4|32308ff570c50b74927da4af7373854193c83f87fff0fba8c28dd3427a9a2f1e|wrapper reports Java PID#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
restart/handoff|next|2|D4|4-11,16-21,25-32,94-101,112-120,124-133,137-145,149-156,158,162-166|b78478626956a72274806709d4488c92ffd05f26645cfcf0daf3919e5e45cec0|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
restart/handoff|next|2|R28|22-24,102-109,121-123,134-136,146-148,157,159-161,167,170,173,176,178,180,182,184|6f8674c4d4839f61d0c6d38d68630f0fd2301305a85335239b43ff51709a11bb|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/handoff|next|2|R3|33-46,55-62|b449a86a9d06524755f6b8736d154061a454fe57f747b716c90798152002f19d|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
restart/handoff|same|1|D2|19-29|d4a800ff624f7242e719f90ece7a521bbd7cd214d26e16f237ee04723070f50b|rename after desktop.json#4: (('reason', 'locked', 'quit'),)
restart/handoff|same|1|R3|4-5|e9f067cf7a1b12c742c25b962210109c3c11be2248d3359f09ca49a4cdec979f|wrapper reports Java PID#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
restart/handoff|same|2|D2|20-22,91-100,107-109,118-120,128-130,137,142-161|9cdab66838369c04cca5fd61b6ab9b0c3ab5265bb798da4999d696f8eb216979|rename after desktop.json#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/handoff|same|2|R3|30-61|abfaa309779575eedfdbc55a59d9bf1b53e28e326ccc10d40c5e7b46e16237d7|wrapper reports Java PID#1 > runner before start_helper#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
restart/quit|next|1|D4|1|45bf3626bbb43305b4c12bfe5c1feb4ba3254c5ef610d1355e8f4b2dfbe1ed3d|entry#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/quit|next|2|D4|1-3|464278dfa988164e6408567ab6476ae19e7f4b2fd28cefa3b0b7f54402265643|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/quit|same|1|R8|2-3|7ae2642aed3240c4f778f3d657b6098e3df803f5c4cfaea89500210860d510ce|rename after desktop.json#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/quit|same|2|R8|3-7|6662bd92997179e9df89fddb3988aede620b1a2a997e64705670f2e562393b97|rename after desktop.json#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/setup|next|1|D4|1|202a174a162e5bf8cbfc589312fe2555e240acecd62386c39fcf63b1789cb99f|entry#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
restart/setup|next|2|D4|1-3|3e19d03ecdaacc73912669d160098ac1792900ddc768bced4c6f0188a318a7a2|entry#1 > runner before start_helper#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
restart/setup|same|1|R8|2-3|23f35d5078dd1c45170243e609c51d0ae4189c23be4c3bf1c3fc4a078ff6e6b1|rename after desktop.json#1: (('reason', 'setup', 'setup_closed'), ('starts', 1, 0))
restart/setup|same|2|R8|3-7|3563e47d0ef0c7722c81a20b261fa685fff4a2bae0dd2a5f81802bfbc898e620|rename after desktop.json#1 > runner before start_helper#1: (('reason', 'setup', 'setup_closed'), ('starts', 1, 0))
restart/world|next|1|D4|6-12|4a937e8c81c7cd2ee5bbda16652350185a00bb15397521e5744500d0f6a54f5c|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world|next|1|R28|13-20|3fd55cafedcc160d9ece4aad7667c14897724c18071e6c49643c942e191186d5|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world|next|2|D4|22-29,40-45,49-58,62-70,74-81,83,87-91|b2e995e7964124740cc5432102faa3e2d3414f35ca704c7bc2e84d1dfdb76384|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world|next|2|R28|30-37,46-48,59-61,71-73,82,84-86,92,95,98,101,103,105,107,109|90e0eae2131c5d34821a4614f5e8bc4c66a37879f99fbc467484d7832d7462b6|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world|same|1|D2|13-23|f7a07b9f26dd4c69b6de87302d238672a65facccc49af150c2d4a9c108a091f4|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world|same|2|D2|25-34,39-41,50-52,60-62,69,74-93|079314c67672fb8924ccd8f42d339dc47ad09fbbb4f5b433b9cbcc5deea5902a|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world|stopping|1|R17|4-30|dd30c06eaca523aec73b283f19b58146255748b98b8f168ecde44091d0fc2c81|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world|stopping|2|R17|57-169|0bed8df4a4e2ba50dd400b4f016448aa9ad786ef6d608de4f617a58ca38d3e5d|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world|unknown|1|D2|13-23|f7a07b9f26dd4c69b6de87302d238672a65facccc49af150c2d4a9c108a091f4|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world|unknown|2|D2|25-34,39-41,50-52,60-62,69,74-93|079314c67672fb8924ccd8f42d339dc47ad09fbbb4f5b433b9cbcc5deea5902a|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/logout/after-signal|live|0|R30|1-2|85822a07b935f8f22513e2ad7a591a7c37cff480645d9706e3b8a8ac048c4bb0|at rest: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/after-signal|next|1|D4|6-13|98782c4570c71324f0fdaac95193e336d936cad657a3d9c6fbf74248b71364e1|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/after-signal|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/after-signal|next|1|R30|26-32|602471b719fea04365842d442c4e31307de4156f3ee842e98e701cc7ef08bb02|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|next|2|D4|22-29,40-50,61-66,70-79,83-91,95-102,104,108-112|4e76c05408e57cbade14e3547c7e326b04d80a55bf752ae4664bf66acc17ba7d|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/after-signal|next|2|R28|30-37,51-58,67-69,80-82,92-94,103,105-107,113,116,119,122,124,126,128,130|643c782aab4f636d52c466dc0a26dd73511cae5fac013e31a0b6730ea95d15f7|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/after-signal|next|2|R30|147-181|09576594edbfd1b3ea1504b28ccc844861472c770dbf33533bee695057c24976|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|reboot|1|R30|26-32|602471b719fea04365842d442c4e31307de4156f3ee842e98e701cc7ef08bb02|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|reboot|2|R30|140-190|1a75c902bdd3a87332d922c6acc11877daafc494b7eca85a497265bbb0487dae|answer 1#1 > fsync before temporary file#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/logout/after-signal|same|1|R30|26-32|b24e85790726121637bb8b503114b4996a9e2d3fa6bce07c0cf8f455496a1626|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|same|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/logout/after-signal|same|2|R30|117-144|7538bed028213676fc55ab086fd4cd6111e662a1302e1192e9deb6d94fb7e63f|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-116|0a7824b896f6318bf6bbf7b6ea2995470ffcf03616a4274e69218a5a3aab0d39|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/after-signal|stopping|1|R17|4-32|676c0cfefb40a834f0dffcfc8ad82306c1a62551e59caf5226548ae36cfc7b95|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/after-signal|stopping|2|R17|57-193|ac89309a9916e3dbeaee87c0c6a56be9e9a70eb92abc36db2e30918ab75fb186|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/after-signal|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/logout/after-signal|unknown|1|R30|26-32|b24e85790726121637bb8b503114b4996a9e2d3fa6bce07c0cf8f455496a1626|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|unknown|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/after-signal|unknown|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/logout/after-signal|unknown|2|R30|118-145|cc6aa144affb5eee063067fda2453c488c1220c8a6213764b6e944cad9958882|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|unknown|2|R8|33-34,53-54,95-96,98-99,101-117|7244333226f1a25c85f2dc1dafbf3127fcf4d6bc8d2355604ae83abc4fa6444d|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/before-save|live|0|R30|1-2|85822a07b935f8f22513e2ad7a591a7c37cff480645d9706e3b8a8ac048c4bb0|at rest: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/before-save|next|1|D4|7-13|cf27c718ed2ca8c4b19bfbcf815e0ea1118022238414e74ab21ff3d8fa8b9eb9|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/before-save|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/before-save|next|1|R30|26-32|602471b719fea04365842d442c4e31307de4156f3ee842e98e701cc7ef08bb02|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|next|2|D4|27-34,45-50,54-63,67-75,79-86,88,92-96|de3b93271ac207728a7d2afac75019ee3ec41b15383a655d287155a430178640|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/before-save|next|2|R28|35-42,51-53,64-66,76-78,87,89-91,97,100,103,106,108,110,112,114|6543b3db0e18f12577a567de50ab76cc19098291b93cd30347cc09471f49392e|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/before-save|next|2|R30|131-165|52b48ce735533544a71baa0438c587f063f822539943edb11732074cdd3ef050|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|reboot|1|R30|26-32|602471b719fea04365842d442c4e31307de4156f3ee842e98e701cc7ef08bb02|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|reboot|2|R30|133-183|79182120c32d59ff2ccbe653f997b216493426dd3c5a6868291742c90cf667e7|answer 1#1 > fsync before temporary file#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/logout/before-save|same|1|R30|26-32|b24e85790726121637bb8b503114b4996a9e2d3fa6bce07c0cf8f455496a1626|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|same|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/logout/before-save|same|2|R30|101-128|e183306f6aa4cbc154703bdbaa85a599b9e39fa6477c6ca8cb77bead66570359|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|same|2|R8|37-38,79-80,82-83,85-100|4b080a517549316a9d79d0661793cd6962c3d50bf4de22a4bbeea1952afc0d85|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/before-save|stopping|1|R17|5-32|dc32e45f894ceded594a9316abd3ebc6d60082c382a1e8b81a1d1c056d637b4d|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/before-save|stopping|2|R17|85-201|6f49376a523d202e667f2b7ce37b0550e86d1848da8ba3be9ad399feb7f8b2db|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/before-save|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/logout/before-save|unknown|1|R30|26-32|b24e85790726121637bb8b503114b4996a9e2d3fa6bce07c0cf8f455496a1626|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|unknown|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/before-save|unknown|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/logout/before-save|unknown|2|R30|102-129|a60ef7185739748b6fb4d6220e1fe2476bbcc2f32b2327abd27379a2a984788b|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|unknown|2|R8|37-38,79-80,82-83,85-101|5924f3ae442ae80aa170bdbbfb6db319da5cc11501c657e92e318159164dfd69|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/logout/overrun|live|0|R30|2|613ade9568f197ecad31c42f5d8fa78c0a70d0d0289f40aabbb86203988ef434|answers: (('caller 2 (logout)', 'restart drop absent', 'restart explicitly dropped'), ('caller 2 (logout)', 'lost the completed save', 'saved before close'))
restart/world/logout/overrun|next|1|D4|6-13|71853dca57c9d485397c87e0e356ce21cdd6e2d9a2c271a3981b59025b9dc2de|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/overrun|next|1|R29|14-36|28d3dde58f0eb56879e51241da44212183e8912dec21424f9919c40f2174fc46|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|next|2|D4|22-33,37-57,61-74,78-91,95-98|26838dcd057cb7c665e68cdbbc6d75db2c43cb40a92d1834cff1470fd505895a|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/overrun|next|2|R28|34-36,58-60,75-77,92-94|3d70aab7426850345dcaf966affce8c2572008d1d6d2d86ad70a5439917d17f2|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/overrun|next|2|R29|99-233|ab5c1ce15876945b6ba9b6a67f42d2d007a346721d2f36829fe6548cff9dfe44|rename after desktop.json#4 > runner before alive#1: (('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|reboot|1|R29|14-36|bac7089a3a68d9cdcfbb34108c536c65426233607d84353816f047a31ef00278|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/logout/overrun|reboot|2|R29|91-159|3cb917ed82e57737b26b03cfd14e4634d144973e092543698fba384276f9167b|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/logout/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/logout/overrun|same|1|R17|13|e1b3b3c92caa200d0564e12f951897fd322bc9efa1a392a3667313007b41fac9|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/logout/overrun|same|1|R29|14-36|2a6d7c42421ec5303332671d15f73ba8fc2e8532459368d50c17070e9aec1f07|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|same|2|R17|71-84|de662826cc5a561d82f9892518a1da6e7aa1cdc71f497969156aa286b8dfe9cd|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/logout/overrun|same|2|R29|85-203|9268084e5831ec785163b2e032643fa76549c5d5dd45b5fa829c585a25fe7bae|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
restart/world/logout/overrun|stopping|1|R17|4-12|0c881393b08368f43cf20bc77b3c1a9ab5dd82772a956af83d25d27e9ae64ae9|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/overrun|stopping|1|R29|14-36|3219682b10a6f1b62fc07bced217b0d58a9f75298428bbf2f7f843f4af5d1125|rename after desktop.json#4: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|stopping|2|R17|57-118|c0563c1e56a40af2b1c289f19d782b23296a7026053aa113c01484e621387307|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/overrun|stopping|2|R29|133-251|70c710f07bf2b0e8d211faeec3d08b54c4864835b125ca48988f300327229626|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|unknown|1|R17|13|e1b3b3c92caa200d0564e12f951897fd322bc9efa1a392a3667313007b41fac9|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/logout/overrun|unknown|1|R29|14-36|2a6d7c42421ec5303332671d15f73ba8fc2e8532459368d50c17070e9aec1f07|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|unknown|2|R17|71-84|de662826cc5a561d82f9892518a1da6e7aa1cdc71f497969156aa286b8dfe9cd|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/logout/overrun|unknown|2|R29|85-203|9268084e5831ec785163b2e032643fa76549c5d5dd45b5fa829c585a25fe7bae|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
restart/world/shutdown/after-signal|live|0|R30|2|6bf90195bf79d7cb9b6188865d5a1a97aebd356211c97a1e3b564b8e3809650d|answers: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 2 (shutdown)', 'restart drop absent', 'restart explicitly dropped'))
restart/world/shutdown/after-signal|next|1|D4|6-8|3d3822321daacf2d3e10030cf220d5f3fad3515aac0dfc9fad19916876d4c963|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/after-signal|next|1|R17|9-11|64a8286055c9cec571a9f24ee7dd4c81d17f618a6bcdab5a99853dfc493369f8|rename after desktop.json#3: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
restart/world/shutdown/after-signal|next|1|R28|12-24|c6b23fee6bdcb2f3b19d8e30ce38e5f47ebefab32ceba1c31ebb983b2f8227f5|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/after-signal|next|1|R30|27-29|dadbc42a04b9fe78be15fbba376193e032d9ec35c48d54f261818297c4bb4d71|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/after-signal|next|2|D4|22-29,40-50,61-71,82-84|8685c92f4b68263c19b19e8dd8d56e16a931ffbcfccd05d5f6780f74b96e3590|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/after-signal|next|2|R17|85-87,104-106,110|59bec2142778ce04d7ee876ec3af56c3d1dd2e6a3115be674c405e89a57bdd0d|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
restart/world/shutdown/after-signal|next|2|R28|30-37,51-58,72-79,88-100,107-109,112-121,124-132,135-140,143-149,152,155,157,159,161,163|0648090cfff948a4b2bc992f1db43a482c71eb34e7ddf98d1f7a2c0c4c9186de|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/after-signal|next|2|R30|174-188|ef2c3fd97172bf0f48ccc20329b31ed4c2f5afbf42ce697214429200101d97fe|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/after-signal|reboot|1|R30|27-29|dadbc42a04b9fe78be15fbba376193e032d9ec35c48d54f261818297c4bb4d71|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/after-signal|reboot|2|R30|142-165|761e4fea2c4f0c2be347567a34cbef0926e8182d0ea7b1d898618930a60008ac|answer 1#1 > fsync before temporary file#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/after-signal|same|1|R17|8-29|57517c464e1a3d569ec093a103e01a0d74af4ef95f8f45cbc1d38ed3dc0d6869|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/after-signal|same|2|R17|58-142|77bc9cd0cef392d0201cdc0c6b6eb046e65390326a59162355d7b37ca6fd1276|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/after-signal|same|2|R3|25-32,45-52|bb2549fbb24b15ff3565056aed3d39cb972a0cf944a9016afd12927537af766e|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/shutdown/after-signal|same|2|R8|33-34,53-54|1e142394d6555203a3040b1a21415faff7812bbe98e719ac5708f206fdbe8a52|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/shutdown/after-signal|stopping|1|R17|4-7,27-29|16f0c5196a7633b3e9d16a6ed758a29d2afda830f4157c35578f14963b95ec51|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/shutdown/after-signal|stopping|2|R17|57-105,185-190|08866677ae61748eb1b2bd10828a3e230cc1404a816daf53a613852accaeef06|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/shutdown/after-signal|unknown|1|R17|8-29|57517c464e1a3d569ec093a103e01a0d74af4ef95f8f45cbc1d38ed3dc0d6869|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/after-signal|unknown|2|R17|58-142|77bc9cd0cef392d0201cdc0c6b6eb046e65390326a59162355d7b37ca6fd1276|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/after-signal|unknown|2|R3|25-32,45-52|bb2549fbb24b15ff3565056aed3d39cb972a0cf944a9016afd12927537af766e|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/shutdown/after-signal|unknown|2|R8|33-34,53-54|1e142394d6555203a3040b1a21415faff7812bbe98e719ac5708f206fdbe8a52|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/shutdown/before-save|live|0|R30|2|6bf90195bf79d7cb9b6188865d5a1a97aebd356211c97a1e3b564b8e3809650d|answers: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 2 (shutdown)', 'restart drop absent', 'restart explicitly dropped'))
restart/world/shutdown/before-save|next|1|R17|8-11|3aa4c847543e16d270c10dc6fcc3c5e32ff985316ec154525544c24e2cb7c3eb|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
restart/world/shutdown/before-save|next|1|R17-save|6-7|637771dff1245fc04e4c7a68a2fcfde51e0eb547efbba1d007c4414069cda441|rename after desktop.json#2: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
restart/world/shutdown/before-save|next|1|R28|12-24|c6b23fee6bdcb2f3b19d8e30ce38e5f47ebefab32ceba1c31ebb983b2f8227f5|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/before-save|next|1|R30|27-29|dadbc42a04b9fe78be15fbba376193e032d9ec35c48d54f261818297c4bb4d71|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|next|2|R17|23-24,45-58,75|ce007622ed6f5ad0ccf00909705e416d9380339702dcfb28c231cdb009467fce|rename after desktop.json#2 > rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
restart/world/shutdown/before-save|next|2|R17-save|21-22,25-26,43-44|c49cd6cec099b2f24af431b6fe1131529d5a6fcdbc12645559512adb721ab6fd|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
restart/world/shutdown/before-save|next|2|R28|27-39,59-71,77-86,89-97,100-105,108-114,117,120,122,124,126,128|59cfeab088892580674ed3acbda09cc16e1c5a12be78b95fa1ca689bae0bebca|rename after desktop.json#2 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/before-save|next|2|R30|139-153|0aa240a670013fe3207de05bc4973fe809584669e5405b329631f5f7ead75518|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|reboot|1|R30|27-29|dadbc42a04b9fe78be15fbba376193e032d9ec35c48d54f261818297c4bb4d71|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|reboot|2|R30|134-157|8ff4ee49ce5a02bdaa414763f3bfa8c0dfab8bc402de639d3847fd1464bec68b|answer 1#1 > fsync before temporary file#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|same|1|R17|5,8-29|d74144192f5538fd49b74bd020c69937e7fa66b818e59f55a8bee99cfbf1dc43|rename after desktop-stopping.json#1: (('blocked', True, False),)
restart/world/shutdown/before-save|same|1|R17-save|6-7|0f3f4f1f911605bdbd74a045bf3cfb2cd8e37420ccf537f53745427f8ee232f6|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/before-save|same|2|R17|13-16,18-19,39-109|962dbf9e7193db96c14d5e200322954807e6bf808fccf7c4c76ef0420707074c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
restart/world/shutdown/before-save|same|2|R17-save|17,20-38|41af1026f81b2cd39f787518122ce20c51c13c6fb091fc9a6581024440197236|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/before-save|stopping|1|R17|27-29|dadbc42a04b9fe78be15fbba376193e032d9ec35c48d54f261818297c4bb4d71|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|stopping|2|R17|199-204|910a4597a8851b9fd56c2b54053ac6d5b34cf868ab692bfddd1234b94c026aca|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|unknown|1|R17|5,8-29|d74144192f5538fd49b74bd020c69937e7fa66b818e59f55a8bee99cfbf1dc43|rename after desktop-stopping.json#1: (('blocked', True, False),)
restart/world/shutdown/before-save|unknown|1|R17-save|6-7|0f3f4f1f911605bdbd74a045bf3cfb2cd8e37420ccf537f53745427f8ee232f6|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/before-save|unknown|2|R17|13-16,18-19,39-109|962dbf9e7193db96c14d5e200322954807e6bf808fccf7c4c76ef0420707074c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
restart/world/shutdown/before-save|unknown|2|R17-save|17,20-38|41af1026f81b2cd39f787518122ce20c51c13c6fb091fc9a6581024440197236|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/overrun|live|0|R29|1|9535a106737c5ac82f05462f8bf1fe2cee22f0295875002de4bdb1682f89e109|at rest: (('latch', 'unsaved', None),)
restart/world/shutdown/overrun|live|0|R30|2|8b1e93f139465a504b56823764e45b88941924e9f77c22bb229ab12451192aa8|answers: (('caller 2 (shutdown)', 'restart drop absent', 'restart explicitly dropped'), ('caller 2 (shutdown)', 'lost the completed save', 'saved before close'))
restart/world/shutdown/overrun|next|1|D4|6-13|71853dca57c9d485397c87e0e356ce21cdd6e2d9a2c271a3981b59025b9dc2de|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/overrun|next|1|R29|14-34|15a06533826a13718c94d81806e30aa4a47885e17fcacf05162ef4d91e5252f7|rename after desktop.json#4: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|next|2|D4|22-33,37-57,61-74,78-91,95-98|26838dcd057cb7c665e68cdbbc6d75db2c43cb40a92d1834cff1470fd505895a|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/overrun|next|2|R28|34-36,58-60,75-77,92-94|3d70aab7426850345dcaf966affce8c2572008d1d6d2d86ad70a5439917d17f2|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/overrun|next|2|R29|99-194|d2742f2b1a3951ffe711dee30c7db63643057307608297c8a081f31d3996277c|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|reboot|1|R29|14-34|83815d202e5ec46c05882df292596da4378f9b55af8f29f5c3f554e76d9eb87c|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|reboot|2|R29|91-155|216cbc05bb1ce744a39710aa29fd7aaa59570cacf8088856ad069984df65e5e1|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|same|1|R17|13|e1b3b3c92caa200d0564e12f951897fd322bc9efa1a392a3667313007b41fac9|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/overrun|same|1|R29|14-34|34ef72f94b9ec68039565a8657477bb5948d51aa2b7da4368d6d2002e29769b5|rename after desktop.json#4: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
restart/world/shutdown/overrun|same|2|R17|71-84|de662826cc5a561d82f9892518a1da6e7aa1cdc71f497969156aa286b8dfe9cd|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/overrun|same|2|R29|85-156|a7b3c5556a630406b1d91adf71e2e919e9d28e18dd9d2c35d90f3197db750edb|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
restart/world/shutdown/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
restart/world/shutdown/overrun|stopping|1|R17|4-12|0c881393b08368f43cf20bc77b3c1a9ab5dd82772a956af83d25d27e9ae64ae9|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/shutdown/overrun|stopping|1|R29|14-34|6fbf41a865e4349c9a4ba5083d18b9065876e24b43ae0ea0e147c99c46d8800a|rename after desktop.json#4: (('latch', 'unsaved', None),)
restart/world/shutdown/overrun|stopping|2|R17|57-118|c0563c1e56a40af2b1c289f19d782b23296a7026053aa113c01484e621387307|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/shutdown/overrun|stopping|2|R29|133-204|51d3289143fecbe59fbf288d64ee988915e2d66aaf383c60eb35f26232c8c212|rename after desktop.json#4 > runner before alive#1: (('latch', 'unsaved', None),)
restart/world/shutdown/overrun|unknown|1|R17|13|e1b3b3c92caa200d0564e12f951897fd322bc9efa1a392a3667313007b41fac9|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/overrun|unknown|1|R29|14-34|34ef72f94b9ec68039565a8657477bb5948d51aa2b7da4368d6d2002e29769b5|rename after desktop.json#4: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
restart/world/shutdown/overrun|unknown|2|R17|71-84|de662826cc5a561d82f9892518a1da6e7aa1cdc71f497969156aa286b8dfe9cd|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/overrun|unknown|2|R29|85-156|a7b3c5556a630406b1d91adf71e2e919e9d28e18dd9d2c35d90f3197db750edb|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
restart/world/shutdown/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
restart/world/stop/after-signal|live|0|R30|1-2|1c676a787ad728ce4dbf7951787f30b9e8bb9cb851606594c30b7dd8d1bd5ab1|at rest: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/after-signal|next|1|D4|6-13|98782c4570c71324f0fdaac95193e336d936cad657a3d9c6fbf74248b71364e1|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/after-signal|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/after-signal|next|1|R30|26-32|439bbde0aa627e7f0dcf21513b4a32ca57bbb201566b3bff0b93c7a217847a85|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|next|2|D4|22-29,40-50,61-66,70-79,83-91,95-102,104,108-112|4e76c05408e57cbade14e3547c7e326b04d80a55bf752ae4664bf66acc17ba7d|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/after-signal|next|2|R28|30-37,51-58,67-69,80-82,92-94,103,105-107,113,116,119,122,124,126,128,130|643c782aab4f636d52c466dc0a26dd73511cae5fac013e31a0b6730ea95d15f7|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/after-signal|next|2|R30|147-181|b57743d4cc70d6129b8a29f8b41dcaf3e8c41e7fd822c698cf78b137c430b2d0|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|reboot|1|R30|26-32|439bbde0aa627e7f0dcf21513b4a32ca57bbb201566b3bff0b93c7a217847a85|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|reboot|2|R30|140-190|07c698f11060375c05b82e9eaac6ec2ff8fefe554a5533f8b9fa4d174804ca23|answer 1#1 > fsync before temporary file#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/stop/after-signal|same|1|R30|26-32|b0538a866f0bbdb00103d4edfa6b56465d1c83024a6a66b540e44849735ceb91|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|same|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/stop/after-signal|same|2|R30|117-144|be6b2e6c4deabea5737b9a20e040e8b3ce3dcb80bb9b796693d1165a746625f8|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-116|0a7824b896f6318bf6bbf7b6ea2995470ffcf03616a4274e69218a5a3aab0d39|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/after-signal|stopping|1|R17|4-32|a2ec3b4c06115962b7d263bd5b82437de17e39c4bec04f1d0dd358a961d34267|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/stop/after-signal|stopping|2|R17|57-193|0b50701aacd5b5683818398ba1d9395197387b310109fe82c8d04cd26bdd39d4|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/stop/after-signal|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/stop/after-signal|unknown|1|R30|26-32|b0538a866f0bbdb00103d4edfa6b56465d1c83024a6a66b540e44849735ceb91|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|unknown|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/after-signal|unknown|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/stop/after-signal|unknown|2|R30|118-145|d17764ea5c4440b347eac4b9acae38e29783005a49fbaccf3108bcc1ed184e28|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|unknown|2|R8|33-34,53-54,95-96,98-99,101-117|7244333226f1a25c85f2dc1dafbf3127fcf4d6bc8d2355604ae83abc4fa6444d|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/before-save|live|0|R30|1-2|1c676a787ad728ce4dbf7951787f30b9e8bb9cb851606594c30b7dd8d1bd5ab1|at rest: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/before-save|next|1|D4|7-13|cf27c718ed2ca8c4b19bfbcf815e0ea1118022238414e74ab21ff3d8fa8b9eb9|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/before-save|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/before-save|next|1|R30|26-32|439bbde0aa627e7f0dcf21513b4a32ca57bbb201566b3bff0b93c7a217847a85|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|next|2|D4|27-34,45-50,54-63,67-75,79-86,88,92-96|de3b93271ac207728a7d2afac75019ee3ec41b15383a655d287155a430178640|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/before-save|next|2|R28|35-42,51-53,64-66,76-78,87,89-91,97,100,103,106,108,110,112,114|6543b3db0e18f12577a567de50ab76cc19098291b93cd30347cc09471f49392e|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/before-save|next|2|R30|131-165|031467269a1905996ff40e09d3159d46b48e15d23b28bce9ec127ef4e32fd6a8|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|reboot|1|R30|26-32|439bbde0aa627e7f0dcf21513b4a32ca57bbb201566b3bff0b93c7a217847a85|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|reboot|2|R30|133-183|ed3ad2694f8dbec24f0a2d8a1d5d947fff6634e438dbd4af5870dccd7eb3d650|answer 1#1 > fsync before temporary file#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/stop/before-save|same|1|R30|26-32|b0538a866f0bbdb00103d4edfa6b56465d1c83024a6a66b540e44849735ceb91|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|same|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/stop/before-save|same|2|R30|101-128|6a0d2d064c035e117ade7b1cb8559e5dd0fa2dbdd24e03f0e29e6953999acca7|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|same|2|R8|37-38,79-80,82-83,85-100|4b080a517549316a9d79d0661793cd6962c3d50bf4de22a4bbeea1952afc0d85|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/before-save|stopping|1|R17|5-32|200fbdba708ce95e1a6748fea21d23f51f3d3553710021c6866eaa3b92d0c662|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/stop/before-save|stopping|2|R17|85-201|d58ef652ab486a7ca7d393a4ff5d999b14e1ec2eea5e1bad21291e5e9a26114a|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/stop/before-save|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/stop/before-save|unknown|1|R30|26-32|b0538a866f0bbdb00103d4edfa6b56465d1c83024a6a66b540e44849735ceb91|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|unknown|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/before-save|unknown|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/stop/before-save|unknown|2|R30|102-129|e79e3abb626625ad2c5a03320c9d97ef95213a66a549a1e485a9e0aa8b37a453|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|unknown|2|R8|37-38,79-80,82-83,85-101|5924f3ae442ae80aa170bdbbfb6db319da5cc11501c657e92e318159164dfd69|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/stop/overrun|live|0|R30|2|df535d7d6aacc64bbb0e10e40f96bbdcba804cb36488f60ebb239ca29d327202|answers: (('caller 2 (stop)', 'restart drop absent', 'restart explicitly dropped'), ('caller 2 (stop)', 'lost the completed save', 'saved before close'))
restart/world/stop/overrun|next|1|D4|6-12|d299fe87dcfb0286071641c7386dc9df4c871c5519df1609f8342b4c62c1ce27|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/overrun|next|1|R29|13-34|55db9c1609d1a19dc534478622707e0ff6cbbf94975bd322318829e7be6cd45d|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|next|2|D4|22-33,37-57,61-74,78-81|eeac6375649c1d5e04eb46724bd3aa55b4209e9fd07d7b1fd128d3f58abd4e40|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/overrun|next|2|R28|34-36,58-60,75-77|28c50752d89f5b1b268895b1e5280c5b3ec116e4d1b9abd4293e52f9fa51dc83|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/overrun|next|2|R29|82-213|6f5f899e094e40873c4dd0ba719e22fbf2ca881671b2a1ae068e7df2fa99ce8d|rename after desktop.json#4 > runner before alive#1: (('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|reboot|1|R29|13-34|fbea2137f24da07f5d75ad2029fecf793cccaaa7db2bbf54f0cae7d6f09c29ce|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/stop/overrun|reboot|2|R29|91-159|620d3908a50df60239fc834fec051b9cb79363f52d325c69951874285a9f1b87|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/stop/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/stop/overrun|same|1|R29|13-34|1cc43177d06ac4f14fa92ff7c04e7433c94b1e503abc4c3d05b0c784a69421cc|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|same|2|R29|71-183|17dc4bacbf463c83bc6eb1625bf092617c296e3c1d4749bed59c539c466b457a|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
restart/world/stop/overrun|stopping|1|R17|4-12|0c881393b08368f43cf20bc77b3c1a9ab5dd82772a956af83d25d27e9ae64ae9|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/stop/overrun|stopping|1|R29|13-34|2c94e83ff37d7daf88b57fb7a0456c1910a19ba127822d128efdfd43f1b892d6|rename after desktop.json#4: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|stopping|2|R17|57-118|c0563c1e56a40af2b1c289f19d782b23296a7026053aa113c01484e621387307|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/stop/overrun|stopping|2|R29|119-231|56bfec1be372b236c267f84a4a0501404c5a9fa1748d5c9e657c42338bda5763|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|unknown|1|R29|13-34|1cc43177d06ac4f14fa92ff7c04e7433c94b1e503abc4c3d05b0c784a69421cc|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|unknown|2|R29|71-183|17dc4bacbf463c83bc6eb1625bf092617c296e3c1d4749bed59c539c466b457a|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
shutdown/auth|next|1|D4|1-5|c21b34f3627a85775812b6a8d9635faa2a35a27ea2671a3d95ec3fa08cce28ec|entry#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
shutdown/auth|next|2|D4|1-14|300b672025e7807e795c56e8b320ac46be3bca8f27b37a5ce493b4cc20a9915d|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
shutdown/auth|same|1|R17|2-5|3c1e2b80a179e48d90a36989db814bc8721b4c522106ee897e77712f17ee48e0|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/auth|same|2|R17|3-9|7a7c7389b2aab74d550e92d0c3e4099be7487bf174b7e1380d606029f3d5cffc|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/auth|stopping|1|R17|1|8cd51f682ffa1af63c3a9af60083e32100ca5139ea9c19514daf59f2a1f85afa|entry#1: (('state', 'AUTH_REQUIRED', 'STOPPING'), ('reason', 'auth', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/auth|stopping|2|R17|1-2|20dac08da6d9545602628ccae34c7ac8426e29256a195ae75cec32c81a060a8f|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STOPPING'), ('reason', 'auth', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/auth|unknown|1|R17|2-5|3c1e2b80a179e48d90a36989db814bc8721b4c522106ee897e77712f17ee48e0|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/auth|unknown|2|R17|3-9|7a7c7389b2aab74d550e92d0c3e4099be7487bf174b7e1380d606029f3d5cffc|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/due|next|1|D4|1-5|d022e4f2455434d99de50b7c6ce8a444faedefc132c73593b4c00b210a32ef0f|entry#1: (('deferred_start', True, False),)
shutdown/due|next|2|D4|1-3,8-10,15-17,22-23,25-26|522de6e9eabb1c960bc7663bdf0036d11aec95c902157a536780677d95d08a87|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
shutdown/due|same|1|R17|2-5|a01b6ad9dccd397da79daf670e661ea17b9382265ef5274524f48274163cef3e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/due|same|2|R17|7-13|273ec65978ccf34650bcc1986878870979e65c8303eaf6be1afaa9e9e81734ce|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/due|stopping|1|R17|1|f3d89771e7aee58a80b55cd1bd1c6ea1133075ed95c9a1c58acdae12efebf41b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/due|stopping|2|R17|1-6|076f44a46958a0ee28bd8df47c0ab1464151f7b8054b75094740706cdb34505f|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/due|unknown|1|R17|2-5|a01b6ad9dccd397da79daf670e661ea17b9382265ef5274524f48274163cef3e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/due|unknown|2|R17|7-13|273ec65978ccf34650bcc1986878870979e65c8303eaf6be1afaa9e9e81734ce|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|next|1|R17|10-14|1d05d60592c374f9af3f734856ac414645f2baf25c7ff228b73735bbe1f082f1|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/handoff|next|1|R17-save|7-9|342f3500cd3b18f986aa1f4148077771f03ad6ebf87a05ebdf9c8297430de858|runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/handoff|next|1|R28|3-4,15-27|0dc1b9216a756311858ddbeb9b5efdc249253973352390d88b1d64058e5f89bd|rename after desktop.json#1: (('starts', 0, 1),)
shutdown/handoff|next|1|R3|5-6|cee5e09b4fea715478b172689eae09df393af060914e14ede03e66fdd54c4af0|wrapper reports Java PID#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
shutdown/handoff|next|2|D4|4-11,19-26|5ec5f80db08767d0292f8120217f8875850ebbdf68921237ec0bd398ede8d24a|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
shutdown/handoff|next|2|R17|85-86,107-108,127-139,156-157,159|807b627faeb3e87219dffb2de3b48844620cbfbbc5503b582809be7455e8505b|runner before alive#1 > rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/handoff|next|2|R17-save|82-84,87-88,105-106,109-110|086f250498c8968b177f84715d93aa54abb623ec12b78c73165a4f0448eff7cc|runner before alive#1 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/handoff|next|2|R28|31-40,43-46,89-101,111-123,140-152,161-170,173-181,184-189,192-198,201,204,206,208,210,212|694a9c54f0f4d2fc929e98395f52e79787105df825b51ac003da76c5e230643f|rename after desktop.json#1 > runner before start_helper#1: (('starts', 0, 1),)
shutdown/handoff|next|2|R3|47-81|52cc0a47862d9ff9d2e88928b6817974d8469e9d7cc160e692779d13c50ac94c|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
shutdown/handoff|same|1|R17|2-4,10-31|d33b162a9e25130765b1e3d52817017abd1c17908d0a3054f97cc52c3020c759|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|same|1|R17-save|7-9|aded6bc136fa351e8849a4c9509d47649fc0820292535143a3f52c388238b945|runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|same|1|R3|5-6|629d65820fdf9dae7acf587f3938011eaaf8d6c8ac2e19550c8387d50325a491|wrapper reports Java PID#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1), ('blocked', True, False))
shutdown/handoff|same|2|R17|15-39,75-76,96-97,116-185|019bf7af82a9c5c2ad447ce62c981ab78d006345987b76c78fb1b9eaea134fbc|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|same|2|R17-save|73-74,77-95,98-115|8e9ce9e91aca47d11cc09b66f92a48ed01d655fe08b25f8893e097eff2f534c8|runner before alive#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|same|2|R3|40-72|00e5f391a268d37417e6e8c54760e3d946c157e8266ac6cba5628f59f5143136|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1), ('blocked', True, False))
shutdown/handoff|stopping|1|R17|1|f3d89771e7aee58a80b55cd1bd1c6ea1133075ed95c9a1c58acdae12efebf41b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/handoff|stopping|1|R3|5-6|1459528762d2f085143de184d99ec7dc3cec7b5cc07ca07c0f106c77264acbf7|wrapper reports Java PID#1: (('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
shutdown/handoff|stopping|2|R17|1-14|a6a12b5eb275d04b6e96ec99aa7f6fa67373f5b8e4a1d51fe5970a5965ea013b|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/handoff|stopping|2|R3|40-72|378977c8aa069087052772558f29f4ab26ddbab7eaae945323dde87f2d81ad88|wrapper reports Java PID#1 > runner before start_helper#1: (('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
shutdown/handoff|unknown|1|R17|2-4,10-31|d33b162a9e25130765b1e3d52817017abd1c17908d0a3054f97cc52c3020c759|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|unknown|1|R17-save|7-9|aded6bc136fa351e8849a4c9509d47649fc0820292535143a3f52c388238b945|runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|unknown|1|R3|5-6|629d65820fdf9dae7acf587f3938011eaaf8d6c8ac2e19550c8387d50325a491|wrapper reports Java PID#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1), ('blocked', True, False))
shutdown/handoff|unknown|2|R17|15-39,75-76,96-97,116-185|019bf7af82a9c5c2ad447ce62c981ab78d006345987b76c78fb1b9eaea134fbc|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|unknown|2|R17-save|73-74,77-95,98-115|8e9ce9e91aca47d11cc09b66f92a48ed01d655fe08b25f8893e097eff2f534c8|runner before alive#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|unknown|2|R3|40-72|00e5f391a268d37417e6e8c54760e3d946c157e8266ac6cba5628f59f5143136|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1), ('blocked', True, False))
shutdown/internet|same|1|R17|2-6|aa6ebce38eed992d6ff355e2908e54e9f59d9da0d0e31e5e73dec39da8469637|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/internet|same|2|R17|5-13|fe8133bd8203314a1e98bf2c651c525c7bce0d833aee0f065237028d78df198b|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/internet|stopping|1|R17|1|f3d89771e7aee58a80b55cd1bd1c6ea1133075ed95c9a1c58acdae12efebf41b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/internet|stopping|2|R17|1-4|6e2e503dd04f2c09c11f0c928a6a1de1c08000f6650c344437d5b1afde027948|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/internet|unknown|1|R17|2-6|aa6ebce38eed992d6ff355e2908e54e9f59d9da0d0e31e5e73dec39da8469637|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/internet|unknown|2|R17|5-13|fe8133bd8203314a1e98bf2c651c525c7bce0d833aee0f065237028d78df198b|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/latch|same|1|R17|2-6|5062da03112722a59f5513a77ecd2815c413121206ed528b1b5bfd18be7bbcc1|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/latch|same|2|R17|3-11|f070574b2565e22533baa1400fdbecd917b1de932f56f8616766cdc88f14a9af|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/latch|stopping|1|R17|1|adec54e5700aba0fb0cda1f9af534ac4f79f34837093319df5f7a6618e5340d2|entry#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'crashes', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/latch|stopping|2|R17|1-2|02b2cd77a2eeb454d5098e46000ae94fce03a7191a04916fa7c5f69c96d3ce89|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'crashes', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/latch|unknown|1|R17|2-6|5062da03112722a59f5513a77ecd2815c413121206ed528b1b5bfd18be7bbcc1|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/latch|unknown|2|R17|3-11|f070574b2565e22533baa1400fdbecd917b1de932f56f8616766cdc88f14a9af|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/loading|same|1|R17|2-5|a01b6ad9dccd397da79daf670e661ea17b9382265ef5274524f48274163cef3e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/loading|same|2|R17|5-11|283092d64e8f7693526835f2f3ac5cad04a31dcbdaa4fc1d7d9ac310ac067998|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/loading|stopping|1|R17|1|f3d89771e7aee58a80b55cd1bd1c6ea1133075ed95c9a1c58acdae12efebf41b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/loading|stopping|2|R17|1-4|6e2e503dd04f2c09c11f0c928a6a1de1c08000f6650c344437d5b1afde027948|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/loading|unknown|1|R17|2-5|a01b6ad9dccd397da79daf670e661ea17b9382265ef5274524f48274163cef3e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/loading|unknown|2|R17|5-11|283092d64e8f7693526835f2f3ac5cad04a31dcbdaa4fc1d7d9ac310ac067998|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit|next|1|D4|1-5|73f048e1b73414ca54d1020f8470eea1e85712f72bbdf589c0323c18c5a56d1a|entry#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
shutdown/quit|next|2|D4|1-14|64227d142ef0eaaab2f8e0f388c3d3cdafd0fbb2256aebfbec3de3917f682940|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
shutdown/quit|same|1|R17|2-5|a01b6ad9dccd397da79daf670e661ea17b9382265ef5274524f48274163cef3e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit|same|2|R17|3-9|5c8bd3de193a35c3bd17b09fa41983433c8317af911f8a02e664eaa0aa508420|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit|stopping|1|R17|1|7017e805cf76f96d774579ed23f68145e0cacfee5bf87a648e2c4bd8a0fbcc19|entry#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/quit|stopping|2|R17|1-2|1d450da8af6fd05284d53a8ad1bddc438f0236d5ec03134079633722cf501eb4|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/quit|unknown|1|R17|2-5|a01b6ad9dccd397da79daf670e661ea17b9382265ef5274524f48274163cef3e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit|unknown|2|R17|3-9|5c8bd3de193a35c3bd17b09fa41983433c8317af911f8a02e664eaa0aa508420|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit/retry-same|named|1|R17|1|c426ae1ddd8ab67c3cf74a9bcbdc5c06b2775d822c9226d10849708956501299|replacement before retry: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit/retry-same|named|1|R17-retry|2|72c122d17fa4dbbf4f7867c9e478af7a1d81a43b909cd3bab3b77b07a46c4cc9|after retry: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('retry accepted', False, True))
shutdown/quit/retry-stopping|named|1|R17|1|c426ae1ddd8ab67c3cf74a9bcbdc5c06b2775d822c9226d10849708956501299|replacement before retry: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit/retry-unknown|named|1|R17|1|c426ae1ddd8ab67c3cf74a9bcbdc5c06b2775d822c9226d10849708956501299|replacement before retry: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit/retry-unknown|named|1|R17-retry|2|53c6e99faa30fd42b94dd5a9a7d6ad5b183dddafe1ae6ed1be403fc2634ac6ee|after retry: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False), ('retry explains uncertainty', 'aresos is shutting down or logging out, so nothing is started any more.', 'why shutdown could not be confirmed'))
shutdown/setup|next|1|D4|1-4|b387e5a85f45704156095b370511b5aaa5e34f41a8008d0997fb6c1ca7882aa3|entry#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
shutdown/setup|next|2|D4|1-11|d3a2841e16eef80d0f0669a7c0663c4c0e375616c7370ea1039ddb0d44ffbb51|entry#1 > runner before start_helper#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
shutdown/setup|same|1|R17|2-4|d549f809f63f6a7a0543db50620fd28ef1f9190cdc1e1a68618fbe33ec47c61f|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/setup|same|2|R17|3-7|cc23950874979f7cedf98b70ae11fea46bdbf3013f2c06c2565e07af137b7cb5|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/setup|stopping|1|R17|1|2288f42f78573b75b4ae7228859941ec5c061e96790f916bdbba277ea0093655|entry#1: (('state', 'SETUP', 'STOPPING'), ('reason', 'setup_closed', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/setup|stopping|2|R17|1-2|601dd5bdb761ad0daf20be3c8876ff22dd58829444ee688f44e5dab2d565e343|entry#1 > runner before start_helper#1: (('state', 'SETUP', 'STOPPING'), ('reason', 'setup_closed', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/setup|unknown|1|R17|2-4|d549f809f63f6a7a0543db50620fd28ef1f9190cdc1e1a68618fbe33ec47c61f|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/setup|unknown|2|R17|3-7|cc23950874979f7cedf98b70ae11fea46bdbf3013f2c06c2565e07af137b7cb5|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world|next|1|R17|5-8|ac2e25f221d943971e758e0f278aae64edab2094f804543bbb2fb807c48f284c|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world|next|1|R17-save|3-4|90d4d19cdb8fce9c19b171ea9cc7859c26c681bf0bb6bb2ef4ae41ceb11828c7|rename after desktop.json#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/world|next|1|R28|9-21|f55f8201d4b85b2469e7cc8b9d31b0e7aaae67fd1a51314043dad532a8cb5454|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world|next|2|R17|9-10,31-44,61|05ef2110ca05402a5cf36b2b8bf671de2b6f1ef395ceab409b4539cd2a8e01f8|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world|next|2|R17-save|7-8,11-12,29-30|c6aa951a48dc102739797a50fd6ed149db94fbd73ab3aa9661ce614ef1732ccd|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/world|next|2|R28|13-25,45-57,63-72,75-83,86-91,94-100,103,106,108,110,112,114|d21a0b4c6e56ced6b8f7f0a7af9e321621a8638db202234dc22925727ae11ddc|rename after desktop.json#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world|same|1|R17|2,5-25|90874b711c4153ab67f44c579b1131fd96f943097e3abbcbe67109693d351d79|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world|same|1|R17-save|3-4|1683880a2ba9eaada5c6c5447492c7967c07003b2309c2571bcc73531ce94f1d|rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world|same|2|R17|3-4,6-7,27-95|6a16912085b4b43442724203102ee3ac15d165afc9c5798fb964652730060050|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world|same|2|R17-save|5,8-26|47f22b9b0b78478ca16d5bec8a925ba419d39b1d16410b1197c511be86abb5b8|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world|unknown|1|R17|2,5-25|90874b711c4153ab67f44c579b1131fd96f943097e3abbcbe67109693d351d79|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world|unknown|1|R17-save|3-4|1683880a2ba9eaada5c6c5447492c7967c07003b2309c2571bcc73531ce94f1d|rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world|unknown|2|R17|3-4,6-7,27-95|6a16912085b4b43442724203102ee3ac15d165afc9c5798fb964652730060050|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world|unknown|2|R17-save|5,8-26|47f22b9b0b78478ca16d5bec8a925ba419d39b1d16410b1197c511be86abb5b8|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/same-refused|named|1|R17-save|1|a4bcef87eae48efe8edea24e62e43c2dc407b6fab5010376555f937ce7688593|save answer received#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'save_failed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('game', False, True), ('latch', 'unsaved', None), ('lock', False, True), ('stop_called_off', False, True), ('signals', 1, 0), ('blocked', True, False))
shutdown/world/same-silent|named|1|R17-save|1|a4bcef87eae48efe8edea24e62e43c2dc407b6fab5010376555f937ce7688593|save answer received#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'save_failed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('game', False, True), ('latch', 'unsaved', None), ('lock', False, True), ('stop_called_off', False, True), ('signals', 1, 0), ('blocked', True, False))
shutdown/world/shutdown/after-signal|next|1|R17|5-9|2efff301d59ab0dbe3f5eba933f0e6c55746bbdb7db684d9dc84ff89e914fdc7|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/after-signal|next|1|R17-save|3-4|90d4d19cdb8fce9c19b171ea9cc7859c26c681bf0bb6bb2ef4ae41ceb11828c7|rename after desktop.json#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/world/shutdown/after-signal|next|1|R28|10-22|070c54a10a383f4d4f7b09912ef24c5b752a92617aca86b58a64463b40a600d5|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/after-signal|next|2|R17|9-10,31-44,61-63,80|7d7b27e1b8e5ec8be18b1f9de4449270f7ba5b3a2145c7715f4604a203514767|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/after-signal|next|2|R17-save|7-8,11-12,29-30|c6aa951a48dc102739797a50fd6ed149db94fbd73ab3aa9661ce614ef1732ccd|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/world/shutdown/after-signal|next|2|R28|13-25,45-57,64-76,82-91,94-102,105-110,113-119,122,125,127,129,131,133|8fafaba04776e5d70d6e0609fa8b8677b765722499563ee4430d0e4ce66c68ac|rename after desktop.json#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/after-signal|same|1|R17|2,5-27|bfce9ef769192919ec2296ce0d2de27c6fe42590845b5512368a42fd1e713bfd|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/after-signal|same|1|R17-save|3-4|1683880a2ba9eaada5c6c5447492c7967c07003b2309c2571bcc73531ce94f1d|rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/after-signal|same|2|R17|3-4,6-7,27-115|7d35bffe55384dd4f937a0ca241ec9002e250377f5e8ea7c88d0eb7dd844478b|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/after-signal|same|2|R17-save|5,8-26|47f22b9b0b78478ca16d5bec8a925ba419d39b1d16410b1197c511be86abb5b8|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/after-signal|unknown|1|R17|2,5-27|bfce9ef769192919ec2296ce0d2de27c6fe42590845b5512368a42fd1e713bfd|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/after-signal|unknown|1|R17-save|3-4|1683880a2ba9eaada5c6c5447492c7967c07003b2309c2571bcc73531ce94f1d|rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/after-signal|unknown|2|R17|3-4,6-7,27-115|7d35bffe55384dd4f937a0ca241ec9002e250377f5e8ea7c88d0eb7dd844478b|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/after-signal|unknown|2|R17-save|5,8-26|47f22b9b0b78478ca16d5bec8a925ba419d39b1d16410b1197c511be86abb5b8|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/before-save|next|1|R17|6-9|cf5be0b96e1b254a902e078905d408bf051442888eb77aa039311c0038b14d46|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/before-save|next|1|R17-save|3-5|1f121d01d6f71b0a3312d96038a3ee33a80015f31d0f8492c9bf4ccd95d4b572|rename after desktop.json#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/world/shutdown/before-save|next|1|R28|10-22|070c54a10a383f4d4f7b09912ef24c5b752a92617aca86b58a64463b40a600d5|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/before-save|next|2|R17|9-10,31,34-35,54-66,83|aad5bd3a902cc4bfc027713825987764eac148f1ec4933b76bbac2b4c939a1ba|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/before-save|next|2|R17-save|7-8,11-12,29-30,32-33,36-37|2d358237af16aa43816e1c0e8bc6a5d6f6aae7f29ccef19a2adb26107d24df12|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/world/shutdown/before-save|next|2|R28|13-25,38-50,67-79,85-94,97-105,108-113,116-122,125,128,130,132,134,136|b0b302207d8bc780086f74e4c748dbc47cd70d20d30c5d78d07f2abdc6fdabd5|rename after desktop.json#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/before-save|same|1|R17|2,6-27|74a6a5f8fad4e9231ce43ddde9f4c3b190d48d9acb3d5045df3fc8224db2496c|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/before-save|same|1|R17-save|3-5|18c1cda7c4c027f371c32831df30f6b97438cd197569196ad1f2c2dd2092b011|rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/before-save|same|2|R17|3-4,6-7,27,29-30,49-118|3c6418bc049033bafc48aa57953be29beb3f215397f1bf10b374798aaaee2d97|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/before-save|same|2|R17-save|5,8-26,28,31-48|95e0529849f29f246853ecb432dae1feb5f69bf8e0b048cdeaa4112da2e4f5f2|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/before-save|unknown|1|R17|2,6-27|74a6a5f8fad4e9231ce43ddde9f4c3b190d48d9acb3d5045df3fc8224db2496c|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/before-save|unknown|1|R17-save|3-5|18c1cda7c4c027f371c32831df30f6b97438cd197569196ad1f2c2dd2092b011|rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/before-save|unknown|2|R17|3-4,6-7,27,29-30,49-118|3c6418bc049033bafc48aa57953be29beb3f215397f1bf10b374798aaaee2d97|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/before-save|unknown|2|R17-save|5,8-26,28,31-48|95e0529849f29f246853ecb432dae1feb5f69bf8e0b048cdeaa4112da2e4f5f2|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/overrun|live|0|R29|1|9535a106737c5ac82f05462f8bf1fe2cee22f0295875002de4bdb1682f89e109|at rest: (('latch', 'unsaved', None),)
shutdown/world/shutdown/overrun|live|0|R30|2|16ff6d1c34956eb05367bc01f4bb0d874405b7549acd703f2bc4466393eddcc9|answers: (('caller 2 (shutdown)', 'lost the completed save', 'saved before close'),)
shutdown/world/shutdown/overrun|next|1|R17|5-13|cca99e29bd18267d54c24ea7e541fbc8cae87ccafd6d15f103f5c711996f0e98|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/overrun|next|1|R17-save|3-4|90d4d19cdb8fce9c19b171ea9cc7859c26c681bf0bb6bb2ef4ae41ceb11828c7|rename after desktop.json#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/world/shutdown/overrun|next|1|R29|14-34|63609c508a5008ba94ecd1b91e4c50eb95d09574cdd4126ddc6035595adc542e|rename after desktop.json#4: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|next|2|R17|9-10,31-47,59-60,62,64-69,81-84|89be882a1bb057aa47c1fb4f87454d85206d3ae7a5e6dfc6f3c85a4d59382cdf|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/overrun|next|2|R17-save|7-8,11-12,29-30|c6aa951a48dc102739797a50fd6ed149db94fbd73ab3aa9661ce614ef1732ccd|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
shutdown/world/shutdown/overrun|next|2|R28|13-25,48-56,70-78,85-93|298086a399980f8712ab69cdba51cb59561a95dae8898b4de6057b198753d505|rename after desktop.json#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/overrun|next|2|R29|96-191|ecc5db657d7da56c8f851b392eb1c2e6667a75f3ddc3d6c3606db53536a1e8cc|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|reboot|1|R29|14-34|d1fc3b37de6a2f90981f328a8d1342d4378f12778fe1c97f4d91c18fea42dffa|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|reboot|2|R29|99-163|c55c4f35cbc8630040a864518821b6b9777557f8aebbff566925d544ff47eb5a|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|same|1|R17|2,5-13|69a625e855d0731b7df3e100e57bfe9506e43d3cb0dc2ba94fd850c527c6f2b7|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/overrun|same|1|R17-save|3-4|1683880a2ba9eaada5c6c5447492c7967c07003b2309c2571bcc73531ce94f1d|rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/overrun|same|1|R29|14-34|7515b4e3716fcc86c8b72be78c14bd93b70db7c4cbfdb3fd1e1adf7aa80ea9a6|rename after desktop.json#4: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
shutdown/world/shutdown/overrun|same|2|R17|3-4,6-7,27-82|a0123eb40a225bd255e8eafb29c6e39ff832034971ce15dbd0e053d2e81b8d80|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/overrun|same|2|R17-save|5,8-26|47f22b9b0b78478ca16d5bec8a925ba419d39b1d16410b1197c511be86abb5b8|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/overrun|same|2|R29|83-154|0e2cf42d68e4163f14b81a0aa6afa3d5c211a1aed0d1ebed838ef0b168b8f3d9|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
shutdown/world/shutdown/overrun|stopping|1|R29|14-34|f42d3f2b5e7b93d32deee2858389b9ed7a87b1501544c714a333f3fe99b1a533|rename after desktop.json#4: (('latch', 'unsaved', None),)
shutdown/world/shutdown/overrun|stopping|2|R29|130-201|86fbe1155e9ff3f306e1f02f1f4d5c2e88b7045955d7a19457e16976d26623e2|rename after desktop.json#4 > runner before alive#1: (('latch', 'unsaved', None),)
shutdown/world/shutdown/overrun|unknown|1|R17|2,5-13|69a625e855d0731b7df3e100e57bfe9506e43d3cb0dc2ba94fd850c527c6f2b7|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/overrun|unknown|1|R17-save|3-4|1683880a2ba9eaada5c6c5447492c7967c07003b2309c2571bcc73531ce94f1d|rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/overrun|unknown|1|R29|14-34|7515b4e3716fcc86c8b72be78c14bd93b70db7c4cbfdb3fd1e1adf7aa80ea9a6|rename after desktop.json#4: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
shutdown/world/shutdown/overrun|unknown|2|R17|3-4,6-7,27-82|a0123eb40a225bd255e8eafb29c6e39ff832034971ce15dbd0e053d2e81b8d80|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/overrun|unknown|2|R17-save|5,8-26|47f22b9b0b78478ca16d5bec8a925ba419d39b1d16410b1197c511be86abb5b8|rename after desktop.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/overrun|unknown|2|R29|83-154|0e2cf42d68e4163f14b81a0aa6afa3d5c211a1aed0d1ebed838ef0b168b8f3d9|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
shutdown/world/unknown-refused|named|1|R17-save|1|a4bcef87eae48efe8edea24e62e43c2dc407b6fab5010376555f937ce7688593|save answer received#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'save_failed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('game', False, True), ('latch', 'unsaved', None), ('lock', False, True), ('stop_called_off', False, True), ('signals', 1, 0), ('blocked', True, False))
shutdown/world/unknown-silent|named|1|R17-save|1|a4bcef87eae48efe8edea24e62e43c2dc407b6fab5010376555f937ce7688593|save answer received#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'save_failed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('game', False, True), ('latch', 'unsaved', None), ('lock', False, True), ('stop_called_off', False, True), ('signals', 1, 0), ('blocked', True, False))
stop/auth|next|1|D4|1-4|8ac9b6682045d122d1c4e62f5b86da6a85e34f7982c9ea79a039fd996ae98a78|entry#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
stop/auth|next|2|D4|1-11|9d3dddccea6f7c0346e777e1313a0bb42fbc7a3be8143594935d7f9717bf2339|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
stop/due|next|1|D4|1-5|78c7b66b78501fc3c4912297148bbaa8fb18cf98287824a230047462fc83437f|entry#1: (('deferred_start', True, False),)
stop/due|next|2|D4|1-3,8-18|3fb3feb890a052cf17ff5e0d390a17a56d1dc8b72f2b2d0f6f6e85097f3e0f37|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
stop/handoff|next|1|D4|2-3,5,11-18,29-32|0174d75d4e06cea6ed8bbc48d2350171d816d8282381dedd8f1dc986ae2e525f|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/handoff|next|1|R28|19-26|1a96dd84f877b13d96fb591753ee26e1e1d52455fc698047036f6a4e19801ed7|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/handoff|next|1|R3|4|32308ff570c50b74927da4af7373854193c83f87fff0fba8c28dd3427a9a2f1e|wrapper reports Java PID#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
stop/handoff|next|2|D4|4-11,16-21,25-32,94-101,112-120,124-133,137-145,149-156,158,162-166,195-205|c04be411eef9cb0289594b528ac54b570d195db3d1eb8aafad0b32b3ec414fbc|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
stop/handoff|next|2|R28|22-24,102-109,121-123,134-136,146-148,157,159-161,167,170,173,176,178,180,182,184|6f8674c4d4839f61d0c6d38d68630f0fd2301305a85335239b43ff51709a11bb|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/handoff|next|2|R3|33-46,55-62|b449a86a9d06524755f6b8736d154061a454fe57f747b716c90798152002f19d|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
stop/handoff|same|1|D2|19-28|8c1d180a468b30ea24faa8ac793463812e6cc355fe669dd5b1a0e82ff4dba07e|rename after desktop.json#4: (('reason', 'locked', 'quit'),)
stop/handoff|same|1|R3|4-5|e9f067cf7a1b12c742c25b962210109c3c11be2248d3359f09ca49a4cdec979f|wrapper reports Java PID#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
stop/handoff|same|2|D2|20-22,91-100,107-109,118-120,128-130,137,142-160|75683826c20bf864ffef418ae517113886fd825bb2d0c1395eaa5d26ecd74e74|rename after desktop.json#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/handoff|same|2|R3|30-61|abfaa309779575eedfdbc55a59d9bf1b53e28e326ccc10d40c5e7b46e16237d7|wrapper reports Java PID#1 > runner before start_helper#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None), ('consecutive', 0, 1), ('failures', 0, 1))
stop/internet|next|1|D4|3-6|70ec5af4d40e6111909f6a6593cfdecd763ae038681cfc984db49e72ffb34863|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/internet|next|2|D4|7-17|4bab5203a8e2052480ac3ab332b847326ef796606583d40a09f89b09a1975daf|rename after desktop.json#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading|next|1|D4|2-5|e441ed3a53904a25a4a6db4fe706beea2bde1882502bfde3bac8d1a2b5028761|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading|next|2|D4|6-16|cba28f879597635b8c85fe3bd818b57233f123064dacb3c3a04576d355407a35|rename after desktop.json#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading/late-wrapper|live|0|D3|1-2|c585d9e62e5a24a53d5ab7569957689d0d4df39f7a7b4d29a65960bb3653b047|at rest: (('state', 'IN_WORLD', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('search', 'world', 'view'), ('game', True, False), ('lock', True, False), ('admissions', 1, 0))
stop/loading/late-wrapper|named|0|D3|1|c3f0ecf6d025501a0373ef525d982dfe9fbbefd7ddb13dd8b12e8fc86f9cfc3b|answer and late wrapper: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|next|1|D3|9-12|b4893bc690e394dc817b6b91e55b21314c640504f9cb04fe1ac65eb9e5f9b817|runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|next|1|D4|2-3,7-8|5d0a18b3949287733008490969404c818453253853595181aabdc52fcb0a9ba6|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading/late-wrapper|next|1|R2|4|8716513dd96ff369586a7a095644262b740b2c242c669af420edc1cdb09a6910|runner before guard_active#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading/late-wrapper|next|2|D3|57-65|0d12da1b8a777ce7f1f2c7774a7bdacfd7542a1614039d7ffff7c0e87a557aee|runner before alive#1 > runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|next|2|D4|6-11|9aa78ce1072a2744cb406ed13ddcd1bf28d89891b946c360ad86effd47fbc02b|rename after desktop.json#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading/late-wrapper|next|2|R3|27-34,45-52|fd5cda94dab865000ac836bb80009753956576f2cd833457176ad38356ed5959|wrapper reports Java PID#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
stop/loading/late-wrapper|same|1|D3|9-12|b4893bc690e394dc817b6b91e55b21314c640504f9cb04fe1ac65eb9e5f9b817|runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|same|1|R2|5|cf26ca0dd7c8ad1a8b11a0ba88e90ade1a47126656003e6e1b92d06768c0bd03|rename after desktop.json#2: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/loading/late-wrapper|same|1|R3|7-8|db830868e52c1c86837bd6c18e03b230b8b1cf4ddc7f641a702fb906aa025124|wrapper reports Java PID#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/loading/late-wrapper|same|2|D3|50-55|e980b624ec8154745cee7d69c03bf5116f57340676c129bb293098df4bc463cb|runner before alive#1 > runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|same|2|R2|9-12|3683a56762f899eef8719cbb15fa94336d40dea8e7d8a6b5803061af49aa6e69|rename after desktop.json#2 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/loading/late-wrapper|same|2|R3|17-49|3f2f4d0efbb0df5d7c340ff4a7278de27fa7165a806c9aae3cdbc5df06c52fc3|wrapper reports Java PID#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/quit|next|1|D4|1-4|e504c76ced830b9ecd9cac60dc05e7eedd46f159dcb0ef08f37dd127a84ebecd|entry#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/quit|next|2|D4|1-11|327efd712614ada185c0a6ce8ad6073c89acd4ce2236a07def2e7572048f9482|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/setup|next|1|D4|1-4|ba401cac04a07d3aaaf4d73cae6f3aeff3004307907eb4f8dc342dfb50560124|entry#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
stop/setup|next|2|D4|1-11|32b79894b4b08083497c5cc3f26fe1b74f99106796fb84da694bbf683b4a8913|entry#1 > runner before start_helper#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
stop/world|named|1|D2|1|5d6d6a9e2b5120de8ac95509e1720f552f908f19b102359511391378da07c22b|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world|next|1|D4|6-12,23-26|58a97ed232785d80a1167d43a33b204497e463c735f89e1b9f965e4de49b973d|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world|next|1|R28|13-20|3fd55cafedcc160d9ece4aad7667c14897724c18071e6c49643c942e191186d5|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world|next|2|D4|22-29,40-45,49-58,62-70,74-81,83,87-91,120-130|02f3872a975ee99d4ae0abe25d9fe56e25faf9aec31e81e9fa9bfba36f8e88f6|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world|next|2|R28|30-37,46-48,59-61,71-73,82,84-86,92,95,98,101,103,105,107,109|90e0eae2131c5d34821a4614f5e8bc4c66a37879f99fbc467484d7832d7462b6|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world|same|1|D2|13-22|97128358760a9a1b0baf3b3245278999e37e3aed1a09804145c5b0b109fa8630|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world|same|2|D2|25-34,39-41,50-52,60-62,69,74-92|aca2cc3c8b2b0d22fe9274526cf1863877e9446053364c5f2ad48c40ba9307ef|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world|stopping|1|R17|4-26|e93b94216161eeda01c8c0205d2324ec79de4c0d76c5454a0d03ae953ccb63f5|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world|stopping|2|R17|57-147|04f7c404db2dc282da7a42de7fde4565b24c71165f15a949edecea70422daf83|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world|unknown|1|D2|13-22|97128358760a9a1b0baf3b3245278999e37e3aed1a09804145c5b0b109fa8630|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world|unknown|2|D2|25-34,39-41,50-52,60-62,69,74-92|aca2cc3c8b2b0d22fe9274526cf1863877e9446053364c5f2ad48c40ba9307ef|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/logout/after-signal|live|0|R30|2|c54df4f88189f70c0dcffac2e1a411a16dba7adc2044b3d4d11bcaff221fc391|answers: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|next|1|D4|6-13,24-28|ac592019199a76f9931cea69e7c725aa65f3fb00f33746bf3e873b1807e194dc|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/after-signal|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/after-signal|next|2|D4|22-29,40-50,61-66,70-79,83-91,95-102,104,108-112,141-154|35d842cf1cdb239566e7172dc26e4c137ebd1ceaace1a973242eb5494f441963|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/after-signal|next|2|R28|30-37,51-58,67-69,80-82,92-94,103,105-107,113,116,119,122,124,126,128,130|643c782aab4f636d52c466dc0a26dd73511cae5fac013e31a0b6730ea95d15f7|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/after-signal|reboot|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|reboot|2|R30|150-175|a13ab11225562cd68c8964718dba2ccac6a5e4c9e7c709ba12dc512bcc1c34f2|answer 2#1 > fsync before temporary file#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|reboot-old|1|R30|7-9|cb376c23d7aab3d13f2ef75d83dfdae7804ca163697d1b6f24d3852e11517f7f|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|reboot-old|2|R30|23-45|9106817f0c9b26b791bee88d32ad04295c8e5d0e733bd891e8d2c966e22171b9|answer 2#1 > fsync before temporary file#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/logout/after-signal|same|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/logout/after-signal|same|2|R30|116-121|cb852044690c80ec2588f72dd981a2fcd919c0a3f50b268cd1ab2cbe4b8274f9|answer 2#1 > runner before start_helper#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/after-signal|stopping|1|R17|4-28|eb8f07b67c9180106c6a2285528dfed4b4e264393140b5fab610d54f12934b43|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/after-signal|stopping|2|R17|57-169|a6a2c0a2507de214cbfcbb9ff283d4563797af10bae00699c857d55afe5a8965|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/after-signal|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/logout/after-signal|unknown|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|unknown|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/after-signal|unknown|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/logout/after-signal|unknown|2|R30|116-121|cb852044690c80ec2588f72dd981a2fcd919c0a3f50b268cd1ab2cbe4b8274f9|answer 2#1 > runner before start_helper#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|unknown|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/before-save|live|0|R30|2|c54df4f88189f70c0dcffac2e1a411a16dba7adc2044b3d4d11bcaff221fc391|answers: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|next|1|D4|7-13,24-28|13375485a7998c794f8e7b868fb6ad3d7c1ca61f559a25f49e37ff6901223bac|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/before-save|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/before-save|next|2|D4|27-34,45-50,54-63,67-75,79-86,88,92-96,125-138|29acccd7e8b60aba5a5f189ae0b28ed8edb275bfbb4455fb4bef47164ec3e1d6|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/before-save|next|2|R28|35-42,51-53,64-66,76-78,87,89-91,97,100,103,106,108,110,112,114|6543b3db0e18f12577a567de50ab76cc19098291b93cd30347cc09471f49392e|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/before-save|reboot|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|reboot|2|R30|143-168|62c79659c53fb3b1a03fbe540c720bc9e448f67e7b27ebb397892c1fd4705b71|answer 2#1 > fsync before temporary file#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|reboot-old|1|R30|7-9|cb376c23d7aab3d13f2ef75d83dfdae7804ca163697d1b6f24d3852e11517f7f|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|reboot-old|2|R30|23-45|9106817f0c9b26b791bee88d32ad04295c8e5d0e733bd891e8d2c966e22171b9|answer 2#1 > fsync before temporary file#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/logout/before-save|same|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/logout/before-save|same|2|R30|100-105|f2a1872d88f67ac8c903383db6a82b8b49b21f34c233c83c3bafb4f46db9e4dc|answer 2#1 > runner before start_helper#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|same|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/before-save|stopping|1|R17|5-28|7548ebd8efe9fb0356ca64efbd90009ed26b01e2a8719415d6f4d3a32f583a4b|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/before-save|stopping|2|R17|85-177|fa2ad47f610060083df93b049ceb59ce65fcf50601c9f4529861ddd7db379227|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/before-save|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/logout/before-save|unknown|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|unknown|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/before-save|unknown|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/logout/before-save|unknown|2|R30|100-105|f2a1872d88f67ac8c903383db6a82b8b49b21f34c233c83c3bafb4f46db9e4dc|answer 2#1 > runner before start_helper#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|unknown|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/logout/overrun|live|0|R30|2|a393adb8c5b2734e514560d52f92bd382e8ed797ebea0faf8423d72e93f35bc3|answers: (('caller 2 (logout)', 'lost the completed save', 'saved before close'),)
stop/world/logout/overrun|next|1|D4|6-13|372a7767df5dc5302ffafd755a3b7c8cfc5dfbc7e43d2648afaa01433c03e1c8|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/overrun|next|1|R29|14-36|600d6ef79552493a2ec9292a16e2c217623c76b757da547c60f4865ee2f8e11c|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|next|2|D4|22-33,37-57,61-74,78-91,95-98|d80390eea0527e3f29138cbc763431d3c5ee194c447a9a93aff6353a23956abf|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/overrun|next|2|R28|34-36,58-60,75-77,92-94|3d70aab7426850345dcaf966affce8c2572008d1d6d2d86ad70a5439917d17f2|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/overrun|next|2|R29|99-233|196aa9ea31bf33b9e14cd2cb73f57468cb3cc937d1b6972aa8c2af39ea996045|rename after desktop.json#4 > runner before alive#1: (('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|reboot|1|R29|14-36|9327b0d805bb688316b0708558cd462badc0eadeeff4577d94fa480575946bc7|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/logout/overrun|reboot|2|R29|91-159|f40c422db0fa74bb6e4143833d99cbc2cf3f5fc0180674ec59aa2521263b4c49|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/logout/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/logout/overrun|same|1|R17|13|e1b3b3c92caa200d0564e12f951897fd322bc9efa1a392a3667313007b41fac9|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/logout/overrun|same|1|R29|14-36|3b1918491a2fc611933d46bd6d549973d7dc006ca264672ca3a30a571fce732f|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|same|2|R17|71-84|de662826cc5a561d82f9892518a1da6e7aa1cdc71f497969156aa286b8dfe9cd|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/logout/overrun|same|2|R29|85-203|09b540bf3352a5be0ee744e815331e4577a2210faedc8690dc800fe87172d978|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/logout/overrun|stopping|1|R17|4-12|fb590fdf3bc5fa508e65870a396a55845c11a4083d7ce1beea03b10a9764361e|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/overrun|stopping|1|R29|14-36|786936a2ddfd4e368ca5c32ff42ea16de1a9c2577b7049011bc2f6be788b96e1|rename after desktop.json#4: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|stopping|2|R17|57-118|e89de95e43d6c7c2fc3b0fe711d702f56ebeb0fa34ee7d00d3edc4759f963022|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/overrun|stopping|2|R29|133-251|2f1e44a7919bc017871d9fe519b0b142afd8e1a9b371d824c2236bc1ba6cf1f8|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|unknown|1|R17|13|e1b3b3c92caa200d0564e12f951897fd322bc9efa1a392a3667313007b41fac9|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/logout/overrun|unknown|1|R29|14-36|3b1918491a2fc611933d46bd6d549973d7dc006ca264672ca3a30a571fce732f|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|unknown|2|R17|71-84|de662826cc5a561d82f9892518a1da6e7aa1cdc71f497969156aa286b8dfe9cd|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/logout/overrun|unknown|2|R29|85-203|09b540bf3352a5be0ee744e815331e4577a2210faedc8690dc800fe87172d978|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/restart/after-signal|next|1|D4|6-13,24-28|624c0922d04dd9b372d480d96aa856956ca8d918261f9c1b5eb60e3128772b40|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/after-signal|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/after-signal|next|2|D4|22-29,40-50,61-66,70-79,83-91,95-102,104,108-112,141-154|ecc7ebd482edef6dc07216752f4bd738768fb806da1bb3083bc8ce51892fd1a1|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/after-signal|next|2|R28|30-37,51-58,67-69,80-82,92-94,103,105-107,113,116,119,122,124,126,128,130|643c782aab4f636d52c466dc0a26dd73511cae5fac013e31a0b6730ea95d15f7|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/restart/after-signal|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/restart/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/after-signal|stopping|1|R17|4-28|cd84ff43f3589c139fa87155c38dbc65e7deb19e764482a77d64eb406dcdb611|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/restart/after-signal|stopping|2|R17|57-169|62295cc14a3343524c2aeaa8c975e19e7001494133b9725d4163c79fa7c89aff|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/restart/after-signal|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/restart/after-signal|unknown|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/after-signal|unknown|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/restart/after-signal|unknown|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/before-save|next|1|D4|7-13,24-28|e559807307606202ce6da54de8bd970cda5be80476c03ea074e6a5e524778d70|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/before-save|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/before-save|next|2|D4|27-34,45-50,54-63,67-75,79-86,88,92-96,125-138|18f711468cbf4192fe9f86cd9a25fdfe7a128decc54d597d93e13e55012353ee|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/before-save|next|2|R28|35-42,51-53,64-66,76-78,87,89-91,97,100,103,106,108,110,112,114|6543b3db0e18f12577a567de50ab76cc19098291b93cd30347cc09471f49392e|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/restart/before-save|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/restart/before-save|same|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/before-save|stopping|1|R17|5-28|0011af9b8abc1493c035dccca04b40966e320c31cd6dea2ff7ad8c239ffdac8b|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/restart/before-save|stopping|2|R17|85-177|814b22fa298bc0899c0596a5de1a50d7336d7b33775b1fb6bcaa762841a897b5|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/restart/before-save|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/restart/before-save|unknown|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/before-save|unknown|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/restart/before-save|unknown|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/restart/overrun|live|0|R30|2|eb7b0bac70943be5497863c25251dd0cfed745e3db2d60168c85a6bf5927a944|answers: (('caller 2 (restart)', 'lost the completed save', 'saved before close'),)
stop/world/restart/overrun|next|1|D4|6-12|0322d424ade29300af7978fc6a3a469846363ae66c6226ef4aa468a8f43b38e1|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/overrun|next|1|R29|13-34|3e2994a8f0e994fe5681d89286da9578a5cc3590decae506243c0962d6771e5b|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|next|2|D4|22-33,37-57,61-74,78-81|2716039218835b34902f87ace2d35fefcfe772951e2b90621cd2a2b4faa02adf|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/overrun|next|2|R28|34-36,58-60,75-77|28c50752d89f5b1b268895b1e5280c5b3ec116e4d1b9abd4293e52f9fa51dc83|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/overrun|next|2|R29|82-213|3a69cf6e642e3b7b10b7f47d9c427fadc2dba1e392c04fba3bd9ef38ba8e868f|rename after desktop.json#4 > runner before alive#1: (('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|reboot|1|R29|13-34|e7cfdd568e0c4d7ea1081c3683253b2cae7493dc934dfb9e0dc23b5bb464ccbd|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/restart/overrun|reboot|2|R29|91-159|a18bc2561054dc8b3c3ad77b360f0a411cc92149f21583f0cf5ad65d0ce24681|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/restart/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/restart/overrun|same|1|R29|13-34|78796d6c7b325fb4253345e30e2e5551276c2706da26049aa377212a62d5f4a0|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|same|2|R29|71-183|f768b3bff40c67ba6ea01934d6928814148d241736a23dced230da3ccddff3e0|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/restart/overrun|stopping|1|R17|4-12|fb590fdf3bc5fa508e65870a396a55845c11a4083d7ce1beea03b10a9764361e|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/restart/overrun|stopping|1|R29|13-34|faf48f122ba2a64dcd7c92e2545bee32425f897eff4755896d20ffb34ab03d03|rename after desktop.json#4: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|stopping|2|R17|57-118|e89de95e43d6c7c2fc3b0fe711d702f56ebeb0fa34ee7d00d3edc4759f963022|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/restart/overrun|stopping|2|R29|119-231|c0830d5e1461dfb017eee36d542478abe6f9d477947d243b4385828b506392b5|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|unknown|1|R29|13-34|78796d6c7b325fb4253345e30e2e5551276c2706da26049aa377212a62d5f4a0|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|unknown|2|R29|71-183|f768b3bff40c67ba6ea01934d6928814148d241736a23dced230da3ccddff3e0|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/shutdown/after-signal|next|1|D4|6-8|3d3822321daacf2d3e10030cf220d5f3fad3515aac0dfc9fad19916876d4c963|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/after-signal|next|1|R17|9-11|64a8286055c9cec571a9f24ee7dd4c81d17f618a6bcdab5a99853dfc493369f8|rename after desktop.json#3: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
stop/world/shutdown/after-signal|next|1|R28|12-24|c6b23fee6bdcb2f3b19d8e30ce38e5f47ebefab32ceba1c31ebb983b2f8227f5|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/after-signal|next|2|D4|22-29,40-50,61-71,82-84|8685c92f4b68263c19b19e8dd8d56e16a931ffbcfccd05d5f6780f74b96e3590|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/after-signal|next|2|R17|85-87,104-106,110|59bec2142778ce04d7ee876ec3af56c3d1dd2e6a3115be674c405e89a57bdd0d|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
stop/world/shutdown/after-signal|next|2|R28|30-37,51-58,72-79,88-100,107-109,112-121,124-132,135-140,143-149,152,155,157,159,161,163|0648090cfff948a4b2bc992f1db43a482c71eb34e7ddf98d1f7a2c0c4c9186de|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/after-signal|same|1|R17|8-29|6867100fc8a1eb5ceec5b684cd4d9a2fc3f70a9f90a35a2f9fc0c70cb2567c2e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/after-signal|same|2|R17|58-142|fe3ed2cc0d321dfde55e28765c7342f0b44034bc6e29c64f771f6f19c3fe38d9|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/after-signal|same|2|R3|25-32,45-52|bb2549fbb24b15ff3565056aed3d39cb972a0cf944a9016afd12927537af766e|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/shutdown/after-signal|same|2|R8|33-34,53-54|1e142394d6555203a3040b1a21415faff7812bbe98e719ac5708f206fdbe8a52|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/shutdown/after-signal|stopping|1|R17|4-7|a8df2a2c1c965276f7370947f2402093939cb31625e74206d9b1f8e361718029|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/shutdown/after-signal|stopping|2|R17|57-105|65e4a32859fefd2ca50e50cc1c34d7ecde2d27d785930ccf442e0529375eaea2|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/shutdown/after-signal|unknown|1|R17|8-29|6867100fc8a1eb5ceec5b684cd4d9a2fc3f70a9f90a35a2f9fc0c70cb2567c2e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/after-signal|unknown|2|R17|58-142|fe3ed2cc0d321dfde55e28765c7342f0b44034bc6e29c64f771f6f19c3fe38d9|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/after-signal|unknown|2|R3|25-32,45-52|bb2549fbb24b15ff3565056aed3d39cb972a0cf944a9016afd12927537af766e|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/shutdown/after-signal|unknown|2|R8|33-34,53-54|1e142394d6555203a3040b1a21415faff7812bbe98e719ac5708f206fdbe8a52|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/shutdown/before-save|next|1|R17|8-11|3aa4c847543e16d270c10dc6fcc3c5e32ff985316ec154525544c24e2cb7c3eb|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
stop/world/shutdown/before-save|next|1|R17-save|6-7|637771dff1245fc04e4c7a68a2fcfde51e0eb547efbba1d007c4414069cda441|rename after desktop.json#2: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
stop/world/shutdown/before-save|next|1|R28|12-24|c6b23fee6bdcb2f3b19d8e30ce38e5f47ebefab32ceba1c31ebb983b2f8227f5|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/before-save|next|2|R17|23-24,45-58,75|ce007622ed6f5ad0ccf00909705e416d9380339702dcfb28c231cdb009467fce|rename after desktop.json#2 > rename after desktop.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
stop/world/shutdown/before-save|next|2|R17-save|21-22,25-26,43-44|c49cd6cec099b2f24af431b6fe1131529d5a6fcdbc12645559512adb721ab6fd|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1))
stop/world/shutdown/before-save|next|2|R28|27-39,59-71,77-86,89-97,100-105,108-114,117,120,122,124,126,128|59cfeab088892580674ed3acbda09cc16e1c5a12be78b95fa1ca689bae0bebca|rename after desktop.json#2 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/before-save|same|1|R17|5,8-29|174010edd4f532c0acc42b9b49b1281144096abcd10c5218c4056a7eff8605e9|rename after desktop-stopping.json#1: (('blocked', True, False),)
stop/world/shutdown/before-save|same|1|R17-save|6-7|0f3f4f1f911605bdbd74a045bf3cfb2cd8e37420ccf537f53745427f8ee232f6|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/before-save|same|2|R17|13-16,18-19,39-109|cb635fecc131953b6ea0c6718bf881eaf34b4a2d0bc7a768d94f2cf22c52795a|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
stop/world/shutdown/before-save|same|2|R17-save|17,20-38|41af1026f81b2cd39f787518122ce20c51c13c6fb091fc9a6581024440197236|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/before-save|unknown|1|R17|5,8-29|174010edd4f532c0acc42b9b49b1281144096abcd10c5218c4056a7eff8605e9|rename after desktop-stopping.json#1: (('blocked', True, False),)
stop/world/shutdown/before-save|unknown|1|R17-save|6-7|0f3f4f1f911605bdbd74a045bf3cfb2cd8e37420ccf537f53745427f8ee232f6|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/before-save|unknown|2|R17|13-16,18-19,39-109|cb635fecc131953b6ea0c6718bf881eaf34b4a2d0bc7a768d94f2cf22c52795a|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
stop/world/shutdown/before-save|unknown|2|R17-save|17,20-38|41af1026f81b2cd39f787518122ce20c51c13c6fb091fc9a6581024440197236|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|live|0|R29|1|9535a106737c5ac82f05462f8bf1fe2cee22f0295875002de4bdb1682f89e109|at rest: (('latch', 'unsaved', None),)
stop/world/shutdown/overrun|live|0|R30|2|16ff6d1c34956eb05367bc01f4bb0d874405b7549acd703f2bc4466393eddcc9|answers: (('caller 2 (shutdown)', 'lost the completed save', 'saved before close'),)
stop/world/shutdown/overrun|next|1|D4|6-13|372a7767df5dc5302ffafd755a3b7c8cfc5dfbc7e43d2648afaa01433c03e1c8|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/overrun|next|1|R29|14-34|366537c99df49e901cbb5b815d948d892264c3e2ec53b9f78565c2ec7a1481b5|rename after desktop.json#4: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|next|2|D4|22-33,37-57,61-74,78-91,95-98|d80390eea0527e3f29138cbc763431d3c5ee194c447a9a93aff6353a23956abf|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/overrun|next|2|R28|34-36,58-60,75-77,92-94|3d70aab7426850345dcaf966affce8c2572008d1d6d2d86ad70a5439917d17f2|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/overrun|next|2|R29|99-194|0d8ec22e05272a7c8cfe306ade1c77575a368166028157a060d3cc830c2fe55a|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|reboot|1|R29|14-34|3e87e1425dad5b4e758f69d05532b422b3ed93edfddc774db40cdcf4866aca13|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|reboot|2|R29|91-155|5ddfc6806cf35db9a2f0e11de4978e8bd0c0ee690ac88ab9c942d292467bba35|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|same|1|R17|13|e1b3b3c92caa200d0564e12f951897fd322bc9efa1a392a3667313007b41fac9|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|same|1|R29|14-34|74f766a6963751bbf039cf9c98502ae3bc76e087ea7660db649d3429cbac04fb|rename after desktop.json#4: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
stop/world/shutdown/overrun|same|2|R17|71-84|de662826cc5a561d82f9892518a1da6e7aa1cdc71f497969156aa286b8dfe9cd|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|same|2|R29|85-156|89802782ca233c1d4ade47d152840cb27477b4d765181beccd8bed8672d946fd|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
stop/world/shutdown/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/shutdown/overrun|stopping|1|R17|4-12|fb590fdf3bc5fa508e65870a396a55845c11a4083d7ce1beea03b10a9764361e|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/shutdown/overrun|stopping|1|R29|14-34|a0449fc2d229fb2e6c6a74d59508714b4d76af361dc4882789329cee1927e2a9|rename after desktop.json#4: (('latch', 'unsaved', None),)
stop/world/shutdown/overrun|stopping|2|R17|57-118|e89de95e43d6c7c2fc3b0fe711d702f56ebeb0fa34ee7d00d3edc4759f963022|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/shutdown/overrun|stopping|2|R29|133-204|a0ce41d67e1df96a7c633be96f787c84c1cae7e5e4d27bb62497081465c97b40|rename after desktop.json#4 > runner before alive#1: (('latch', 'unsaved', None),)
stop/world/shutdown/overrun|unknown|1|R17|13|e1b3b3c92caa200d0564e12f951897fd322bc9efa1a392a3667313007b41fac9|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|unknown|1|R29|14-34|74f766a6963751bbf039cf9c98502ae3bc76e087ea7660db649d3429cbac04fb|rename after desktop.json#4: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
stop/world/shutdown/overrun|unknown|2|R17|71-84|de662826cc5a561d82f9892518a1da6e7aa1cdc71f497969156aa286b8dfe9cd|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|unknown|2|R29|85-156|89802782ca233c1d4ade47d152840cb27477b4d765181beccd8bed8672d946fd|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('latch', 'unsaved', None), ('blocked', True, False))
stop/world/shutdown/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/stop/after-signal|next|1|D4|6-13,24-28|624c0922d04dd9b372d480d96aa856956ca8d918261f9c1b5eb60e3128772b40|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/after-signal|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/after-signal|next|2|D4|22-29,40-50,61-66,70-79,83-91,95-102,104,108-112,141-154|ecc7ebd482edef6dc07216752f4bd738768fb806da1bb3083bc8ce51892fd1a1|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/after-signal|next|2|R28|30-37,51-58,67-69,80-82,92-94,103,105-107,113,116,119,122,124,126,128,130|643c782aab4f636d52c466dc0a26dd73511cae5fac013e31a0b6730ea95d15f7|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/stop/after-signal|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/stop/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/after-signal|stopping|1|R17|4-28|cd84ff43f3589c139fa87155c38dbc65e7deb19e764482a77d64eb406dcdb611|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/stop/after-signal|stopping|2|R17|57-169|62295cc14a3343524c2aeaa8c975e19e7001494133b9725d4163c79fa7c89aff|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/stop/after-signal|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/stop/after-signal|unknown|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/after-signal|unknown|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/stop/after-signal|unknown|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/before-save|next|1|D4|7-13,24-28|e559807307606202ce6da54de8bd970cda5be80476c03ea074e6a5e524778d70|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/before-save|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/before-save|next|2|D4|27-34,45-50,54-63,67-75,79-86,88,92-96,125-138|18f711468cbf4192fe9f86cd9a25fdfe7a128decc54d597d93e13e55012353ee|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/before-save|next|2|R28|35-42,51-53,64-66,76-78,87,89-91,97,100,103,106,108,110,112,114|6543b3db0e18f12577a567de50ab76cc19098291b93cd30347cc09471f49392e|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/stop/before-save|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/stop/before-save|same|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/before-save|stopping|1|R17|5-28|0011af9b8abc1493c035dccca04b40966e320c31cd6dea2ff7ad8c239ffdac8b|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/stop/before-save|stopping|2|R17|85-177|814b22fa298bc0899c0596a5de1a50d7336d7b33775b1fb6bcaa762841a897b5|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/stop/before-save|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/stop/before-save|unknown|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/before-save|unknown|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/stop/before-save|unknown|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/stop/overrun|live|0|R30|2|8612fee7e4f691b17646ae00802aaa9caf211e973b60076027c0bfe950e0628d|answers: (('caller 2 (stop)', 'lost the completed save', 'saved before close'),)
stop/world/stop/overrun|next|1|D4|6-12|0322d424ade29300af7978fc6a3a469846363ae66c6226ef4aa468a8f43b38e1|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/overrun|next|1|R29|13-34|171be23887a91cba75ecf6e00ea5bc618075f095e4893a479fccbaa96c5ecdb9|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|next|2|D4|22-33,37-57,61-74,78-81|2716039218835b34902f87ace2d35fefcfe772951e2b90621cd2a2b4faa02adf|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/overrun|next|2|R28|34-36,58-60,75-77|28c50752d89f5b1b268895b1e5280c5b3ec116e4d1b9abd4293e52f9fa51dc83|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/overrun|next|2|R29|82-213|72ccb79c129a28111faaf0c51fd5ccbb7af7740c79e8365c5a07cc07bc7657e7|rename after desktop.json#4 > runner before alive#1: (('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|reboot|1|R29|13-34|a66b860a881487e2317cd5a9b939be528e0b18155ebaa287b20fca9ac3498fb5|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/stop/overrun|reboot|2|R29|91-159|d7fad7ba1f572ac83bca8dfdbee90779b637a619556ec9b7e2e12a6b67e6d69b|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/stop/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/stop/overrun|same|1|R29|13-34|2a345bd2c594e7964d6a506beb013a08ccbe5430b7a1fe77c80421e7d193127f|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|same|2|R29|71-183|df0ed6da30454c9114fc4bbbe79fa92639db4ba3f9cd5d6a8fc1f1f9d83cf3a1|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/stop/overrun|stopping|1|R17|4-12|fb590fdf3bc5fa508e65870a396a55845c11a4083d7ce1beea03b10a9764361e|rename after desktop.json#2: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/stop/overrun|stopping|1|R29|13-34|354cc08b93b77cc627342f6d55802114bfc86f533581c21a9c49c8382831160d|rename after desktop.json#4: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|stopping|2|R17|57-118|e89de95e43d6c7c2fc3b0fe711d702f56ebeb0fa34ee7d00d3edc4759f963022|rename after desktop.json#2 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/stop/overrun|stopping|2|R29|119-231|14927e3efa64265f12e9759ee8fce6b4cd84aee67a2dc929cee0b357e1574582|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|unknown|1|R29|13-34|2a345bd2c594e7964d6a506beb013a08ccbe5430b7a1fe77c80421e7d193127f|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|unknown|2|R29|71-183|df0ed6da30454c9114fc4bbbe79fa92639db4ba3f9cd5d6a8fc1f1f9d83cf3a1|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
"""
