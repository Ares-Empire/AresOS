"""Package 370, for the disposable CI guest only: aresos-after-update.service on a real, enforcing system.

1. The unit's own run at this boot: behind graphical.target, and nothing was due.
2. Does the system answer a root service as it answers sudo? The guest has no installed tools, so this asks the tools'
   read-only questions from a transient root service with exactly that unit's settings and the program's own
   environment, and names every command that was refused.
3. The shipped unit once more with a change to check: with stand-in tools and records, which are gone afterwards.

Importing this changes nothing, and outside that guest it refuses before it changes anything.
"""
import configparser
import contextlib
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import types

UNIT = 'aresos-after-update.service'
UNIT_FILE = '/usr/lib/systemd/system/' + UNIT
PROGRAM = '/usr/libexec/aresos-after-update'
# What the tools' `check` reads (os/owner-tools/owner.py). sfdisk follows, on the disk that lsblk shows, and the boot
# entries.
COMMANDS = (('rpm-ostree', 'status', '--json'), ('bootc', 'status', '--json'),
            ('dumpkeys', '-C', '/dev/tty3', '--keys-only'), ('efibootmgr', '-v'),
            ('lsblk', '--json', '--tree', '--bytes', '--output',
             'PATH,TYPE,MODEL,SERIAL,SIZE,PTUUID,PARTUUID,PARTTYPE,START,LOG-SEC,MOUNTPOINTS'),
            *(('findmnt', '--json', '--list', '--mountpoint', mount, '--output', 'SOURCE,TARGET,FSTYPE')
              for mount in ('/boot/efi', '/boot', '/sysroot')),
            ('busctl', '--system', '--json=short', 'call', 'org.freedesktop.locale1', '/org/freedesktop/locale1',
             'org.freedesktop.DBus.Properties', 'GetAll', 's', 'org.freedesktop.locale1'),
            ('pgrep', '-u', 'ares', '-x', 'labwc'))

# The guest's own marks: only the CI disk's layer has this unit, and only the CI's virtual machine has this port.
GUEST_UNIT = pathlib.Path('/usr/lib/systemd/system/aresos-ci.service')
GUEST_PORT = pathlib.Path('/dev/virtio-ports/org.aresos.ci')

# The places the program reads and writes, and who owns them there.
TOOLS, CHANGES = pathlib.Path('/var/lib/ares'), pathlib.Path('/var/lib/aresos-change')
SYSROOT, ENTRIES = pathlib.Path('/sysroot'), pathlib.Path('/boot/loader/entries')
BOOT_ID = pathlib.Path('/proc/sys/kernel/random/boot_id')
MOUNTS = pathlib.Path('/proc/self/mountinfo')
TRACE = pathlib.Path('/sys/kernel/tracing/instances/aresos-ci-after-update')  # the kernel's log of forks, our own copy
OWNER = (0, 0)
CHANGE, EARLIER_BOOT = '370' + 'c' * 29, '00000000-0000-4000-8000-000000000370'
# The stand-in for the tools' entry, and what it has to say when it runs as root with the program's environment.
ENTRY = """#!/usr/bin/bash
test "$*" = 'check after-start' || exit 2
echo 'PASS check after-start'
echo "$(id -u) $HOME $PATH"
id -Z
"""
SAID = ['PASS check after-start', '0 /root /usr/sbin:/usr/bin:/sbin:/bin']


def require_guest():
    if not (GUEST_UNIT.is_file() and GUEST_PORT.is_char_device()):
        raise RuntimeError('this is not the disposable CI guest: nothing was changed')


def shipped():
    """The shipped program as a module, for its own rules and environments."""
    program = types.ModuleType('aresos_after_update')
    exec(compile(pathlib.Path(PROGRAM).read_text(), PROGRAM, 'exec'), program.__dict__)
    return program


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
    if not isinstance(disk, str) or not disk.startswith('/dev/'):
        raise ValueError('the system disk has no device path')
    return disk


def ask(argv, options):
    """One read-only command as the tools run it: (what happened, its output)."""
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd='/', timeout=25,
                                **options)
    except (OSError, subprocess.SubprocessError, UnicodeError) as error:
        return dict(command=' '.join(argv), refused=str(error)), ''
    refused = None
    if result.returncode:
        refused = f'exit status {result.returncode}: ' + result.stderr[-1000:]
    elif not result.stdout.strip():
        refused = 'no output: ' + result.stderr[-1000:]
    elif argv[0] == 'efibootmgr' and result.stderr:
        refused = 'wrote to stderr, which the tools refuse: ' + result.stderr[-1000:]
    elif any(word.startswith('--json') for word in argv):
        try:
            json.loads(result.stdout)
        except (ValueError, RecursionError):
            refused = 'its output is not JSON'
    return dict(command=' '.join(argv), refused=refused), result.stdout


def boot_entries():
    """Every boot entry is read and its link leads to a deployment's folder, as in the tools' resolved_bls()."""
    path = ENTRIES
    try:
        paths = sorted(ENTRIES.glob('*.conf'))
        for path in paths:
            link, = re.findall(r'^options .*\bostree=(\S+)', path.read_text(), re.MULTILINE)
            (SYSROOT / link.lstrip('/')).resolve(strict=True)
    except (OSError, ValueError) as error:
        return dict(command='the boot entries', refused=f'{path}: {error}')
    return dict(command='the boot entries', refused=None if paths else 'there are none')


def main():
    """Inside the transient service."""
    require_guest()
    output = pathlib.Path(sys.argv[1])
    program = shipped()
    rows, outputs = [], {}
    for argv in COMMANDS:
        row, outputs[argv[0]] = ask(argv, program.AS_ROOT)
        rows.append(row)
    try:
        disk = system_disk(json.loads(outputs['lsblk']))
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as error:
        rows.append(dict(command='sfdisk --json', refused=f'lsblk shows no single system disk: {error!r}'))
    else:
        rows.append(ask(('sfdisk', '--json', disk), program.AS_ROOT)[0])
    rows.append(boot_entries())
    # The program's own two questions: as the ordinary user over his supervisor's socket, and to systemd.
    program.SETTLE = 60
    desktop = program.wait_for_desktop(program.time.monotonic(), lambda word: word == program.HEALTHY)
    guardian = program.ask_guardian()
    rows += [dict(command='aresos-desktop status as ares', refused=None if desktop == program.HEALTHY else desktop),
             dict(command='systemctl show ' + program.GUARDIAN, refused=None if guardian == 'active' else guardian)]
    output.write_text(json.dumps(dict(enforcing=pathlib.Path('/sys/fs/selinux/enforce').read_text().strip(),
                                      context=pathlib.Path('/proc/self/attr/current').read_text().strip('\0\n'),
                                      rows=rows)), encoding='utf-8')


def command(*args, timeout=30):
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    assert result.returncode == 0, (args, f'exit status {result.returncode}', result.stdout[-2000:], result.stderr[-2000:])
    return result.stdout


def shown(unit, *names):
    return dict(line.split('=', 1) for line in
                command('systemctl', 'show', unit, *('--property=' + name for name in names)).splitlines() if '=' in line)


def own_run():
    """The shipped unit's own run at this boot: after graphical.target, it ended well and said that nothing was due."""
    deadline = time.monotonic() + 60
    while True:
        values = shown(UNIT, 'Result', 'ExecMainStatus', 'ExecMainStartTimestampMonotonic',
                       'ExecMainExitTimestampMonotonic')
        if values.get('ExecMainExitTimestampMonotonic', '0') != '0':
            break
        assert time.monotonic() < deadline, f'{UNIT} did not run at this boot: {values}'
        time.sleep(1)
    said = command('journalctl', '-b', '-u', UNIT, '-o', 'cat', '--no-pager')
    assert (values['Result'], values['ExecMainStatus']) == ('success', '0') \
        and 'nothing due: no change was ever recorded' in said.splitlines(), (values, said)
    target = shown('graphical.target', 'ActiveEnterTimestampMonotonic')
    assert 0 < int(target['ActiveEnterTimestampMonotonic']) <= int(values['ExecMainStartTimestampMonotonic']), (
        UNIT + ' did not start after graphical.target', target, values)
    return dict(values, graphical_target=target)


def put(path, text, mode):
    path.write_text(text)
    path.chmod(mode)


def placed(path):
    """What is at this path: the file itself, its bytes and every mount on it."""
    info = path.lstat()
    return dict(file=(info.st_dev, info.st_ino), content=path.read_bytes(),
                mounts=[line for line in MOUNTS.read_text().splitlines() if line.split()[4] == str(path)])


def restore_origin(origin, before, tools):
    """Keep the source of the bind mount until its target has been restored."""
    error = None
    for attempt in range(3):  # check before unmounting, after the first try, and after the retry
        try:
            after = placed(origin)
        except OSError as problem:
            after = str(problem)
        if after == before:
            tools.close()
            return
        if attempt < 2:
            try:
                command('umount', str(origin))
            except (AssertionError, OSError, subprocess.SubprocessError) as problem:
                error = problem
    raise AssertionError(('the stand-ins are not gone: the .origin bind mount was not restored', before, after)) from error


def family(main, trace):
    """The process `main` and all that it and its children started, from the kernel's log of forks."""
    counts = re.search(r'^# entries-in-buffer/entries-written:\s*(\d+)/(\d+)\b', trace, re.MULTILINE)
    forks = re.findall(r' sched_process_fork: .*? pid=(\d+) child_comm=.* child_pid=(\d+)$', trace, re.MULTILINE)
    assert counts and int(counts[1]) == int(counts[2]) == len(forks), ('incomplete log of forks', trace[:500], trace[-2000:])
    assert main in [child for _, child in forks], f'incomplete log of forks: lacks the start of process {main}'
    found = {main}
    while more := {child for parent, child in forks if parent in found} - found:
        found |= more
    return found


def due_run():
    """The shipped unit's whole way when a check is due: it calls the installed tools and writes health.json.

    The guest was installed by the image's name, so its .origin file names no digest; a release's does. For this run a
    copy that names the digest bootc knows lies over it (a bind mount). The deployment itself is not changed.
    """
    require_guest()
    program = shipped()
    booted = json.loads(command('bootc', 'status', '--json'))['status']['booted']
    name, digest = booted['ostree'], booted['image']['imageDigest']
    origin = SYSROOT / f'ostree/deploy/{name["stateroot"]}/deploy/{name["checksum"]}.{name["deploySerial"]}.origin'
    before, boot = placed(origin), BOOT_ID.read_text().strip()
    assert not os.path.lexists(TOOLS) and not os.path.lexists(CHANGES) and not before['mounts'], (
        'this guest has tools, records or a mount of its own')
    with contextlib.ExitStack() as tools, contextlib.ExitStack() as undo:
        toolset = TOOLS / ('tools-' + 'f' * 64)
        for folder, mode in ((TOOLS, 0o700), (TOOLS / 'records', 0o700), (toolset, 0o700), (CHANGES, 0o755)):
            folder.mkdir()
            if folder == TOOLS:
                tools.callback(shutil.rmtree, folder)
            elif folder == CHANGES:
                undo.callback(shutil.rmtree, folder)
            folder.chmod(mode)
        put(toolset / 'at', ENTRY, 0o700)
        put(toolset / 'history.json', json.dumps(dict(tools_version=8, releases=[])), 0o600)
        (TOOLS / 'at').symlink_to(toolset.name + '/at')
        put(TOOLS / 'records/last-change.json', json.dumps(dict(
            schema='aresos-change1', change=CHANGE, word='update', reference='localhost/aresos@' + digest, digest=digest,
            status='confirmed', made_in=EARLIER_BOOT, boot=boot, time='2026-12-02T00:00:00Z', finish=None)), 0o600)
        named = TOOLS / 'origin'
        command('cp', '--preserve=all', str(origin), str(named))  # with its owner, mode and label
        named.write_text('[origin]\ncontainer-image-reference=ostree-unverified-registry:localhost/aresos@'
                         + digest + '\n')
        undo.callback(restore_origin, origin, before, tools.pop_all())
        command('mount', '--bind', str(named), str(origin))
        # Which processes the run consists of: they are gone before anything can ask for them.
        command('mkdir', str(TRACE))
        undo.callback(command, 'rmdir', str(TRACE))
        (TRACE / 'events/sched/sched_process_fork/enable').write_text('1')
        cursor = command('journalctl', '--lines=1', '--show-cursor', '--output=cat', '--no-pager').rsplit(
            '-- cursor: ', 1)[1].strip()
        undo.callback(command, 'systemctl', 'stop', UNIT)
        command('systemctl', 'start', UNIT, timeout=420)  # longer than a desktop that never settles takes
        (TRACE / 'events/sched/sched_process_fork/enable').write_text('0')
        values = shown(UNIT, 'Result', 'ExecMainStatus', 'ExecMainPID')
        processes = family(values.pop('ExecMainPID'), (TRACE / 'trace').read_text())
        command('journalctl', '--sync')
        since = ('journalctl', '--after-cursor=' + cursor, '--output=cat', '--no-pager')
        said, journal = command(*since, '--unit=' + UNIT).splitlines(), command(*since).splitlines()
        health = json.loads((CHANGES / 'health.json').read_text())
        files = {path.name: (info.st_uid, info.st_gid, oct(stat.S_IMODE(info.st_mode)))
                 for path in (CHANGES, *sorted(CHANGES.iterdir())) for info in [path.lstat()]}
        # What is true at this point of the pass, asked without the unit and judged by the program's own rule.
        reply = json.loads(command('runuser', '-u', 'ares', '--', 'env', '-i', 'HOME=/var/home/ares',
                                   'XDG_RUNTIME_DIR=/run/user/1001', '/usr/libexec/aresos-desktop', 'status'))
    assert not os.path.lexists(TOOLS) and not os.path.lexists(CHANGES), 'the stand-ins are not gone'
    found = dict(values=values, health=health, files=files, said=said, desktop=program.judged(reply),
                 reply=[reply.get(name) for name in ('ok', 'state', 'reason')])
    expected = dict(schema='aresos-health1', change=CHANGE, digest=digest, boot=boot, result='pass', check='pass',
                    desktop='healthy', guardian='active')
    assert values == dict(Result='success', ExecMainStatus='0') and found['desktop'] == expected['desktop'] \
        and {key: health.get(key) for key in expected} == expected and health['lines'][:-1] == SAID, (expected, found)
    # And no outcome.json: the tools alone write that.
    assert files == {CHANGES.name: (*OWNER, '0o755'), 'health.json': (*OWNER, '0o644')}, found
    # Only this run's own processes: others in the same SELinux domain are refused things too.
    refused = [line for line in journal if re.search(r'\bavc:\s+denied\b', line) and re.search(r'\spermissive=0(?:\s|$)', line)
               and processes.intersection(re.findall(r'\bpid=(\d+)', line))]
    assert not refused, ('SELinux refused something', refused, found)
    return found


def check():
    require_guest()
    own = own_run()
    used = settings()
    with tempfile.TemporaryDirectory(dir='/run', prefix='aresos-ci-after-update-probe-') as folder:
        output = pathlib.Path(folder) / 'result.json'
        output.touch(mode=0o600)
        command('restorecon', '-R', folder)
        unit = pathlib.Path(folder).name + '.service'
        try:
            # Each question has its own limit. Leave room for the due run in the host's 900 s request.
            command('systemd-run', '--quiet', '--wait', f'--unit={unit}', '--property=StandardInput=null', *used,
                    '/usr/bin/python3', '-I', '-B', str(pathlib.Path(__file__).resolve()), str(output), timeout=420)
            found = json.loads(output.read_text(encoding='utf-8'))
        except (AssertionError, OSError, ValueError, subprocess.SubprocessError) as error:
            if isinstance(error, subprocess.TimeoutExpired):
                with contextlib.suppress(AssertionError, OSError, subprocess.SubprocessError):
                    command('systemctl', 'stop', unit, timeout=15)
            try:
                status = shown(unit, 'Result', 'ExecMainCode', 'ExecMainStatus')
            except (AssertionError, OSError, subprocess.SubprocessError) as problem:
                status = str(problem)
            with contextlib.suppress(AssertionError, OSError, subprocess.SubprocessError):
                command('journalctl', '--sync', timeout=10)
            try:
                journal = command('journalctl', '-b', '-u', unit, '-o', 'cat', '--no-pager', '-n', '20', timeout=15)
            except (AssertionError, OSError, subprocess.SubprocessError) as problem:
                journal = str(problem)
            try:
                with output.open('rb') as stream:
                    stream.seek(max(0, output.stat().st_size - 4000))
                    tail = stream.read(4000).decode('utf-8', errors='replace')
            except OSError as problem:
                tail = str(problem)
            raise AssertionError((unit, str(error), status, tail, journal[-8000:])) from None
    refused = [f'{row["command"]}: {row["refused"]}' for row in found['rows'] if row['refused'] is not None]
    assert not refused, 'a root service with the settings of ' + UNIT + ' was refused: ' + '; '.join(refused)
    assert found['enforcing'] == '1', ('SELinux does not enforce in this guest, so the probe proves nothing', found)
    due = due_run()
    return dict(returncode=0, stdout=f'AFTER_UPDATE_PROBE_PASSED {len(found["rows"])} questions from {found["context"]}; '
                                     f'{due["health"]["result"]} for a due change\n',
                own_run=own, settings=used, probe=found, due_run=due)


if __name__ == '__main__':
    main()
