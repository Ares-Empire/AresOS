"""Load the Deskflow guard for its tests, with a stand-in for PySide6 where that is missing (brief 321c).

The guard imports Qt at the top. A takeover launch uses only QSettings from it, so the stand-in has that on a real
ini file. The classes of the pairing dialog are there for the import only: using one fails the test.
"""
from configparser import ConfigParser
from enum import Enum
from pathlib import Path
import re
import runpy
import sys
from types import ModuleType

# Qt writes these names and values to an ini file as they are. Anything else it can quote, escape or split.
PLAIN = re.compile(r'[A-Za-z0-9_.-]+')


def plain(text):
    if not PLAIN.fullmatch(text):
        raise AssertionError(f'the QSettings stand-in has no Qt escaping, so it cannot handle {text!r}')
    return text


def split(key):
    section, _, name = key.partition('/')
    return plain(section), plain(name)


class QSettings:
    """The calls a takeover launch makes. A file that this can't read or write raises, so the status is never bad."""

    class Format(Enum):
        IniFormat = 1

    class Status(Enum):
        NoError = 0

    def __init__(self, path, file_format):
        if file_format is not QSettings.Format.IniFormat:
            raise AssertionError(f'the QSettings stand-in only handles ini files, not {file_format!r}')
        self.path = Path(path)
        self.ini = ConfigParser(delimiters=('=',), interpolation=None)
        self.ini.optionxform = str
        if self.path.exists():
            self.ini.read_string(self.path.read_text())

    def status(self):
        return QSettings.Status.NoError

    def allKeys(self):
        return [f'{section}/{name}' for section in self.ini.sections() for name in self.ini[section]]

    def value(self, key, default=None, type=str):
        section, name = split(key)
        if not self.ini.has_option(section, name):
            return default
        text = plain(self.ini[section][name])
        return {'true': True, 'false': False}[text] if type is bool else type(text)

    def setValue(self, key, value):
        section, name = split(key)
        if not self.ini.has_section(section):
            self.ini.add_section(section)
        self.ini[section][name] = plain(str(value).lower() if isinstance(value, bool) else value)

    def sync(self):
        with self.path.open('w') as stream:
            self.ini.write(stream, space_around_delimiters=False)


class Unreachable:
    """A Qt class that only the pairing dialog uses."""

    def __init__(self, name):
        self.name = name

    def __getattr__(self, attribute):
        raise AssertionError(f'the guard used {self.name}.{attribute}, which a takeover launch must never reach')

    def __call__(self, *args, **kwargs):
        raise AssertionError(f'the guard used {self.name}(), which a takeover launch must never reach')


def qt_stand_in():
    core, widgets = ModuleType('PySide6.QtCore'), ModuleType('PySide6.QtWidgets')
    core.QSettings = QSettings
    core.Qt, core.QTimer = Unreachable('Qt'), Unreachable('QTimer')
    widgets.QApplication, widgets.QMessageBox = Unreachable('QApplication'), Unreachable('QMessageBox')
    return {module.__name__: module for module in (ModuleType('PySide6'), core, widgets)}


def load_guard(path, qt_missing):
    """The guard's globals. Its Qt is the installed one, or the stand-in if `qt_missing`."""
    stand_in = qt_stand_in() if qt_missing else {}
    # The guard keeps the classes it imported. Nothing else may find a fake PySide6.
    before = {name: sys.modules[name] for name in stand_in if name in sys.modules}
    sys.modules.update(stand_in)
    try:
        return runpy.run_path(str(path))
    finally:
        for name in stand_in:
            del sys.modules[name]
        sys.modules.update(before)
