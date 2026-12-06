"""Package 366: the native search's model (aresos_home/search.py), with no GTK and no helper."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / 'os/config/usr/lib/aresos-home'
CASES = ROOT / 'mod/src/test/resources/search-cases.json'
sys.path[:] = [str(MODULES), *(p for p in sys.path if p != str(MODULES))]

from aresos_home import search  # noqa: E402


def cases_catalogue(cases):
    """The pair HomeView hands over: the catalogue rows, and each house named as the catalogue names it, else by its
    short name (helper.py's _search_houses)."""
    programs = cases['catalogue']
    names = {program['id']: program['name'] for program in programs}
    houses = [dict(house, name=names.get(house['id'], house['short'])) for house in cases['home']]
    return programs, houses


def model(programs=None, houses=()):
    found = search.Search()
    if programs is not None:
        found.set_catalogue((programs, list(houses)))
    return found


def app(app_id, name, generic_name=None, keywords=()):
    return dict(id=app_id, name=name, generic_name=generic_name, keywords=list(keywords))


class RankingCasesTest(unittest.TestCase):
    def test_every_case_in_the_shared_file(self):
        cases = json.loads(CASES.read_text())
        self.assertGreaterEqual(len(cases['cases']), 20)
        found = model(*cases_catalogue(cases))
        for case in cases['cases']:
            with self.subTest(query=case['query'], why=case['why']):
                found.reset()
                found.add_text(case['query'])
                self.assertEqual(found.ranked, case['expected'])
                shown = (case['expected'] or [])[:search.MAX_ROWS]
                self.assertEqual([row['id'] for row in found.rows], shown)
                self.assertEqual(found.framed, shown[0] if shown else None)

    def test_the_file_covers_each_kind_and_the_tie_rules(self):
        """Guard the file's own claim: its hits hold each of the seven kinds, as the finder scores them."""
        from aresos_home import finder

        cases = json.loads(CASES.read_text())
        programs, houses = cases_catalogue(cases)
        by_id = finder.catalogue_index(programs, [dict(house, mine=True) for house in houses])
        kinds = {finder.score(by_id[app_id], finder.squeeze(case['query'].removeprefix('/')))
                 for case in cases['cases'] for app_id in case['expected'] or ()}
        self.assertEqual(kinds, set(range(1, 8)))


class ModelTest(unittest.TestCase):
    def test_world_rows_by_presentation_and_switch(self):
        labels = {'picture': 'Home style: Minecraft world', 'closed': 'Start the Minecraft world',
                  'memory': 'Start the Minecraft world anyway', None: None}
        for start, label in labels.items():
            for switched in (False, True):
                with self.subTest(start=start, switched=switched):
                    found = model([])
                    state = dict(style='picture' if start == 'picture' else 'minecraft', start=start, start_id=8)
                    found.set_world(state if switched else None, wake=switched)
                    self.assertEqual([row['name'] for row in found.rows], [label] if label and switched else [])
                    self.assertIsNone(found.key('Return'))
                    if switched and label:
                        found.key('Down')
                        self.assertEqual(found.key('Return')[0], 'world')
                    for query in ('home', 'style', 'world', 'minecraft', 'picture'):
                        found.set_query(query)
                        picture = ['Home style: Picture'] if start != 'picture' else []
                        start_match = [label] if label and query != 'picture' else []
                        want = picture + start_match if query in ('home', 'style', 'picture') else start_match + picture
                        self.assertEqual([row['name'] for row in found.rows], want if switched else [])

    def test_typing_picture_never_prefers_start_even_from_a_memory_wait(self):
        found = model([])
        found.set_world(dict(style='minecraft', start='memory', start_id=21), wake=True)
        found.set_query('pic')
        self.assertEqual([row['name'] for row in found.rows], ['Home style: Picture'])
        self.assertEqual(found.key('Return')[1].value, 'picture')

    def test_same_app_name_and_stale_action_get_distinct_targets(self):
        label = 'Start the Minecraft world'
        found = model([app('start', label)])
        found.set_world(dict(style='minecraft', start='closed', start_id=7), wake=True)
        stale = found.rows[0]['id']
        found.set_query('start')
        self.assertEqual(found.key('Return'), ('open', 'start'))
        found.key('Down')
        self.assertEqual(found.key('Return'), ('world', stale))
        found.set_world(dict(style='minecraft', start='memory', start_id=8), wake=True)
        self.assertIsNone(found.action(stale))
        self.assertEqual(found.key('Return'), ('open', 'start'))

    def test_a_typed_start_needs_fresh_selection_after_state_changes(self):
        found = model([])
        found.set_world(dict(style='minecraft', start='closed', start_id=7), wake=True)
        found.set_query('world')
        self.assertEqual(found.key('Return')[0], 'world')
        found.set_world(dict(style='minecraft', start='memory', start_id=8), wake=True)
        self.assertIsNone(found.key('Return'))
        found.key('Down')
        self.assertEqual(found.key('Return')[1].start_id, 8)

    def test_hints(self):
        found = search.Search()
        self.assertEqual((found.hint, found.rows, found.ranked, found.framed), (search.OFFLINE, [], None, None))
        found.add_text('note')
        self.assertEqual((found.query, found.hint, found.rows), ('note', search.OFFLINE, []))
        self.assertIsNone(found.key('Return'), 'nothing opens while there is no catalogue')
        found.set_catalogue(([app('notepad', 'Notepad')], []))
        self.assertEqual(found.hint, 'Enter opens Notepad')
        found.reset()
        self.assertEqual(found.hint, 'Type a name to find an app')
        found.add_text('zz')
        self.assertEqual(found.hint, 'Nothing with that name')
        found.set_catalogue(None)
        self.assertEqual((found.hint, found.rows, found.ranked, found.framed), (search.OFFLINE, [], None, None))
        self.assertEqual(found.query, 'zz', 'the query stays while the helper is away')

    def test_offline_text_is_the_helpers(self):
        # helper.py imports asyncio, so its text is compared in a child that sets the ssl entry first.
        code = ("import sys; sys.modules.setdefault('ssl', None); sys.path.insert(0, sys.argv[1]); "
                "from aresos_home import helper; print(helper.UNAVAILABLE['message'])")
        shown = subprocess.run([sys.executable, '-I', '-c', code, str(MODULES)], capture_output=True, text=True,
                               check=True).stdout
        self.assertEqual(shown, search.OFFLINE + '\n')

    def test_typing_backspace_and_the_query_limit(self):
        found = model([app('notepad', 'Notepad'), app('notes', 'Notes')])
        found.add_text('/')
        self.assertEqual((found.query, found.ranked), ('', None))
        found.add_text('No')
        found.add_text('t\x00\n\x7f\x9b\ud800')
        self.assertEqual(found.query, 'Not', 'controls and lone surrogates are not typed')
        self.assertEqual(found.ranked, ['notepad', 'notes'])
        found.key('BackSpace')
        self.assertEqual(found.query, 'No')
        for _ in range(3):
            found.key('BackSpace')
        self.assertEqual((found.query, found.ranked, found.hint), ('', None, search.EMPTY))
        found.add_text('é' * 200)
        self.assertEqual(found.query, 'é' * search.MAX_QUERY)
        found.add_text('x')
        self.assertEqual(found.query, 'é' * search.MAX_QUERY, 'text past the limit is dropped')
        found.reset()
        found.add_text('/ab/')
        self.assertEqual(found.query, 'ab/', 'only a leading slash is dropped')
        found.add_text('')
        self.assertEqual(found.query, 'ab/')

    def test_at_most_eight_rows_and_the_frame(self):
        apps = [app(f'app-{number:02}', f'App {number}') for number in range(12)]
        found = model(apps, [dict(id='app-11', short='Eleven', name='App 11')])
        found.add_text('app')
        self.assertEqual(len(found.ranked), 12)
        self.assertEqual(found.ranked[0], 'app-11', 'My apps first')
        self.assertEqual([row['id'] for row in found.rows], found.ranked[:8])
        self.assertEqual([row['name'] for row in found.rows[:3]], ['App 11', 'App 0', 'App 1'])
        self.assertEqual([row['framed'] for row in found.rows], [True] + [False] * 7)
        self.assertEqual(found.hint, 'Enter opens App 11')
        self.assertIsNone(found.key('Up'), 'the first row stays framed')
        self.assertEqual(found.framed, 'app-11')
        for _ in range(3):
            found.key('Down')
        self.assertEqual(found.framed, 'app-02')
        self.assertEqual([row['framed'] for row in found.rows], [False, False, False, True] + [False] * 4)
        self.assertEqual(found.hint, 'Enter opens App 2')
        for _ in range(10):
            found.key('KP_Down')
        self.assertEqual(found.framed, found.ranked[7], 'the frame stops at the last row shown')
        found.key('KP_Up')
        self.assertEqual(found.framed, found.ranked[6])
        self.assertEqual(found.key('Return'), ('open', found.ranked[6]))
        self.assertEqual(found.key('KP_Enter'), ('open', found.ranked[6]))
        # A new catalogue keeps a moved frame while its row is still shown, and gives it back to the best hit if not.
        found.set_catalogue((apps + [app('app-x', 'App X')], [dict(id='app-11', short='Eleven', name='App 11')]))
        self.assertEqual(found.framed, found.ranked[6])
        found.set_catalogue(([row for row in apps if row['id'] != found.framed], []))
        self.assertEqual(found.framed, 'app-00')
        found.key('Down')
        found.key('Down')
        self.assertEqual(found.framed, 'app-02')
        found.add_text(' ')
        self.assertIn('app-02', [row['id'] for row in found.rows])
        self.assertEqual(found.framed, 'app-00', 'typing gives the frame back to the best hit')

    def test_keys(self):
        found = model([app('notepad', 'Notepad')])
        self.assertIsNone(found.key('Return'), 'Enter with no hit does nothing')
        self.assertEqual(found.key('Escape'), search.CLOSE)
        found.add_text('note')
        self.assertEqual(found.key('Return'), ('open', 'notepad'))
        self.assertEqual(found.key('ISO_Enter'), ('open', 'notepad'))
        self.assertEqual(found.key('Escape'), ('close', None))
        self.assertEqual(found.query, 'note', 'Escape closes; the next open resets the query')
        for name in ('a', 'space', 'Tab', 'Left', 'Right', 'Home', 'Delete', 'F1', 'Super_L'):
            with self.subTest(key=name):
                self.assertIsNone(found.key(name))
                self.assertEqual((found.query, found.framed), ('note', 'notepad'))
        found.key('BackSpace')
        self.assertEqual(found.query, 'not')
        found.reset()
        self.assertEqual((found.query, found.framed, found.hint), ('', None, search.EMPTY))
        self.assertIsNone(found.key('BackSpace'))
        self.assertIsNone(found.key('Down'))
        self.assertEqual(found.query, '')

    def test_an_app_named_close_still_opens(self):
        found = model([app('close', 'Close')])
        found.add_text('close')
        self.assertEqual(found.key('Return'), ('open', 'close'))
        self.assertNotEqual(found.key('Return'), search.CLOSE)

    def test_toast_lines(self):
        found = model([app('notepad', 'Notepad')])
        for state in ('activated', 'starting', 'focused', 'background', 'closed'):
            with self.subTest(state=state):
                self.assertIsNone(found.toast('notepad', {'state': state}))
        self.assertEqual(found.toast('notepad', {'state': 'failed', 'message': 'not_installed'}),
                         "Couldn't open Notepad: not_installed")
        self.assertEqual(found.toast('notepad', {'state': 'failed', 'message': search.OFFLINE}), search.OFFLINE)
        self.assertEqual(found.toast('gone', {'state': 'failed', 'message': 'Could not open the app'}),
                         "Couldn't open gone: Could not open the app")
        found.set_catalogue(None)
        self.assertEqual(found.toast('notepad', {'state': 'failed', 'message': 'checks_busy'}),
                         "Couldn't open notepad: checks_busy")

    def test_standard_library_only(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import aresos_home.search; "
                "print(' '.join(sorted(name for name in sys.modules if name.startswith('aresos_home') "
                "or name.split('.')[0] in ('asyncio', 'ssl', 'gi', 'cairo'))))")
        loaded = subprocess.run([sys.executable, '-I', '-c', code, str(MODULES)], capture_output=True, text=True,
                                check=True).stdout.split()
        self.assertEqual(loaded, ['aresos_home', 'aresos_home.finder', 'aresos_home.search'])


if __name__ == '__main__':
    unittest.main()
