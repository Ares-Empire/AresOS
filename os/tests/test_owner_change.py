"""B370, steps 2 and 3: durable outcomes, the repeat guard and finish evidence.

The private journal decides everything. Closing a change is one save of the journal (K1), the
private record of the latest change (last-change.json), its readable copy (outcome.json), and the
rename of the journal to its archive (K2). Here every write is cut, for every way a change can
end, over the modelled machine of test_owner_update (a library here: nothing of that module runs).
A cut is a power loss: the next command is a new start.
"""
import contextlib
import copy
import datetime
import errno
import functools
import hashlib
import io
import json
import os
import pathlib
import stat
import subprocess
import tempfile
import types
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_owner_update as base
from test_ways_back import R13, R21, R30, H21, H30, archived, journal, laptop, listed, menu, restart, roles, row
from test_ways_back_compatibility import blob as version_2_blob, version2
from ways_back_keyboard import KeyboardMachine, PowerCut, identity, keyboard_sessions

ROOT, owner, common = base.ROOT, base.owner, base.common
VERSION_7 = 'c9d9a57f'  # the merge commit whose payload is tools version 7, the laptop's since 2026-12-02
AFTER_UPDATE = 'os/config/usr/libexec/aresos-after-update'  # step 1's program, which reads last-change.json
STEP_1 = '2128ce01a1010bc56d08322ad58f74f9b1cf09ab'  # where it is as long as this branch is without it

NOT_COPIED = 'The readable copy of the latest change could not be written'
FIELDS = ['schema', 'change', 'word', 'reference', 'digest', 'status', 'made_in', 'boot', 'time', 'finish']
GUARDED = 'Help decides a repeat; nothing was changed'
FINISH_ERROR = 'confirmed-with-finish-error'


def neutral_finish(scenario):
    if scenario.made_in == scenario.boot:
        return None
    return dict(boot_complete='clean', finalizer='no-log', text='', boot=scenario.boot)


@functools.lru_cache(maxsize=1)
def version7():
    """Version 7's own program from git, for the journals it writes."""
    raw = subprocess.check_output(['git', 'show', VERSION_7 + ':os/owner-tools/payload/owner.py'], cwd=ROOT)
    history = json.loads(subprocess.check_output(['git', 'show', VERSION_7 + ':os/owner-tools/payload/history.json'], cwd=ROOT))
    assert history['tools_version'] == 7
    module = types.ModuleType('owner_v7_' + VERSION_7)
    module.__file__ = str(ROOT / 'os/owner-tools/payload/owner.py')
    exec(compile(raw, VERSION_7 + ':owner.py', 'exec'), module.__dict__)
    return module


def after_update():
    """Step 1's program as a module: from this tree once it is here, else from its own branch."""
    path = ROOT / AFTER_UPDATE
    raw = path.read_bytes() if path.exists() else subprocess.check_output(['git', 'show', STEP_1 + ':' + AFTER_UPDATE], cwd=ROOT)
    module = types.ModuleType('aresos_after_update')
    exec(compile(raw, AFTER_UPDATE, 'exec'), module.__dict__)
    return module


def shown():
    """outcome.json as any user reads it, or None."""
    path = owner.CHANGES / 'outcome.json'
    return json.loads(path.read_text()) if path.exists() else None


def latest(store):
    """last-change.json, or None."""
    path = store / (owner.LATEST + '.json')
    return json.loads(path.read_text()) if path.exists() else None


def failed_copies(tools):
    return [line for line in tools.notes if line.startswith(NOT_COPIED)]


def filed(store, change):
    """The archives that carry this change's id."""
    found = [(path, json.loads(path.read_text())) for path in store.glob('*-outcome-*.json')]
    return [(path, value) for path, value in found if value.get('change') == change]


def run(tools, word, *arguments):
    """One command as the laptop runs it: nothing of an earlier command is left in memory."""
    tools.notes = []
    return getattr(tools, word)(*arguments)


@contextlib.contextmanager
def writes(stop=None):
    """Every write of the title, the journal, last-change.json, its readable copy and the archive, in order; stop cuts
    the power after one. No journal is ever filed before last-change.json says how its change ended."""
    seen = []
    save, replace, chmod = owner.Tools.save, pathlib.Path.replace, pathlib.Path.chmod

    def after(label):
        seen.append(label)
        if stop == len(seen):
            raise PowerCut(label)

    def saved(tools, name, value, *mode):
        save(tools, name, value, *mode)
        if tools.store == owner.CHANGES:
            return  # the copy is written when its mode says so
        if name == 'title':
            after('K0')
        elif name == owner.LATEST:
            after('latest ' + value['status'])
        elif name == owner.OUTCOME:
            after('K1 ' + value['closed']['status'] if 'closed' in value else 'B2' if value['status'] == 'intent' else 'recorded')

    def readable(path, mode):
        chmod(path, mode)
        if path == owner.CHANGES / 'outcome.json':
            after('copy ' + json.loads(path.read_text())['status'])

    def moved(path, target):
        if path.name == owner.OUTCOME + '.json':
            closed, kept = json.loads(path.read_text()), latest(path.parent)
            assert (kept['change'], *(kept[k] for k in closed['closed'])) == (closed['change'], *closed['closed'].values()), (closed, kept)
        result = replace(path, target)
        if path.name == owner.OUTCOME + '.json':
            after('K2')
        return result
    with patch.object(owner.Tools, 'save', saved), patch.object(pathlib.Path, 'replace', moved), patch.object(pathlib.Path, 'chmod', readable):
        yield seen


def close(status):
    """The writes that close a change, in their order."""
    return ['K1 ' + status, 'latest ' + status, 'copy ' + status, 'K2']


BEGIN = ['B2', 'latest open', 'copy open']


@contextlib.contextmanager
def refused_reorder(tools, host):
    """The list changes under the reorder's own check, which refuses before set-default."""
    script = host.script

    def drift(text, name, mutation=True):
        host.state = listed((R13, R21, 'S'), R21)
        return script(text, name, mutation)
    with patch.object(host, 'script', drift):
        yield


class Scenario:
    """One way a change ends: the list it starts from, what happens before the closing command, that
    command, and the list the next start finds if the power goes while it closes."""

    def __init__(self, status, prepare, close, state=None, known=H21, stops=False, made_in='boot-1', boot='boot-2', word='previous'):
        self.status, self.prepare, self.close, self.known, self.stops = status, prepare, close, known, stops
        self.state = state or (lambda: listed((R21, R13, 'S'), R21))
        self.made_in, self.boot, self.word = made_in, boot, word

    @contextlib.contextmanager
    def opened(self, boot=str):
        """The change is open and its closing command comes next. boot: how a boot id looks."""
        with laptop(self.state(), self.known) as (tools, host, store), \
                patch.object(owner, 'boot_id', side_effect=lambda: boot(tools.boot[0])), \
                patch.object(owner, 'finalizer_masks', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            host.wheel = True
            self.prepare(tools, host)
            yield tools, host, store

    def closing(self, tools, host):
        """Run the closing command. Returns its STOP, which some endings have."""
        try:
            self.close(tools, host)
        except owner.Stop as error:
            assert self.stops, error
            return error
        assert not self.stops


def previous_then(choice=0, power_off=False):
    def prepare(tools, host):
        run(tools, 'previous')
        restart(tools, host, choice, power_off)
    return prepare


def updated_then(choice=0, power_off=False):
    def prepare(tools, host):
        run(tools, 'update')
        restart(tools, host, choice, power_off)
    return prepare


def stopping(tools, host):
    host.interrupt = ('update', 'after')
    run(tools, 'update')


def refusing(tools, host):
    with refused_reorder(tools, host):
        run(tools, 'recover')


def same_boot(tools, host):
    run(tools, 'recover', True)  # keep-stock while the stock runs: applied, and no restart waits


def interrupted_previous(tools, host):
    host.interrupt = ('start-next', 'before')
    with contextlib.suppress(owner.Stop):
        run(tools, 'previous')


SCENARIOS = {
    'title confirms a return': Scenario('confirmed', previous_then(), lambda t, h: run(t, 'title')),
    'check confirms an update': Scenario('confirmed', updated_then(), lambda t, h: run(t, 'check'), known=H30, word='update'),
    'records confirms an update': Scenario('confirmed', updated_then(), lambda t, h: run(t, 'records'), known=H30, word='update'),
    'a new change takes a confirmed one\'s place': Scenario('confirmed', previous_then(), lambda t, h: run(t, 'forward')),
    'a new change before any start': Scenario('applied-not-restarted', same_boot, lambda t, h: run(t, 'previous'),
        state=lambda: listed((R21, R13, 'S'), 'S'), boot='boot-1', word='keep-stock'),
    'a new change after another start': Scenario('in-place-not-started', previous_then(1), lambda t, h: run(t, 'forward')),
    'an update lost at the shutdown': Scenario('not-applied', updated_then(power_off=True), lambda t, h: run(t, 'title'), known=H30, word='update'),
    'a reorder that never ran': Scenario('not-applied', interrupted_previous, lambda t, h: run(t, 'title'), boot='boot-1'),
    'an update that stopped cleanly': Scenario('stopped-not-applied', lambda t, h: None, stopping, known=H30, stops=True, boot='boot-1', word='update'),
    'a reorder its own checks refused': Scenario('refused-before-change', lambda t, h: None, refusing, stops=True, boot='boot-1', word='rollback'),
}


class ClosingTest(unittest.TestCase):
    """The five calls of archive and every status they leave."""

    def closed(self, store, scenario, change):
        """The change is closed once, under its status, in the journal's own words; returns its archive."""
        (path, value), = filed(store, change)
        # The id is in the name too, so two changes never have the same one, whatever the clock says.
        self.assertRegex(path.name, r'^\d{8}T\d{6}\.\d{6}Z-' + change + '-outcome-' + scenario.status + r'\.json$')
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(list(value['closed']), ['status', 'boot', 'time', 'finish'])
        self.assertEqual((value['closed']['status'], value['closed']['boot'], value['closed']['finish']),
                         (scenario.status, scenario.boot, neutral_finish(scenario)))
        self.assertEqual(owner.journalled(value)['boot'], scenario.made_in)
        return value

    def copied(self, store, scenario, value):
        """last-change.json says the same as the closed journal, and the readable copy the same as that."""
        found = latest(store)
        self.assertEqual(shown(), found)
        self.assertEqual(stat.S_IMODE((store / (owner.LATEST + '.json')).lstat().st_mode), 0o600)
        self.assertEqual(list(found), FIELDS)
        meant = owner.journalled(value)
        self.assertEqual(found, dict(schema='aresos-change1', change=value['change'], word=scenario.word, reference=meant['reference'],
            digest=meant['digest'], status=scenario.status, made_in=scenario.made_in, boot=scenario.boot,
            time=value['closed']['time'], finish=neutral_finish(scenario)))

    def test_every_closing_path_leaves_its_status_id_and_boots(self):
        seen = set()
        for name, scenario in SCENARIOS.items():
            with self.subTest(name), scenario.opened() as (tools, host, store):
                begun = shown()
                if begun is not None:
                    self.assertEqual((begun['status'], begun['boot'], begun['made_in']), ('open', 'boot-1', 'boot-1'))
                    self.assertRegex(begun['change'], '^[0-9a-f]{32}$')
                    self.assertEqual(begun['change'], journal(store)['change'])
                self.assertEqual(begun, latest(store))
                with writes() as made:
                    scenario.closing(tools, host)
                self.assertEqual(failed_copies(tools), [])
                change, = {value['change'] for path in store.glob('*-outcome-*.json') for value in [json.loads(path.read_text())]}
                self.assertEqual(change, begun['change'] if begun else change)
                value = self.closed(store, scenario, change)
                seen.add(scenario.status)
                left = journal(store)
                # K1, last-change.json, the copy, K2: next to each other, and after the title where title closes (K0).
                at = made.index('K1 ' + scenario.status)
                self.assertEqual(made[at:at + 4], close(scenario.status))
                if name.startswith(('title', 'check', 'records')):
                    self.assertEqual(made[:at], ['recorded', 'latest open', 'copy open', 'K0'])
                if left is None:
                    self.copied(store, scenario, value)
                    continue
                # A new change took its place: another id, its journal, then the copy shows it as open.
                self.assertNotEqual(left['change'], change)
                self.assertEqual(made[at + 4:at + 7], BEGIN)
                self.assertEqual((shown()['change'], shown()['status'], shown()['word']), (left['change'], 'open', left['word']))
                self.assertEqual(latest(store), shown())
        self.assertEqual(seen, {'confirmed', 'applied-not-restarted', 'in-place-not-started', 'not-applied',
                                'stopped-not-applied', 'refused-before-change'})
        self.assertEqual(set(owner.Tools.ARCHIVES.values()) | {'not-applied', 'stopped-not-applied', 'refused-before-change'}, seen)

    def test_a_cut_after_every_write_of_a_close_keeps_the_status_the_journal_was_closed_with(self):
        """Section 2's table, K0 to K2: after K1 the list may say anything, the written status stays."""
        for name, scenario in SCENARIOS.items():
            with scenario.opened() as (tools, host, store), writes() as made:
                scenario.closing(tools, host)
            first = made.index('K1 ' + scenario.status)
            for stop in range(1, len(made) + 1):
                if made[stop - 1].startswith('B2') and stop <= first:
                    continue  # the change that will be closed here, not yet made: BeginTest
                with self.subTest(name, cut=made[stop - 1], write=stop), scenario.opened() as (tools, host, store):
                    with writes(stop), self.assertRaises(PowerCut):
                        scenario.closing(tools, host)
                    if stop <= first:
                        # K0, or an earlier write of the command that is about to close it: still open.
                        self.assertNotIn('closed', journal(store))
                        if made[stop - 1] == 'K0':
                            self.assertEqual(json.loads((store / 'title.json').read_text())['state'], host.state)
                        change = journal(store)['change']
                        if scenario.status != 'confirmed':
                            continue
                        restart(tools, host, next(i for i, d in enumerate(host.state['rpm']['deployments']) if d['booted']))
                        run(tools, 'title')
                        self.assertEqual(archived(store), ['confirmed'])
                        self.assertEqual((shown()['change'], shown()['status']), (change, 'confirmed'))
                        continue
                    waiting = journal(store)
                    half = waiting is not None and 'closed' in waiting
                    self.assertEqual(half, made[stop - 1] in close(scenario.status)[:3])
                    if half:
                        change, written = waiting['change'], waiting['closed']
                        self.assertEqual((written['status'], archived(store)), (scenario.status, []))
                    else:
                        value, = [json.loads(p.read_text()) for p in store.glob('*-outcome-*.json')]
                        change, written = value['change'], value['closed']
                    begun = None if half or waiting is None else waiting['change']
                    # The next start. A staged release that never finished is gone; the running row starts again.
                    restart(tools, host, next(i for i, d in enumerate([d for d in host.state['rpm']['deployments'] if not d.get('staged')])
                                              if d['booted']), power_off=True)
                    with writes() as after:
                        lines = run(tools, 'title')
                    (path, value), = filed(store, change)
                    self.assertEqual(value['closed'], written)  # status, boot and time as they were written first
                    self.assertTrue(path.name.endswith('-outcome-' + scenario.status + '.json'))
                    if half:
                        # The next word does exactly what the cut left out, and then its own work.
                        order = close(scenario.status)
                        self.assertEqual(after, [*order[order.index(made[stop - 1]) + 1:], 'K0'])
                        self.assertIn(owner.Tools.change(shown(), True) + ': ' + scenario.status, tools.notes)
                    if begun is None:
                        self.assertIsNone(journal(store))
                        self.assertEqual(latest(store), shown())
                        self.assertEqual((shown()['change'], shown()['status'], shown()['boot'], shown()['time']),
                                         (change, scenario.status, written['boot'], written['time']))
                        self.assertIn('Last change: ' + owner.Tools.change(shown()) + ': ' + scenario.status + ', written '
                                      + written['time'][:10] + ' ' + written['time'][11:16] + ' UTC', lines)
                        self.assertFalse([n for n in tools.notes if 'was not applied' in n])
                    # Nothing is left to do, and the same record is shown again.
                    with writes() as after:
                        run(tools, 'title')
                    self.assertEqual(after, ['K0'])
                    self.assertEqual(filed(store, change), [(path, value)])


class BeginTest(unittest.TestCase):
    """B1 to the copy: a new change over an older one that is in place."""

    @contextlib.contextmanager
    def older(self):
        """A return that is in place and has not started; the bundle's release is not installed yet."""
        with laptop(listed((R21, R13, 'S'), R13), H30) as (tools, host, store), \
                patch.object(owner, 'finalizer_masks', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            run(tools, 'previous')
            self.assertEqual(roles(host), ([R13, R21, 'S'], R13))
            yield tools, host, store, journal(store)['change']

    def test_a_cut_after_every_write_of_a_beginning(self):
        with self.older() as (tools, host, store, change), writes() as made:
            run(tools, 'update')
        status = 'applied-not-restarted'
        self.assertEqual(made, [*close(status), *BEGIN, 'recorded', 'K0'])
        for stop, label in enumerate(made, 1):
            with self.subTest(cut=label), self.older() as (tools, host, store, change):
                with writes(stop), self.assertRaises(PowerCut):
                    run(tools, 'update')
                staged = label in ('recorded', 'K0')
                self.assertEqual(any(d.get('staged') for d in host.state['rpm']['deployments']), staged)
                now = journal(store)
                if label == 'K2':
                    self.assertIsNone(now)  # no journal and nothing changed: update starts normally
                if label == 'B2':
                    # The journal is begun; last-change.json and the copy still name the older change.
                    self.assertEqual((latest(store)['change'], latest(store)['status'], shown()), (change, status, latest(store)))
                if label == 'latest open':
                    self.assertEqual((latest(store)['change'], shown()['change']), (now['change'], change))
                begun = now['change'] if now and 'closed' not in now else None
                restart(tools, host, power_off=True)
                self.assertEqual(roles(host), ([R13, R21, 'S'], R13))
                if begun is None:
                    run(tools, 'update')
                    self.assertEqual(roles(host)[0][0], R30)
                    self.assertEqual((shown()['change'], shown()['status']), (journal(store)['change'], 'open'))
                    self.assertEqual(archived(store), [status])
                    continue
                self.assertNotEqual(begun, change)
                for word in ('check', 'title'):  # any word closes it, and then says it again
                    lines = run(tools, word)
                    self.assertEqual((shown()['change'], shown()['status'], shown()['word']), (begun, 'not-applied', 'update'))
                    self.assertEqual(latest(store), shown())
                    self.assertEqual(sum(line.startswith('Last change: update to ' + R30 + ': not-applied, written ') for line in lines), 1)
                self.assertEqual(sorted(archived(store)), [status, 'not-applied'])

    def test_an_interrupted_staging_that_goes_on_in_the_same_boot_is_the_same_change(self):
        with laptop(listed((R21, R13, 'S'), R21), H30) as (tools, host, store), \
                patch.object(owner, 'finalizer_masks', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            host.wheel = True
            with writes(1), self.assertRaises(PowerCut):  # killed after B2, in the same boot
                run(tools, 'update')
            first = journal(store)
            # The acknowledgement stays with the change across a same-boot continuation.
            tools.save(owner.OUTCOME, dict(first, again=['a' * 32]))
            with writes() as made:
                run(tools, 'update')
            self.assertEqual(made, ['latest open', 'copy open', 'B2', 'recorded', 'K0'])
            value = journal(store)
            self.assertEqual((value['change'], value['again'], value['status']), (first['change'], ['a' * 32], 'recorded'))
            self.assertEqual(archived(store), [])
            # Cut once more after that fresh intent, and closed after the restart: one change, one archive.
            restart(tools, host)
            run(tools, 'title')
            (path, value), = filed(store, first['change'])
            self.assertEqual((archived(store), value['again'], shown()['change']), (['confirmed'], ['a' * 32], first['change']))

    def test_each_change_has_its_own_id(self):
        with laptop(listed((R21, R13, 'S'), 'S')) as (tools, host, store):
            ids = []
            for word in ('previous', 'forward', 'previous'):
                run(tools, word)
                ids.append(journal(store)['change'])
                restart(tools, host)
                run(tools, 'title')
            self.assertEqual(len(set(ids)), 3)
            self.assertEqual({v['change'] for p in store.glob('*-outcome-*.json') for v in [json.loads(p.read_text())]}, set(ids))


class OldJournalTest(unittest.TestCase):
    """Journals of version 7 (its own code, from git) and version 2 have no id."""

    @staticmethod
    def expected_id(stored):
        raw = json.dumps(stored, sort_keys=True, separators=(',', ':')).encode()
        return 'old-' + hashlib.sha256(raw).hexdigest()[:32]

    # state: what version 7 journalled, what happened then, and how the next word of these tools closes it.
    CASES = {
        'staging intent, lost': ('update', 'intent', dict(power_off=True), 'title', 'not-applied'),
        'staging intent, finished': ('update', 'intent', {}, 'title', 'confirmed'),
        'staging record, lost': ('update', 'recorded', dict(power_off=True), 'check', 'not-applied'),
        'staging record, finished': ('update', 'recorded', {}, 'check', 'confirmed'),
        'staging record, another system started': ('update', 'recorded', dict(choice=1), 'previous', 'in-place-not-started'),
        'reorder intent, not made': ('rollback', 'before', dict(choice=0), 'title', 'not-applied'),
        'reorder intent, made': ('rollback', 'intent', {}, 'title', 'confirmed'),
        'reorder record, started': ('rollback', 'recorded', {}, 'records', 'confirmed'),
        'reorder record, another system started': ('rollback', 'recorded', dict(choice=1), 'forward', 'in-place-not-started'),
        'reorder record, same boot': ('keep-stock', 'recorded', None, 'previous', 'applied-not-restarted'),
    }

    @contextlib.contextmanager
    def written(self, word, status, then):
        """Version 7 made the change and wrote its journal; the machine stands as after `then`."""
        running = 'S' if word == 'keep-stock' else R21
        with laptop(listed((R21, R13, 'S'), running), H30 if word == 'update' else H21) as (tools, host, store), \
                patch.object(owner, 'finalizer_masks', return_value=[]), contextlib.redirect_stdout(io.StringIO()), \
                patch.object(version7(), 'boot_id', side_effect=lambda: tools.boot[0]):
            host.wheel = True
            old = version7().Tools(tools.payload, host, store)
            rows = host.state['rpm']['deployments']
            old.intend(word, host.state, None, None if word == 'update' else rows[-1])
            if status != 'before':
                host.state = listed((R21, R13, 'S'), R21, staged=R30) if word == 'update' else listed(('S', R21, R13), running)
            if status == 'recorded':
                old.finish(host.state)
            self.assertNotIn('change', journal(store))
            if then is not None:
                restart(tools, host, **then)
            yield tools, host, store

    def test_version_7_journals_in_every_state_close_with_a_stable_id_also_after_a_cut(self):
        for name, (word, status, then, closer, ending) in self.CASES.items():
            with self.written(word, status, then) as (tools, host, store), writes() as made:
                run(tools, closer)
            first = made.index('K1 ' + ending)
            for stop in [None, *range(1, first + 5)]:
                with self.subTest(name, cut=stop and made[stop - 1]), self.written(word, status, then) as (tools, host, store):
                    stored = journal(store)
                    if stop is None:
                        run(tools, closer)
                    else:
                        with writes(stop), self.assertRaises(PowerCut):
                            run(tools, closer)
                        if stop <= first:
                            self.assertEqual((shown(), latest(store)), (None, None))  # version 7 wrote none, and an open change without an id shows none
                        if stop > first and journal(store) is not None:
                            self.assertEqual(journal(store)['closed']['status'], ending)
                        # The same running system again, and the same word.
                        restart(tools, host, next(i for i, d in enumerate(host.state['rpm']['deployments']) if d['booted']))
                        run(tools, closer)
                    closed = [json.loads(p.read_text()) for p in store.glob('*-outcome-*.json')]
                    old, = [v for v in closed if str(v.get('change')).startswith('old-')]
                    # An intent whose change is in place is recorded first, as before; the id follows from what is stored then.
                    if status == 'intent' and ending == 'confirmed':
                        stored = {k: v for k, v in old.items() if k not in ('change', 'closed', 'confirmed_state', 'finish')}
                        self.assertEqual((stored['status'], stored['boot']), ('recorded', 'boot-1'))
                    self.assertEqual(old['change'], self.expected_id(stored))
                    # Cut before K1 nothing was decided: the status is then what the list says after the new start.
                    if stop is None or stop > first:
                        self.assertEqual((old['closed']['status'], shown() is not None), (ending, True))
                    if journal(store) is None:
                        self.assertEqual((shown()['change'], shown()['status'], shown()['made_in']), (old['change'], old['closed']['status'], 'boot-1'))
                        self.assertEqual(latest(store), shown())

    def test_an_open_version_7_change_shows_no_copy_and_the_finish_field_does_not_move_its_id(self):
        with self.written('rollback', 'recorded', None) as (tools, host, store):
            lines = run(tools, 'title')
            self.assertIsNone(latest(store))
            self.assertFalse(owner.CHANGES.exists())
            self.assertTrue(any('is not finished until the restart' in line for line in lines))
            self.assertFalse([line for line in lines if line.startswith('Last change')])
            stored = journal(store)
            self.assertEqual(owner.change_id(dict(stored, finish=dict(boot_complete='failed'))), self.expected_id(stored))

    def test_version_2_journals_close_with_a_stable_id(self):
        self.assertEqual(json.loads(version_2_blob('history.json'))['tools_version'], 2)
        for kind, then, ending in (('update', {}, 'confirmed'), ('update', dict(power_off=True), 'not-applied'),
                                   ('previous', {}, 'confirmed'), ('previous', dict(choice=1), None)):
            for status in ('intent', 'recorded'):
                for stop in (None, 'K1', 'latest', 'copy', 'K2') if ending else (None,):
                    with self.subTest(kind=kind, status=status, ending=ending, cut=stop), \
                            laptop(listed((R13, 'S') if kind == 'update' else (R21, R13, 'S'), R13 if kind == 'update' else R21)) as (tools, host, store), \
                            patch.object(version2(), 'boot_id', side_effect=lambda: tools.boot[0]):
                        host.wheel = True
                        old = version2().Tools(tools.payload, host, store)
                        before = copy.deepcopy(host.state)
                        target = None if kind == 'update' else list(owner.key(row(R13)))
                        old.intend(kind, before, R21 if kind == 'update' else R13, target, None)
                        host.state = listed((R13, 'S'), R13, staged=R21) if kind == 'update' else listed((R13, R21, 'S'), R21)
                        if status == 'recorded':
                            old.finish(kind, host.state)
                        stored = journal(store)
                        self.assertNotIn('schema', stored)
                        restart(tools, host, **then)
                        if ending is None:
                            run(tools, 'title')  # in place and not started: open, and still without a copy
                            self.assertEqual((archived(store), shown(), latest(store)), ([], None, None))
                            continue
                        if stop:
                            at = next(i for i, label in enumerate(self.order(status, ending), 1) if label.startswith(stop))
                            with writes(at), self.assertRaisesRegex(PowerCut, '^' + stop):
                                run(tools, 'title')
                            restart(tools, host)
                        run(tools, 'title')
                        (path, value), = [(p, json.loads(p.read_text())) for p in store.glob('*-outcome-*.json')]
                        self.assertEqual((archived(store), journal(store)), ([ending], None))
                        if status == 'recorded' or ending == 'not-applied':
                            self.assertEqual(value['change'], self.expected_id(stored))
                        self.assertRegex(value['change'], '^old-[0-9a-f]{32}$')
                        self.assertEqual(latest(store), shown())
                        self.assertEqual((shown()['change'], shown()['status'], shown()['word'], shown()['reference'], shown()['digest'], shown()['made_in']),
                                         (value['change'], ending, kind, R21 if kind == 'update' else R13,
                                          (R21 if kind == 'update' else R13).split('@')[1], 'boot-1'))

    @staticmethod
    def order(status, ending):
        """The writes of the title that closes a version 2 journal."""
        if ending == 'not-applied':
            return [*close(ending), 'K0']
        return ['recorded', 'K0', *close(ending)]


def again(tools, host):
    """The running system starts again. A staged release whose shutdown never finished is gone."""
    installed = [d for d in host.state['rpm']['deployments'] if not d.get('staged')]
    restart(tools, host, next(i for i, d in enumerate(installed) if d['booted']), power_off=True)


class FailedWriteTest(unittest.TestCase):
    """A full disk at K1, at last-change.json and at the copy, and a folder whose sync fails."""

    @contextlib.contextmanager
    def full(self, where, times=None):
        """Every write of one kind fails, or only the first ones."""
        save, left = owner.Tools.save, [times]

        def failing(tools, name, value, *mode):
            here = ('copy' if tools.store == owner.CHANGES else 'K1' if name == owner.OUTCOME and 'closed' in value else
                    'latest open' if name == owner.LATEST and value['status'] == 'open' else 'latest closed' if name == owner.LATEST else None)
            if here == where and left[0] != 0:
                left[0] = None if left[0] is None else left[0] - 1
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
            return save(tools, name, value, *mode)
        with patch.object(owner.Tools, 'save', failing):
            yield

    @contextlib.contextmanager
    def unsynced(self, folder):
        """The folder cannot be synced: what was renamed in it can be read, and may be lost with the power."""
        sync, asked = owner.sync_directory, []

        def failing(path):
            asked.append(path)
            if path == folder:
                raise OSError(errno.EIO, os.strerror(errno.EIO))
            return sync(path)
        with patch.object(owner, 'sync_directory', failing):
            yield asked

    def stopped(self, scenario, tools, host):
        try:
            found = scenario.closing(tools, host)
        except OSError as error:
            found = error
        self.assertIsInstance(found, (OSError, owner.Stop))
        return str(found)

    def test_a_failed_k1_closes_nothing_and_the_next_command_closes_it(self):
        for name, scenario in SCENARIOS.items():
            with self.subTest(name), scenario.opened() as (tools, host, store):
                with self.full('K1'):
                    stopped = self.stopped(scenario, tools, host)
                self.assertEqual((archived(store), shown()['status'], latest(store)), ([], 'open', shown()))
                self.assertNotIn('closed', journal(store))
                change = journal(store)['change']
                if scenario.status == 'stopped-not-applied':
                    # The stop routine says that it did not finish, and that nothing may restart.
                    self.assertIn('stopping it did not finish: records: OSError', stopped)
                    self.assertIn('Do not reboot', stopped)
                if scenario.status != 'refused-before-change':  # its drifted list matches neither side: Help's, as before
                    again(tools, host)
                    run(tools, 'title')
                    self.assertEqual((shown()['change'], latest(store)), (change, shown()))

    def test_without_last_change_json_the_journal_stays_and_the_next_command_does_the_rest(self):
        for name, scenario in SCENARIOS.items():
            with self.subTest(name), scenario.opened() as (tools, host, store):
                with self.full('latest closed'):
                    self.stopped(scenario, tools, host)
                # Closed and not filed: only the journal says how it ended.
                waiting = journal(store)
                self.assertEqual((archived(store), waiting['closed']['status']), ([], scenario.status))
                self.assertEqual((latest(store)['status'], shown()), ('open', latest(store)))
                again(tools, host)
                with writes() as made:
                    run(tools, 'title')
                self.assertEqual(made, [*close(scenario.status)[1:], 'K0'])
                (path, value), = filed(store, waiting['change'])
                self.assertEqual((value['closed'], journal(store)), (waiting['closed'], None))
                self.assertEqual((latest(store)['change'], latest(store)['status'], shown()), (waiting['change'], scenario.status, latest(store)))

    def test_without_last_change_json_no_change_begins(self):
        for word in ('update', 'previous'):
            with self.subTest(word), laptop(listed((R21, R13, 'S'), R21), H30) as (tools, host, store), \
                    patch.object(owner, 'finalizer_masks', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
                host.wheel = True
                before = copy.deepcopy(host.state)
                with self.full('latest open'), self.assertRaises(OSError):
                    run(tools, word)
                self.assertEqual((host.state, host.changes, latest(store), shown()), (before, [], None, None))
                change = journal(store)['change']
                restart(tools, host)
                run(tools, 'title')
                self.assertEqual((archived(store), journal(store)), (['not-applied'], None))
                self.assertEqual((latest(store)['change'], latest(store)['status'], shown()), (change, 'not-applied', latest(store)))

    def test_a_failed_copy_is_one_line_and_the_next_command_writes_it(self):
        for name, scenario in SCENARIOS.items():
            with self.subTest(name), scenario.opened() as (tools, host, store):
                before = shown()
                with self.full('copy'):
                    stopped = scenario.closing(tools, host)
                # The command ended as it does with a copy: closed, filed, and a STOP only where the change has one.
                self.assertEqual(scenario.stops, stopped is not None)
                self.assertEqual((archived(store), shown()), ([scenario.status], before))
                line, = failed_copies(tools)
                self.assertIn('OSError: [Errno 28] No space left on device); this changes nothing else', line)
                kept = latest(store)
                self.assertEqual(kept['status'], scenario.status if journal(store) is None else 'open')
                with writes() as made:
                    run(tools, 'title')
                self.assertEqual((made, failed_copies(tools)), (['copy ' + kept['status'], 'K0'], []))
                self.assertEqual((shown(), latest(store)), (kept, kept))

    def test_a_later_change_is_shown_also_when_every_one_of_its_copies_failed(self):
        """Review 1, finding 1: the copy of an earlier change must never stay as the latest."""
        with laptop(listed((R21, R13, 'S'), R21), H30) as (tools, host, store), \
                patch.object(owner, 'finalizer_masks', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            host.wheel = True
            host.interrupt = ('update', 'after')
            with self.assertRaises(owner.Stop):
                run(tools, 'update')
            stopped = shown()
            self.assertEqual(stopped['status'], 'stopped-not-applied')
            with self.full('copy'):  # the same release again, and now it starts
                run(tools, 'update')
                restart(tools, host)
                lines = run(tools, 'check')
            said = 'Last change: update to ' + R30 + ': confirmed, written '
            self.assertEqual((shown(), sum(line.startswith(said) for line in lines)), (stopped, 1))  # the line needs no copy
            self.assertEqual(sum(line.startswith(said) for line in run(tools, 'check')), 1)
            confirmed = shown()
            self.assertEqual((confirmed['status'], confirmed['digest'], confirmed), ('confirmed', stopped['digest'], latest(store)))
            self.assertNotEqual(confirmed['change'], stopped['change'])
            # The other way round: a return that never ran, after a confirmed update.
            with self.full('copy'):
                interrupted_previous(tools, host)
                run(tools, 'title')
            self.assertEqual(shown(), confirmed)
            run(tools, 'check')
            self.assertEqual((shown()['word'], shown()['status'], shown()), ('previous', 'not-applied', latest(store)))

    def test_a_copy_that_a_later_try_of_the_same_command_writes_needs_no_line(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
            with self.full('copy', times=1):
                run(tools, 'previous')
            self.assertEqual((failed_copies(tools), shown()['status'], shown()), ([], 'open', latest(store)))
            restart(tools, host)
            with self.full('copy'):
                lines = run(tools, 'title')
            # A confirmation and the line about the latest change say the same.
            self.assertIn('Return to ' + R13 + ' confirmed after the restart', lines)
            line, = [line for line in lines if line.startswith('Last change')]
            self.assertTrue(line.startswith('Last change: return to ' + R13 + ': confirmed, written '), line)

    def test_main_passes_and_prints_one_line_more(self):
        printed = {}
        for fails in (False, True):
            with base.LockTest().entry(listed((R13, 'S'), R13)) as (tools, host, store, command), \
                    patch.object(owner, 'finalizer_masks', return_value=[]), \
                    patch.object(owner, 'utc_now', return_value='2026-12-02T11:00:00Z'), \
                    self.full('copy') if fails else contextlib.nullcontext():
                printed[fails] = [command(word) for word in ('update', 'check', 'title')]
                self.assertEqual(host.changes, ['bootc switch --retain ' + R21])
                restart(tools, host)
                host.wheel = True  # release 21's record
                printed[fails] += [command(word) for word in ('check', 'title')]
                self.assertEqual((shown() is None, latest(store)['status'], archived(store)), (fails, 'confirmed', ['confirmed']))
                for word, count in (('update', 1), ('check', 2), ('title', 2)):
                    self.assertEqual([json.loads(p.read_text())['status'] for p in store.glob('*Z-' + word + '.json')], ['passed'] * count)
                self.assertFalse((store.parent / 'diagnostics').exists())
        for plain, failed in zip(printed[False], printed[True], strict=True):
            lines = failed.splitlines()
            line, = [line for line in lines if line.startswith(NOT_COPIED)]
            lines.remove(line)
            self.assertEqual(lines, plain.splitlines())
            self.assertTrue(plain.startswith('PASS ') or '\nPASS ' in plain, plain)

    def test_a_copy_whose_folder_could_not_be_synced_is_written_again(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
            run(tools, 'previous')
            restart(tools, host)
            for expected in (['recorded', 'latest open', 'K0', 'K1 confirmed', 'latest confirmed', 'K2'], ['K0']):
                with self.unsynced(owner.CHANGES), writes() as made:
                    run(tools, 'title')
                self.assertEqual(made, expected)
                # The new bytes can be read already, and every command tries again and says so.
                self.assertEqual((shown(), latest(store)['status']), (latest(store), 'confirmed'))
                line, = failed_copies(tools)
                self.assertIn('Input/output error', line)
            for expected in (['copy confirmed', 'K0'], ['K0']):
                with writes() as made:
                    run(tools, 'title')
                self.assertEqual((made, failed_copies(tools), shown()), (expected, [], latest(store)))

    def test_a_new_folder_whose_own_name_could_not_be_synced_is_synced_before_the_copy_counts(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
            with self.unsynced(owner.CHANGES.parent):
                run(tools, 'previous')
            self.assertEqual((list(owner.CHANGES.iterdir()), len(failed_copies(tools))), ([], 1))
            with self.unsynced(None) as asked:
                run(tools, 'title')
            self.assertLess(asked.index(owner.CHANGES.parent), asked.index(owner.CHANGES))
            self.assertEqual((shown(), failed_copies(tools)), (latest(store), []))


class FolderTest(unittest.TestCase):
    """/var/lib/aresos-change: root's, readable for everyone, writable for nobody else."""

    def setUp(self):
        self.enterContext(common.kept_umask())
        os.umask(0o077)  # as main sets it

    def test_modes_are_explicit_under_mains_umask(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
            run(tools, 'previous')
            self.assertEqual(stat.S_IMODE(owner.CHANGES.lstat().st_mode), 0o755)
            self.assertEqual([p.name for p in owner.CHANGES.iterdir()], ['outcome.json'])
            self.assertEqual(stat.S_IMODE((owner.CHANGES / 'outcome.json').lstat().st_mode), 0o644)
            for name in (owner.OUTCOME, owner.LATEST, 'title'):
                self.assertEqual(stat.S_IMODE((store / (name + '.json')).lstat().st_mode), 0o600)
            # No disk serial and no path of the owner's.
            self.assertFalse([word for word in ('TARGET', 'KEEP', '/home', '/dev/') if word in (owner.CHANGES / 'outcome.json').read_text()])

    def test_the_folder_has_its_mode_from_the_first_moment_and_mains_umask_stays(self):
        mkdir = pathlib.Path.mkdir

        def cut(path, *args, **kwargs):
            mkdir(path, *args, **kwargs)
            if path == owner.CHANGES:
                raise PowerCut('the folder')
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
            with patch.object(pathlib.Path, 'mkdir', cut), self.assertRaises(PowerCut):
                run(tools, 'previous')
            self.assertEqual(stat.S_IMODE(owner.CHANGES.lstat().st_mode), 0o755)
            self.assertEqual(os.umask(0o077), 0o077)
            restart(tools, host)
            run(tools, 'title')
            self.assertEqual((shown()['status'], shown(), failed_copies(tools)), ('not-applied', latest(store), []))
            self.assertEqual(os.umask(0o077), 0o077)

    def test_any_other_folder_is_left_alone_and_the_change_is_made_all_the_same(self):
        def linked():
            (owner.CHANGES.parent / 'elsewhere').mkdir()
            (owner.CHANGES.parent / 'elsewhere').chmod(0o755)
            owner.CHANGES.symlink_to(owner.CHANGES.parent / 'elsewhere')
        def file():
            owner.CHANGES.write_text('')
        def folder(mode):
            owner.CHANGES.mkdir()
            (owner.CHANGES / 'diagnostic').write_text('not for everyone')
            (owner.CHANGES / 'diagnostic').chmod(0o644)  # only the folder's mode keeps it private
            owner.CHANGES.chmod(mode)
        cases = {'linked': linked, 'dangling': lambda: owner.CHANGES.symlink_to('nowhere'), 'a file': file,
                 'group may write': lambda: folder(0o775), 'others may write': lambda: folder(0o757), 'private': lambda: folder(0o700),
                 'closed to others': lambda: folder(0o750), 'foreign': lambda: folder(0o755)}
        for name, make in cases.items():
            with self.subTest(name), laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store), contextlib.ExitStack() as stack:
                make()
                before = owner.CHANGES.lstat()
                if name == 'foreign':
                    stack.enter_context(patch.object(owner.os, 'geteuid', return_value=os.geteuid() + 1))
                run(tools, 'previous')
                self.assertEqual((roles(host)[0][0], journal(store)['status']), (R13, 'recorded'))
                line, = failed_copies(tools)
                self.assertIn("is not root's own folder with mode 0755", line)
                # Closing does not depend on it either, and the latest change is said from the private record.
                restart(tools, host)
                self.assertEqual(sum(line.startswith('Last change: return to ' + R13 + ': confirmed, ') for line in run(tools, 'title')), 1)
                self.assertEqual((journal(store), archived(store), len(failed_copies(tools))), (None, ['confirmed'], 1))
                after = owner.CHANGES.lstat()
                self.assertEqual((before.st_mode, before.st_ino), (after.st_mode, after.st_ino))
                if owner.CHANGES.is_dir():
                    self.assertEqual([p.name for p in owner.CHANGES.iterdir()], [] if name == 'linked' else ['diagnostic'])

    def test_a_copy_that_is_not_as_the_tools_left_it_is_written_again_and_never_followed(self):
        def linked(path):
            path.rename(path.with_name('kept'))
            path.symlink_to('kept')
        cases = {'a link': linked, 'others may write': lambda path: path.chmod(0o666), 'cut short': lambda path: path.write_text('{'),
                 'another word': lambda path: path.write_text(path.read_text().replace('"previous"', '"update"')),
                 'gone': lambda path: path.unlink()}
        for name, spoil in cases.items():
            with self.subTest(name), laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
                run(tools, 'previous')
                path = owner.CHANGES / 'outcome.json'
                spoil(path)
                kept = path.with_name('kept').read_bytes() if name == 'a link' else None
                with writes() as made:
                    run(tools, 'title')
                self.assertEqual((made, shown()), (['copy open', 'K0'], latest(store)))
                self.assertEqual((path.is_symlink(), stat.S_IMODE(path.lstat().st_mode)), (False, 0o644))
                self.assertEqual(kept, path.with_name('kept').read_bytes() if name == 'a link' else None)


class LatestTest(unittest.TestCase):
    """last-change.json says which change was the latest: no search, and no date decides."""

    @contextlib.contextmanager
    def clock(self, step):
        """The tools' clock: it stands at noon, moves by step at each look, and a test may set it."""
        now = [datetime.datetime(2026, 12, 2, 12, 0, 0, tzinfo=datetime.timezone.utc)]

        class Clock(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                now[0] += step
                return now[0]
        with patch.object(owner, 'datetime', SimpleNamespace(datetime=Clock, timezone=datetime.timezone)):
            yield now

    def test_a_clock_that_jumps_back_an_hour_between_two_changes(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store), self.clock(datetime.timedelta(milliseconds=1)) as now:
            run(tools, 'previous')
            restart(tools, host)
            run(tools, 'title')
            first = shown()['change']
            now[0] -= datetime.timedelta(hours=1)
            host.interrupt = ('start-next', 'before')
            with self.assertRaises(owner.Stop):
                run(tools, 'forward')
            second = journal(store)['change']
            with FailedWriteTest().full('copy'):
                run(tools, 'title')
            names = sorted(p.name for p in store.glob('*-outcome-*.json'))
            self.assertEqual([name.split('Z-')[1] for name in names],  # the older change sorts later
                             [second + '-outcome-not-applied.json', first + '-outcome-confirmed.json'])
            lines = run(tools, 'title')
            self.assertEqual((shown()['change'], shown()['status'], shown()['time'][:13]), (second, 'not-applied', '2026-12-02T11'))
            self.assertIn('Last change: forward to ' + R21 + ': not-applied, written 2026-12-02 11:00 UTC', lines)

    def test_two_changes_filed_in_the_same_microsecond_keep_both_archives(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store), self.clock(datetime.timedelta()):
            changes = []
            for word in ('previous', 'rollback'):  # each is interrupted before its reorder
                host.interrupt = ('start-next', 'before')
                with self.assertRaises(owner.Stop):
                    run(tools, 'recover' if word == 'rollback' else word)
                changes.append(journal(store)['change'])
                run(tools, 'title')
            self.assertEqual({p.name for p in store.glob('*-outcome-*.json')},
                             {'20261202T120000.000000Z-' + change + '-outcome-not-applied.json' for change in changes})
            self.assertEqual([journalled['word'] for change in changes for path, journalled in filed(store, change)], ['previous', 'rollback'])

    def test_a_damaged_record_is_written_again_by_an_open_change_and_by_the_next_one(self):
        cases = {'cut short': lambda path: path.write_text('{'), 'empty': lambda path: path.write_text(''), 'not a record': lambda path: path.write_text('[1]'),
                 'another schema': lambda path: path.write_text(path.read_text().replace('aresos-change1', 'aresos-change9')),
                 'a link': lambda path: (path.unlink(), path.symlink_to('title.json')), 'gone': lambda path: path.unlink()}
        for field in FIELDS:
            cases['missing ' + field] = lambda path, field=field: path.write_text(
                json.dumps({k: v for k, v in json.loads(path.read_text()).items() if k != field}))
        for name, spoil in cases.items():
            with self.subTest(name), laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
                path = store / (owner.LATEST + '.json')
                run(tools, 'previous')
                before = latest(store)
                spoil(path)
                run(tools, 'title')
                fields = lambda value: {k: v for k, v in value.items() if k != 'time'}
                self.assertEqual((fields(latest(store)), shown(), path.is_symlink()), (fields(before), latest(store), False))
                restart(tools, host)
                run(tools, 'title')
                kept = shown()
                # Closed and filed: without the record nothing is shown and nothing is guessed from the archive.
                spoil(path)
                with writes() as made:
                    lines = run(tools, 'title')
                self.assertEqual((made, shown(), [line for line in lines if line.startswith('Last change')]), (['K0'], kept, []))
                run(tools, 'forward')
                self.assertEqual((latest(store)['word'], latest(store)['status'], shown()), ('forward', 'open', latest(store)))

    def test_without_a_record_and_without_a_journal_nothing_is_published(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
            host.wheel = True  # release 21's record; release 13's says no
            tools.save('20261120T120000.000000Z-outcome-confirmed', dict(schema='change1', word='update'))  # an archive of version 7
            for word in ('check', 'title', 'records'):
                self.assertFalse([line for line in run(tools, word) if line.startswith('Last change')])
            self.assertEqual((owner.CHANGES.exists(), latest(store)), (False, None))  # reading made nothing

    def test_the_line_is_left_out_while_a_journal_is_open(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
            host.wheel = True
            run(tools, 'previous')
            for word in ('check', 'title', 'records'):
                self.assertFalse([line for line in run(tools, word) if line.startswith('Last change')])
            restart(tools, host)
            host.wheel = False
            for word in ('check', 'title', 'records'):
                self.assertEqual(sum(line.startswith('Last change: return to ' + R13 + ': confirmed, written ') for line in run(tools, word)), 1)


class AfterUpdateTest(unittest.TestCase):
    """Step 1's program, which decides from last-change.json whether a check is due, reads what these tools write."""

    @staticmethod
    def boot(name):
        """The fixture's boots as the kernel writes a boot id."""
        return '%08x-0000-4000-8000-000000000000' % int(name.split('-')[1])

    def reader(self, store):
        """The program over the fixture's folders. Its own rules hold: the owner (here this process's), the modes, no links."""
        program = after_update()
        for folder in (store, store.parent):
            folder.chmod(0o700)
        program.ROOT, program.HOME, program.CHANGES = os.geteuid(), str(store.parent), str(owner.CHANGES)
        program.JOURNAL = str(store / (owner.OUTCOME + '.json'))
        return program

    def test_every_ending_is_read_and_a_check_is_due_until_it_has_passed(self):
        for name, scenario in SCENARIOS.items():
            with self.subTest(name), scenario.opened(self.boot) as (tools, host, store):
                program = self.reader(store)
                if journal(store) is None:
                    self.assertIsNone(program.read_latest())
                else:
                    self.assertEqual((program.read_latest(), program.read_latest()['status']), (latest(store), 'open'))
                with FailedWriteTest().full('copy'):  # it never depends on the copy
                    scenario.closing(tools, host)
                found = program.read_latest()
                self.assertEqual((found, found['made_in']), (latest(store), self.boot('boot-1' if journal(store) is None else tools.boot[0])))
                if journal(store) is not None:
                    self.assertEqual(program.due(found['digest']), (True, 'the tools have an open change'))
                    continue
                self.assertEqual((found['status'], found['finish']), (scenario.status, neutral_finish(scenario) and
                    dict(neutral_finish(scenario), boot=self.boot(scenario.boot))))
                self.assertEqual(program.due(found['digest']), (True, 'change ' + found['change'] + ' was never checked after a start'))
                run(tools, 'title')
                program.write_health(dict(schema=program.HEALTH_SCHEMA, change=found['change'], boot=self.boot(tools.boot[0]),
                                          digest=found['digest'], result='pass'))
                self.assertFalse(program.due(found['digest'])[0])
                self.assertEqual((shown(), program.read_health()['change']), (found, found['change']))

    def test_the_id_of_a_version_7_journal_is_read_too(self):
        scenario = SCENARIOS['title confirms a return']
        with scenario.opened(self.boot) as (tools, host, store):
            stored = journal(store)
            del stored['change']
            tools.save(owner.OUTCOME, stored)
            (store / (owner.LATEST + '.json')).unlink()
            program = self.reader(store)
            self.assertEqual((program.read_latest(), program.due(None)), (None, (True, 'the tools have an open change')))
            run(tools, 'title')
            self.assertEqual(program.read_latest(), latest(store))
            self.assertEqual((latest(store)['change'], latest(store)['status']), (OldJournalTest.expected_id(stored), 'confirmed'))


class EntryTest(unittest.TestCase):
    UNFINISHED = 'A tools installation is unfinished; the update line or Help finishes it'

    def version(self, home, version):
        folder = home / 'fixture-tools'
        manifest = base.write_bundle(folder, base.history(H21, version), H21[-1])
        payload = home / ('tools-' + manifest)
        folder.rename(payload)
        payload.chmod(0o700)
        for name in ('at', 'history.json'):
            (payload / name).chmod(0o600)
        return payload, manifest

    @contextlib.contextmanager
    def entry(self):
        with base.LockTest().entry(base.pair()) as (tools, host, store, command):
            home = store.parent
            previous = home / 'tools'
            payload, manifest = self.version(home, 8)
            home.chmod(0o700)
            store.chmod(0o700)
            (home / 'at').symlink_to(payload.name + '/at')
            tools_intent = home / (owner.TOOLS_JOURNAL + '.json')
            lstat = pathlib.Path.lstat

            def metadata(path):
                info = lstat(path)
                return SimpleNamespace(st_uid=0, st_mode=info.st_mode) if path in (home, tools_intent) else info

            def intent(phase, fingerprint=manifest, old=previous):
                writer = object.__new__(owner.Tools)
                writer.store = home
                writer.save(owner.TOOLS_JOURNAL, dict(schema='tools-update1', phase=phase, manifest=fingerprint,
                    previous=owner.checked_bundle(old), previous_directory=old.name))

            with patch.object(owner, '__file__', str(payload / 'owner.py')), \
                    patch.object(pathlib.Path, 'lstat', metadata), \
                    patch.object(owner, 'finalizer_masks', return_value=[]), \
                    patch.object(owner, 'boot_id', side_effect=lambda: AfterUpdateTest.boot(tools.boot[0])):
                yield tools, host, store, command, payload, intent

    def snapshot(self, home):
        return base.ToolsUpdateTest().snapshot(home)

    def test_superseded_tools_stop_without_settling_or_writing(self):
        for phase in ('publish', 'complete'):
            with self.subTest(phase=phase), self.entry() as (_, host, store, command, payload, intent):
                self.assertIn('PASS check\n', command('check'))
                home = store.parent
                newer, manifest = self.version(home, 9)
                owner.switch_entry(newer.name)
                intent(phase, manifest, payload)
                before, trace = self.snapshot(home), list(host.trace)
                with patch.object(owner, 'settle_tools', wraps=owner.settle_tools) as settle:
                    status, output = command('update', cli=True)
                self.assertEqual(status, 1, output)
                self.assertIn('STOP: These tools are not the installed entry (the tools update was undone or '
                              'superseded); run sudo /var/lib/ares/at update again', output.splitlines())
                settle.assert_not_called()
                self.assertEqual((self.snapshot(home), host.trace), (before, trace))

    def test_ordinary_entry_checks_again_after_settlement_switches_the_entry(self):
        with self.entry() as (_, _, store, command, _, intent), patch.object(owner, 'refusal_record'):
            intent('publish')
            status, output = command('check', cli=True)
            self.assertEqual(status, 1, output)
            self.assertIn(base.ToolsUpdateTest.BOUNCE, output.splitlines())
            self.assertEqual(os.readlink(store.parent / 'at'), 'tools/at')

    def test_install_can_run_with_a_different_entry(self):
        with self.entry() as (_, host, store, command, payload, _), \
                patch.object(owner, 'install', return_value=['Fixture installed']) as install:
            owner.switch_entry('tools')
            self.assertIn('PASS install\n', command('install'))
            install.assert_called_once_with(payload, host, 'folder')

    def test_after_start_refuses_an_unfinished_or_unusable_intent_without_writes(self):
        for form in ('copy', 'publish', 'retire', 'records', 'wrong-toolset', 'missing-entry', 'unreadable'):
            with self.subTest(form=form), self.entry() as (_, host, store, command, _, intent):
                home = store.parent
                if form == 'wrong-toolset':
                    intent('complete', '9' * 64)
                elif form == 'missing-entry':
                    intent('complete')
                    (home / 'at').unlink()
                elif form == 'unreadable':
                    intent('complete')
                    (home / (owner.TOOLS_JOURNAL + '.json')).write_text('{')
                else:
                    intent(form)
                before, trace = self.snapshot(home), list(host.trace)
                with patch.object(owner, 'settle_tools', wraps=owner.settle_tools) as settle:
                    status, output = command('check', 'after-start', cli=True)
                self.assertEqual(status, 1, output)
                self.assertIn('STOP: ' + self.UNFINISHED, output.splitlines())
                settle.assert_not_called()
                self.assertEqual((self.snapshot(home), host.trace), (before, trace))

    def test_boot_check_and_its_private_result_pass_the_one_shot_reader(self):
        for journalled in (False, True):
            with self.subTest(journalled=journalled), self.entry() as (tools, host, store, command, payload, intent):
                if journalled:
                    intent('complete')
                command('update')
                restart(tools, host)
                host.wheel = True
                reader = after_update()
                reader.ROOT, reader.HOME = store.stat().st_uid, str(store.parent)
                before = {p.name: p.read_bytes() for p in store.parent.glob('tools-update-intent.json')}

                def invoke(argv, *args, **options):
                    self.assertEqual(argv, ['/usr/bin/bash', str(payload / 'at'), 'check', 'after-start'])
                    status, output = command(*argv[2:], cli=True)
                    return status, output.encode()

                read = owner.tools_intent
                def under_lock():
                    with self.assertRaises(owner.Busy):
                        owner.owner_lock()
                    return read()

                with patch.object(reader, 'run', side_effect=invoke), patch.object(owner, 'tools_intent', under_lock), \
                        patch.object(owner, 'settle_tools') as settle:
                    verdict, lines = reader.run_check(reader.time.monotonic())
                self.assertEqual(verdict, 'pass', lines)
                settle.assert_not_called()
                self.assertEqual([line for line in lines if line.startswith('PASS ')], ['PASS check after-start'])
                found = reader.read_latest()
                self.assertEqual((found, found['status']), (latest(store), 'confirmed'))
                self.assertEqual(reader.result_of(verdict, reader.HEALTHY, 'active', found, found['digest'], owner.boot_id()), 'pass')
                self.assertFalse((store / (owner.OUTCOME + '.json')).exists())
                self.assertEqual({p.name: p.read_bytes() for p in store.parent.glob('tools-update-intent.json')}, before)

    def test_busy_lock_is_the_only_stop_with_status_75(self):
        with self.entry() as (_, _, _, command, _, _), patch.object(owner, 'refusal_record') as refused:
            descriptor = owner.owner_lock()
            try:
                status, output = command('check', 'after-start', cli=True)
                self.assertEqual(status, 75, output)
                self.assertIn('STOP: Another owner command is running; let it finish, then run this one again', output.splitlines())
                refused.assert_not_called()
            finally:
                os.close(descriptor)
            with patch.object(owner.Tools, 'check', side_effect=owner.Failed('Fixture failure', 75)):
                status, output = command('check', 'after-start', cli=True)
            self.assertEqual(status, 1, output)
            self.assertIn('STOP: Fixture failure', output.splitlines())
            refused.assert_called_once()

    def test_only_the_exact_extra_word_is_accepted(self):
        with self.entry() as (_, _, _, command, _, _), patch.object(owner, 'refusal_record') as refused:
            for args in (('check', 'after-start', 'extra'), ('check', 'after'), ('title', 'after-start')):
                with self.subTest(args=args):
                    status, output = command(*args, cli=True)
                    self.assertEqual(status, 1, output)
                    self.assertIn('STOP: Unexpected arguments; tokens are accepted only at the hidden login prompt', output.splitlines())
                    self.assertEqual(refused.call_args.args[1]['command'], [args[0]])


class ToolsInstallTest(unittest.TestCase):
    """The install reads the journal with the new rules before publication and writes nothing then."""

    @contextlib.contextmanager
    def installation(self, form):
        """An older toolset and a change that did not happen: 'old' (a journal without an id), 'open' (with one, as
        from version 8 on), or 'closed' (a close that was cut after K1)."""
        harness = base.ToolsUpdateTest()
        harness.setUp()
        self.addCleanup(harness.doCleanups)
        stick = (base.history(H21, base.VERSION), H21[-1]) if form == 'update' else None
        with harness.installation(state=base.pair(), stick=stick) as (home, install, fingerprint, old, host):
            records = object.__new__(owner.Tools)
            records.store = home / 'records'
            keys = [list(owner.key(d)) for d in host.state['rpm']['deployments']]
            value = dict(schema='change1', word='rollback', status='intent', boot='boot-1', running=keys[0], before=keys, mode='reorder',
                         reference='example/stock', digest=owner.BASE, target=keys[1], intended=keys[::-1])
            if form != 'old':
                value = dict(value, change='c' * 32)
            if form == 'closed':
                value = dict(value, closed=dict(status='refused-before-change', boot='boot-1', time='2026-12-02T11:00:00Z', finish=None))
            if form == 'update':
                value = dict(value, word='update', mode='staging', reference=R21, digest=R21.split('@')[1], target=None, intended=None)
            records.save(owner.OUTCOME, value)
            with patch.object(owner, 'boot_id', return_value='boot-2'):
                yield home, install, fingerprint, old, host, value

    def test_the_preflight_neither_renames_nor_publishes_and_the_published_tools_do_both(self):
        for form in ('old', 'open', 'closed', 'update'):
            with self.subTest(form), self.installation(form) as (home, install, fingerprint, old, host, value), \
                    FinishTest().readings(host, [FinishTest.FAILED], 'error: finalizer') as reads:
                before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in (home / 'records').iterdir()}
                phases, save, settle = [], owner.Tools.save, owner.settle_tools

                def cut(tools, name, value, *mode):
                    if name == owner.TOOLS_JOURNAL and value['phase'] == 'retire':
                        raise PowerCut('the last moment before publication')
                    if tools.store != home:
                        phases.append(name)
                    return save(tools, name, value, *mode)
                with patch.object(owner.Tools, 'save', cut), patch.object(owner, 'settle_tools', lambda: settle() if not phases else None), \
                        self.assertRaises(PowerCut):
                    owner.update_tools(home.parent / 'usb/ares-tools', fingerprint, host, None)
                # Both preflights ran (before the copy, and under the block): the old tools could still come back.
                self.assertEqual(phases, [])
                self.assertEqual({p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in (home / 'records').iterdir()}, before)
                self.assertFalse(owner.CHANGES.exists())
                if form == 'update':
                    self.assertLess(reads.index(base.BOOT_COMPLETE), reads.index(('rpm-ostree', 'status', '--json')))
                    self.assertFalse(any(c[0] == 'journalctl' for c in reads))
                lines = install()
                ending = 'refused-before-change' if form == 'closed' else 'not-applied'
                self.assertEqual(lines[0], 'Tools updated from version 1 to ' + str(base.VERSION))
                self.assertEqual((archived(home / 'records'), shown()['status']), ([ending], ending))
                self.assertEqual(latest(home / 'records'), shown())
                self.assertEqual(shown()['change'], OldJournalTest.expected_id(value) if form == 'old' else 'c' * 32)
                self.assertEqual(any('was not applied' in line for line in lines), form != 'closed')
                if form == 'update':
                    self.assertIn('error: finalizer', shown()['finish']['text'])

    def test_a_copy_that_cannot_be_written_is_a_line_of_an_install_that_passes(self):
        with self.installation('closed') as (home, install, fingerprint, old, host, value):
            owner.CHANGES.symlink_to(home)
            lines = install()
            self.assertEqual(lines[0], 'Tools updated from version 1 to ' + str(base.VERSION))
            self.assertEqual(sum(line.startswith(NOT_COPIED) for line in lines), 1)
            self.assertEqual(json.loads((home / (owner.TOOLS_JOURNAL + '.json')).read_text())['phase'], 'complete')
            self.assertEqual(owner.entry_toolset(), 'tools-' + fingerprint)
            self.assertEqual(latest(home / 'records')['status'], 'refused-before-change')
            self.assertEqual(install()[0], 'Tools already installed; nothing changed')

    def test_install_finds_the_failed_update_and_resumed_retire_syncs_before_archiving(self):
        with self.installation('update') as (home, install, fingerprint, old, host, value):
            save, archive = owner.Tools.save, owner.Tools.archive

            def after_retire(tools, name, value, *mode):
                save(tools, name, value, *mode)
                if name == owner.TOOLS_JOURNAL and value['phase'] == 'retire':
                    raise PowerCut('after publication')

            with patch.object(owner.Tools, 'save', after_retire), self.assertRaises(PowerCut):
                install()
            store = home / 'records'
            self.assertEqual((journal(store), archived(store)), (value, []))

            def after_sync(tools, *args):
                sync.assert_any_call(home)
                return archive(tools, *args)

            with patch.object(owner, 'sync_directory', wraps=owner.sync_directory) as sync, \
                    patch.object(owner.Tools, 'archive', after_sync):
                install()
            self.assertEqual((archived(store), shown()['change']), (['not-applied'], value['change']))
            self.guarded_after_install(home, fingerprint, host)

    def test_install_preserves_an_already_archived_failure(self):
        with self.installation('update') as (home, install, fingerprint, old, host, value):
            store = home / 'records'
            recorder = owner.Tools(home / 'tools', host, store)
            recorder.archive('not-applied', value)
            (path, prior), = filed(store, value['change'])
            install()
            self.assertEqual(filed(store, value['change']), [(path, prior)])
            self.guarded_after_install(home, fingerprint, host)

    def test_install_settles_a_change_when_finish_reads_are_unavailable(self):
        timeout = subprocess.TimeoutExpired('journalctl', 30)
        for unit, log, complete in ((owner.Stop('unit read refused'), '', 'unknown'),
                                    (FinishTest.FAILED, timeout, 'failed')):
            with self.subTest(unit=unit, log=log), self.installation('update') as (home, install, fingerprint, old, host, value), \
                    FinishTest().readings(host, [unit], log, current_log=log) as reads:
                install()
                self.assertIn(base.BOOT_COMPLETE, reads)
                self.assertTrue(any(c[0] == 'journalctl' for c in reads))
                (path, closed), = filed(home / 'records', value['change'])
                self.assertEqual((closed['closed']['status'], closed['finish']['boot_complete'], closed['finish']['finalizer']),
                                 ('not-applied', complete, 'no-log'))

    def guarded_after_install(self, home, fingerprint, host):
        tools = owner.Tools(home / ('tools-' + fingerprint), host, home / 'records')
        with patch.object(owner, 'resolved_bls', return_value=menu(host.state)), \
                patch.object(owner, 'stored_login') as login, self.assertRaisesRegex(owner.Stop, GUARDED):
            run(tools, 'update')
        login.assert_not_called()


class RepeatGuardTest(unittest.TestCase):
    @contextlib.contextmanager
    def machine(self):
        with laptop(listed((R21, R13, 'S'), R21), H30) as (tools, host, store), \
                patch.object(owner, 'finalizer_masks', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            host.wheel = True
            yield tools, host, store

    def refuses(self, tools, host, message=GUARDED):
        state, offset = copy.deepcopy(host.state), len(host.trace)
        with patch.object(owner, 'stored_login') as login, self.assertRaisesRegex(owner.Stop, message):
            run(tools, 'update')
        login.assert_not_called()
        self.assertEqual(host.state, state)
        self.assertFalse(any(t.get('script') == 'verify' or t.get('mutation') for t in host.trace[offset:]))

    def test_check_or_update_itself_finds_the_failure_before_login_and_verification(self):
        for finder in ('check', 'update'):
            with self.subTest(finder=finder), self.machine() as (tools, host, store):
                run(tools, 'update')
                first = journal(store)['change']
                again(tools, host)
                if finder == 'check':
                    run(tools, finder)
                self.refuses(tools, host)
                self.assertEqual((journal(store), shown()['change'], archived(store)), (None, first, ['not-applied']))

    def test_previous_and_forward_leave_the_failure_unanswered(self):
        with self.machine() as (tools, host, store):
            updated_then(power_off=True)(tools, host)
            run(tools, 'previous')
            restart(tools, host)
            self.refuses(tools, host)
            run(tools, 'forward')
            restart(tools, host)
            self.refuses(tools, host)
            self.assertEqual(archived(store), ['confirmed', 'not-applied'])

    def test_each_help_answer_allows_one_attempt_even_when_the_clock_goes_back(self):
        with self.machine() as (tools, host, store), LatestTest().clock(datetime.timedelta(milliseconds=1)) as now:
            run(tools, 'update')
            first = journal(store)['change']
            again(tools, host)
            run(tools, 'check')
            now[0] -= datetime.timedelta(hours=1)
            run(tools, 'update', True)
            second = journal(store)
            self.assertEqual(second['again'], [first])
            again(tools, host)
            self.refuses(tools, host)
            run(tools, 'update', True)
            self.assertEqual(journal(store)['again'], [second['change']])

    def test_clean_stop_with_or_without_help_allows_an_ordinary_update(self):
        for repeat in (False, True):
            with self.subTest(repeat=repeat), self.machine() as (tools, host, store):
                expected = []
                if repeat:
                    run(tools, 'update')
                    expected = [journal(store)['change']]
                    again(tools, host)
                host.interrupt = ('update', 'after')
                with self.assertRaisesRegex(owner.Stop, 'was stopped safely'):
                    run(tools, 'update', repeat)
                receipt, = store.glob('*-outcome-stopped-not-applied.json')
                self.assertEqual(json.loads(receipt.read_text()).get('again', []), expected)
                run(tools, 'update')
                self.assertEqual(journal(store)['status'], 'recorded')

    def test_old_archive_name_and_a_corrupt_archive_can_both_be_answered(self):
        with self.machine() as (tools, host, store):
            run(tools, 'update')
            change = journal(store)['change']
            again(tools, host)
            run(tools, 'check')
            (path, value), = filed(store, change)
            old = path.with_name('20261202T120000.000000Z-outcome-not-applied.json')
            del value['closed'], value['change']
            old.write_text(json.dumps(value))
            path.unlink()
            self.refuses(tools, host)
            bad = store / '20261202T130000.000000Z-outcome-confirmed.json'
            bad.write_text('{')
            run(tools, 'check')
            self.refuses(tools, host, bad.name)
            with writes(1), self.assertRaises(PowerCut):
                run(tools, 'update', True)
            open_repeat = journal(store)
            self.assertEqual(open_repeat['again'], sorted([OldJournalTest.expected_id({k: v for k, v in value.items() if k != 'finish'}), bad.name]))
            run(tools, 'update')  # the open journal already answers both after a cut at B2
            self.assertEqual((journal(store)['change'], journal(store)['again']), (open_repeat['change'], open_repeat['again']))

    def test_failure_for_another_digest_does_not_need_help(self):
        with laptop(listed((R13, 'S'), R13), H21) as (tools, host, store), patch.object(owner, 'finalizer_masks', return_value=[]):
            updated_then(power_off=True)(tools, host)
            run(tools, 'check')
            tools.release['reference'] = R30
            tools._lineage = base.history(H30)
            run(tools, 'update')
            self.assertEqual(journal(store)['reference'], R30)
            self.assertNotIn('again', journal(store))

    def test_bad_status_and_nontext_legacy_reference_can_both_be_answered(self):
        for damage in ('closing status', 'legacy reference'):
            with self.subTest(damage=damage), self.machine() as (tools, host, store):
                updated_then(power_off=True)(tools, host)
                run(tools, 'check')
                bad, = store.glob('*-outcome-not-applied.json')
                value = json.loads(bad.read_text())
                if damage == 'closing status':
                    value['closed']['status'] = 'not-appliee'
                else:
                    value = dict(status='recorded', kind='update', boot=value['boot'], before=value['before'],
                                 reference=None)
                bad.write_text(json.dumps(value))
                self.refuses(tools, host, bad.name)
                run(tools, 'update', True)
                self.assertEqual(journal(store)['again'], [bad.name])
                self.assertEqual(json.loads(bad.read_text()), value)

    def test_a_named_unreadable_archive_stays_answered_after_a_tools_release_change(self):
        with laptop(listed((R13, 'S'), R13), H21) as (tools, host, store), \
                patch.object(owner, 'finalizer_masks', return_value=[]):
            bad = store / '20261202T130000.000000Z-outcome-confirmed.json'
            bad.write_text('{')
            self.refuses(tools, host, bad.name)
            run(tools, 'update', True)
            self.assertEqual(journal(store)['again'], [bad.name])
            restart(tools, host)
            host.wheel = True
            run(tools, 'check')
            tools.release['reference'] = R30
            tools._lineage = base.history(H30)
            run(tools, 'update')
            self.assertNotIn('again', journal(store))
            self.assertEqual(bad.read_text(), '{')

    def test_main_accepts_only_update_again_and_checks_the_same_preflight(self):
        with base.LockTest().entry(base.pair()) as (tools, host, store, command), \
                patch.object(owner, 'finalizer_masks', return_value=[]), patch.object(owner, 'refusal_record') as refused:
            command('update')
            change = journal(store)['change']
            again(tools, host)
            for argv in (('update', 'besides'), ('update', 'again', 'again'), ('check', 'again')):
                with self.subTest(argv=argv), self.assertRaisesRegex(owner.Stop, 'Unexpected arguments'):
                    command(*argv)
                self.assertEqual(refused.call_args.args[1]['command'], [argv[0]])
            with self.assertRaisesRegex(owner.Stop, GUARDED):
                command('update')
            with patch.object(owner.Tools, 'may_stage', side_effect=owner.Stop('preflight safeguard')), \
                    self.assertRaisesRegex(owner.Stop, 'preflight safeguard'):
                command('update', 'again')
            self.assertIn('PASS update again', command('update', 'again'))
            self.assertEqual(journal(store)['again'], [change])


class FinishTest(unittest.TestCase):
    FAILED = 'LoadState=loaded\nActiveState=failed\nResult=exit-code\n'
    MISSING = 'LoadState=not-found\nActiveState=inactive\nResult=success\n'
    COMPLETE = 'Finalized deployment\nCleanup complete\n'
    CURRENT_LOG = ('journalctl', '-b', '0', '-u', 'ostree-boot-complete.service', '--no-pager', '--output=cat')

    @contextlib.contextmanager
    def readings(self, host, unit, log='', current_log=''):
        read, status, commands = host.read, host.json, []

        def finish(*args, **kwargs):
            commands.append(args)
            if args == base.BOOT_COMPLETE:
                result = unit[0]
            elif args == self.CURRENT_LOG:
                result = current_log
            elif args[:2] == ('journalctl', '-b'):
                result = log if log is not None else owner.Stop('Read failed: unknown boot (exit 1)')
            else:
                return read(*args, **kwargs)
            if isinstance(result, BaseException):
                raise result
            return result
        def deployments(*args):
            if args[0] in ('rpm-ostree', 'bootc'):
                commands.append(args)
            return status(*args)

        with patch.object(host, 'read', side_effect=finish), patch.object(host, 'json', side_effect=deployments):
            yield commands

    def test_skipped_missing_and_missing_logs_are_recorded_and_allow_confirmation(self):
        cases = ((base.SKIPPED, self.COMPLETE, 'clean', 'complete'), (self.MISSING, self.COMPLETE, 'unknown', 'complete'),
                 (base.SKIPPED, '-- No entries --\n', 'clean', 'no-log'), (base.SKIPPED, None, 'clean', 'no-log'),
                 ('  LoadState = loaded \n ActiveState = inactive \n Result = success \n', '', 'clean', 'no-log'),
                 (base.SKIPPED.replace('success', 'odd-result'), '', 'unknown', 'no-log'))
        scenario = SCENARIOS['check confirms an update']
        for unit, log, complete, finalizer in cases:
            with self.subTest(complete=complete, log=log), scenario.opened(AfterUpdateTest.boot) as (tools, host, store), \
                    self.readings(host, [unit], log) as commands:
                first = journal(store)
                self.assertIn('Update to ' + R30 + ' confirmed after the restart', run(tools, 'check'))
                assert_boot = '00000001000040008000000000000000'
                self.assertIn(('journalctl', '-b', assert_boot, '-u', 'ostree-finalize-staged.service', '-u',
                               'bootc-finalize-staged.service', '--no-pager', '--output=cat'), commands)
                (path, value), = filed(store, first['change'])
                self.assertEqual(value['finish'], dict(boot_complete=complete, finalizer=finalizer, text='', boot=AfterUpdateTest.boot('boot-2')))
                self.assertEqual((value['closed']['status'], shown()['finish']), ('confirmed', value['finish']))

    def test_a_known_failure_with_whitespace_is_saved_even_when_the_unit_is_inactive(self):
        with SCENARIOS['check confirms an update'].opened() as (tools, host, store), \
                self.readings(host, [base.SKIPPED.replace('success', ' timeout ')]), \
                self.assertRaisesRegex(owner.Stop, r'reported an error: .* \(timeout\)'):
            run(tools, 'check')

    def test_the_first_save_precedes_a_deployment_read_failure_or_disagreement(self):
        for problem in ('read', 'disagreement'):
            with self.subTest(problem=problem), SCENARIOS['check confirms an update'].opened() as (tools, host, store):
                before, read = copy.deepcopy(host.state), host.json

                def deploy(*command):
                    if command[0] == 'rpm-ostree':
                        self.assertEqual((journal(store).get('finish') or {}).get('boot_complete'), 'failed')
                        if problem == 'read':
                            raise owner.Stop('deployment read failed')
                    if command[0] == 'bootc' and problem == 'disagreement':
                        different = copy.deepcopy(read(*command))
                        different['status']['booted']['ostree']['deploySerial'] += 10
                        return different
                    return read(*command)

                with self.readings(host, [self.FAILED]), patch.object(host, 'json', side_effect=deploy), \
                        self.assertRaisesRegex(owner.Stop, 'deployment read failed|identity disagreement'):
                    run(tools, 'check')
                evidence = journal(store)['finish']
                self.assertEqual((evidence['boot_complete'], host.state, archived(store)), ('failed', before, []))
                restart(tools, host)
                run(tools, 'check')
                self.assertEqual((archived(store), shown()['finish']), ([FINISH_ERROR], evidence))

    def test_a_cut_during_the_log_read_keeps_the_error_saved_before_it(self):
        with SCENARIOS['check confirms an update'].opened() as (tools, host, store):
            with self.readings(host, [self.FAILED], PowerCut('log read')), \
                    self.assertRaisesRegex(PowerCut, 'log read'):
                run(tools, 'title')
            evidence = journal(store)['finish']
            self.assertEqual((evidence['boot_complete'], evidence['finalizer'], archived(store)), ('failed', 'no-log', []))
            restart(tools, host)
            run(tools, 'check')
            self.assertEqual((archived(store), shown()['finish']), ([FINISH_ERROR], evidence))

    def test_missing_old_log_uses_current_boot_error_in_a_second_save(self):
        for old_log in (None, '', '-- No entries --\n'):
            with self.subTest(old_log=old_log), SCENARIOS['check confirms an update'].opened() as (tools, host, store):
                with self.readings(host, [self.FAILED], old_log, '  Could not write the boot entries \n') as commands, \
                        writes() as made, self.assertRaisesRegex(owner.Stop, 'Could not write the boot entries'):
                    run(tools, 'title')
                self.assertEqual(commands.count(self.CURRENT_LOG), 1)
                self.assertEqual(made[:2], ['recorded', 'recorded'])
                finish = journal(store)['finish']
                self.assertEqual((finish['finalizer'], finish['text']),
                                 ('no-log', 'ostree-boot-complete.service (exit-code) Could not write the boot entries'))

    def test_failure_survives_an_early_check_stop_and_is_confirmed_only_with_error(self):
        with SCENARIOS['check confirms an update'].opened() as (tools, host, store):
            unit = [self.FAILED]
            with self.readings(host, unit, 'error: ' + 'x' * 600):
                with patch.object(tools, 'processes', return_value=[{'excluded_as_daemon': False}]), \
                        self.assertRaisesRegex(owner.Stop, 'client active'):
                    run(tools, 'check')
                failed = journal(store)
                self.assertEqual(failed['finish']['boot_complete'], 'failed')
                with patch.object(tools, 'keyboard', side_effect=owner.Stop('keyboard check refused')), \
                        self.assertRaisesRegex(owner.Stop, 'keyboard check refused'):
                    run(tools, 'check')
                self.assertEqual(journal(store), failed)
                evidence = failed['finish']
                self.assertEqual((evidence['boot_complete'], evidence['finalizer'], len(evidence['text'])), ('failed', 'incomplete', 500))
                self.assertEqual((archived(store), shown()['status'], shown()['finish']), ([], 'open', evidence))
                with self.assertRaisesRegex(owner.Stop, 'finishing it at the last shutdown reported an error'):
                    run(tools, 'check')
                unit[0] = base.SKIPPED  # the error is still sticky in the same start
                with self.assertRaisesRegex(owner.Stop, 'The update to ' + R30 + ' runs, but finishing it at the last shutdown reported an error: .*; get help'):
                    run(tools, 'title')
                self.assertEqual((tools.load('title')['state'], journal(store)), (host.state, failed))
                run(tools, 'reboot')
                restart(tools, host)
                lines = run(tools, 'check')
                self.assertFalse(any('confirmed after the restart' in line for line in lines))
                self.assertEqual((archived(store), shown()['finish'], shown()['status']), ([FINISH_ERROR], evidence, FINISH_ERROR))

    def test_previous_as_next_change_files_the_failed_update_and_still_works(self):
        with SCENARIOS['check confirms an update'].opened() as (tools, host, store), self.readings(host, [self.FAILED]):
            run(tools, 'previous')  # the first command in the start with an error
            self.assertEqual((roles(host), journal(store)['word'], archived(store)), (([R21, R30, 'S'], R30), 'previous', [FINISH_ERROR]))
            prior, = store.glob('*-outcome-' + FINISH_ERROR + '.json')
            value = json.loads(prior.read_text())
            self.assertEqual(value['closed']['finish'], value['finish'])
            self.assertEqual((value['finish']['boot_complete'], value['finish']['finalizer']), ('failed', 'no-log'))

    def test_finish_evidence_survives_a_cut_before_the_public_copy_and_a_boot_menu_choice(self):
        with RepeatGuardTest().machine() as (tools, host, store):
            updated_then(choice=1)(tools, host)
            with self.readings(host, [self.FAILED]), writes(1), self.assertRaisesRegex(PowerCut, '^recorded$'):
                run(tools, 'title')
            saved = journal(store)['finish']
            self.assertEqual((saved['boot_complete'], shown()['finish']), ('failed', None))
            with self.readings(host, [base.SKIPPED]):
                lines = run(tools, 'title')
                self.assertIn('Update to ' + R30 + ' is in place and has not started yet', lines)
                self.assertEqual(shown()['finish'], saved)
                restart(tools, host)
                run(tools, 'check')
            self.assertEqual((archived(store), shown()['finish']), ([FINISH_ERROR], saved))

    def test_a_failed_finish_with_the_old_list_is_not_applied_with_evidence(self):
        with SCENARIOS['an update lost at the shutdown'].opened() as (tools, host, store), \
                self.readings(host, [self.FAILED], 'error: could not finalize'):
            run(tools, 'check')
            self.assertEqual((archived(store), shown()['status'], shown()['finish']['boot_complete']), (['not-applied'], 'not-applied', 'failed'))
            self.assertIn('could not finalize', shown()['finish']['text'])

    def test_fixed_table_for_a_change_running_newest_older_and_stock(self):
        callers = ('check', 'title', 'records', 'update', 'previous', 'forward', 'recover', 'keep-stock', 'reboot')
        cases = (('newest', 'forward', (R13, R21, 'S'), R13), ('older', 'previous', (R21, R13, 'S'), R21),
                 ('stock', 'recover', (R21, R13, 'S'), R21))
        for (role, change, order, running) in cases:
            for word in callers:
                outcomes = []
                for unit in (base.SKIPPED, self.FAILED):
                    with self.subTest(role=role, word=word, unit=unit), laptop(listed(order, running)) as (tools, host, store), \
                            self.readings(host, [unit]) as commands:
                        run(tools, change)
                        restart(tools, host)
                        host.wheel = role == 'newest'
                        script = host.script
                        host.script = lambda text, name, *args: '' if name == 'stock-session' else script(text, name, *args)
                        error = ''
                        try:
                            run(tools, 'recover', True) if word == 'keep-stock' else run(tools, word)
                        except owner.Stop as exc:
                            error = str(exc)
                        self.assertFalse(any(c[:2] == ('journalctl', '-b') for c in commands))
                        if word in ('check', 'title', 'records'):
                            self.assertEqual(tools.load('title')['state'], host.state)
                            if unit == self.FAILED:
                                self.assertIn('finishing it at the last shutdown reported an error', error)
                                self.assertEqual((journal(store)['finish']['boot_complete'], archived(store)), ('failed', []))
                            else:
                                self.assertEqual((error, archived(store)), ('', ['confirmed']))
                        else:
                            outcomes.append((error, roles(host), host.changes))
                if outcomes:
                    self.assertEqual(*outcomes)

    def test_unit_stop_and_log_timeout_leave_each_list_reading_word_and_way_back_available(self):
        routes = (
            (0, ('check', 'title', 'records', 'update', ('update', True), 'previous', 'forward', 'recover', 'reboot',
                 'prepare', 'login', 'verify', 'switch', ('layout', 'begin', 'us'))),
            (1, ('previous', 'forward', 'recover')),
            (2, ('previous', 'forward', ('recover', True))),
        )
        for choice, words in routes:
            for word in words:
                args = (word,) if isinstance(word, str) else word
                outcomes = []
                for fault in ('none', 'unit', 'log'):
                    with self.subTest(choice=choice, word=args, fault=fault), \
                            laptop(listed((R21, R13, 'S'), R21), H30, host_class=KeyboardMachine) as (tools, host, store), \
                            keyboard_sessions(tools, host), patch.object(owner, 'finalizer_masks', return_value=[]), \
                            LatestTest().clock(datetime.timedelta(milliseconds=1)), contextlib.redirect_stdout(io.StringIO()):
                        updated_then(choice)(tools, host)
                        host.settings.setdefault(identity(host.running()), dict(base.DE))
                        if word == 'reboot':
                            tools.save('title', dict(tools.load('title'), state=host.state, bls=menu(host.state)))
                        unit = owner.Stop('unit read refused') if fault == 'unit' else base.SKIPPED
                        log = subprocess.TimeoutExpired('journalctl', 30) if fault == 'log' else ''
                        with self.readings(host, [unit], log) as commands:
                            try:
                                lines, error = run(tools, *args), ''
                            except owner.Stop as exc:
                                lines, error = [], str(exc)
                        self.assertEqual(commands[0], base.BOOT_COMPLETE)
                        self.assertTrue(any(c[0] == 'journalctl' for c in commands))
                        outcomes.append((lines, error, roles(host), host.changes, archived(store)))
                self.assertEqual(len(outcomes), 3)
                self.assertEqual(outcomes[1:], outcomes[:1] * 2)

    def test_layout_finish_and_abandon_work_with_failed_unit_and_unavailable_reads(self):
        for action in ('finish', 'abandon'):
            timeout = subprocess.TimeoutExpired('journalctl', 30)
            for unit, log, diagnostic in ((self.FAILED, 'error: finalizer', 'error: finalizer'),
                                          (owner.Stop('unit read refused'), '', ''),
                                          (self.FAILED, timeout, 'ostree-boot-complete.service (exit-code)')):
                with self.subTest(action=action, unit=unit, log=log), \
                        laptop(listed((R21, R13, 'S'), R21), H30, host_class=KeyboardMachine) as (tools, host, store), \
                        keyboard_sessions(tools, host) as current, patch.object(owner, 'finalizer_masks', return_value=[]), \
                        contextlib.redirect_stdout(io.StringIO()):
                    updated_then()(tools, host)
                    host.settings[identity(host.running())] = dict(base.DE)
                    current[0]['boot'] = tools.boot[0]
                    run(tools, 'layout', 'begin', 'us')
                    original = current[0]
                    current[0] = dict(original, tty='tty4', session='fresh', started_us=tools.load('layout-pending')['began_us'] + 1)
                    if action == 'finish':
                        run(tools, 'layout', 'proof')
                        current[0] = original
                    with self.readings(host, [unit], log, current_log=log) as commands:
                        lines = run(tools, 'layout', action)
                    self.assertIn(base.BOOT_COMPLETE, commands)
                    self.assertFalse((store / 'layout-pending.json').exists())
                    self.assertEqual(host.loaded, 'us' if action == 'finish' else 'de')
                    self.assertEqual(host.keyboard()['VConsoleKeymap'], host.loaded)
                    if diagnostic:
                        self.assertTrue(any(diagnostic in line for line in lines), lines)
                        self.assertEqual((journal(store)['finish']['boot_complete'], archived(store)), ('failed', []))
                    else:
                        self.assertEqual(archived(store), ['confirmed'])


class ExportTest(unittest.TestCase):
    """F7: the readable files lie outside what an export copies, so a stick that was used before takes the next one."""

    def test_a_stick_used_before_takes_an_export_after_a_closed_change(self):
        media = common.module('media')
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store), tempfile.TemporaryDirectory(dir=ROOT / 'os/tests') as directory:
            root = pathlib.Path(directory)
            usb, mount = root / 'usb', root / 'mount'
            usb.mkdir(); mount.mkdir()
            fingerprint = common.fixture_bundle(usb / 'ares-tools')

            class Stick:
                where = None

                def json(self, *args):
                    return dict(blockdevices=[dict(path='/dev/SYNTHETIC', type='disk', tran='usb', rm=True, mountpoints=[None], children=[dict(
                        path='/dev/SYNTHETIC1', type='part', label='ARESTOOLS', fstype='exfat', uuid='synthetic', mountpoints=[self.where])])])

                def mutate(self, *args):
                    if args[0] == 'mount':
                        mount.rmdir(); usb.rename(mount); self.where = str(mount)
                    elif args[0] == 'umount':
                        mount.rename(usb); mount.mkdir(); self.where = None
                    else:
                        assert args[0] == 'sync', args
            stick = Stick()

            def export():
                with patch.object(media, 'MOUNT', mount):
                    self.assertEqual(media.export(stick, store, [fingerprint], owner.checked_bundle, owner.require)[-1].split(';')[0], 'SAFE TO REMOVE ARESTOOLS')
                return {p.name for p in (usb / 'ares-records').iterdir()}
            # An archive as version 7 named it, without an id: it is exported like every other.
            earlier = '20261120T120000.000000Z-outcome-confirmed'
            tools.save(earlier, dict(schema='change1', word='update'))
            run(tools, 'previous')
            self.assertLessEqual({'outcome-pending.json', 'last-change.json', earlier + '.json'}, export())
            restart(tools, host)
            with writes(5), self.assertRaisesRegex(PowerCut, '^K1 confirmed$'):
                run(tools, 'title')
            self.assertIn('closed', journal(store))
            export()
            run(tools, 'title')
            change = latest(store)['change']
            names = {name.split('Z-', 1)[1] for name in export() if '-outcome-' in name}
            self.assertEqual(names, {'outcome-confirmed.json', change + '-outcome-confirmed.json'})
            run(tools, 'forward')  # another change and another export on the same stick
            names = export()
            self.assertEqual(json.loads((usb / 'ares-records/last-change.json').read_text()), latest(store))
            self.assertNotEqual(latest(store)['change'], change)
            self.assertFalse([name for name in names if name in ('outcome.json', 'health.json')])


if __name__ == '__main__':
    unittest.main()
