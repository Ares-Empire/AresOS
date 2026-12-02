"""Labwc settings, including the rows the release diff will see."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
RC = ROOT / 'os/config/usr/share/aresos/labwc/rc.xml'
FIXTURES = ROOT / 'os/tests/fixtures/329-window-frame'
sys.path.insert(0, str(ROOT / 'os/ci'))
from release_diff import rc_xml_changes, rc_xml_settings


ADDED_BINDINGS = rc_xml_settings('''<labwc_config>
  <keyboard><keybind key="A-S-Tab"><action name="PreviousWindow" /></keybind></keyboard>
  <mouse>
    <default />
    <context name="TitleBar">
      <mousebind direction="Up" action="Scroll"><action name="None" /></mousebind>
      <mousebind direction="Down" action="Scroll"><action name="None" /></mousebind>
    </context>
    <context name="Root">
      <mousebind button="Left" action="Press"><action name="None" /></mousebind>
      <mousebind button="Right" action="Press"><action name="None" /></mousebind>
      <mousebind button="Middle" action="Press"><action name="None" /></mousebind>
    </context>
  </mouse>
</labwc_config>''')
REPLACED_SECTIONS = ('theme: ', 'windowSwitcher: ')
PACKAGE_ROWS = (*REPLACED_SECTIONS, 'keyboard: <keybind key="A-S-Tab"',
                'mouse: <default', 'mouse: <context name="TitleBar"', 'mouse: <context name="Root"')


class LabwcRcTest(unittest.TestCase):
    def test_release_diff_replaces_two_rows_and_adds_four(self):
        before = (FIXTURES / 'rc-pre-329.xml').read_bytes()
        after = (FIXTURES / 'rc-expected-329.xml').read_bytes()
        removed = [row for row in rc_xml_settings(before) if row.startswith(REPLACED_SECTIONS)]
        replaced = [row for row in rc_xml_settings(after) if row.startswith(REPLACED_SECTIONS)]
        self.assertEqual(len(removed), 2)
        self.assertEqual(len(replaced), 2)
        self.assertEqual(rc_xml_changes(before, after),
                         {'removed': sorted(removed), 'added': sorted(replaced + ADDED_BINDINGS)})

    def test_live_config_keeps_all_six_package_settings(self):
        expected = [row for row in rc_xml_settings((FIXTURES / 'rc-expected-329.xml').read_bytes())
                    if row.startswith(PACKAGE_ROWS)]
        live = [row for row in rc_xml_settings(RC.read_bytes()) if row.startswith(PACKAGE_ROWS)]
        self.assertEqual(len(expected), 6)
        self.assertEqual(sorted(live), sorted(expected))

    def assert_package_373_drag_settings(self, raw):
        # Labwc compares names without case and ignores value nodes with children, including comments.
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
        root = ET.fromstring(raw, parser=parser)
        sections = {}
        for section in root:
            if isinstance(section.tag, str):
                name = section.tag.lower()
                self.assertNotIn(name, sections, f'duplicate top-level section: {name}')
                sections[name] = section

        for section, setting in (('mouse', 'doubleclicktime'), ('snapping', 'range')):
            values = [child for child in sections.get(section, ())
                      if isinstance(child.tag, str) and child.tag.lower() == setting]
            self.assertEqual(len(values), 1, f'expected one {section}/{setting}')
            self.assertEqual(len(values[0]), 0, f'{section}/{setting} must contain only a value')

        rows = [row for row in rc_xml_settings(raw)
                if row.startswith(('snapping: ', 'resistance: ', 'placement: ', 'mouse: <doubleClickTime'))]
        self.assertEqual(rows, ['snapping: <snapping><range outer="2"></range></snapping>',
                                'mouse: <doubleClickTime>350</doubleClickTime>'])

    def test_package_373_adds_only_the_two_drag_settings(self):
        # Their effect on a title bar is checked by the headless harness (run.sh drag).
        self.assert_package_373_drag_settings(RC.read_bytes())

    def test_rejects_later_case_insensitive_sections(self):
        raw = RC.read_bytes()
        for section, override in (
                ('mouse', b'<Mouse><doubleClickTime>500</doubleClickTime></Mouse>'),
                ('snapping', b'<Snapping><range outer="10" /></Snapping>')):
            with self.subTest(section=section):
                broken = raw.replace(b'</labwc_config>', override + b'\n</labwc_config>', 1)
                with self.assertRaisesRegex(AssertionError, f'duplicate top-level section: {section}'):
                    self.assert_package_373_drag_settings(broken)

    def test_rejects_comments_inside_values(self):
        raw = RC.read_bytes()
        for setting, value, replacement in (
                ('mouse/doubleclicktime', b'>350</doubleClickTime>', b'>350<!-- ms --></doubleClickTime>'),
                ('snapping/range', b'<range outer="2" />', b'<range outer="2"><!-- px --></range>')):
            with self.subTest(setting=setting):
                broken = raw.replace(value, replacement, 1)
                with self.assertRaisesRegex(AssertionError, f'{setting} must contain only a value'):
                    self.assert_package_373_drag_settings(broken)
