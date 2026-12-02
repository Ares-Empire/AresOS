"""Package 370, for the disposable CI guest only: does the enforcing system answer a root service as it answers sudo?

aresos-after-update.service will run the owner tools' check in a service of its own. The guest has no installed tools,
so this asks the same read-only questions from a transient root service with exactly that unit's settings and the
program's own environment, and names every command that was refused. It also needs the unit's own run at this boot.
Importing this changes nothing.
"""
import configparser
import json
import pathlib
import subprocess
import sys
import time
import types

UNIT = 'aresos-after-update.service'
UNIT_FILE = '/usr/lib/systemd/system/' + UNIT
PROGRAM = '/usr/libexec/aresos-after-update'
# What the tools' `check` reads (os/owner-tools/owner.py). sfdisk follows, on the disk that lsblk shows.
COMMANDS = (('rpm-ostree', 'status', '--json'), ('bootc', 'status', '--json'),
            ('dumpkeys', '-C', '/dev/tty3', '--keys-only'), ('efibootmgr', '-v'),
            ('lsblk', '--json', '--tree', '--bytes', '--output',
             'PATH,TYPE,MODEL,SERIAL,SIZE,PTUUID,PARTUUID,PARTTYPE,START,LOG-SEC,MOUNTPOINTS'))


def settings(path=UNIT_FILE):
    """Everything the shipped unit sets, as systemd-run's options; only its name and its program are the probe's own."""
    unit = configparser.ConfigParser(interpolation=None)
    unit.optionxform = str
    assert unit.read(path), path + ' is missing'
    return [f'--property={key}={value}' for section in ('Unit', 'Service') for key, value in unit[section].items()
            if key not in ('Description', 'Documentation', 'ExecStart')]


def system_disk(tree):
    """The one disk with the running system on it."""
    def mounts(row):
        yield from row.get('mountpoints') or []
        for child in row.get('children', []):
            yield from mounts(child)
    disk, = [row['path'] for row in tree['blockdevices'] if row['type'] == 'disk' and '/sysroot' in mounts(row)]
    return disk


def ask(argv, options):
    """One read-only command as the tools run it: (what happened, its output)."""
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd='/', timeout=60,
                                **options)
    except (OSError, subprocess.SubprocessError) as error:
        return dict(command=' '.join(argv), refused=str(error)), ''
    refused = None
    if result.returncode:
        refused = f'exit status {result.returncode}: ' + result.stderr[-1000:]
    elif not result.stdout.strip():
        refused = 'no output: ' + result.stderr[-1000:]
    elif argv[0] == 'efibootmgr' and result.stderr:
        refused = 'wrote to stderr, which the tools refuse: ' + result.stderr[-1000:]
    elif '--json' in argv:
        try:
            json.loads(result.stdout)
        except ValueError:
            refused = 'its output is not JSON'
    return dict(command=' '.join(argv), refused=refused), result.stdout


def main():
    """Inside the transient service."""
    program = types.ModuleType('aresos_after_update')
    exec(compile(pathlib.Path(PROGRAM).read_text(), PROGRAM, 'exec'), program.__dict__)
    rows, outputs = [], {}
    for argv in COMMANDS:
        row, outputs[argv[0]] = ask(argv, program.AS_ROOT)
        rows.append(row)
    try:
        disk = system_disk(json.loads(outputs['lsblk']))
    except (KeyError, TypeError, ValueError) as error:
        rows.append(dict(command='sfdisk --json', refused=f'lsblk shows no single system disk: {error!r}'))
    else:
        rows.append(ask(('sfdisk', '--json', disk), program.AS_ROOT)[0])
    # The program's own two questions: as the ordinary user over his supervisor's socket, and to systemd.
    program.SETTLE = 60
    desktop = program.wait_for_desktop(program.time.monotonic(), lambda word: word == program.HEALTHY)
    guardian = program.ask_guardian()
    rows += [dict(command='aresos-desktop status as ares', refused=None if desktop == program.HEALTHY else desktop),
             dict(command='systemctl show ' + program.GUARDIAN, refused=None if guardian == 'active' else guardian)]
    print(json.dumps(dict(enforcing=pathlib.Path('/sys/fs/selinux/enforce').read_text().strip(),
                          context=pathlib.Path('/proc/self/attr/current').read_text().strip('\0\n'), rows=rows)))


def command(*args, timeout=30):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    assert result.returncode == 0, (args, result.returncode, result.stdout, result.stderr)
    return result.stdout


def own_run():
    """The shipped unit's own run at this boot: it ended well and said that nothing was due."""
    names = ('Result', 'ExecMainStatus', 'ExecMainExitTimestampMonotonic')
    deadline = time.monotonic() + 60
    while True:
        shown = command('systemctl', 'show', UNIT, *('--property=' + name for name in names))
        values = dict(line.split('=', 1) for line in shown.splitlines() if '=' in line)
        if values.get('ExecMainExitTimestampMonotonic', '0') != '0':
            break
        assert time.monotonic() < deadline, f'{UNIT} did not run at this boot: {values}'
        time.sleep(1)
    said = command('journalctl', '-b', '-u', UNIT, '-o', 'cat', '--no-pager')
    assert (values['Result'], values['ExecMainStatus']) == ('success', '0') \
        and 'nothing due: no change was ever recorded' in said.splitlines(), (values, said)
    return values


def check():
    own = own_run()
    used = settings()
    output = command('systemd-run', '--quiet', '--collect', '--wait', '--pipe', '--unit=aresos-ci-after-update-probe', *used,
                     '/usr/bin/python3', '-I', '-B', str(pathlib.Path(__file__).resolve()), timeout=600)
    found = json.loads(output)
    refused = [f'{row["command"]}: {row["refused"]}' for row in found['rows'] if row['refused'] is not None]
    assert not refused, 'a root service with the settings of ' + UNIT + ' was refused: ' + '; '.join(refused)
    assert found['enforcing'] == '1', ('SELinux does not enforce in this guest, so the probe proves nothing', found)
    return dict(returncode=0, stdout=f'AFTER_UPDATE_PROBE_PASSED {len(found["rows"])} questions from {found["context"]}\n',
                own_run=own, settings=used, probe=found)


if __name__ == '__main__':
    sys.exit(main())
