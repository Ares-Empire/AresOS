"""B370, step 2 (F1): how each change ended is kept, and ares can read it.

The private journal decides everything. Closing a change is one save of the journal (K1), the
readable copy, and the rename of the journal to its archive (K2). Here every write is cut, for
every way a change can end, over the modelled machine of test_owner_update (a library here:
nothing of that module runs). A cut is a power loss: the next command is a new start.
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
from test_ways_back import R13, R21, R30, H21, H30, archived, journal, laptop, listed, restart, roles, row
from test_ways_back_compatibility import blob as version_2_blob, version2
from ways_back_keyboard import PowerCut

ROOT, owner, common = base.ROOT, base.owner, base.common
VERSION_7 = 'c9d9a57f'  # the merge commit whose payload is tools version 7, the laptop's since 2026-12-02
FIELDS = ['schema', 'change', 'word', 'reference', 'digest', 'status', 'made_in', 'boot', 'time', 'finish']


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


def shown():
    """outcome.json as any user reads it, or None."""
    path = owner.CHANGES / 'outcome.json'
    return json.loads(path.read_text()) if path.exists() else None


def filed(store, change):
    """The archives that carry this change's id."""
    found = [(path, json.loads(path.read_text())) for path in store.glob('*-outcome-*.json')]
    return [(path, value) for path, value in found if value.get('change') == change]


def run(tools, word, *arguments):
    """One command as the laptop runs it: nothing of an earlier command is left in memory."""
    tools.notes, tools.filed, tools.unpublished = [], None, None
    return getattr(tools, word)(*arguments)


@contextlib.contextmanager
def writes(stop=None):
    """Every write of the title, the journal, the readable copy and the archive, in order; stop cuts the power after one."""
    seen = []
    save, replace = owner.Tools.save, pathlib.Path.replace

    def after(label):
        seen.append(label)
        if stop == len(seen):
            raise PowerCut(label)

    def saved(tools, name, value, *mode):
        save(tools, name, value, *mode)
        if tools.store == owner.CHANGES:
            after('copy ' + value['status'])
        elif name == 'title':
            after('K0')
        elif name == owner.OUTCOME:
            after('K1 ' + value['closed']['status'] if 'closed' in value else 'B2' if value['status'] == 'intent' else 'recorded')

    def moved(path, target):
        result = replace(path, target)
        if path.name == owner.OUTCOME + '.json':
            after('K2')
        return result
    with patch.object(owner.Tools, 'save', saved), patch.object(pathlib.Path, 'replace', moved):
        yield seen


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
    def opened(self):
        """The change is open and its closing command comes next."""
        with laptop(self.state(), self.known) as (tools, host, store), \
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
        self.assertTrue(path.name.endswith('-outcome-' + scenario.status + '.json'), path.name)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(list(value['closed']), ['status', 'boot', 'time', 'finish'])
        self.assertEqual((value['closed']['status'], value['closed']['boot'], value['closed']['finish']), (scenario.status, scenario.boot, None))
        self.assertEqual(owner.journalled(value)['boot'], scenario.made_in)
        return value

    def copied(self, scenario, value):
        """The readable copy says the same as the closed journal."""
        found = shown()
        self.assertEqual(list(found), FIELDS)
        meant = owner.journalled(value)
        self.assertEqual(found, dict(schema='aresos-change1', change=value['change'], word=scenario.word, reference=meant['reference'],
            digest=meant['digest'], status=scenario.status, made_in=scenario.made_in, boot=scenario.boot,
            time=value['closed']['time'], finish=None))

    def test_every_closing_path_leaves_its_status_id_and_boots(self):
        seen = set()
        for name, scenario in SCENARIOS.items():
            with self.subTest(name), scenario.opened() as (tools, host, store):
                begun = shown()
                if begun is not None:
                    self.assertEqual((begun['status'], begun['boot'], begun['made_in']), ('open', 'boot-1', 'boot-1'))
                    self.assertRegex(begun['change'], '^[0-9a-f]{32}$')
                    self.assertEqual(begun['change'], journal(store)['change'])
                with writes() as made:
                    scenario.closing(tools, host)
                self.assertIsNone(tools.unpublished)
                change, = {value['change'] for path in store.glob('*-outcome-*.json') for value in [json.loads(path.read_text())]}
                self.assertEqual(change, begun['change'] if begun else change)
                value = self.closed(store, scenario, change)
                seen.add(scenario.status)
                left = journal(store)
                # K1, the copy, K2: next to each other, and after the title where title closes (K0).
                at = made.index('K1 ' + scenario.status)
                self.assertEqual(made[at:at + 3], ['K1 ' + scenario.status, 'copy ' + scenario.status, 'K2'])
                if name.startswith(('title', 'check', 'records')):
                    self.assertEqual(made[:at], ['K0'])
                if left is None:
                    self.copied(scenario, value)
                    continue
                # A new change took its place: another id, its journal, then the copy shows it as open.
                self.assertNotEqual(left['change'], change)
                self.assertEqual(made[at + 3:at + 5], ['B2', 'copy open'])
                self.assertEqual((shown()['change'], shown()['status'], shown()['word']), (left['change'], 'open', left['word']))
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
                    self.assertEqual(half, made[stop - 1].startswith(('K1', 'copy ' + scenario.status)))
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
                        self.assertEqual(after, (['copy ' + scenario.status] if made[stop - 1].startswith('K1') else []) + ['K2', 'K0'])
                    if begun is None:
                        self.assertIsNone(journal(store))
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
        self.assertEqual(made, ['K1 ' + status, 'copy ' + status, 'K2', 'B2', 'copy open', 'recorded', 'K0'])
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
                    self.assertEqual((shown()['change'], shown()['status']), (change, status))  # the older change is still shown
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
                    self.assertEqual(sum(line.startswith('Last change: update to ' + R30 + ': not-applied, written ') for line in lines), 1)
                self.assertEqual(sorted(archived(store)), [status, 'not-applied'])

    def test_an_interrupted_staging_that_goes_on_in_the_same_boot_is_the_same_change(self):
        with laptop(listed((R21, R13, 'S'), R21), H30) as (tools, host, store), \
                patch.object(owner, 'finalizer_masks', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            host.wheel = True
            with writes(1), self.assertRaises(PowerCut):  # killed after B2, in the same boot
                run(tools, 'update')
            first = journal(store)
            # What the repeat guard will write there (step 3) stays with the change.
            tools.save(owner.OUTCOME, dict(first, again=['a' * 32]))
            with writes() as made:
                run(tools, 'update')
            self.assertEqual(made[:2], ['copy open', 'B2'])
            self.assertEqual(made[2:], ['recorded', 'K0'])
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
            for stop in [None, *range(1, first + 4)]:
                with self.subTest(name, cut=stop and made[stop - 1]), self.written(word, status, then) as (tools, host, store):
                    stored = journal(store)
                    if stop is None:
                        run(tools, closer)
                    else:
                        with writes(stop), self.assertRaises(PowerCut):
                            run(tools, closer)
                        if stop <= first:
                            self.assertIsNone(shown())  # version 7 wrote none, and an open change without an id shows none
                        if stop > first and journal(store) is not None:
                            self.assertEqual(journal(store)['closed']['status'], ending)
                        # The same running system again, and the same word.
                        restart(tools, host, next(i for i, d in enumerate(host.state['rpm']['deployments']) if d['booted']))
                        run(tools, closer)
                    closed = [json.loads(p.read_text()) for p in store.glob('*-outcome-*.json')]
                    old, = [v for v in closed if str(v.get('change')).startswith('old-')]
                    # An intent whose change is in place is recorded first, as before; the id follows from what is stored then.
                    if status == 'intent' and ending == 'confirmed':
                        stored = {k: v for k, v in old.items() if k not in ('change', 'closed', 'confirmed_state')}
                        self.assertEqual((stored['status'], stored['boot']), ('recorded', 'boot-1'))
                    self.assertEqual(old['change'], self.expected_id(stored))
                    # Cut before K1 nothing was decided: the status is then what the list says after the new start.
                    if stop is None or stop > first:
                        self.assertEqual((old['closed']['status'], shown() is not None), (ending, True))
                    if journal(store) is None:
                        self.assertEqual((shown()['change'], shown()['status'], shown()['made_in']), (old['change'], old['closed']['status'], 'boot-1'))

    def test_an_open_version_7_change_shows_no_copy_and_the_finish_field_does_not_move_its_id(self):
        with self.written('rollback', 'recorded', None) as (tools, host, store):
            lines = run(tools, 'title')
            self.assertIsNone(shown())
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
                for stop in (None, 'K1', 'copy', 'K2') if ending else (None,):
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
                            self.assertEqual((archived(store), shown()), ([], None))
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
                        self.assertEqual((shown()['change'], shown()['status'], shown()['word'], shown()['reference'], shown()['digest'], shown()['made_in']),
                                         (value['change'], ending, kind, R21 if kind == 'update' else R13,
                                          (R21 if kind == 'update' else R13).split('@')[1], 'boot-1'))

    @staticmethod
    def order(status, ending):
        """The writes of the title that closes a version 2 journal."""
        close = ['K1', 'copy', 'K2']
        if ending == 'not-applied':
            return [*close, 'K0']
        return [*(['recorded'] if status == 'intent' else []), 'K0', *close]


class FailedWriteTest(unittest.TestCase):
    """A full disk at K1 and at the copy."""

    @contextlib.contextmanager
    def full(self, where):
        save = owner.Tools.save

        def failing(tools, name, value, *mode):
            if where == 'copy' and tools.store == owner.CHANGES or where == 'K1' and name == owner.OUTCOME and 'closed' in value:
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
            return save(tools, name, value, *mode)
        with patch.object(owner.Tools, 'save', failing):
            yield

    def test_a_failed_k1_closes_nothing_and_the_next_command_closes_it(self):
        for name, scenario in SCENARIOS.items():
            with self.subTest(name), scenario.opened() as (tools, host, store):
                with self.full('K1'):
                    try:
                        stopped = scenario.closing(tools, host)
                    except OSError as error:
                        stopped = error
                self.assertIsInstance(stopped, (OSError, owner.Stop))
                self.assertEqual((archived(store), shown()['status']), ([], 'open'))
                self.assertNotIn('closed', journal(store))
                change = journal(store)['change']
                if scenario.status == 'stopped-not-applied':
                    # The stop routine says that it did not finish, and that nothing may restart.
                    self.assertIn('stopping it did not finish: records: OSError', str(stopped))
                    self.assertIn('Do not reboot', str(stopped))
                if scenario.status != 'refused-before-change':  # its drifted list matches neither side: Help's, as before
                    restart(tools, host, next(i for i, d in enumerate(host.state['rpm']['deployments']) if d['booted']))
                    run(tools, 'title')
                    self.assertEqual(shown()['change'], change)

    def test_a_failed_copy_changes_nothing_in_the_journal_and_the_next_command_renews_it(self):
        for name, scenario in SCENARIOS.items():
            with self.subTest(name), scenario.opened() as (tools, host, store):
                before = shown()
                with self.full('copy'):
                    stopped = scenario.closing(tools, host)
                    self.assertIn('No space left on device', tools.unpublished)
                    self.assertEqual(sum('The readable copy of the change could not be written (OSError' in n for n in tools.notes), 1)
                    with self.assertRaisesRegex(owner.Stop, 'did its own work, but the readable copy of the change could not be written'):
                        tools.copied()
                self.assertEqual(scenario.stops, stopped is not None)
                self.assertEqual((archived(store), shown()), ([scenario.status], before))
                if journal(store) is not None:
                    continue  # a new change is open now: its own copy follows
                value, = [json.loads(p.read_text()) for p in store.glob('*-outcome-*.json')]
                run(tools, 'title')
                if before is not None:
                    # Found by its id, with the status, boot and time it was closed with.
                    self.assertEqual((shown()['change'], shown()['status'], shown()['time']),
                                     (value['change'], scenario.status, value['closed']['time']))

    def test_an_update_goes_on_without_its_copy_and_main_stops_after_the_work(self):
        with base.LockTest().entry(listed((R13, 'S'), R13)) as (tools, host, store, command), \
                patch.object(owner, 'finalizer_masks', return_value=[]):
            said, records = [], []
            with self.full('copy'), patch.object(owner, 'say', said.append), \
                    patch.object(owner, 'refusal_record', lambda host, result: records.append(copy.deepcopy(result))), \
                    self.assertRaises(owner.Stop) as caught:
                command('update')
            # The staging is made and recorded; the STOP comes after all its lines.
            self.assertEqual(host.changes, ['bootc switch --retain ' + R21])
            self.assertEqual(journal(store)['status'], 'recorded')
            self.assertIsNone(shown())
            self.assertRegex(str(caught.exception), 'The command did its own work, but the readable copy .*No space left on device.*; get help')
            record, = records
            self.assertEqual((record['status'], record['error']), ('stopped', str(caught.exception)))
            for lines in (said, record['result']):
                self.assertIn('Signed exact release staged ' + R21, lines)
                self.assertIn('Reboot only after saving this refreshed title; F12 then Linux', lines)
                self.assertEqual(sum('could not be written' in line for line in lines), 1)
            self.assertEqual(list(store.glob('*Z-update.json')), [])
            # The next command writes the copy and passes.
            self.assertIn('PASS check\n', command('check'))
            self.assertEqual((shown()['change'], shown()['status']), (journal(store)['change'], 'open'))

    def test_a_copy_that_works_at_the_end_is_enough(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
            with self.full('copy'):
                run(tools, 'previous')
            self.assertIsNotNone(tools.unpublished)
            tools.copied()
            self.assertEqual((tools.unpublished, shown()['status']), (None, 'open'))


class FolderTest(unittest.TestCase):
    """/var/lib/aresos-change: root's, readable for everyone, writable for nobody else."""

    def setUp(self):
        self.enterContext(common.kept_umask())
        os.umask(0o077)  # as main sets it

    def test_modes_are_explicit_under_mains_umask_and_a_private_folder_is_opened(self):
        for mode in (None, 0o700):  # missing, or cut between its creation and its mode
            with self.subTest(mode=mode), laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
                if mode is not None:
                    owner.CHANGES.mkdir(mode=mode)
                run(tools, 'previous')
                self.assertEqual(stat.S_IMODE(owner.CHANGES.lstat().st_mode), 0o755)
                self.assertEqual([p.name for p in owner.CHANGES.iterdir()], ['outcome.json'])
                self.assertEqual(stat.S_IMODE((owner.CHANGES / 'outcome.json').lstat().st_mode), 0o644)
                self.assertEqual(stat.S_IMODE((store / (owner.OUTCOME + '.json')).lstat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE((store / 'title.json').lstat().st_mode), 0o600)
                # No disk serial and no path of the owner's.
                self.assertFalse([word for word in ('TARGET', 'KEEP', '/home', '/dev/') if word in (owner.CHANGES / 'outcome.json').read_text()])

    def test_a_linked_foreign_or_writable_folder_is_refused_and_the_change_is_made_all_the_same(self):
        def linked():
            (owner.CHANGES.parent / 'elsewhere').mkdir(mode=0o755)
            owner.CHANGES.symlink_to(owner.CHANGES.parent / 'elsewhere')
        def file():
            owner.CHANGES.write_text('')
        def writable(mode):
            owner.CHANGES.mkdir()
            owner.CHANGES.chmod(mode)
        cases = {'linked': linked, 'dangling': lambda: owner.CHANGES.symlink_to('nowhere'), 'a file': file,
                 'group may write': lambda: writable(0o775), 'others may write': lambda: writable(0o757), 'foreign': lambda: writable(0o755)}
        for name, make in cases.items():
            with self.subTest(name), laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store), contextlib.ExitStack() as stack:
                make()
                before = owner.CHANGES.lstat()
                if name == 'foreign':
                    stack.enter_context(patch.object(owner.os, 'geteuid', return_value=os.geteuid() + 1))
                run(tools, 'previous')
                self.assertEqual((roles(host)[0][0], journal(store)['status']), (R13, 'recorded'))
                self.assertIn("is not root's own folder", tools.unpublished)
                with self.assertRaisesRegex(owner.Stop, "is not root's own folder"):
                    tools.copied()
                after = owner.CHANGES.lstat()
                self.assertEqual((before.st_mode, before.st_ino), (after.st_mode, after.st_ino))
                if owner.CHANGES.is_dir():
                    self.assertEqual(list(owner.CHANGES.iterdir()), [])
                # Closing does not depend on it either, and nothing is said from such a folder.
                restart(tools, host)
                self.assertFalse([line for line in run(tools, 'title') if line.startswith('Last change')])
                self.assertEqual((journal(store), archived(store)), (None, ['confirmed']))

    def test_a_copy_that_is_not_roots_own_file_is_neither_believed_nor_followed(self):
        def linked(path):
            path.rename(path.with_name('kept'))
            path.symlink_to('kept')
        cases = {'a link': linked, 'others may write': lambda path: path.chmod(0o666), 'cut short': lambda path: path.write_text('{'),
                 'another schema': lambda path: path.write_text(path.read_text().replace('aresos-change1', 'aresos-change9')),
                 'no date': lambda path: path.write_text(path.read_text().replace('"time": "', '"time": "x'))}
        for name, spoil in cases.items():
            with self.subTest(name), laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
                run(tools, 'previous')
                restart(tools, host)
                self.assertTrue([line for line in run(tools, 'title') if line.startswith('Last change')])
                path = owner.CHANGES / 'outcome.json'
                spoil(path)
                self.assertFalse([line for line in run(tools, 'title') if line.startswith('Last change')])
                kept = (path.with_name('kept').read_bytes()) if name == 'a link' else None
                run(tools, 'forward')  # the next change replaces it whole
                self.assertEqual((shown()['status'], path.is_symlink(), stat.S_IMODE(path.lstat().st_mode)), ('open', False, 0o644))
                self.assertEqual(kept, path.with_name('kept').read_bytes() if name == 'a link' else None)


class LookupTest(unittest.TestCase):
    """No journal, and the copy still shows an open change: its archive is found by the id, never by a date."""

    @contextlib.contextmanager
    def two_changes(self, minutes=-60):
        """A return confirmed at noon; then the clock jumps, and the next change is lost and filed without its copy."""
        clock = [datetime.datetime(2026, 12, 2, 12, 0, 0, tzinfo=datetime.timezone.utc)]

        class Clock(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                clock[0] += datetime.timedelta(milliseconds=1)
                return clock[0]
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store), \
                patch.object(owner, 'datetime', SimpleNamespace(datetime=Clock, timezone=datetime.timezone)):
            run(tools, 'previous')
            restart(tools, host)
            run(tools, 'title')
            first = shown()['change']
            clock[0] += datetime.timedelta(minutes=minutes)
            host.interrupt = ('start-next', 'before')
            with self.assertRaises(owner.Stop):
                run(tools, 'forward')
            second = journal(store)['change']
            with FailedWriteTest().full('copy'):
                run(tools, 'title')
            self.assertEqual((journal(store), shown()['change'], shown()['status']), (None, second, 'open'))
            yield tools, host, store, first, second

    def test_a_clock_that_jumps_back_an_hour_between_two_changes(self):
        with self.two_changes() as (tools, host, store, first, second):
            names = sorted(p.name for p in store.glob('*-outcome-*.json'))
            self.assertTrue(names[0].endswith('-not-applied.json') and names[1].endswith('-confirmed.json'), names)  # the older change files later
            lines = run(tools, 'title')
            self.assertEqual((shown()['change'], shown()['status'], shown()['time'][:13]), (second, 'not-applied', '2026-12-02T11'))
            self.assertIn('Last change: forward to ' + R21 + ': not-applied, written 2026-12-02 11:00 UTC', lines)

    def test_an_archive_that_cannot_be_read_gives_unknown_never_another_changes_status(self):
        def unreadable(path):
            path.write_text('{')
        def gone(path):
            path.unlink()
        def other(path):
            path.write_text('[1]')
        for name, spoil in (('cut short', unreadable), ('gone', gone), ('not a record', other)):
            with self.subTest(name), self.two_changes() as (tools, host, store, first, second):
                (path, value), = filed(store, second)
                raw = path.read_bytes()
                spoil(path)
                lines = run(tools, 'title')
                found = shown()
                self.assertEqual((found['change'], found['status'], found['word']), (second, 'unknown', 'forward'))
                self.assertTrue([line for line in lines if line.startswith('Last change: forward to ' + R21 + ': unknown, written ')])
                # Written once, not at every command; and right again when the archive can be read.
                with writes() as made:
                    run(tools, 'title')
                self.assertEqual((made, shown()), (['K0'], found))
                path.write_bytes(raw)
                run(tools, 'title')
                self.assertEqual((shown()['change'], shown()['status'], shown()['time']), (second, 'not-applied', value['closed']['time']))

    def test_the_line_is_left_out_while_a_journal_is_open_and_without_any_record(self):
        with laptop(listed((R21, R13, 'S'), R21)) as (tools, host, store):
            host.wheel = True  # release 21's record; release 13's says no
            for word in ('check', 'title', 'records'):
                self.assertFalse([line for line in run(tools, word) if line.startswith('Last change')])
            self.assertFalse(owner.CHANGES.exists())  # reading made nothing
            run(tools, 'previous')
            for word in ('check', 'title', 'records'):
                self.assertFalse([line for line in run(tools, word) if line.startswith('Last change')])
            restart(tools, host)
            host.wheel = False
            for word in ('check', 'title', 'records'):
                self.assertEqual(sum(line.startswith('Last change: return to ' + R13 + ': confirmed, written ') for line in run(tools, word)), 1)


class ToolsInstallTest(unittest.TestCase):
    """The install reads the journal with the new rules before publication and writes nothing then."""

    @contextlib.contextmanager
    def installation(self, form):
        """An older toolset and a change that did not happen: 'old' (a journal without an id), 'open' (with one, as
        from version 8 on), or 'closed' (a close that was cut after K1)."""
        harness = base.ToolsUpdateTest()
        harness.setUp()
        self.addCleanup(harness.doCleanups)
        with harness.installation(state=base.pair()) as (home, install, fingerprint, old, host):
            records = object.__new__(owner.Tools)
            records.store = home / 'records'
            keys = [list(owner.key(d)) for d in host.state['rpm']['deployments']]
            value = dict(schema='change1', word='rollback', status='intent', boot='boot-1', running=keys[0], before=keys, mode='reorder',
                         reference='example/stock', digest=owner.BASE, target=keys[1], intended=keys[::-1])
            if form != 'old':
                value = dict(value, change='c' * 32)
            if form == 'closed':
                value = dict(value, closed=dict(status='refused-before-change', boot='boot-1', time='2026-12-02T11:00:00Z', finish=None))
            records.save(owner.OUTCOME, value)
            with patch.object(owner, 'boot_id', return_value='boot-2'):
                yield home, install, fingerprint, old, host, value

    def test_the_preflight_neither_renames_nor_publishes_and_the_published_tools_do_both(self):
        for form in ('old', 'open', 'closed'):
            with self.subTest(form), self.installation(form) as (home, install, fingerprint, old, host, value):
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
                lines = install()
                ending = 'refused-before-change' if form == 'closed' else 'not-applied'
                self.assertEqual(lines[0], 'Tools updated from version 1 to ' + str(base.VERSION))
                self.assertEqual((archived(home / 'records'), shown()['status']), ([ending], ending))
                self.assertEqual(shown()['change'], OldJournalTest.expected_id(value) if form == 'old' else 'c' * 32)
                self.assertEqual(any('was not applied' in line for line in lines), form != 'closed')

    def test_a_copy_that_cannot_be_written_stops_the_install_only_after_it_is_complete(self):
        with self.installation('closed') as (home, install, fingerprint, old, host, value):
            owner.CHANGES.symlink_to(home)
            with self.assertRaisesRegex(owner.Stop, 'did its own work, but the readable copy'):
                install()
            self.assertEqual(json.loads((home / (owner.TOOLS_JOURNAL + '.json')).read_text())['phase'], 'complete')
            self.assertEqual(owner.entry_toolset(), 'tools-' + fingerprint)
            self.assertEqual(install()[0], 'Tools already installed; nothing changed')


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
            run(tools, 'previous')
            self.assertIn('outcome-pending.json', export())
            restart(tools, host)
            with writes(2), self.assertRaises(PowerCut):  # K0, K1: the journal says how it ended and is not filed yet
                run(tools, 'title')
            self.assertIn('closed', journal(store))
            export()
            run(tools, 'title')
            names = export()
            self.assertEqual([name.split('-outcome-')[1] for name in names if '-outcome-' in name], ['confirmed.json'])
            run(tools, 'forward')  # another change and another export on the same stick
            names = export()
            self.assertFalse([name for name in names if name in ('outcome.json', 'health.json')])


if __name__ == '__main__':
    unittest.main()
