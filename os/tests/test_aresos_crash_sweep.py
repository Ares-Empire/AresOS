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
)


@dataclass(frozen=True)
class Want:
    state: str
    reason: str | None = None
    starts: int = 0
    game: bool = False
    latch: str | None = None
    count: int = 0
    blocked: bool = False

    @property
    def view(self):
        return self.state in ('RECOVERY', 'AUTH_REQUIRED', 'SETUP')


def expected(case, cut, login, *, durable=False):
    """Section 5's table, using the request and facts of the live game as inputs."""
    facts = cut.durable_facts if durable else cut.facts
    processes = dict(cut.processes)
    wrapper = cut.wrapper
    game = sweep.JAVA in processes and not login.reboot
    old_login = login.new
    count = {'due': 1, 'latch': 3, 'almost-latched': 2}.get(case.start, 0)
    latch = 'crashes' if case.start == 'latch' else None
    has_exit = wrapper is not None and wrapper.status is not None
    shutting_down = login.system is True or (not old_login and (
        login.labwc not in processes or cut.labwc_exit_at is not None))
    if login.reboot:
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
    else:
        if not game and wrapper and wrapper.pid is None:
            if not facts.stop_opened:
                count += 1  # the wrapper's failed hand-off is one failed start (row 3)
        elif case.operation == 'crash' and has_exit:
            count += 1  # row 7, even if the exit report arrives after a replacement
        if game and not has_exit and facts.save_marked:
            if not shutting_down:
                return Want('RECOVERY', 'stuck', game=True, count=count)  # limit 5
        elif game and not has_exit and not shutting_down:
            return Want('IN_WORLD', game=True)  # rows 4 and 5, followed by the healthy reset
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
        if not facts.restart_accepted and (case.start == 'quit' or (case.operation == 'quit' and has_exit)
                                           or facts.newer_closed or (facts.accepted and case.operation in STOPS)):
            return Want('RECOVERY', 'quit', count=count)  # rows 8, 10, 11, 12, 17, 29 and 30
    return Want('SETUP', 'setup', starts=1, count=count) if case.start == 'setup' else Want(
        'STARTING', starts=1, count=count)


def open_for_lead(case, cut, login, *, durable=False):
    wrapper = cut.wrapper
    facts = cut.durable_facts if durable else cut.facts
    live_java = sweep.JAVA in dict(cut.processes)
    if not login.reboot:
        if cut.asking_wrapper or (wrapper and wrapper.pid is not None and not wrapper.reported):
            return 'death inside the wrapper acknowledgement'
        if live_java and wrapper and wrapper.status is None:
            if login.system is True:
                return 'positive systemd evidence with Java alive and no delivered SIGTERM'
            if facts.shutdown and facts.stop_opened and not facts.save_marked:
                return 'downgraded shutdown before the save result'
    if (login.reboot and case.operation in ('quit', 'crash') and wrapper and wrapper.status is not None
            and not live_java and not (facts.exit_accounted or facts.unexplained)
            and (wrapper.exit_durable if durable else wrapper.exit_published)):
        return 'reboot with unaccounted exit facts'
    return None


def differences(want, end, *, case=None, cut=None, login=None, live=False):
    search = {'STOPPING': 'none', 'IN_WORLD': 'world'}.get(want.state, 'view')
    fields = dict(state=want.state, reason=want.reason, window=want.view, search=search,
                  home=want.state != 'STOPPING', starts=want.starts, game=want.game, latch=want.latch,
                  consecutive=want.count, failures=want.count, lock=want.game, unsafe_starts=0)
    if not live:
        fields['admissions'] = 0
    if case is not None and end.before_labwc_exit is not None:
        interim = expected(case, replace(cut, labwc_exit_at=None), login)
        fields['before_labwc_exit'] = (interim.state, interim.reason, interim.view, True, 'view')
    if cut is not None and want.reason == 'stuck':
        fields['signals'] = cut.signals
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
        return replace(want, starts=want.starts + (case.start == 'due'))
    if 'shutdown' in case.callers or case.operation == 'logout':
        return expected(case, cut, sweep.Login('original', system=True))
    if case.operation == 'restart' and not (case.join or case.start == 'latch'):
        if case.start in ('internet', 'loading'):
            return Want('STARTING')  # continues the Prism the owner was already waiting for
        if case.start == 'setup':
            return Want('SETUP', 'setup', starts=1)
        return Want('STARTING', starts=1, count=int(case.start == 'due'))
    return expected(case, cut, sweep.SAME)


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
    'R3': 'wrapper hand-off or lock held while settling an end (rows 3, 7 and 8)',
    'R7': 'launch exit or crash accounting differed (row 7)',
    'R8': 'the accepted stop or restart was lost (rows 8 and 11)',
    'R9': 'a late report overrode a newer stop (row 9)',
    'R17': 'current shutdown evidence and the resting session disagreed (row 17)',
    'R28': 'settling an old stop or end affected the new login (row 28)',
    'R29': 'a join after the overrun lost the saved close (row 29 and section 6)',
    'R30': 'the join or its reply retained a restart or misstated logout (row 30 and section 6)',
}


def rule(case, mode, diff):
    changes = {field: (seen, want) for field, seen, want in diff}
    state = changes.get('state', ())
    reason = changes.get('reason', ())
    if case.variant == 'late-wrapper' and (mode == 'live' or 'game' in changes or any(
            seen == 'nothing to stop, then Java ran' for _, seen, _ in diff)):
        return 'D3'
    if mode in ('same', 'unknown') and state[:1] == ('STOPPING',) and case.operation == 'logout' and not case.join:
        return 'D1'
    if 'before_labwc_exit' in changes and case.operation == 'logout' and not case.join:
        return 'D1'
    if mode == 'next' and ('deferred_start' in changes or
                           reason[:1] in (('quit',), ('auth',), ('setup_closed',)) and state != ('RECOVERY', 'STOPPING')):
        return 'D4'
    if case.variant == 'after-stop' and state == ('STARTING', 'RECOVERY'):
        return 'R9'
    if mode == 'stopping' or 'STOPPING' in state or 'overrun' in reason:
        return 'R17'
    if case.when == 'overrun' and ('unsaved' in reason or changes.get('latch', ())[:1] == ('unsaved',)):
        return 'R29'
    if mode == 'same' and case.operation in ('stop', 'restart') and case.start in ('world', 'handoff') \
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

    def record(self, case, mode, depth, boundary, diff, code=None):
        counter = case.name, mode, depth
        self.cuts[counter] += 1
        number = self.cuts[counter]
        if self.selected == case.name and (not self.show_cut or self.show_cut == f'{mode}:{depth}:{number}'):
            print(f'{case.name} {mode}:{depth}:{number} {boundary}: {diff or "as expected"}')
        if diff:
            self.failures[(*counter, code or rule(case, mode, diff))].append((number, boundary, diff))

    def check(self, test, *, select):
        expected_rows = {key: row for key, row in known_rows().items() if select(key)}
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
        totals, opened = Counter(), Counter()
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
                if any(op in ('shutdown', 'logout') for op in case.callers) or case.name == 'idle/quit':
                    logins += [sweep.UNKNOWN, sweep.STOPPING]
                for login in logins:
                    state = tuple((path, data) for path, data in cut.files if not path.is_relative_to(run.roots[1]))
                    for durable in (False, True) if login.reboot and cut.durable != state else (False,):
                        mode = login.name + ('-old' if durable else '')
                        if gap := open_for_lead(case, cut, login, durable=durable):
                            opened[gap] += 1
                            continue
                        got = run.replay(cut, login, durable=durable, observe=True)
                        want = expected(case, cut, login, durable=durable)
                        totals['endings'] += 1
                        endings.add(got)
                        states.add((got.state, got.reason))
                        diff = differences(want, got, case=case, cut=cut, login=login)
                        diff += reply_differences(case, got, interrupted=True)
                        results.record(case, mode, 1, name, diff)
                        for next_cut, next_name in run.cuts.items():
                            totals['second boundaries'] += len(run.aliases[next_name])
                            second.setdefault((next_cut, login, want), (mode, name, next_name))
            for (cut, login, want), (mode, first_name, name) in second.items():
                totals['second cuts'] += 1
                got = run.replay(cut, login, same_context=True)
                totals['endings'] += 1
                endings.add(got)
                states.add((got.state, got.reason))
                diff = differences(want, got, case=case, cut=cut, login=login)
                diff += reply_differences(case, got, interrupted=True)
                results.record(case, mode, 2, f'{first_name} > {name}', diff)
        self.assertGreater(totals['cases'], 0, 'unknown ARESOS_SWEEP_CASE')
        counts = Counter()
        for (_, _, _, code), failures in results.failures.items():
            counts[code] += len(failures)
        print(f'Sweep {dict(totals)}. Distinct endings {len(endings)} across {len(states)} states/reasons. '
              f'Failures {dict(sorted(counts.items()))}.')
        print('Open for the lead', dict(opened))
        results.check(self, select=lambda key: key[1] != 'named' and (not results.selected or key[0] == results.selected))

    def named_cut(self, case, boundary, login, want, code, results, *, horizon=None):
        run = self.run_case(case)
        run.trace()
        cut, _ = next((cut, name) for cut, name in run.cuts.items() if boundary in run.aliases[name])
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


# case | login | replay depth | rule | cut numbers | checksum of (number, boundary, mismatch) | first example
# Cut numbers are local to each case, login and depth, in traversal order. Ranges list *every* failing cut.
# The checksum also detects a changed boundary or ending at any of those numbers. Run with
# ARESOS_SWEEP_CASE and optionally ARESOS_SWEEP_CUT (for example same:2:18) to print the actual boundaries.
BASELINE = """
crash/due|next|1|D4|1-3,12-19|60494896cede30a85553fa8ebdc289d86722a4c08f1d922d833f4bafd1c6fee7|entry#1: (('deferred_start', True, False),)
crash/due|next|2|D4|1-3,8-9,11,27-34,48-55,65-71,80-88,93-103,106-110,115-119,121,123-124|b0497d1ead87c0c03706c6c576004a7dd58bdd5b9ee3f26ddbfd8260f9fb687b|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
crash/handoff|next|1|D4|7-15|512630faf6b9e94eb3994702d1add06e0cf7e8c212aed0cea7aafee578162b53|rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/handoff|next|2|D4|4-11,24-31,41-47,56-64,69-75,77-81,86-90,92,94-96,98|ecc2584b9751b04258758e5c7422f1e3baa07debb8a4f75da55c5a2f40fa9e8f|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/loading|next|1|D4|8-16|3bea866bb5338761c907d7a58eaf65fd4e07d9adc14636fc1379f70dee6997c7|rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/loading|next|2|D4|9-16,29-36,46-52,61-69,74-80,82-86,91-95,97,99-101,103|7e31c03c2d27d9aa141ce313e120169d7c8aa43bc93d891d507ecfb25e956b59|wrapper accepted#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world/after-stop|live|0|R9|1|7ed45de0b87d89f97fdde602d4c9e55fc731bcd583a873ada9913ba68e64421c|at rest: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
crash/world/after-stop|next|1|D4|8-18|018c0a080aede312f7f1ec9fd5fd35c40ffd5aff9503605f2bbc668bb4cc2379|rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world/after-stop|next|2|D4|11-18,27-30,42-49,57-59,62-69,74-83,88-93,98-101,106-109,114-116,121-122,124|a4e69d685f2b9cfb5f589f53574a10a385d6184b3f1043c252d07ffc7a1518bd|Java exit pending#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world/after-stop|same|1|R9|14-22|c26effd1cfc585a8bc54b34836d5a4cd11635aa32a44f32ecf7a8e86be193a38|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
crash/world/after-stop|same|2|R9|79-112|f47968609969102454dbb35544b71110b37568b56fea607718c5038ddcb577bc|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
crash/world/late-report|next|1|D4|8-14|0675ef20c854cfc3b2a1e18ca362e5f55f59368005d2b436b583d8832beec760|rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world/late-report|next|2|D4|11-17,33-40,48-50,53-60,65-74,79,81-82|2e55c4aa45e12c16c82c087e424168aa8b915b413761febecad1f107360366de|Java exit pending#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world|next|1|D4|5-13|07ff00b96d25a569e885d61767ad5a930527ca9acc176658cc9038d20ec1c4a2|rename after desktop-exit.json#1: (('deferred_start', True, False),)
crash/world|next|2|D4|8-15,25-31,40-48,53-59,61-65,70-74,76,78-80,82|c67e32167a2bd28887b7b41703973c6d65039178f7aebb6c31580aee89d74543|Java exit pending#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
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
logout/handoff|next|1|D4|3-4,10-17|1c38e6ca720c11af8c2ba709ad273492116b9b8e2505160f02fc85397a0eb86a|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/handoff|next|1|R28|18-25|b539fc33b7bbea692de38796f45e897db55799eb12f75313e76199cdffb0d7ad|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/handoff|next|2|D4|4-11,19-26,31-36,40-47,75-82,93-101,105-114,118-126,130-137,139,143-147|964443d8f93980b9211e206057d1aa99b79d55b489ce89cbeb1463da01040e87|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
logout/handoff|next|2|R28|37-39,83-90,102-104,115-117,127-129,138,140-142,148,151,154,157,159,161,163,165|a7d13866e2ba45b55317ca1f0ab3ec25dbb177c3443cb29431042910db55b5ab|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/handoff|same|1|D1|2-4,13-28|5b8bde281da791def7ae79e044014d9b9912ceba31d5d592c6b26a8d0fb880c1|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/handoff|same|2|D1|15-39,93-157|487d401f09de03c09a2521d60ab4c02110f0c6183412dbc6e0e8ae9bfdd7cdca|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/handoff|same|2|R3|75-84|73fb514a6ada97d3e855d8250b8237ecc0030495d41f40d6ea225f88205d2405|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
logout/handoff|stopping|1|R17|1,5-7|0442962dada9a7e737e534bdc3dc16ea3593b310193e3f43a24714cea7cfed31|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/handoff|stopping|2|R17|1-14,40-65|8844ac3ff3f76d450aed55be3ed22c8d2312bbfe15d5fbf78bfb76e22f706c3a|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
logout/handoff|unknown|1|D1|2-4,13-28|5b8bde281da791def7ae79e044014d9b9912ceba31d5d592c6b26a8d0fb880c1|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/handoff|unknown|2|D1|15-39,93-157|487d401f09de03c09a2521d60ab4c02110f0c6183412dbc6e0e8ae9bfdd7cdca|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/handoff|unknown|2|R3|75-84|73fb514a6ada97d3e855d8250b8237ecc0030495d41f40d6ea225f88205d2405|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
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
logout/world/shutdown/after-signal|same|1|R8|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/after-signal|same|2|R17|66-150|e17da73877f384554e602a5b5f5180677bf67c6b1adddbee30b6cfee2b32131e|rename after desktop-stopping.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/after-signal|same|2|R3|32-39,53-60|4e5bec3af804e2bf4da92dd54df1f0cbb380c15759883ab9c3e8823a6d383afc|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
logout/world/shutdown/after-signal|same|2|R8|3-4,40-41,61-62|442970376b31cea432764277fd8857d485e6363da761351f05b3584fc27ebaf2|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/after-signal|stopping|1|R17|1-2,22-24|f40cad378c2f513ca7fc0d4152a339e791d1b6b9fcde2dbe340a77aa1941e793|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world/shutdown/after-signal|stopping|2|R17|1-42,122-127|107cb7900b66c04e8a07785c856a565e2a6c1f7fee26e95139469e6fc01b6b7c|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world/shutdown/after-signal|unknown|1|R17|9-30|546dc307bd727fb29000a808202b84467ec4a846c51fca19a773c4531711d11e|rename after desktop-stopping.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/after-signal|unknown|1|R8|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/after-signal|unknown|2|R17|66-150|e17da73877f384554e602a5b5f5180677bf67c6b1adddbee30b6cfee2b32131e|rename after desktop-stopping.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/after-signal|unknown|2|R3|32-39,53-60|4e5bec3af804e2bf4da92dd54df1f0cbb380c15759883ab9c3e8823a6d383afc|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
logout/world/shutdown/after-signal|unknown|2|R8|3-4,40-41,61-62|442970376b31cea432764277fd8857d485e6363da761351f05b3584fc27ebaf2|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/before-save|live|0|R30|2|6e919f2c006887dfa1c02bed9092e273a2fa50293b3c1f314a13cb7d82911ade|answers: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|next|1|R17|5-8|d3038f55a0f23658cc813c660e597297ba7a122a6e8c669078112ee909979413|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/world/shutdown/before-save|next|1|R28|9-21|70ffc78dbda9fb8fff6b61c29463eb505688d55ba66dcd3880fd5f4c8e734a10|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/before-save|next|1|R30|24-26|85658d9d1f96137013fa24d2b2a97bdd7641a5a5a68a1256c91614ee42ecf543|answer 1#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|next|2|R17|14-26,43|e212c7bf6f8f76a8c0d9499b37b4f9850509332dab820478fdac756cb03c6c5b|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
logout/world/shutdown/before-save|next|2|R28|27-39,45-54,57-65,68-73,76-82,85,88,90,92,94,96|30a3fc63ad093a8aa03cb89b1eecc4fd835dcf507951d50f16938b276e04d76a|runner after signal_jvm#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/before-save|next|2|R30|107-121|bea82c137e259c933da3c175d6ccfca026bf6ae34be1629040c1438530ef1e62|answer 1#1 > runner before start_helper#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|reboot|1|R30|28-30|f7a3647c4a4daf70737457ef84693d51e0cee1ce1c245ebcb208e4d66b1327eb|answer 1#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|reboot|2|R30|142-165|8351a28bac08685f1599eb80f9ad6de1d45cf75453e8e008284387fe33300754|answer 1#1 > fsync before temporary file#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|same|1|R17|5-26|73004647061e497dde57711946884f50cd8febbe2a6dfa8811a6376a15299bb9|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/before-save|same|1|R8|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/before-save|same|2|R17|13-82|780318155aa8bce5ef4bf12974b381a240ed71b4dfc1e1d2e409a0a780a37fb9|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/before-save|same|2|R8|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/before-save|stopping|1|R17|18-20|d898390014f65434396dc39e327c3f64b752c6354a419e17e6aed825cde9beee|answer 1#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|stopping|2|R17|57-62|1ff9315de6f7511230a8b30f2a8b358427b18a50baffbe8c018750d1aca1ed94|answer 1#1 > runner before start_helper#1: (('caller 1 (logout)', 'success without logout', 'accurate logout outcome'),)
logout/world/shutdown/before-save|unknown|1|R17|5-26|73004647061e497dde57711946884f50cd8febbe2a6dfa8811a6376a15299bb9|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/before-save|unknown|1|R8|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/before-save|unknown|2|R17|13-82|780318155aa8bce5ef4bf12974b381a240ed71b4dfc1e1d2e409a0a780a37fb9|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/before-save|unknown|2|R8|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/overrun|live|0|R29|1|9535a106737c5ac82f05462f8bf1fe2cee22f0295875002de4bdb1682f89e109|at rest: (('latch', 'unsaved', None),)
logout/world/shutdown/overrun|live|0|R30|2|16ff6d1c34956eb05367bc01f4bb0d874405b7549acd703f2bc4466393eddcc9|answers: (('caller 2 (shutdown)', 'lost the completed save', 'saved before close'),)
logout/world/shutdown/overrun|next|1|D4|7-15|a64e4224426ba5cc8a6a623fe3e90805bd512163dce4795da61c0d7dbb290175|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/overrun|next|1|R17|16-19|0d335650abfbb5f07c7cf23d5e9b111eeed1c60781b69047f5f4c44e81ba935e|rename after desktop.json#4: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|next|1|R29|20-36|bda21ee1e1fddc380aa174bd7278676a217f30b298157c3f132eb4717774e929|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|next|2|D4|25-36,40-59,63-76,80-93,97-110,114-117|461d56f28a91eafdfe30107e796a38cd1b3f4b650b3be47705240b26ebc728f0|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/overrun|next|2|R17|118-123,140-145,149,151|ddfbdae3bc9ebc98845477af79832382da5156315fcbfd515241d2360dc849d3|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|next|2|R28|37-39,60-62,77-79,94-96,111-113|e2876d21ce96180e88f5717320e4f1d26929e24208a2b5cb1389fa5794c7d8ae|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world/shutdown/overrun|next|2|R29|124-139,146-148,150,152-213|d707f6469cafaa5e26cef34aaf8430ba74b85f5185b3d511c0935a43d4c2ed2e|rename after desktop.json#4 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|reboot|1|R29|16-36|3da12f6518a1289cd13f785b43062bd2733d73b95ad6e32cda40099a2e46ee50|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|reboot|2|R29|99-163|fd736a8f350add48821ee60c5e25647d41ceb757bf36b97b59b882a627aff33f|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
logout/world/shutdown/overrun|same|1|R17|15-36|75f6f4453c5f78f37acde3330f93490c399e8c765313291f7562026e0674b65b|rename after desktop-stopping.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/overrun|same|1|R8|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/overrun|same|2|R17|82-167|35c5c5cab10e06617f3d3a464eec84c3b98d66a5b6f299378cdaa32012522f66|rename after desktop-stopping.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/overrun|same|2|R3|36-38,59-61,75-77|88ebcc03d08cebd84c91785936e44377debf1dfea0b89c36ca3cf418c356104a|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
logout/world/shutdown/overrun|same|2|R8|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world/shutdown/overrun|stopping|1|R17|1-8,10-30|fef959063ed6a2094e52e03e26bd8be4c0c5a542ab0ff794d9507c94e8e8ffa2|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world/shutdown/overrun|stopping|2|R17|1-58,73-144|e7e2d95c8fb731f8c283605dc07c333aa0792f8cc30feae08a80e6442d8e5918|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world/shutdown/overrun|unknown|1|R17|15-36|75f6f4453c5f78f37acde3330f93490c399e8c765313291f7562026e0674b65b|rename after desktop-stopping.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/overrun|unknown|1|R8|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world/shutdown/overrun|unknown|2|R17|82-167|35c5c5cab10e06617f3d3a464eec84c3b98d66a5b6f299378cdaa32012522f66|rename after desktop-stopping.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world/shutdown/overrun|unknown|2|R3|36-38,59-61,75-77|88ebcc03d08cebd84c91785936e44377debf1dfea0b89c36ca3cf418c356104a|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
logout/world/shutdown/overrun|unknown|2|R8|3-4|5cca292bb6215312dc66e117b20569c8afcfb841479a64dcb889f505ae64c37c|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world|named|1|D1|1|6a2d512aa804cea377f2657c4a03ac723ba463cd27f62c867a5df70b5a28ec36|runner after request_windows#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|next|1|D4|7-13|94a7ddefc30b5340114cdc703ac950af0fd5ba9897031ac1e82c4d4e404ead84|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world|next|2|D4|25-32,43-48,52-61,65-73,77-84,86,90-94|2c3e6ab8000c0d177befe476ea60b6fb05bbd2eb1fb6bdd786824897b0d4efe7|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
logout/world|next|2|R28|33-40,49-51,62-64,74-76,85,87-89,95,98,101,104,106,108,110,112|93fe938b6fd58e0440bc041a48a1894059e6eb9312d229ce2d9b1204f13fc6e8|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
logout/world|same|1|D1|9-24|2e6f5779194ae838b838cb02b9b236c8acb8ff155bfb973cf07a6c8e976d30d7|Java exit#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|same|1|R8|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world|same|2|D1|47-111|fe26e698b406a0430082cac2e0b831c64f487e02d065acfd2a1e76a2d8e94fc3|Java exit#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|same|2|R3|32-39|b8416125e4ec5324613eb95fc64d7c2571129d59077974cee3564c65bee014fb|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
logout/world|same|2|R8|3-4,40-41|5b7250f340a3dcc6c7a0e07d69ffcb31185fa9a7b3fc0233205eb725ffff7d54|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
logout/world|stopping|1|R17|1-2|8bcd7e2fac8abde6ff25de9afca017e1ff03fd0509b51f2627b9760f755496d2|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world|stopping|2|R17|1-23|471379283b3b7708145abe6b5d02df3b2334d6ebcd593b07d30b40612344ec94|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
logout/world|unknown|1|D1|9-24|2e6f5779194ae838b838cb02b9b236c8acb8ff155bfb973cf07a6c8e976d30d7|Java exit#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|unknown|1|R8|2|e8bc3747c03c29ecea3afb64b22d6e8d81ea904ead93e86b4480de6c186e84ef|rename after desktop-stopping.json#1: (('blocked', True, False),)
logout/world|unknown|2|D1|47-111|fe26e698b406a0430082cac2e0b831c64f487e02d065acfd2a1e76a2d8e94fc3|Java exit#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
logout/world|unknown|2|R3|32-39|b8416125e4ec5324613eb95fc64d7c2571129d59077974cee3564c65bee014fb|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
logout/world|unknown|2|R8|3-4,40-41|5b7250f340a3dcc6c7a0e07d69ffcb31185fa9a7b3fc0233205eb725ffff7d54|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
quit/due|next|1|D4|1-3,9-19|8655b3513671f376855fc4c1065c7e0120d9a30b200c26d2ce7d47dae17b4777|entry#1: (('deferred_start', True, False),)
quit/due|next|2|D4|1-3,8-9,11,27-34,44-107|943bff37d8b187a5607b0ed8f91970721e9ab5654876674e67c7a2096bbf1f6b|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
quit/handoff|next|1|D4|4-15|5b412ddef2317932b4bb2b1604f629c6f4b7887fb02a943843457b1de7d1e55b|Java exit pending#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/handoff|next|2|D4|4-11,20-83|bb4c524c8dbb5cbc96ce919ba0c35879e4ce856dcce7a0dbdcac4c3a2eae1f07|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
quit/loading|next|1|D4|5-16|80e932b13a82494ef3fc251ea04caf9b7670d67b431b578a78d8d94827077736|Java exit pending#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/loading|next|2|D4|9-16,25-88|c2017419e87d44a9bce8488ae0b615efd75bfbd7d61373e925b9ca262745c0e1|wrapper accepted#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
quit/world/after-stop|next|1|D4|2-18|d15bf2842913a042769d8484afe08580a74b953c0d47af590991f37d30f6c8d3|Java exit pending#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world/after-stop|next|2|D4|4-87|d6546383a87e4281dfbbf9fa2a086c9a5a5e1ea2f084db799106aff27dc0b58f|Java exit pending#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world/late-report|next|1|D4|2-14|67445b2ff280ce9942829486bd7dc68ea4b2ec5d58b07333b32c61716887f352|Java exit pending#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world/late-report|next|2|D4|4-68|fc3b7348419c6021be0aa1a5f8246c971421658265fc7415b64cde18bd1a2e30|Java exit pending#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world|next|1|D4|2-13|e06e13422f0801f5ec2d76bb57751e87c120db4d7305fe242dfa7914eae55859|Java exit pending#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
quit/world|next|2|D4|4-67|34eab1ef958ca116e8263ca18f8a7c2d33e09404408bb2c600c69db23921df90|Java exit pending#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/auth|next|1|D4|1|9460dcca7b34eef163570bdcdc317be9ac5ae201f7adbb24a65e34ea58ba7174|entry#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
restart/auth|next|2|D4|1-3|8dae98873c1a5a4fe249ed6a1f86c33f2d327e96ec3a932bdd7775ff18bc5371|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
restart/auth|same|1|R8|2-3|4e9d0daa828a3125e07c50ea589e983e4228d4f96c2d48f2baa8d9da6f58755c|rename after desktop.json#1: (('state', 'STARTING', 'AUTH_REQUIRED'), ('reason', None, 'auth'), ('window', False, True), ('starts', 1, 0))
restart/auth|same|2|R8|3-7|467f52b4650037b649cf10e5ec5d55eab851762b7505e069c6f43bea1ee24bd8|rename after desktop.json#1 > runner before start_helper#1: (('state', 'STARTING', 'AUTH_REQUIRED'), ('reason', None, 'auth'), ('window', False, True), ('starts', 1, 0))
restart/due|next|1|D4|1|7a8f43bc2576f07b4e58e7451643f118590b2e9958c8833770e4d37175f277b9|entry#1: (('deferred_start', True, False),)
restart/due|next|2|D4|1-3|6223d738e75bf6fc5d7ada8a6431a6980d390d6914d1eddf6167daaa4010b78c|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
restart/due|same|1|R8|2-3|7ae2642aed3240c4f778f3d657b6098e3df803f5c4cfaea89500210860d510ce|rename after desktop.json#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/due|same|2|R8|7-11|6c628c0eac312aace34ffe5d864ff3d71036b3aa6ed9f1ee1adfbdd9cbcaff89|rename after desktop.json#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/handoff|next|1|D4|2-3,9-16|d52aecc20f8d66e69c547ca94f8729bb52adb1f9ad0bc9906baeab5186d71567|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/handoff|next|1|R28|17-24|8f47b21da0c80d3d18e8149dffc898f9ddbfb851c17d9ed454173d68b1c52f92|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/handoff|next|2|D4|4-11,16-21,25-32,60-67,78-86,90-99,103-111,115-122,124,128-132|9dfc75b9e0baa15cdfc0157012ca5b0dfe4c2de38b4dc3a217aa1601072e7bfc|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
restart/handoff|next|2|R28|22-24,68-75,87-89,100-102,112-114,123,125-127,133,136,139,142,144,146,148,150|a4e9adee1eacd2b85257b3e5845ee29d463d6124bf6ca0d6a5879176074de826|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/handoff|same|1|D2|17-27|895697ac4f054d737a7ae11ab9834b6e2dbebb749c74836a8f3bd622385a3540|rename after desktop.json#4: (('reason', 'locked', 'quit'),)
restart/handoff|same|2|D2|20-22,59-68,75-77,86-88,96-98,105,110-129|5cf90d12e1ecdc2d029223e6868838307c0b446e56ef082e8399e323b8fbe0b4|rename after desktop.json#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/quit|next|1|D4|1|45bf3626bbb43305b4c12bfe5c1feb4ba3254c5ef610d1355e8f4b2dfbe1ed3d|entry#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/quit|next|2|D4|1-3|464278dfa988164e6408567ab6476ae19e7f4b2fd28cefa3b0b7f54402265643|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/quit|same|1|R8|2-3|7ae2642aed3240c4f778f3d657b6098e3df803f5c4cfaea89500210860d510ce|rename after desktop.json#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/quit|same|2|R8|3-7|6662bd92997179e9df89fddb3988aede620b1a2a997e64705670f2e562393b97|rename after desktop.json#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/setup|next|1|D4|1|202a174a162e5bf8cbfc589312fe2555e240acecd62386c39fcf63b1789cb99f|entry#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
restart/setup|next|2|D4|1-3|3e19d03ecdaacc73912669d160098ac1792900ddc768bced4c6f0188a318a7a2|entry#1 > runner before start_helper#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
restart/setup|same|1|R8|2-3|23f35d5078dd1c45170243e609c51d0ae4189c23be4c3bf1c3fc4a078ff6e6b1|rename after desktop.json#1: (('reason', 'setup', 'setup_closed'), ('starts', 1, 0))
restart/setup|same|2|R8|3-7|3563e47d0ef0c7722c81a20b261fa685fff4a2bae0dd2a5f81802bfbc898e620|rename after desktop.json#1 > runner before start_helper#1: (('reason', 'setup', 'setup_closed'), ('starts', 1, 0))
restart/world/logout/after-signal|live|0|R30|1-2|85822a07b935f8f22513e2ad7a591a7c37cff480645d9706e3b8a8ac048c4bb0|at rest: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/after-signal|next|1|D4|6-13|98782c4570c71324f0fdaac95193e336d936cad657a3d9c6fbf74248b71364e1|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/after-signal|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/after-signal|next|1|R30|26-32|602471b719fea04365842d442c4e31307de4156f3ee842e98e701cc7ef08bb02|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|next|2|D4|22-29,40-50,61-66,70-79,83-91,95-102,104,108-112|4e76c05408e57cbade14e3547c7e326b04d80a55bf752ae4664bf66acc17ba7d|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/after-signal|next|2|R28|30-37,51-58,67-69,80-82,92-94,103,105-107,113,116,119,122,124,126,128,130|643c782aab4f636d52c466dc0a26dd73511cae5fac013e31a0b6730ea95d15f7|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/after-signal|next|2|R30|147-181|09576594edbfd1b3ea1504b28ccc844861472c770dbf33533bee695057c24976|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|reboot|1|R30|26-32|602471b719fea04365842d442c4e31307de4156f3ee842e98e701cc7ef08bb02|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|reboot|2|R30|140-190|1a75c902bdd3a87332d922c6acc11877daafc494b7eca85a497265bbb0487dae|answer 1#1 > fsync before temporary file#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|same|1|R30|26-32|b24e85790726121637bb8b503114b4996a9e2d3fa6bce07c0cf8f455496a1626|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/logout/after-signal|same|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/after-signal|same|2|R30|117-144|7538bed028213676fc55ab086fd4cd6111e662a1302e1192e9deb6d94fb7e63f|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/logout/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-116|0a7824b896f6318bf6bbf7b6ea2995470ffcf03616a4274e69218a5a3aab0d39|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/after-signal|stopping|1|R17|1-27|3e4e4a66d4c5f224b9b119b814450cdde1478417e612b2908d525288faf54b2c|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/after-signal|stopping|2|R17|1-128|490d36485678d7234537423f0b9e13cf20dd30ec09d6b3a53c32886a23f06705|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/after-signal|unknown|1|R30|26-32|b24e85790726121637bb8b503114b4996a9e2d3fa6bce07c0cf8f455496a1626|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/logout/after-signal|unknown|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/after-signal|unknown|2|R30|118-145|cc6aa144affb5eee063067fda2453c488c1220c8a6213764b6e944cad9958882|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/after-signal|unknown|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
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
restart/world/logout/before-save|same|1|R30|26-32|b24e85790726121637bb8b503114b4996a9e2d3fa6bce07c0cf8f455496a1626|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/logout/before-save|same|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/before-save|same|2|R30|101-128|e183306f6aa4cbc154703bdbaa85a599b9e39fa6477c6ca8cb77bead66570359|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/logout/before-save|same|2|R8|37-38,79-80,82-83,85-100|4b080a517549316a9d79d0661793cd6962c3d50bf4de22a4bbeea1952afc0d85|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/before-save|stopping|1|R17|1-26|129e72768f48f47ceb63a8a7f8ac6501fd22b1945ec264a96ba6ef3fbc62c390|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/before-save|stopping|2|R17|1-108|05b198ac151c1bd0687f141b3b68739b4a7ac35df1b343103ec3ec0b3f13d246|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/before-save|unknown|1|R30|26-32|b24e85790726121637bb8b503114b4996a9e2d3fa6bce07c0cf8f455496a1626|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/logout/before-save|unknown|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/before-save|unknown|2|R30|102-129|a60ef7185739748b6fb4d6220e1fe2476bbcc2f32b2327abd27379a2a984788b|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/logout/before-save|unknown|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/logout/before-save|unknown|2|R8|37-38,79-80,82-83,85-101|5924f3ae442ae80aa170bdbbfb6db319da5cc11501c657e92e318159164dfd69|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/logout/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/logout/overrun|live|0|R30|2|613ade9568f197ecad31c42f5d8fa78c0a70d0d0289f40aabbb86203988ef434|answers: (('caller 2 (logout)', 'restart drop absent', 'restart explicitly dropped'), ('caller 2 (logout)', 'lost the completed save', 'saved before close'))
restart/world/logout/overrun|next|1|D4|6-13|71853dca57c9d485397c87e0e356ce21cdd6e2d9a2c271a3981b59025b9dc2de|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/overrun|next|1|R28|14-17|706f4b9f5fa361bd5504f8429101c81453041c1d122100dd601a63207ffae2e6|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|next|1|R29|18-36|d3beeb9cd3a5ce2a5f457f81c12722e457dc188241750a474bd5fff2d956d28b|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/logout/overrun|next|2|D4|22-33,37-57,61-74,78-91,95-98,106-113,127-134,145-152|7dfdd206b741bb8c7d60c624e3fa3b68e80b4692903e1593c9355f68ab16e78b|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/overrun|next|2|R28|34-36,58-60,75-77,92-94,99-105,114-126,135-144,153-156|4c2d158d051c3bb3244a953c2ae18448372d372a13b7a862a8a120a09eaa5de9|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/logout/overrun|next|2|R29|157-233|3306de04ef0406ba8c1f58c7856cb2fe51e7bd5fa77d221c8bd4c0d0a63fbcfb|Java exit#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/logout/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/logout/overrun|reboot|1|R29|14-36|bac7089a3a68d9cdcfbb34108c536c65426233607d84353816f047a31ef00278|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/logout/overrun|reboot|2|R29|91-159|3cb917ed82e57737b26b03cfd14e4634d144973e092543698fba384276f9167b|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/logout/overrun|same|1|R17|13,18-32|4afe653b6220486bb4af10d7f25b0fe5e9f404d0edb0a3d7ed20d95e68c0a162|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/logout/overrun|same|1|R29|33-36|5e9b64ee417ab84c37efd7a551094c7baa7e20d89b20da410d0f4aedc915b03a|unlink after desktop-stopping.json#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/logout/overrun|same|1|R8|14-17|f93e1c4980908bc91de84f2a36d26107ac73228a3d18be79b9535ae4ba342489|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|same|2|R17|71-84,144-195|b67dacc5674a44ebbd6b83cf8a1a3db71bde96b1461c466bb9c6c02c8650b42d|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/logout/overrun|same|2|R29|196-203|1a1ceec79b4e96e54ed7ddb1005592782d528b6d3e7aa2da2ac4a18f77d218df|unlink after desktop-stopping.json#1 > runner before start_helper#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/logout/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
restart/world/logout/overrun|same|2|R8|85-143|0350b0bd1ba66991ac6763b118136452ed30538ced358e0fc1678a6260f5812a|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|stopping|1|R17|1-7,9-31|2ffed4d420ecafdaeb3e2c423fdef02d7b6e27445145b30b7d131881dbd13c02|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/overrun|stopping|2|R17|1-53,68-186|06827436e254689839980f99f7f39f6b288898390ef12721c7bbf8d71f73f97b|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/logout/overrun|unknown|1|R17|13,18-32|4afe653b6220486bb4af10d7f25b0fe5e9f404d0edb0a3d7ed20d95e68c0a162|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/logout/overrun|unknown|1|R29|33-36|5e9b64ee417ab84c37efd7a551094c7baa7e20d89b20da410d0f4aedc915b03a|unlink after desktop-stopping.json#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/logout/overrun|unknown|1|R8|14-17|f93e1c4980908bc91de84f2a36d26107ac73228a3d18be79b9535ae4ba342489|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/logout/overrun|unknown|2|R17|71-84,144-195|b67dacc5674a44ebbd6b83cf8a1a3db71bde96b1461c466bb9c6c02c8650b42d|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/logout/overrun|unknown|2|R29|196-203|1a1ceec79b4e96e54ed7ddb1005592782d528b6d3e7aa2da2ac4a18f77d218df|unlink after desktop-stopping.json#1 > runner before start_helper#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/logout/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
restart/world/logout/overrun|unknown|2|R8|85-143|0350b0bd1ba66991ac6763b118136452ed30538ced358e0fc1678a6260f5812a|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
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
restart/world/shutdown/after-signal|stopping|1|R17|1-2,22-24|62deedb9ddf1eaae80797dd8bc936d9d47334f7bfea5ac821392d8ce6bfb254e|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/shutdown/after-signal|stopping|2|R17|1-40,120-125|4989c37d6a41483305c6d98896518a30eccba1748f5fd4ceea999b54d658523f|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/shutdown/after-signal|unknown|1|R17|8-29|57517c464e1a3d569ec093a103e01a0d74af4ef95f8f45cbc1d38ed3dc0d6869|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/after-signal|unknown|2|R17|58-142|77bc9cd0cef392d0201cdc0c6b6eb046e65390326a59162355d7b37ca6fd1276|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/after-signal|unknown|2|R3|25-32,45-52|bb2549fbb24b15ff3565056aed3d39cb972a0cf944a9016afd12927537af766e|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/shutdown/after-signal|unknown|2|R8|33-34,53-54|1e142394d6555203a3040b1a21415faff7812bbe98e719ac5708f206fdbe8a52|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/shutdown/before-save|live|0|R30|2|6bf90195bf79d7cb9b6188865d5a1a97aebd356211c97a1e3b564b8e3809650d|answers: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 2 (shutdown)', 'restart drop absent', 'restart explicitly dropped'))
restart/world/shutdown/before-save|next|1|R17|4-7|31e190ab72fec5aa9ec322443245727c6c25a686fb0f8f535018ece4c0acdea8|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
restart/world/shutdown/before-save|next|1|R28|8-20|b8cf318a07d0f5155063399f49d59324530064d0c9459744bbffe66f75471a20|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/before-save|next|1|R30|23-25|6155cb25072a63002fa46e63b79a30bad460a3ec1da2150e46076465590ae505|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|next|2|R17|11-23,40|c027943bb451f4fb67017f5eeaf4a530b64999f5e214a0ce043bcfd3e5d88eaf|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
restart/world/shutdown/before-save|next|2|R28|24-36,42-51,54-62,65-70,73-79,82,85,87,89,91,93|9c16cae288c2c07263a38389c3c9574f178326f1f158f1c2bf9065ddd43150a0|runner after signal_jvm#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/before-save|next|2|R30|104-118|82d2c78395a6316547021bd89d60705fc9b312be6f7faf8ad5c8d6e1714c8499|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|reboot|1|R30|27-29|dadbc42a04b9fe78be15fbba376193e032d9ec35c48d54f261818297c4bb4d71|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|reboot|2|R30|134-157|8ff4ee49ce5a02bdaa414763f3bfa8c0dfab8bc402de639d3847fd1464bec68b|answer 1#1 > fsync before temporary file#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|same|1|R17|4-25|009a46b08374f6dc45b961892ec8bbd64798895963d9ec4cbd16d17ff7256940|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/before-save|same|2|R17|9-78|9d3fbebbc616e8a5ea0baccf3be980b7a553f00a818f42e3d98b4ba2f6a423e3|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/before-save|stopping|1|R17|18-20|f2b9cd0cc4da164f2b4a57998a4b313c539daf1afda26ed85b6dcc4b83cd66f1|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|stopping|2|R17|57-62|f2748368a451eef21a08f9c3b9a532206d317c056055cf2afe95de4bafc41bb1|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'),)
restart/world/shutdown/before-save|unknown|1|R17|4-25|009a46b08374f6dc45b961892ec8bbd64798895963d9ec4cbd16d17ff7256940|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/before-save|unknown|2|R17|9-78|9d3fbebbc616e8a5ea0baccf3be980b7a553f00a818f42e3d98b4ba2f6a423e3|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/overrun|live|0|R29|1|9535a106737c5ac82f05462f8bf1fe2cee22f0295875002de4bdb1682f89e109|at rest: (('latch', 'unsaved', None),)
restart/world/shutdown/overrun|live|0|R30|2|8b1e93f139465a504b56823764e45b88941924e9f77c22bb229ab12451192aa8|answers: (('caller 2 (shutdown)', 'restart drop absent', 'restart explicitly dropped'), ('caller 2 (shutdown)', 'lost the completed save', 'saved before close'))
restart/world/shutdown/overrun|next|1|D4|6-13|71853dca57c9d485397c87e0e356ce21cdd6e2d9a2c271a3981b59025b9dc2de|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/overrun|next|1|R17|14-17|5056c8d73651e2088819300f6d976ba13191babfbe29870c143abaa27fff4dd2|rename after desktop.json#4: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|next|1|R29|18-34|6fc92b0c9fca046838c29a0c20a8a44d632daebc6f0412ed00daa49c53558f35|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|next|2|D4|22-33,37-57,61-74,78-91,95-98|26838dcd057cb7c665e68cdbbc6d75db2c43cb40a92d1834cff1470fd505895a|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/overrun|next|2|R17|99-104,121-126,130,132|f7156420c6262378ad977370930614fbee574e566b33c68af97d8f5d85051509|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|next|2|R28|34-36,58-60,75-77,92-94|3d70aab7426850345dcaf966affce8c2572008d1d6d2d86ad70a5439917d17f2|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/shutdown/overrun|next|2|R29|105-120,127-129,131,133-194|84c05e6eb93a7093967408fda1fce47a48f28123dd86e016c7ce868dcb3c8a31|rename after desktop.json#4 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|reboot|1|R29|14-34|83815d202e5ec46c05882df292596da4378f9b55af8f29f5c3f554e76d9eb87c|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|reboot|2|R29|91-155|216cbc05bb1ce744a39710aa29fd7aaa59570cacf8088856ad069984df65e5e1|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/shutdown/overrun|same|1|R17|13-34|2a0ba3b1576393aec0fbb88215b5c9d0f40db27215cb2a9a30cc42c6e9299a67|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/overrun|same|2|R17|71-156|8bba1145ea2dad48d8c15ca9e18654ac76fd633edc57d3abf36260708cb32c27|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
restart/world/shutdown/overrun|stopping|1|R17|1-7,9-29|aa9ea94eeb040c12b39ee10a5472a265d7bfde71c40a7c86085c71996a85fc8e|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/shutdown/overrun|stopping|2|R17|1-53,68-139|daa22c2bcb6685f86d7e67526e35403d0b266c5cecd61b506a23aa85e34ab54d|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
restart/world/shutdown/overrun|unknown|1|R17|13-34|2a0ba3b1576393aec0fbb88215b5c9d0f40db27215cb2a9a30cc42c6e9299a67|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
restart/world/shutdown/overrun|unknown|2|R17|71-156|8bba1145ea2dad48d8c15ca9e18654ac76fd633edc57d3abf36260708cb32c27|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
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
restart/world/stop/after-signal|same|1|R30|26-32|b0538a866f0bbdb00103d4edfa6b56465d1c83024a6a66b540e44849735ceb91|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/stop/after-signal|same|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/after-signal|same|2|R30|117-144|be6b2e6c4deabea5737b9a20e040e8b3ce3dcb80bb9b796693d1165a746625f8|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/stop/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-116|0a7824b896f6318bf6bbf7b6ea2995470ffcf03616a4274e69218a5a3aab0d39|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/before-save|live|0|R30|1-2|1c676a787ad728ce4dbf7951787f30b9e8bb9cb851606594c30b7dd8d1bd5ab1|at rest: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/before-save|next|1|D4|7-13|cf27c718ed2ca8c4b19bfbcf815e0ea1118022238414e74ab21ff3d8fa8b9eb9|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/before-save|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/before-save|next|1|R30|26-32|439bbde0aa627e7f0dcf21513b4a32ca57bbb201566b3bff0b93c7a217847a85|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|next|2|D4|27-34,45-50,54-63,67-75,79-86,88,92-96|de3b93271ac207728a7d2afac75019ee3ec41b15383a655d287155a430178640|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/before-save|next|2|R28|35-42,51-53,64-66,76-78,87,89-91,97,100,103,106,108,110,112,114|6543b3db0e18f12577a567de50ab76cc19098291b93cd30347cc09471f49392e|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/before-save|next|2|R30|131-165|031467269a1905996ff40e09d3159d46b48e15d23b28bce9ec127ef4e32fd6a8|answer 1#1 > runner before start_helper#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|reboot|1|R30|26-32|439bbde0aa627e7f0dcf21513b4a32ca57bbb201566b3bff0b93c7a217847a85|answer 1#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|reboot|2|R30|133-183|ed3ad2694f8dbec24f0a2d8a1d5d947fff6634e438dbd4af5870dccd7eb3d650|answer 1#1 > fsync before temporary file#1: (('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|same|1|R30|26-32|b0538a866f0bbdb00103d4edfa6b56465d1c83024a6a66b540e44849735ceb91|answer 1#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world/stop/before-save|same|1|R8|22-25|688de0b7d4ad5a35b1663f2a02b27350bf6b14eb0b94629062aa9a51761e18bd|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/before-save|same|2|R30|101-128|6a0d2d064c035e117ade7b1cb8559e5dd0fa2dbdd24e03f0e29e6953999acca7|answer 1#1 > runner before start_helper#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('caller 1 (restart)', 'restart drop absent', 'restart explicitly dropped'), ('caller 1 (restart)', 'restart promised', 'restart dropped'))
restart/world/stop/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
restart/world/stop/before-save|same|2|R8|37-38,79-80,82-83,85-100|4b080a517549316a9d79d0661793cd6962c3d50bf4de22a4bbeea1952afc0d85|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
restart/world/stop/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/stop/overrun|live|0|R30|2|df535d7d6aacc64bbb0e10e40f96bbdcba804cb36488f60ebb239ca29d327202|answers: (('caller 2 (stop)', 'restart drop absent', 'restart explicitly dropped'), ('caller 2 (stop)', 'lost the completed save', 'saved before close'))
restart/world/stop/overrun|next|1|D4|6-12|d299fe87dcfb0286071641c7386dc9df4c871c5519df1609f8342b4c62c1ce27|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/overrun|next|1|R28|13-16|55ed87d18deab2639109cfee7d470a5f051def21f98c2a1bd80a92d437c4ba58|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|next|1|R29|17-34|f62acc1f20e07007b3c09ef1b6a70c45e43e2fe88bbf402bd687b6a4bcb33d6c|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/stop/overrun|next|2|D4|22-33,37-57,61-74,78-81,89-96,110-117,128-135|6874fb37e82745695dfc42c278dd1054a2b4511a006d464d95082d4812e93606|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/overrun|next|2|R28|34-36,58-60,75-77,82-88,97-109,118-127,136-139|67f42f5ce02c5bec97640eaf12dd42cca8e6c90a1dd0025f0ce2520049d98f8b|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world/stop/overrun|next|2|R29|140-213|aa7946b915ffcc768c1be495ff0470b21011bae59a8aef5083386f6ed2dc4392|Java exit#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/stop/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/stop/overrun|reboot|1|R29|13-34|fbea2137f24da07f5d75ad2029fecf793cccaaa7db2bbf54f0cae7d6f09c29ce|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/stop/overrun|reboot|2|R29|91-159|620d3908a50df60239fc834fec051b9cb79363f52d325c69951874285a9f1b87|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
restart/world/stop/overrun|same|1|R29|17-34|8dc32ad9c89f541b2cbd173d1b2905da66b0b2c3d0d89a7fc27dac8b144caa28|Java exit#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/stop/overrun|same|1|R8|13-16|cf472966d198f8fdcb3c5b6e80300568daf1b9301fc8ed989aa06655a6f3866a|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world/stop/overrun|same|2|R29|126-183|4a88d0e02a3149652283b979db192af2564bbedd4a4b5ecbdf5bba7371931b82|Java exit#1 > runner before alive#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
restart/world/stop/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
restart/world/stop/overrun|same|2|R8|71-125|2c7892c9c78301f72efee5f60a0d42b1a811a81a0c0d386018250af7b5397f93|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
restart/world|next|1|D4|6-12|4a937e8c81c7cd2ee5bbda16652350185a00bb15397521e5744500d0f6a54f5c|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world|next|1|R28|13-20|3fd55cafedcc160d9ece4aad7667c14897724c18071e6c49643c942e191186d5|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world|next|2|D4|22-29,40-45,49-58,62-70,74-81,83,87-91|b2e995e7964124740cc5432102faa3e2d3414f35ca704c7bc2e84d1dfdb76384|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
restart/world|next|2|R28|30-37,46-48,59-61,71-73,82,84-86,92,95,98,101,103,105,107,109|90e0eae2131c5d34821a4614f5e8bc4c66a37879f99fbc467484d7832d7462b6|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
restart/world|same|1|D2|13-23|f7a07b9f26dd4c69b6de87302d238672a65facccc49af150c2d4a9c108a091f4|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
restart/world|same|2|D2|25-34,39-41,50-52,60-62,69,74-93|079314c67672fb8924ccd8f42d339dc47ad09fbbb4f5b433b9cbcc5deea5902a|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
shutdown/auth|next|1|D4|1-6|e0df00085e20278924f1a6b9d2e45b733b412f38ce336d192e980102a8c9f6d9|entry#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
shutdown/auth|next|2|D4|1-17|fc86b12593dcc97ef56a773025422c3b3816936642728b0b9263c376ab294351|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
shutdown/auth|same|1|R17|3-6|012dbffe28ca26db264f1a388976f8a570bb9a4991f0bb69dc182873e4a50ae7|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/auth|same|2|R17|5-11|b07d7b72abc0961b79b31d5b133c361416e1c8acacd85bd697be39d1da3393b5|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/auth|stopping|1|R17|1-2|a6974812c42522655eb57610dcdbe440975bb4269e214961c8c62dedc3e6b79b|entry#1: (('state', 'AUTH_REQUIRED', 'STOPPING'), ('reason', 'auth', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/auth|stopping|2|R17|1-4|ba9e1792b87c17e9e44029323d5c328ec910040b4c76bfed20862a3714f14449|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STOPPING'), ('reason', 'auth', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/auth|unknown|1|R17|3-6|012dbffe28ca26db264f1a388976f8a570bb9a4991f0bb69dc182873e4a50ae7|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/auth|unknown|2|R17|5-11|b07d7b72abc0961b79b31d5b133c361416e1c8acacd85bd697be39d1da3393b5|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'AUTH_REQUIRED'), ('reason', 'session', 'auth'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/due|next|1|D4|1-6|7e4e862efa8291219688c72f89dbee2b9f32414f45ef8d3e11955f8f3e2ad3f9|entry#1: (('deferred_start', True, False),)
shutdown/due|next|2|D4|1-3,8-10,15-17,22-24,29-30,32-33|5a1b78aa692fcee8eeb71252abd2e7ec9e6915781964d949bed8d1c1b9d46491|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
shutdown/due|same|1|R17|3-6|a41877bb1fd9bdc0277cc3a399eaf93a05258315c5e72871d2a5d4041329a611|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/due|same|2|R17|13-19|2d94d488cc61cfe8b9b541e6f57ab952fcb8c2edb54f26802a4b0ef8c0352e9b|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/due|stopping|1|R17|1-2|2488a7ee4a684f351daf1cdb0b27efefb65f3efbae911e58e4e3aaeb73fa0b2b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/due|stopping|2|R17|1-12|36d7a1133e1e22594bc358cd3aa92f97e15a3b40ad3b438c8ac62fcdfb8cd071|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/due|unknown|1|R17|3-6|a41877bb1fd9bdc0277cc3a399eaf93a05258315c5e72871d2a5d4041329a611|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/due|unknown|2|R17|13-19|2d94d488cc61cfe8b9b541e6f57ab952fcb8c2edb54f26802a4b0ef8c0352e9b|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|next|1|R17|6-10|ee126da9cd0c81c1c3579ad453d9613ef2888eae7a41e5a3c54737f76a0f05cc|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/handoff|next|1|R28|4-5,11-23|1c1e63573470fdb002ba7283e17d8479888179d22ecaf6ddb8f2302ba25099e6|rename after desktop.json#1: (('starts', 0, 1),)
shutdown/handoff|next|2|D4|4-11,19-26,34-41|a2b9d094708f31aabbd800f3850cdf97da5dda5684d29df90fa922524c8e181f|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
shutdown/handoff|next|2|R17|62-74,91-92,94|1fdcc8697294f0931e61cea7c9038d90b7e7def43e70c6fe89ad4e6146dede70|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/handoff|next|2|R28|46-55,58-61,75-87,96-105,108-116,119-124,127-133,136,139,141,143,145,147|8a1172776392c7e7aadafc098a0203580b0133c1c7b8684e4d097627e5d160d6|rename after desktop.json#1 > runner before start_helper#1: (('starts', 0, 1),)
shutdown/handoff|same|1|R17|3-27|87f0fd535ab1276a3416e892585e99161b81e7781d5c775b99091bb12c3326b4|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|same|2|R17|29-123|04ec9517f2f4e77b53d6e9c00a12dde5baf7ff55999123df2f1cf098363a23d6|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|stopping|1|R17|1-2|2488a7ee4a684f351daf1cdb0b27efefb65f3efbae911e58e4e3aaeb73fa0b2b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/handoff|stopping|2|R17|1-28|fff3f1381344ae6758a592670907056e4be23e88c054e6e649325467d87496e8|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/handoff|unknown|1|R17|3-27|87f0fd535ab1276a3416e892585e99161b81e7781d5c775b99091bb12c3326b4|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/handoff|unknown|2|R17|29-123|04ec9517f2f4e77b53d6e9c00a12dde5baf7ff55999123df2f1cf098363a23d6|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/internet|same|1|R17|3-7|8414cef17991d628de296d53403f0f94fac874555b2b84f9f4acfa47462ce959|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/internet|same|2|R17|9-17|fa826a234644a0b294a32994f3043e97cdbefabd86d8c9140d4b2f55de4618b8|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/internet|stopping|1|R17|1-2|2488a7ee4a684f351daf1cdb0b27efefb65f3efbae911e58e4e3aaeb73fa0b2b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/internet|stopping|2|R17|1-8|573cb78e0dc0c166450ac86e6f3b51f569bcfc0c3a801c56b114acabcecb6c35|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/internet|unknown|1|R17|3-7|8414cef17991d628de296d53403f0f94fac874555b2b84f9f4acfa47462ce959|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/internet|unknown|2|R17|9-17|fa826a234644a0b294a32994f3043e97cdbefabd86d8c9140d4b2f55de4618b8|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/latch|same|1|R17|3-7|ad6c529f1d46d55984d61c05ea3339ba755cfb188bb42282eb364d10361e43a1|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/latch|same|2|R17|5-13|4d46c9fd5fc6dea671baa05af00a7d1f2d8dcef48bd221424568cf2012d77c0c|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/latch|stopping|1|R17|1-2|717c90633ee4e61397f4cc9fc938b0a1be656a6676a2665825f433045b52be01|entry#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'crashes', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/latch|stopping|2|R17|1-4|941ec9aafb1c34e25bc84c0a3cd239a83e946e39e549842bf9b8cf12b36dfa91|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'crashes', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/latch|unknown|1|R17|3-7|ad6c529f1d46d55984d61c05ea3339ba755cfb188bb42282eb364d10361e43a1|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/latch|unknown|2|R17|5-13|4d46c9fd5fc6dea671baa05af00a7d1f2d8dcef48bd221424568cf2012d77c0c|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'crashes'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/loading|same|1|R17|3-6|a41877bb1fd9bdc0277cc3a399eaf93a05258315c5e72871d2a5d4041329a611|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/loading|same|2|R17|9-15|4181edddb55eff8f2f21f3ab0b0cceeca924ac0a0cb876e48f27dc380afbea43|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/loading|stopping|1|R17|1-2|2488a7ee4a684f351daf1cdb0b27efefb65f3efbae911e58e4e3aaeb73fa0b2b|entry#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/loading|stopping|2|R17|1-8|573cb78e0dc0c166450ac86e6f3b51f569bcfc0c3a801c56b114acabcecb6c35|entry#1 > runner before start_helper#1: (('state', 'STARTING', 'STOPPING'), ('reason', None, 'session'), ('search', 'view', 'none'), ('home', True, False), ('starts', 1, 0))
shutdown/loading|unknown|1|R17|3-6|a41877bb1fd9bdc0277cc3a399eaf93a05258315c5e72871d2a5d4041329a611|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/loading|unknown|2|R17|9-15|4181edddb55eff8f2f21f3ab0b0cceeca924ac0a0cb876e48f27dc380afbea43|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit|next|1|D4|1-6|1f30aa8931455b4b9dc2d1f41d0001a26b21409d78271c56ca9eda247d778cdf|entry#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
shutdown/quit|next|2|D4|1-17|fa9a28afb654655204e798cdb292011e793811283f90f3a7dc670943a8cc7db9|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
shutdown/quit|same|1|R17|3-6|a41877bb1fd9bdc0277cc3a399eaf93a05258315c5e72871d2a5d4041329a611|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit|same|2|R17|5-11|283092d64e8f7693526835f2f3ac5cad04a31dcbdaa4fc1d7d9ac310ac067998|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit|stopping|1|R17|1-2|0e884d2fef5b627cea01bb1809fbe1a583f6ddf326c3bc01fb7ece7a3ee4bdd9|entry#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/quit|stopping|2|R17|1-4|c19271c08bf764499960c4d0f9c38f38b4a4547d157d9f52b2096ebb37a995ba|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/quit|unknown|1|R17|3-6|a41877bb1fd9bdc0277cc3a399eaf93a05258315c5e72871d2a5d4041329a611|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/quit|unknown|2|R17|5-11|283092d64e8f7693526835f2f3ac5cad04a31dcbdaa4fc1d7d9ac310ac067998|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/setup|next|1|D4|1-5|7e808d3942e84f6eba0a6ce7d42bca84516b3f2fdbd5ef5903f0fb19d34a9b9e|entry#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
shutdown/setup|next|2|D4|1-14|1f719460626f7a6bc712e51fb72796a1e7c73b486a01e5c9b1b6b1b22caa2dd0|entry#1 > runner before start_helper#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
shutdown/setup|same|1|R17|3-5|fe8b58f5ab7da1b000a69f7894ad2917a661b243990061c9d29ab6207c7caf04|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/setup|same|2|R17|5-9|0da13ebf9a8d90a9a6e7e7fa247ad8909613e549c8d7c2281a15685d77bb5ccb|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/setup|stopping|1|R17|1-2|da6b5bd595df728509258e08511b692788c76ad56a7a17ec6bf39f44fee324e5|entry#1: (('state', 'SETUP', 'STOPPING'), ('reason', 'setup_closed', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/setup|stopping|2|R17|1-4|7001609e0754d2da998f2ada358312db12fae4fecc56d1cb985b2f9dd5719d15|entry#1 > runner before start_helper#1: (('state', 'SETUP', 'STOPPING'), ('reason', 'setup_closed', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
shutdown/setup|unknown|1|R17|3-5|fe8b58f5ab7da1b000a69f7894ad2917a661b243990061c9d29ab6207c7caf04|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/setup|unknown|2|R17|5-9|0da13ebf9a8d90a9a6e7e7fa247ad8909613e549c8d7c2281a15685d77bb5ccb|rename after desktop-stopping.json#1 > runner before start_helper#1: (('state', 'STOPPING', 'SETUP'), ('reason', 'session', 'setup_closed'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/after-signal|next|1|R17|4-8|39e4a1a64c9e33a2258561eb3533b71f0f4e24fb442e5e5f6d8a0f37e30aaa5b|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/after-signal|next|1|R28|9-21|f55f8201d4b85b2469e7cc8b9d31b0e7aaae67fd1a51314043dad532a8cb5454|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/after-signal|next|2|R17|10-22,39-41,58|b456b9e4e2b89332c1927010116c0c34d7e46bbd29320de3a5c8b7be346c99cd|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/after-signal|next|2|R28|23-35,42-54,60-69,72-80,83-88,91-97,100,103,105,107,109,111|4e4f1aa5674c5e36a2b1152dca0870dc2e7b445260838a0f7bb51b9834bed480|runner after signal_jvm#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/after-signal|same|1|R17|4-26|4576bb0a61498ed77768e30d641c0599f87feefbe3b9ed01882b60c83d9394ef|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/after-signal|same|1|R8|3|44e270fbded07f659f7af2846732ceb923fb91342279abbd959eeef531b6f174|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/after-signal|same|2|R17|7-94|28c7b0d661ea80bc8dde3cbc0f480fc105c425502e50ed30f4fea96e6ce75279|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/after-signal|same|2|R8|5-6|70a3291aebfa999650e9b85c555fe265adcb6d799d18ccfe6e8890d366f59234|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/after-signal|unknown|1|R17|4-26|4576bb0a61498ed77768e30d641c0599f87feefbe3b9ed01882b60c83d9394ef|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/after-signal|unknown|1|R8|3|44e270fbded07f659f7af2846732ceb923fb91342279abbd959eeef531b6f174|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/after-signal|unknown|2|R17|7-94|28c7b0d661ea80bc8dde3cbc0f480fc105c425502e50ed30f4fea96e6ce75279|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/after-signal|unknown|2|R8|5-6|70a3291aebfa999650e9b85c555fe265adcb6d799d18ccfe6e8890d366f59234|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/before-save|next|1|R17|4-7|0276894236755124df3f2d3884c374cebfa1b5b81822a80f6a0715f8e152c412|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/before-save|next|1|R28|8-20|3987c5894bf19d88b715ab13f2916a92b342588b9956b99529c0944d438737f4|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/before-save|next|2|R17|10-22,39|02596a0bb8dd1655eaf6e3067372e92d0b2c98e6b8d8b370f978885bf2180165|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/before-save|next|2|R28|23-35,41-50,53-61,64-69,72-78,81,84,86,88,90,92|fc4c8aea9983c76fa3f165e6374d88efdcab6b99f87309bdae96a9264aa2e6e9|runner after signal_jvm#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/before-save|same|1|R17|4-25|e980b32f600249bd970c7970e05ea674e8978c2ab1131ff9bab42747818b10a4|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/before-save|same|1|R8|3|44e270fbded07f659f7af2846732ceb923fb91342279abbd959eeef531b6f174|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/before-save|same|2|R17|7-76|59e06af4e19f0b6b20d878ed511854e5400c43494d63b26bc90d0c836f3a0e63|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/before-save|same|2|R8|5-6|70a3291aebfa999650e9b85c555fe265adcb6d799d18ccfe6e8890d366f59234|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/before-save|unknown|1|R17|4-25|e980b32f600249bd970c7970e05ea674e8978c2ab1131ff9bab42747818b10a4|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/before-save|unknown|1|R8|3|44e270fbded07f659f7af2846732ceb923fb91342279abbd959eeef531b6f174|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/before-save|unknown|2|R17|7-76|59e06af4e19f0b6b20d878ed511854e5400c43494d63b26bc90d0c836f3a0e63|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/before-save|unknown|2|R8|5-6|70a3291aebfa999650e9b85c555fe265adcb6d799d18ccfe6e8890d366f59234|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/overrun|live|0|R29|1|9535a106737c5ac82f05462f8bf1fe2cee22f0295875002de4bdb1682f89e109|at rest: (('latch', 'unsaved', None),)
shutdown/world/shutdown/overrun|live|0|R30|2|16ff6d1c34956eb05367bc01f4bb0d874405b7549acd703f2bc4466393eddcc9|answers: (('caller 2 (shutdown)', 'lost the completed save', 'saved before close'),)
shutdown/world/shutdown/overrun|next|1|R17|4-16|31d07ee02d14289760237273367bc09c9058b46560201148f5548e3d48e9516d|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/overrun|next|1|R29|17-33|49c8a8a1fcfabb21ac8690979bac057bd5c7cdad5fae511dfd1f0f040d8928eb|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|next|2|R17|10-25,37-38,40,42-47,59-62,74-79,96-101,105,107|6a1e1172d3e8cdab33197b396bc02ee3ae974e9713d808225cba9e9ede69070c|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world/shutdown/overrun|next|2|R28|26-34,48-56,63-71|9ce1df805a0d6f3bb5db745f599eaad698b3b4eacbe3623eb9891e96e6b54884|runner after signal_jvm#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world/shutdown/overrun|next|2|R29|80-95,102-104,106,108-169|da394b5044ca2942ba93f836b07be4e672ae7eb9ad7ec71fcaae9a053891c1fb|rename after desktop.json#4 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|reboot|1|R29|15-35|d1dfa2f604ebe017784d6e87f6c072af0a185963b949769e188dd97b878c4b58|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|reboot|2|R29|107-171|2cf59b2751ecf8aff0b0cce49ad1a4633407e915fc871936850cf3c376276525|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
shutdown/world/shutdown/overrun|same|1|R17|4-33|aa888112d7b359cd0d1cb58e280e59fd7f997137620c8e0f6d082eb4cddae7a0|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/overrun|same|1|R8|3|44e270fbded07f659f7af2846732ceb923fb91342279abbd959eeef531b6f174|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/overrun|same|2|R17|7-133|3ff914a87cb4a1c40acab911a6ce778f48a2018b6aaf7d4af57228f169f34026|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/overrun|same|2|R8|5-6|70a3291aebfa999650e9b85c555fe265adcb6d799d18ccfe6e8890d366f59234|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world/shutdown/overrun|stopping|1|R17|8-28|9c2095c24e8efe5850abb6d28744c6200d4ea3c4f4379c24f3306a90d14fe4d7|rename after desktop.json#4: (('latch', 'unsaved', None),)
shutdown/world/shutdown/overrun|stopping|2|R17|48-119|c426c1122e8cd3048ad76d78e3a6272d6a3063e899d504a5db75c96278eb0a77|rename after desktop.json#4 > runner before alive#1: (('latch', 'unsaved', None),)
shutdown/world/shutdown/overrun|unknown|1|R17|4-33|aa888112d7b359cd0d1cb58e280e59fd7f997137620c8e0f6d082eb4cddae7a0|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/overrun|unknown|1|R8|3|44e270fbded07f659f7af2846732ceb923fb91342279abbd959eeef531b6f174|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world/shutdown/overrun|unknown|2|R17|7-133|3ff914a87cb4a1c40acab911a6ce778f48a2018b6aaf7d4af57228f169f34026|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world/shutdown/overrun|unknown|2|R8|5-6|70a3291aebfa999650e9b85c555fe265adcb6d799d18ccfe6e8890d366f59234|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world|next|1|R17|4-7|0276894236755124df3f2d3884c374cebfa1b5b81822a80f6a0715f8e152c412|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world|next|1|R28|8-20|3987c5894bf19d88b715ab13f2916a92b342588b9956b99529c0944d438737f4|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world|next|2|R17|10-22,39|02596a0bb8dd1655eaf6e3067372e92d0b2c98e6b8d8b370f978885bf2180165|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
shutdown/world|next|2|R28|23-35,41-50,53-61,64-69,72-78,81,84,86,88,90,92|fc4c8aea9983c76fa3f165e6374d88efdcab6b99f87309bdae96a9264aa2e6e9|runner after signal_jvm#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
shutdown/world|same|1|R17|4-24|b5e3140fed418dbbf6e765fec06507f70c5fa9e4f29134fdc463f35e8d26b71f|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world|same|1|R8|3|44e270fbded07f659f7af2846732ceb923fb91342279abbd959eeef531b6f174|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world|same|2|R17|7-74|7ea3043b0a14be0356944e9e11aaa23a21790a973f545facc26c85d96674cc6b|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world|same|2|R8|5-6|70a3291aebfa999650e9b85c555fe265adcb6d799d18ccfe6e8890d366f59234|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
shutdown/world|unknown|1|R17|4-24|b5e3140fed418dbbf6e765fec06507f70c5fa9e4f29134fdc463f35e8d26b71f|rename after desktop.json#2: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world|unknown|1|R8|3|44e270fbded07f659f7af2846732ceb923fb91342279abbd959eeef531b6f174|rename after desktop-stopping.json#1: (('blocked', True, False),)
shutdown/world|unknown|2|R17|7-74|7ea3043b0a14be0356944e9e11aaa23a21790a973f545facc26c85d96674cc6b|rename after desktop.json#2 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
shutdown/world|unknown|2|R8|5-6|70a3291aebfa999650e9b85c555fe265adcb6d799d18ccfe6e8890d366f59234|rename after desktop-stopping.json#1 > runner before alive#1: (('blocked', True, False),)
stop/auth|next|1|D4|1-4|8ac9b6682045d122d1c4e62f5b86da6a85e34f7982c9ea79a039fd996ae98a78|entry#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
stop/auth|next|2|D4|1-11|9d3dddccea6f7c0346e777e1313a0bb42fbc7a3be8143594935d7f9717bf2339|entry#1 > runner before start_helper#1: (('state', 'AUTH_REQUIRED', 'STARTING'), ('reason', 'auth', None), ('window', True, False), ('starts', 0, 1))
stop/due|next|1|D4|1-5|78c7b66b78501fc3c4912297148bbaa8fb18cf98287824a230047462fc83437f|entry#1: (('deferred_start', True, False),)
stop/due|next|2|D4|1-3,8-18|3fb3feb890a052cf17ff5e0d390a17a56d1dc8b72f2b2d0f6f6e85097f3e0f37|entry#1 > runner before start_helper#1: (('deferred_start', True, False),)
stop/handoff|next|1|D4|2-3,9-16,27-30|02cf4e2f8421fb15360710a1195b0f61bba115f09203b462e4ded672e36810c4|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/handoff|next|1|R28|17-24|8f47b21da0c80d3d18e8149dffc898f9ddbfb851c17d9ed454173d68b1c52f92|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/handoff|next|2|D4|4-11,16-21,25-32,60-67,78-86,90-99,103-111,115-122,124,128-132,161-171|41217a82fffc7000eadf2b6f4e65add72c1e47f7925207eef3e01149691db37c|entry#1 > rename after desktop-exit.json#1: (('deferred_start', True, False),)
stop/handoff|next|2|R28|22-24,68-75,87-89,100-102,112-114,123,125-127,133,136,139,142,144,146,148,150|a4e9adee1eacd2b85257b3e5845ee29d463d6124bf6ca0d6a5879176074de826|rename after desktop.json#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/handoff|same|1|D2|17-26|c3f88cde4e2cfbd85aa42785bda6126c55fe130f3e2ffdd1f31c0a2c52009735|rename after desktop.json#4: (('reason', 'locked', 'quit'),)
stop/handoff|same|2|D2|20-22,59-68,75-77,86-88,96-98,105,110-128|63f9dad666bc4d17602d16b3150b3e41bac502da09ba32057890fa892c84893b|rename after desktop.json#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/internet|next|1|D4|3-6|70ec5af4d40e6111909f6a6593cfdecd763ae038681cfc984db49e72ffb34863|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/internet|next|2|D4|7-17|4bab5203a8e2052480ac3ab332b847326ef796606583d40a09f89b09a1975daf|rename after desktop.json#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading/late-wrapper|live|0|D3|1-2|6263f5db33c88b8932c203773628d308f6a39c1ee7efd26904baa3226fedf74c|at rest: (('state', 'IN_WORLD', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('search', 'world', 'view'), ('game', True, False), ('lock', True, False))
stop/loading/late-wrapper|named|0|D3|1|c3f0ecf6d025501a0373ef525d982dfe9fbbefd7ddb13dd8b12e8fc86f9cfc3b|answer and late wrapper: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|next|1|D3|4-7|3a51092c3b99eec6643e17de04b0b4366de94993978fa1232668e55c5432a3b9|runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|next|1|D4|2-3|daed4077556e1f6e2811acb27a17d3b83cc7027abb9d6d770e922c00420d4125|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading/late-wrapper|next|2|D3|12-20|7bd361450ed924734c3361d8646996fc9a73582203d48ae032d10bf3de04ad80|runner before alive#1 > runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|next|2|D4|6-11|9aa78ce1072a2744cb406ed13ddcd1bf28d89891b946c360ad86effd47fbc02b|rename after desktop.json#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading/late-wrapper|same|1|D3|4-7|3a51092c3b99eec6643e17de04b0b4366de94993978fa1232668e55c5432a3b9|runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading/late-wrapper|same|2|D3|9-14|d83ccbaaa5e23365f37071deb24288ff7812b6f8f4bc6f3ade8e8b261bc78322|runner before alive#1 > runner before alive#1: (('caller 1 (stop)', 'nothing to stop, then Java ran', 'world closed'),)
stop/loading|next|1|D4|2-5|e441ed3a53904a25a4a6db4fe706beea2bde1882502bfde3bac8d1a2b5028761|rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/loading|next|2|D4|6-16|cba28f879597635b8c85fe3bd818b57233f123064dacb3c3a04576d355407a35|rename after desktop.json#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/quit|next|1|D4|1-4|e504c76ced830b9ecd9cac60dc05e7eedd46f159dcb0ef08f37dd127a84ebecd|entry#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/quit|next|2|D4|1-11|327efd712614ada185c0a6ce8ad6073c89acd4ce2236a07def2e7572048f9482|entry#1 > runner before start_helper#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/setup|next|1|D4|1-4|ba401cac04a07d3aaaf4d73cae6f3aeff3004307907eb4f8dc342dfb50560124|entry#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
stop/setup|next|2|D4|1-11|32b79894b4b08083497c5cc3f26fe1b74f99106796fb84da694bbf683b4a8913|entry#1 > runner before start_helper#1: (('reason', 'setup_closed', 'setup'), ('starts', 0, 1))
stop/world/logout/after-signal|live|0|R30|2|c54df4f88189f70c0dcffac2e1a411a16dba7adc2044b3d4d11bcaff221fc391|answers: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|next|1|D4|6-13,24-28|ac592019199a76f9931cea69e7c725aa65f3fb00f33746bf3e873b1807e194dc|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/after-signal|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/after-signal|next|2|D4|22-29,40-50,61-66,70-79,83-91,95-102,104,108-112,141-154|35d842cf1cdb239566e7172dc26e4c137ebd1ceaace1a973242eb5494f441963|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/after-signal|next|2|R28|30-37,51-58,67-69,80-82,92-94,103,105-107,113,116,119,122,124,126,128,130|643c782aab4f636d52c466dc0a26dd73511cae5fac013e31a0b6730ea95d15f7|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/after-signal|reboot-old|1|R30|7-9|cb376c23d7aab3d13f2ef75d83dfdae7804ca163697d1b6f24d3852e11517f7f|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|reboot-old|2|R30|23-45|9106817f0c9b26b791bee88d32ad04295c8e5d0e733bd891e8d2c966e22171b9|answer 2#1 > fsync before temporary file#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|reboot|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|reboot|2|R30|150-175|a13ab11225562cd68c8964718dba2ccac6a5e4c9e7c709ba12dc512bcc1c34f2|answer 2#1 > fsync before temporary file#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|same|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/logout/after-signal|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/after-signal|same|2|R30|116-121|cb852044690c80ec2588f72dd981a2fcd919c0a3f50b268cd1ab2cbe4b8274f9|answer 2#1 > runner before start_helper#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/logout/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/after-signal|stopping|1|R17|1-23|739e6905df649243c1d235670baf544d7546fe939f0a6755ecbcf85e15e06dcf|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/after-signal|stopping|2|R17|1-104|a3728513637cffa8ab7a48d1e4d4e87cd5a0e993cd09c209df3459427944c16e|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/after-signal|unknown|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/logout/after-signal|unknown|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/after-signal|unknown|2|R30|116-121|cb852044690c80ec2588f72dd981a2fcd919c0a3f50b268cd1ab2cbe4b8274f9|answer 2#1 > runner before start_helper#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/after-signal|unknown|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/logout/after-signal|unknown|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/before-save|live|0|R30|2|c54df4f88189f70c0dcffac2e1a411a16dba7adc2044b3d4d11bcaff221fc391|answers: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|next|1|D4|7-13,24-28|13375485a7998c794f8e7b868fb6ad3d7c1ca61f559a25f49e37ff6901223bac|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/before-save|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/before-save|next|2|D4|27-34,45-50,54-63,67-75,79-86,88,92-96,125-138|29acccd7e8b60aba5a5f189ae0b28ed8edb275bfbb4455fb4bef47164ec3e1d6|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/before-save|next|2|R28|35-42,51-53,64-66,76-78,87,89-91,97,100,103,106,108,110,112,114|6543b3db0e18f12577a567de50ab76cc19098291b93cd30347cc09471f49392e|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/before-save|reboot-old|1|R30|7-9|cb376c23d7aab3d13f2ef75d83dfdae7804ca163697d1b6f24d3852e11517f7f|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|reboot-old|2|R30|23-45|9106817f0c9b26b791bee88d32ad04295c8e5d0e733bd891e8d2c966e22171b9|answer 2#1 > fsync before temporary file#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|reboot|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|reboot|2|R30|143-168|62c79659c53fb3b1a03fbe540c720bc9e448f67e7b27ebb397892c1fd4705b71|answer 2#1 > fsync before temporary file#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|same|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/logout/before-save|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/before-save|same|2|R30|100-105|f2a1872d88f67ac8c903383db6a82b8b49b21f34c233c83c3bafb4f46db9e4dc|answer 2#1 > runner before start_helper#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/logout/before-save|same|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/before-save|stopping|1|R17|1-22|175ca254449cec5818c5fb4a38b2d008a74ea1cc935d1b5883cd7e34de9ffc92|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/before-save|stopping|2|R17|1-84|67ea13bc757a15d0ed40754205ea6c609e74bb2d950ac6cfbfe2426a719e8adc|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/before-save|unknown|1|R30|26-28|1721278ab084624ceddebc1024bbbc1837b088b07dc061c04e1d1f7fbbbea98d|answer 2#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|unknown|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/logout/before-save|unknown|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/before-save|unknown|2|R30|100-105|f2a1872d88f67ac8c903383db6a82b8b49b21f34c233c83c3bafb4f46db9e4dc|answer 2#1 > runner before start_helper#1: (('caller 2 (logout)', 'success without logout', 'accurate logout outcome'),)
stop/world/logout/before-save|unknown|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/logout/before-save|unknown|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/logout/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/logout/overrun|live|0|R30|2|a393adb8c5b2734e514560d52f92bd382e8ed797ebea0faf8423d72e93f35bc3|answers: (('caller 2 (logout)', 'lost the completed save', 'saved before close'),)
stop/world/logout/overrun|next|1|D4|6-13|372a7767df5dc5302ffafd755a3b7c8cfc5dfbc7e43d2648afaa01433c03e1c8|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/overrun|next|1|R28|14-17|7720b99a0fb7c38096f74113854755422ea84fae713237941d40fa9b141916f5|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|next|1|R29|18-36|a638a89f5c308645cf71a422a24fbafead6eca03d7e4329511d3faec94686db3|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/logout/overrun|next|2|D4|22-33,37-57,61-74,78-91,95-98,106-113,127-134,145-152|6862c850c90f7cc3b3db8732d0b5ad77480e3f0c34f6f3accebaf13c25cc681d|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/overrun|next|2|R28|34-36,58-60,75-77,92-94,99-105,114-126,135-144,153-156|e2d330b0a1cbb79bad4d5d3a3af0f72f424b81bf47e29dcbef2a8c466b92ca45|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/logout/overrun|next|2|R29|157-233|5a4d75186e699b55d686b317a0626d7195be6e03868b2e119398ef182be0c03f|Java exit#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/logout/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/logout/overrun|reboot|1|R29|14-36|9327b0d805bb688316b0708558cd462badc0eadeeff4577d94fa480575946bc7|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/logout/overrun|reboot|2|R29|91-159|f40c422db0fa74bb6e4143833d99cbc2cf3f5fc0180674ec59aa2521263b4c49|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/logout/overrun|same|1|R17|13,18-32|4afe653b6220486bb4af10d7f25b0fe5e9f404d0edb0a3d7ed20d95e68c0a162|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/logout/overrun|same|1|R29|33-36|6f79a860792009d3029da87caa780b0b37488390913987c44538e3ab6debb152|unlink after desktop-stopping.json#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/logout/overrun|same|1|R8|14-17|cff6f2b5a1da20cf358024d5c75d9c2a5830125b47948f421626931a8f14c074|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|same|2|R17|71-84,144-195|b67dacc5674a44ebbd6b83cf8a1a3db71bde96b1461c466bb9c6c02c8650b42d|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/logout/overrun|same|2|R29|196-203|e8c63b3e93f9d7168001c9204c85174be635322da4ea1af2689ad67467a37417|unlink after desktop-stopping.json#1 > runner before start_helper#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/logout/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/logout/overrun|same|2|R8|85-143|d4401e83d93876ef60bd5f48acd5b1748bd4f2cba5ba53fe0b24745b795ba7c1|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|stopping|1|R17|1-7,9-31|ab54a91171b069f2c8d06af53eefa5b299b6fed8375fc114b56690c370f6ecb7|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/overrun|stopping|2|R17|1-53,68-186|a1ae93a79cb3c331183ff8fc616988b92e4e7fde59da85f9e59237b26e003f12|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/logout/overrun|unknown|1|R17|13,18-32|4afe653b6220486bb4af10d7f25b0fe5e9f404d0edb0a3d7ed20d95e68c0a162|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/logout/overrun|unknown|1|R29|33-36|6f79a860792009d3029da87caa780b0b37488390913987c44538e3ab6debb152|unlink after desktop-stopping.json#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/logout/overrun|unknown|1|R8|14-17|cff6f2b5a1da20cf358024d5c75d9c2a5830125b47948f421626931a8f14c074|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/logout/overrun|unknown|2|R17|71-84,144-195|b67dacc5674a44ebbd6b83cf8a1a3db71bde96b1461c466bb9c6c02c8650b42d|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/logout/overrun|unknown|2|R29|196-203|e8c63b3e93f9d7168001c9204c85174be635322da4ea1af2689ad67467a37417|unlink after desktop-stopping.json#1 > runner before start_helper#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/logout/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/logout/overrun|unknown|2|R8|85-143|d4401e83d93876ef60bd5f48acd5b1748bd4f2cba5ba53fe0b24745b795ba7c1|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/after-signal|next|1|D4|6-13,24-28|624c0922d04dd9b372d480d96aa856956ca8d918261f9c1b5eb60e3128772b40|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/after-signal|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/after-signal|next|2|D4|22-29,40-50,61-66,70-79,83-91,95-102,104,108-112,141-154|ecc7ebd482edef6dc07216752f4bd738768fb806da1bb3083bc8ce51892fd1a1|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/after-signal|next|2|R28|30-37,51-58,67-69,80-82,92-94,103,105-107,113,116,119,122,124,126,128,130|643c782aab4f636d52c466dc0a26dd73511cae5fac013e31a0b6730ea95d15f7|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/restart/after-signal|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/restart/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/before-save|next|1|D4|7-13,24-28|e559807307606202ce6da54de8bd970cda5be80476c03ea074e6a5e524778d70|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/before-save|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/before-save|next|2|D4|27-34,45-50,54-63,67-75,79-86,88,92-96,125-138|18f711468cbf4192fe9f86cd9a25fdfe7a128decc54d597d93e13e55012353ee|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/before-save|next|2|R28|35-42,51-53,64-66,76-78,87,89-91,97,100,103,106,108,110,112,114|6543b3db0e18f12577a567de50ab76cc19098291b93cd30347cc09471f49392e|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/restart/before-save|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/restart/before-save|same|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/restart/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/restart/overrun|live|0|R30|2|eb7b0bac70943be5497863c25251dd0cfed745e3db2d60168c85a6bf5927a944|answers: (('caller 2 (restart)', 'lost the completed save', 'saved before close'),)
stop/world/restart/overrun|next|1|D4|6-12|0322d424ade29300af7978fc6a3a469846363ae66c6226ef4aa468a8f43b38e1|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/overrun|next|1|R28|13-16|55ed87d18deab2639109cfee7d470a5f051def21f98c2a1bd80a92d437c4ba58|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|next|1|R29|17-34|b820b998250e9d61de8a446386b27b34c2036a23042a181a3cd78299c1a72051|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/restart/overrun|next|2|D4|22-33,37-57,61-74,78-81,89-96,110-117,128-135|61f2ebc41d2e247d2f6aadfe81a1cc0fc1febaf38d3c68a527b30aa6ea9a08df|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/overrun|next|2|R28|34-36,58-60,75-77,82-88,97-109,118-127,136-139|67f42f5ce02c5bec97640eaf12dd42cca8e6c90a1dd0025f0ce2520049d98f8b|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/restart/overrun|next|2|R29|140-213|633d27a1ced9973f14cf3cd8848748a07306085aa155429d0381d895cfb5027f|Java exit#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/restart/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/restart/overrun|reboot|1|R29|13-34|e7cfdd568e0c4d7ea1081c3683253b2cae7493dc934dfb9e0dc23b5bb464ccbd|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/restart/overrun|reboot|2|R29|91-159|a18bc2561054dc8b3c3ad77b360f0a411cc92149f21583f0cf5ad65d0ce24681|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/restart/overrun|same|1|R29|17-34|32b779dd1812c6a038b0a466c7ab8de667301d64982f2817f2e83ce0ddf5b4f4|Java exit#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/restart/overrun|same|1|R8|13-16|cf472966d198f8fdcb3c5b6e80300568daf1b9301fc8ed989aa06655a6f3866a|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/restart/overrun|same|2|R29|126-183|bebeea70526e12b8fd215a76efd47903b978821278649bcb822c3a93de97bef2|Java exit#1 > runner before alive#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/restart/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/restart/overrun|same|2|R8|71-125|2c7892c9c78301f72efee5f60a0d42b1a811a81a0c0d386018250af7b5397f93|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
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
stop/world/shutdown/after-signal|stopping|1|R17|1-2|4edf694d41959657c77ab31877e7ba7793f3a5be02b975ecc9ffbdffb447ba52|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/shutdown/after-signal|stopping|2|R17|1-40|0c9000d91432f5937eccde33ba84cfa6dc35f592fb8c5a21c7a7689068339144|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/shutdown/after-signal|unknown|1|R17|8-29|6867100fc8a1eb5ceec5b684cd4d9a2fc3f70a9f90a35a2f9fc0c70cb2567c2e|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/after-signal|unknown|2|R17|58-142|fe3ed2cc0d321dfde55e28765c7342f0b44034bc6e29c64f771f6f19c3fe38d9|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/after-signal|unknown|2|R3|25-32,45-52|bb2549fbb24b15ff3565056aed3d39cb972a0cf944a9016afd12927537af766e|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/shutdown/after-signal|unknown|2|R8|33-34,53-54|1e142394d6555203a3040b1a21415faff7812bbe98e719ac5708f206fdbe8a52|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/shutdown/before-save|next|1|R17|4-7|31e190ab72fec5aa9ec322443245727c6c25a686fb0f8f535018ece4c0acdea8|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
stop/world/shutdown/before-save|next|1|R28|8-20|b8cf318a07d0f5155063399f49d59324530064d0c9459744bbffe66f75471a20|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/before-save|next|2|R17|11-23,40|c027943bb451f4fb67017f5eeaf4a530b64999f5e214a0ce043bcfd3e5d88eaf|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True))
stop/world/shutdown/before-save|next|2|R28|24-36,42-51,54-62,65-70,73-79,82,85,87,89,91,93|9c16cae288c2c07263a38389c3c9574f178326f1f158f1c2bf9065ddd43150a0|runner after signal_jvm#1 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/before-save|same|1|R17|4-25|9b6dcf6f4fe25753dd04c3a79244d4cabd10b5c1e94c4d51f21e9554bcf726e8|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/before-save|same|2|R17|9-78|a6cf54fd25fdb229ac3af26d904b98e991ec6a5ff971add36b022bc8a81cfb7a|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/before-save|unknown|1|R17|4-25|9b6dcf6f4fe25753dd04c3a79244d4cabd10b5c1e94c4d51f21e9554bcf726e8|rename after desktop.json#3: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/before-save|unknown|2|R17|9-78|a6cf54fd25fdb229ac3af26d904b98e991ec6a5ff971add36b022bc8a81cfb7a|rename after desktop.json#3 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'overrun', 'stuck'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|live|0|R29|1|9535a106737c5ac82f05462f8bf1fe2cee22f0295875002de4bdb1682f89e109|at rest: (('latch', 'unsaved', None),)
stop/world/shutdown/overrun|live|0|R30|2|16ff6d1c34956eb05367bc01f4bb0d874405b7549acd703f2bc4466393eddcc9|answers: (('caller 2 (shutdown)', 'lost the completed save', 'saved before close'),)
stop/world/shutdown/overrun|next|1|D4|6-13|372a7767df5dc5302ffafd755a3b7c8cfc5dfbc7e43d2648afaa01433c03e1c8|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/overrun|next|1|R17|14-17|4effbedf50e5af28ef44e76dfeb2c346a1bea1ab155bd370d16d072522b28b5b|rename after desktop.json#4: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|next|1|R29|18-34|e234bffa197ced2adcd176c9074e162174ebee8b9c529b32f368ff234a1da66c|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|next|2|D4|22-33,37-57,61-74,78-91,95-98|d80390eea0527e3f29138cbc763431d3c5ee194c447a9a93aff6353a23956abf|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/overrun|next|2|R17|99-104,121-126,130,132|f0e7dbff96248bb2d7a6ed718e853ba0ca1fca944fdbefcb5a58895b28e2f99b|rename after desktop.json#4 > runner before alive#1: (('state', 'STOPPING', 'STARTING'), ('reason', 'session', None), ('search', 'none', 'view'), ('home', False, True), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|next|2|R28|34-36,58-60,75-77,92-94|3d70aab7426850345dcaf966affce8c2572008d1d6d2d86ad70a5439917d17f2|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/shutdown/overrun|next|2|R29|105-120,127-129,131,133-194|b8f4bdcfc689996ae21928b71f091a9210b0cf285b67197a0d3e5ce0fdeb2227|rename after desktop.json#4 > Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|reboot|1|R29|14-34|3e87e1425dad5b4e758f69d05532b422b3ed93edfddc774db40cdcf4866aca13|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|reboot|2|R29|91-155|5ddfc6806cf35db9a2f0e11de4978e8bd0c0ee690ac88ab9c942d292467bba35|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/shutdown/overrun|same|1|R17|13-34|b3796b676346944badce19a2dca1e415603477207dbcdf2fc90b803411781763|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|same|2|R17|71-156|ed2d3227babcd673d0b11628613e1874da74f35f58029a3b32947fcaec712a34|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/shutdown/overrun|stopping|1|R17|1-7,9-29|7eeccdfcdca3cbe5d45091242be93dc9d86cea304a8096011a9c1a056f940b34|runner after signal_jvm#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/shutdown/overrun|stopping|2|R17|1-53,68-139|dbcfcc3d7362efc911352ff23da0a8fdb255927a5c2f854db0d4fcf1e8c95279|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STOPPING'), ('reason', 'quit', 'session'), ('window', True, False), ('search', 'view', 'none'), ('home', True, False))
stop/world/shutdown/overrun|unknown|1|R17|13-34|b3796b676346944badce19a2dca1e415603477207dbcdf2fc90b803411781763|rename after desktop-stopping.json#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|unknown|2|R17|71-156|ed2d3227babcd673d0b11628613e1874da74f35f58029a3b32947fcaec712a34|rename after desktop-stopping.json#1 > runner before alive#1: (('state', 'STOPPING', 'RECOVERY'), ('reason', 'session', 'quit'), ('window', False, True), ('search', 'none', 'view'), ('home', False, True), ('blocked', True, False))
stop/world/shutdown/overrun|unknown|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/stop/after-signal|next|1|D4|6-13,24-28|624c0922d04dd9b372d480d96aa856956ca8d918261f9c1b5eb60e3128772b40|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/after-signal|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/after-signal|next|2|D4|22-29,40-50,61-66,70-79,83-91,95-102,104,108-112,141-154|ecc7ebd482edef6dc07216752f4bd738768fb806da1bb3083bc8ce51892fd1a1|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/after-signal|next|2|R28|30-37,51-58,67-69,80-82,92-94,103,105-107,113,116,119,122,124,126,128,130|643c782aab4f636d52c466dc0a26dd73511cae5fac013e31a0b6730ea95d15f7|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/after-signal|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/stop/after-signal|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/after-signal|same|2|R3|25-32,45-52,59-61,70-72,80-82,89,94,97,100|4b3bc522078997a644027f4fdd3570b29df101ab98f247ef4e053ba1cfe5ffa0|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/stop/after-signal|same|2|R8|33-34,53-54,95-96,98-99,101-112|7746c510e20aba8bff84bb4eba06e3e1a736c2e5751f543f0decd4140f5ab2e3|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/before-save|next|1|D4|7-13,24-28|e559807307606202ce6da54de8bd970cda5be80476c03ea074e6a5e524778d70|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/before-save|next|1|R28|14-21|b7d77df0b5c23e31f72343bf21fc7a9772f471aabbd429c5024a67c1bcb20fb7|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/before-save|next|2|D4|27-34,45-50,54-63,67-75,79-86,88,92-96,125-138|18f711468cbf4192fe9f86cd9a25fdfe7a128decc54d597d93e13e55012353ee|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/before-save|next|2|R28|35-42,51-53,64-66,76-78,87,89-91,97,100,103,106,108,110,112,114|6543b3db0e18f12577a567de50ab76cc19098291b93cd30347cc09471f49392e|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/before-save|same|1|R3|14-21|e474f2b64df3d7f796e1e033dba069d9443a36d3b21395b6f938bc6e90a9dcbc|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world/stop/before-save|same|1|R8|22-23|5911e8fda60231001159eb73eb8fafc8c346f5181f612dd75c9840f899a96862|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/before-save|same|2|R3|29-36,43-45,54-56,64-66,73,78,81,84|b70713c0b830ac228f4dc0904197b0a456b1dff9e6bcb3ccb7cdb2ad852ad612|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
stop/world/stop/before-save|same|2|R8|37-38,79-80,82-83,85-96|c0ae4a80711d1b07b1067beecfb8cd0b7c1be101883d26a32bbbdb77cc9149dd|runner after signal_jvm#1 > wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world/stop/overrun|live|0|R29|1|4815ebe4042c0f6d7350daf5a57119a5f7928515aad6532dc4da7c5b232fe6b5|at rest: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/stop/overrun|live|0|R30|2|8612fee7e4f691b17646ae00802aaa9caf211e973b60076027c0bfe950e0628d|answers: (('caller 2 (stop)', 'lost the completed save', 'saved before close'),)
stop/world/stop/overrun|next|1|D4|6-12|0322d424ade29300af7978fc6a3a469846363ae66c6226ef4aa468a8f43b38e1|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/overrun|next|1|R28|13-16|d171f6064d8bef7fbaf4c1ded73f637d30f610fce42d6337d5f2c9cd8a8784f7|rename after desktop.json#4: (('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|next|1|R29|17-34|9575bea1452b3372dda0c3dcbf9a887e07577395a221c21520a96fd31d7964d8|Java exit#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/stop/overrun|next|2|D4|22-33,37-57,61-74,78-81,89-96,110-117,128-135|633cab98c414e38594bbc68f87427ed4a7b4c8ce5290739bf7da41d12dd6d3fd|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/overrun|next|2|R28|34-36,58-60,75-77,82-88,97-109,118-127,136-139|3cc87f94d9e4c256a664dc87b85323be4c9bcd17c8adde7a8d9edf1f4560292e|runner after signal_jvm#1 > rename after desktop.json#2: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world/stop/overrun|next|2|R29|140-213|7253c3d82b255feff0a217af64ceaf401167596bd5ddc94773a6d81fe43110f3|Java exit#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/stop/overrun|reboot-old|1|R29|5-6|7dfb59d3bf68e6acaa38af780d788c28628abc991630700ec0f49ef89aad4b90|rename after desktop-exit.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/stop/overrun|reboot|1|R29|13-34|a66b860a881487e2317cd5a9b939be528e0b18155ebaa287b20fca9ac3498fb5|rename after desktop.json#4: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/stop/overrun|reboot|2|R29|91-159|d7fad7ba1f572ac83bca8dfdbee90779b637a619556ec9b7e2e12a6b67e6d69b|rename after desktop.json#4 > fsync before temporary file#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'unsaved', None), ('window', True, False), ('starts', 0, 1), ('latch', 'unsaved', None))
stop/world/stop/overrun|same|1|R29|17-34|9d78d606ded05378d010311860f38b38d4fe2cdb9ec785beb4421244ecc7d1f3|Java exit#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/stop/overrun|same|1|R8|13-16|dba4a19f4701339f17699abf3196787910a72accba7be11cce9fdfd6694bcba5|rename after desktop.json#4: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world/stop/overrun|same|2|R29|126-183|f87fbafa12cc83a2caae39f60eeab337a0a4b7395066e03d4b10d30b1688c09c|Java exit#1 > runner before alive#1: (('reason', 'unsaved', 'quit'), ('latch', 'unsaved', None))
stop/world/stop/overrun|same|2|R3|29-31,48-50,64-66|f55c1489ed0ff035c4c811dd0ff12da45059ac8a8661a9c7bc6dc2aa143603b7|runner after signal_jvm#1 > rename after desktop.json#2: (('reason', 'locked', 'quit'),)
stop/world/stop/overrun|same|2|R8|71-125|d3f034d2f30ce2dd622239ee98f4b08e017039823bc9bd3824d9358816b0171b|rename after desktop.json#4 > runner before alive#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0), ('consecutive', 1, 0), ('failures', 1, 0))
stop/world|named|1|D2|1|5d6d6a9e2b5120de8ac95509e1720f552f908f19b102359511391378da07c22b|wrapper released lock#1: (('state', 'STARTING', 'RECOVERY'), ('reason', None, 'quit'), ('window', False, True), ('starts', 1, 0))
stop/world|next|1|D4|6-12,23-26|58a97ed232785d80a1167d43a33b204497e463c735f89e1b9f965e4de49b973d|runner after signal_jvm#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world|next|1|R28|13-20|3fd55cafedcc160d9ece4aad7667c14897724c18071e6c49643c942e191186d5|rename after desktop.json#3: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world|next|2|D4|22-29,40-45,49-58,62-70,74-81,83,87-91,120-130|02f3872a975ee99d4ae0abe25d9fe56e25faf9aec31e81e9fa9bfba36f8e88f6|runner after signal_jvm#1 > runner before alive#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'quit', None), ('window', True, False), ('starts', 0, 1))
stop/world|next|2|R28|30-37,46-48,59-61,71-73,82,84-86,92,95,98,101,103,105,107,109|90e0eae2131c5d34821a4614f5e8bc4c66a37879f99fbc467484d7832d7462b6|runner after signal_jvm#1 > rename after desktop.json#1: (('state', 'RECOVERY', 'STARTING'), ('reason', 'locked', None), ('window', True, False), ('starts', 0, 1))
stop/world|same|1|D2|13-22|97128358760a9a1b0baf3b3245278999e37e3aed1a09804145c5b0b109fa8630|rename after desktop.json#3: (('reason', 'locked', 'quit'),)
stop/world|same|2|D2|25-34,39-41,50-52,60-62,69,74-92|aca2cc3c8b2b0d22fe9274526cf1863877e9446053364c5f2ad48c40ba9307ef|runner after signal_jvm#1 > rename after desktop.json#1: (('reason', 'locked', 'quit'),)
"""
