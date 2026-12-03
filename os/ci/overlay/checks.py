"""Fixed checks in a disposable test layer; no shell prompt or keyboard login."""
import functools
import importlib.util
import json
import os
import pathlib
import pwd
import stat
import subprocess
import threading
import time
import traceback

from channel import Frames, export_bytes, frame
import console_keymap

HERE = pathlib.Path(__file__).parent
WORLD_SWITCH = pathlib.Path('/usr/share/aresos/desktop-world-switch')
POWEROFF_COMMAND_WAIT = 30
EXPORTS = {'backend.json': '/run/aresos-backend.json',
           'runtime-updaters.json': '/run/aresos-updaters.json',
           'updater-regressions.json': '/run/aresos-updater-regressions.json',
           'power-events.json': '/run/aresos-power-events.json'}


def run(*args, timeout=300, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, **kwargs)
    return dict(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr)


def wait_session(extra_terminal=False):
    for _ in range(120):
        result = run('pgrep', '-u', 'ares', '-x', 'foot')
        if result['returncode'] == 0 and len(result['stdout'].split()) >= (2 if extra_terminal else 1):
            return result
        time.sleep(1)
    raise TimeoutError('AresOS terminal did not start')


RECOVERY_TERMINAL = ['/usr/bin/foot', '--title=AresOS', '/usr/bin/bash', '--rcfile', '/usr/share/aresos/bashrc', '-i']
# Package 23: the desktop supervisor's message window (first start, sign-in, recovery).
DESKTOP_VIEW = ['/usr/bin/foot', '--title=AresOS', '--app-id=aresos.desktop', '--window-size-chars=104x32',
                '/usr/bin/bash', '--rcfile', '/usr/share/aresos/desktop-view.bashrc', '-i']


def terminal_shells(pids):
    """Each AresOS terminal (recovery or desktop message) runs the system bash with an AresOS rcfile."""
    for _ in range(30):
        terminals = []
        for pid in pids:
            cmdline = pathlib.Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')[:-1]
            environ = pathlib.Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')
            children = run('pgrep', '-P', pid)['stdout'].split()
            terminals.append(dict(pid=pid, cmdline=[part.decode() for part in cmdline],
                                  terminal=[v.decode() for v in environ if v.startswith(b'ARESOS_TERMINAL=')],
                                  shells=[os.readlink(f'/proc/{child}/exe') for child in children]))
        if all(terminal['shells'] == ['/usr/bin/bash'] for terminal in terminals):
            break
        time.sleep(1)
    for terminal in terminals:
        assert terminal['cmdline'] in (RECOVERY_TERMINAL, DESKTOP_VIEW), terminals
        assert terminal['shells'] == ['/usr/bin/bash'], terminals
        # Both are set up as recovery terminals: system PATH, never his ~/.bashrc.
        assert terminal['terminal'] == ['ARESOS_TERMINAL=recovery'], terminals
    assert [t for t in terminals if t['cmdline'] == RECOVERY_TERMINAL], ('no recovery terminal', terminals)
    return terminals


def processes():
    rows = []
    for entry in pathlib.Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = [p.decode(errors='replace') for p in (entry / 'cmdline').read_bytes().split(b'\0')[:-1]]
            uid = int(next(line.split()[1] for line in (entry / 'status').read_text().splitlines()
                           if line.startswith('Uid:')))
            exe = os.readlink(entry / 'exe')
            cgroup = (entry / 'cgroup').read_text().strip()
            environ = (entry / 'environ').read_bytes().split(b'\0')
        except (OSError, StopIteration):
            continue
        rows.append(dict(pid=int(entry.name), uid=uid, cmdline=cmdline, exe=exe, cgroup=cgroup,
                         env={k.decode(): v.decode(errors='replace') for k, _, v in
                              (item.partition(b'=') for item in environ if b'=' in item)}))
    return rows


DESKTOP_RUNTIME = pathlib.Path('/run/user/1001/aresos/desktop-runtime.json')
ARES_STATE = pathlib.Path('/var/home/ares/.local/state/aresos')
# Package 365, review 1: the home seen once must stay the same process this long, longer than the supervisor's first
# 2 s restart wait, so a home that keeps failing in the image can't pass by being seen between two restarts.
HOME_STEADY = 5.0


def process_identity(pid):
    """(command line, start time in clock ticks) of a live process, or None once it is gone."""
    try:
        cmdline = pathlib.Path(f'/proc/{pid}/cmdline').read_bytes()
        started = pathlib.Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19]
    except (OSError, IndexError):
        return None
    return cmdline, started


def logged(name, *parts):
    """How many lines of the everyday account's AresOS log `name` hold all of `parts`."""
    try:
        text = (ARES_STATE / name).read_text(errors='replace')
    except FileNotFoundError:
        return 0
    return sum(all(part in line for part in parts) for line in text.splitlines())


def read_desktop_runtime():
    try:
        return json.loads(DESKTOP_RUNTIME.read_text())
    except FileNotFoundError:
        return {}


def desktop_credentials(runtime=None):
    if runtime is None:
        runtime = read_desktop_runtime()
    values = (runtime.get('nonce'), runtime.get('view_token'))
    return {value for value in values if isinstance(value, str) and value}


def checked_excerpt(name, text, credentials):
    if isinstance(text, bytes):
        text = text.decode(errors='replace')
    if any(value in text for value in credentials):
        raise AssertionError(f'{name} contains a desktop credential')
    return text


def checked_status(result, credentials):
    for field in ('stdout', 'stderr'):
        checked_excerpt(f'status {field}', result[field], credentials)
    return result


def process_commands(rows):
    return [(row['pid'], row['cmdline']) for row in rows]


def desktop_session(*, diagnostics=None):
    """The supervisor, helper, native home and Prism run as the everyday account in the VM session."""
    command = ('runuser', '-u', 'ares', '--', 'env', '-i', 'HOME=/var/home/ares', 'XDG_RUNTIME_DIR=/run/user/1001',
               '/usr/libexec/aresos-desktop')

    def prism_processes(rows):
        return [r for r in rows if r['exe'].startswith('/usr/lib/prismlauncher/') or
                any('/usr/lib/prismlauncher/' in part for part in r['cmdline'][:1])]

    for _ in range(90):
        status = run(*command, 'status')
        runtime = read_desktop_runtime()
        credentials = desktop_credentials(runtime)
        checked_status(status, credentials)
        if diagnostics is not None and 'prism_failed_explain' not in diagnostics and status['returncode'] == 0:
            try:
                observed = json.loads(status['stdout'])
            except ValueError:
                observed = None  # The verdict still uses the last status below.
            if isinstance(observed, dict) and (observed.get('state'), observed.get('reason')) == ('RECOVERY', 'prism_failed'):
                try:
                    explain = run(*command, 'explain', timeout=10)
                    explain['stdout'] = explain['stdout'][-4096:]
                    explain['stderr'] = explain['stderr'][-512:]
                except (OSError, subprocess.SubprocessError) as error:
                    explain = dict(error=str(error)[-512:])
                for field in ('stdout', 'stderr', 'error'):
                    if field in explain:
                        checked_excerpt(f'Prism failure {field}', explain[field], credentials)
                diagnostics['prism_failed_explain'] = explain
        rows = processes()
        if status['returncode'] == 0 and prism_processes(rows):
            break
        time.sleep(2)
    assert status['returncode'] == 0, status
    state = json.loads(status['stdout'])
    # A fresh VM has no Microsoft account and no hub world: first start.
    assert state['state'] == 'SETUP' and not state['latched'], state

    # Prism and status can be ready while the asynchronous home launch is still in systemd-run.
    deadline = time.monotonic() + 60
    while True:
        rows = processes()
        runtime = read_desktop_runtime()
        credentials.update(desktop_credentials(runtime))
        for row in rows:
            checked_excerpt(f'process {row["pid"]} command line', ' '.join(row['cmdline']), credentials)
        home = [r for r in rows if r['cmdline'] == ['/usr/bin/python3', '/usr/libexec/aresos-home']]
        if (len(home) == 1 and home[0]['uid'] == 1001
                and home[0]['cgroup'].endswith('/aresos.slice/aresos-home.scope')):
            break
        remaining = deadline - time.monotonic()
        assert remaining > 0, ('expected one native home as uid 1001 in aresos-home.scope', process_commands(home))
        time.sleep(min(1, remaining))

    home_seen = time.monotonic()
    home_identity = process_identity(home[0]['pid'])
    home_ends = logged('desktop.log', 'the native home ', '; retry in ')
    home_refusals = logged('shell.log', 'refused a view hello')

    prism = prism_processes(rows)
    ours = [r for r in rows if any(name in ' '.join(r['cmdline'][:2]) for name in
                                   ('aresos-desktop', 'aresos-shell', 'aresos-home', 'prismlauncher'))
            or r['exe'].startswith('/usr/lib/prismlauncher/')]
    assert ours and all(r['uid'] == 1001 for r in ours), process_commands(ours)
    keeper = [r for r in ours if r['cmdline'][1:3] == ['/usr/libexec/aresos-desktop', 'session']]
    supervisor = [r for r in ours if r['cmdline'][1:3] == ['/usr/libexec/aresos-desktop', 'supervise']]
    assert len(keeper) == 1 and len(supervisor) == 1, process_commands(ours)
    assert keeper[0]['cmdline'][0] == '/usr/bin/python3', process_commands(keeper)
    helper = [r for r in ours if r['cmdline'][1:2] == ['/usr/libexec/aresos-shell']]
    assert len(helper) == 1, process_commands(ours)
    assert helper[0]['env'].get('ARESOS_DESKTOP_INSTANCE') == state['instance'] == runtime['instance'], (
        process_commands(helper))
    assert 'ARESOS_LAUNCH_NONCE' not in helper[0]['env'], 'the helper takes the launch nonce by packet'
    token = runtime.get('view_token')
    assert token and helper[0]['env'].get('ARESOS_VIEW_TOKEN') == token, process_commands(helper)
    home_env = home[0]['env']
    assert home_env.get('ARESOS_DESKTOP_INSTANCE') == runtime['instance'], process_commands(home)
    assert home_env.get('ARESOS_VIEW_TOKEN') == token, process_commands(home)
    assert home_env.get('LD_PRELOAD') == '/usr/lib64/libgtk4-layer-shell.so.0', process_commands(home)
    assert 'ARESOS_LAUNCH_NONCE' not in home_env, process_commands(home)
    token_holders = [r for r in rows if r['uid'] == 1001 and 'ARESOS_VIEW_TOKEN' in r['env']]
    assert {r['pid'] for r in token_holders} == {helper[0]['pid'], home[0]['pid']}, process_commands(token_holders)
    home_file = pathlib.Path(pwd.getpwuid(1001).pw_dir) / '.local/state/aresos/home.json'
    assert helper[0]['env'].get('ARESOS_SHELL_HOME_FILE') == str(home_file), process_commands(helper)
    assert stat.S_IMODE(DESKTOP_RUNTIME.stat().st_mode) == 0o600, 'desktop runtime file must have mode 0600'
    assert prism, process_commands(ours)
    assert all('ARESOS_LAUNCH_NONCE' not in r['env'] for r in prism), 'Prism must not get the launch nonce'
    assert all('ARESOS_VIEW_TOKEN' not in r['env'] for r in prism), process_commands(prism)
    scope = [r for r in prism if f'/aresos.slice/aresos-desktop-{runtime["launch"]}.scope' in r['cgroup']]
    assert scope, process_commands(prism)
    instance = pathlib.Path('/var/home/ares/.local/share/PrismLauncher/instances/AresDesktop')
    links = {link: os.readlink(instance / link) for link in ('patches', 'libraries', 'minecraft/mods',
                                                              'minecraft/saves')}
    assert links == {'patches': '/usr/share/aresos/minecraft/patches',
                     'libraries': '/usr/share/aresos/minecraft/libraries',
                     'minecraft/mods': '/usr/share/aresos/minecraft/mods',
                     'minecraft/saves': '/var/home/ares/.local/share/aresos/worlds'}, links
    prism_log = pathlib.Path('/var/home/ares/.local/share/PrismLauncher/logs/PrismLauncher-0.log').read_text(
        errors='replace')
    checked_excerpt('prism_log', prism_log, credentials)
    assert 'Updates Enabled            : No' in prism_log
    assert 'ID of instance to launch   : "AresDesktop"' in prism_log, prism_log[:3000]
    # The home must still be the same process after HOME_STEADY, with no end logged by the supervisor and no view
    # hello refused by the helper since it was seen (review 1, SHOULD-FIX 1).
    time.sleep(max(0.0, home_seen + HOME_STEADY - time.monotonic()))
    assert home_identity is not None and process_identity(home[0]['pid']) == home_identity, (
        'the native home did not stay up', process_commands(home))
    assert logged('desktop.log', 'the native home ', '; retry in ') == home_ends, 'the supervisor logged a home end'
    assert logged('shell.log', 'refused a view hello') == home_refusals, 'the helper refused a view hello'
    supervisor_log = pathlib.Path('/var/home/ares/.local/state/aresos/desktop.log').read_text(errors='replace')
    checked_excerpt('supervisor_log', supervisor_log, credentials)
    return dict(state=state, runtime={k: v for k, v in runtime.items() if k not in ('nonce', 'view_token')}, links=links,
                prism_scope=scope[0]['cgroup'], home_scope=home[0]['cgroup'],
                processes=[dict(pid=r['pid'], uid=r['uid'], cmdline=r['cmdline'][:4]) for r in ours],
                supervisor_log=supervisor_log[-4000:], prism_log=prism_log[:6000])


AS_ARES = ['runuser', '-u', 'ares', '--', 'env', '-i', 'HOME=/var/home/ares', 'XDG_RUNTIME_DIR=/run/user/1001',
           'PATH=/usr/local/bin:/usr/local/sbin:/usr/bin:/usr/sbin']
MIB, GIB = 1024 ** 2, 1024 ** 3


def desktop_status(*, timeout=300):
    result = run(*AS_ARES, '/usr/libexec/aresos-desktop', 'status', timeout=timeout)
    checked_status(result, desktop_credentials())
    assert result['returncode'] == 0, result
    return json.loads(result['stdout'])


def cgroup_folder(pid):
    line = next(l for l in pathlib.Path(f'/proc/{pid}/cgroup').read_text().splitlines() if l.startswith('0::'))
    return '/sys/fs/cgroup' + line.split('::', 1)[1]


def wait_for_java(pid, java):
    """The wrapper reports systemd-run's PID once that is in the game's scope; it becomes Java there a moment later."""
    expected = os.path.realpath(java)
    deadline = time.monotonic() + 10
    while True:
        try:
            # readlink, unlike realpath alone, fails when the process is gone.
            found = os.path.realpath(os.readlink(f'/proc/{pid}/exe'))
        except OSError as error:
            raise AssertionError(f'JVM PID {pid} ended before it became {expected} ({error})') from None
        if found == expected:
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError(f'JVM PID {pid} still runs {found}, expected {expected}')
        time.sleep(min(0.1, remaining))


def desktop_jvm():
    """Package 23 review 1 (findings 1 and 4): a real JVM through the real wrapper and supervisor, as Prism would
    start it from outside the desktop's scope. It must run in its own game scope with the 2560 MiB target (package
    23d); killing that whole scope must latch recovery and never start Minecraft again by itself."""
    lock = json.loads(pathlib.Path('/usr/share/aresos/minecraft/desktop.lock.json').read_text())
    instance = '/var/home/ares/.local/share/PrismLauncher/instances/AresDesktop'
    pause = '/tmp/aresos-ci-jvm.paused'
    credentials = desktop_credentials()
    # A real JVM that waits (HotSpot's PauseAtStartup) until its pause file is removed or it is killed.
    wrapper = subprocess.Popen([*AS_ARES, 'INST_ID=AresDesktop', f'INST_DIR={instance}',
                                '/usr/libexec/aresos-desktop-java', lock['java']['path'],
                                '-XX:+UnlockDiagnosticVMOptions', '-XX:+PauseAtStartup',
                                f'-XX:PauseAtStartupFile={pause}', '-version'],
                               cwd=f'{instance}/minecraft', stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT)
    for _ in range(120):
        state = desktop_status()
        if state['jvm_pid']:
            break
        if wrapper.poll() is not None:
            output, _ = wrapper.communicate()
            checked_excerpt('wrapper communicate output', output, credentials | desktop_credentials())
            raise AssertionError(f'the JVM wrapper exited before starting the JVM ({wrapper.returncode})')
        time.sleep(0.5)
    jvm = state['jvm_pid']
    assert jvm, state
    wait_for_java(jvm, lock['java']['path'])
    runtime = json.loads(DESKTOP_RUNTIME.read_text())
    credentials.update(desktop_credentials(runtime))
    unit = f'aresos-game-{runtime["launch"]}.scope'
    folder = cgroup_folder(jvm)
    assert folder.endswith(f'/user@1001.service/aresos.slice/{unit}'), folder
    memory_high = pathlib.Path(folder, 'memory.high').read_text().strip()
    assert memory_high == str(2560 * MIB), memory_high
    environ = dict(item.split('=', 1) for item in pathlib.Path(f'/proc/{jvm}/environ').read_text().split('\0')
                   if '=' in item)
    assert environ.get('ARESOS_LAUNCH_NONCE') == runtime['nonce'], 'the JVM has the launch nonce'
    assert 'ARESOS_VIEW_TOKEN' not in environ, 'the JVM must not get the view token'
    assert environ.get('ARESOS_DESKTOP_INSTANCE') == runtime['instance']
    assert '__NV_PRIME_RENDER_OFFLOAD' not in environ, 'no NVIDIA offload without the NVIDIA driver'
    kill = run(*AS_ARES, '/usr/bin/systemctl', '--user', 'kill', '--signal=SIGKILL', unit)
    assert kill['returncode'] == 0, kill
    try:
        output, _ = wrapper.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        raise AssertionError('the JVM wrapper did not exit after the scope was killed') from None
    output = checked_excerpt('wrapper_output', output, credentials)
    assert wrapper.returncode == 128 + 9, (wrapper.returncode, output)
    for _ in range(60):
        state = desktop_status()
        if state['latched']:
            break
        time.sleep(0.5)
    assert (state['state'], state['reason'], state['latched']) == ('RECOVERY', 'killed', True), state
    time.sleep(12)  # longer than the 5 s and 10 s crash backoffs: nothing may start again by itself
    after = desktop_status()
    assert (after['state'], after['reason'], after['jvm_pid']) == ('RECOVERY', 'killed', None), after
    return dict(jvm_cgroup=folder, memory_high=memory_high, unit=unit, wrapper_exit=wrapper.returncode,
                wrapper_output=output[-2000:], after=after)


def survivors():
    rows = processes()
    wanted = {}
    for row in rows:
        if row['uid'] != 1001:
            continue
        if row['exe'] == '/usr/bin/labwc':
            wanted['labwc'] = row
        elif row['cmdline'][1:3] == ['/usr/libexec/aresos-desktop', 'supervise']:
            wanted['supervisor'] = row
        elif row['cmdline'][1:3] == ['/usr/libexec/aresos-desktop', 'session']:
            wanted['keeper'] = row
        elif row['cmdline'] == RECOVERY_TERMINAL:
            wanted['recovery terminal'] = row
    return {name: (row['pid'], row['cgroup']) for name, row in wanted.items()}


def memory_protection():
    """Package 23 review 1 (finding 9): the effective protection of the session and its ancestors, and oomd."""
    found = survivors()
    session = '/sys/fs/cgroup' + found['labwc'][1].split('::', 1)[1]
    assert '/user.slice/user-1001.slice/session-' in session and session.endswith('.scope'), session
    low = {}
    for folder in ('/sys/fs/cgroup/user.slice', '/sys/fs/cgroup/user.slice/user-1001.slice', session):
        low[folder] = pathlib.Path(folder, 'memory.low').read_text().strip()
        assert low[folder] == str(GIB), low
    for name in ('supervisor', 'recovery terminal'):
        assert '/sys/fs/cgroup' + found[name][1].split('::', 1)[1] == session, found
    avoid = {}
    for name in ('user.oomd_avoid', 'trusted.oomd_avoid'):
        try:
            avoid[name] = os.getxattr(session, name).decode(errors='replace')
        except OSError as error:
            avoid[name] = f'unset ({error.strerror})'
    assert any(not value.startswith('unset') for value in avoid.values()), avoid
    oomd = run('systemctl', 'show', 'user@1001.service', '-p', 'ManagedOOMMemoryPressure',
               '-p', 'ManagedOOMMemoryPressureLimit', '-p', 'ManagedOOMSwap')
    oomctl = run('oomctl')
    return dict(memory_low=low, oomd_avoid=avoid, user_service=oomd['stdout'], oomctl=oomctl['stdout'][-3000:],
                oomd_active=run('systemctl', 'is-active', 'systemd-oomd.service')['stdout'].strip())


PRESSURE_UNIT = 'aresos-ci-pressure.scope'
# The pressure source says where it runs, then how much it holds after each step (64 MiB, every page touched).
HOG = """
import os, sys, time
print('SCOPE', os.getpid(), open('/proc/self/cgroup').read().strip().replace('\\n', ' '), flush=True)
chunks = []
chunk_limit = int(sys.argv[1]) if len(sys.argv) > 1 else None
deadline = time.monotonic() + 55
while chunk_limit is None or time.monotonic() < deadline:
    chunk = bytearray(64 << 20)
    chunk[::4096] = b'\\1' * (len(chunk) // 4096)
    chunks.append(chunk)
    print('ALLOCATED', len(chunks) * 64, flush=True)
    if chunk_limit is not None and len(chunks) >= chunk_limit:
        chunks.pop(0)
    time.sleep(0.05)
"""
# The source must reach at least this much before it is killed, so the kill comes from real memory pressure.
PRESSURE_MIN_MIB = 1024
# Every status request to the supervisor during the pressure must be answered within this time.
RESPONSIVE = 30.0


def pressure_command(*, properties=(), chunk_limit=None):
    return [*AS_ARES, '/usr/bin/systemd-run', '--user', '--scope', '--quiet', '--slice=aresos.slice',
            f'--unit={PRESSURE_UNIT}', '--property=MemorySwapMax=0', *properties, '/usr/bin/python3', '-c', HOG,
            *([] if chunk_limit is None else [str(chunk_limit)])]


def timed_status():
    """Seconds the supervisor took to answer a status request, or None if it did not answer in time."""
    started = time.monotonic()
    try:
        result = subprocess.run([*AS_ARES, '/usr/libexec/aresos-desktop', 'status'], capture_output=True,
                                text=True, timeout=RESPONSIVE)
        elapsed = time.monotonic() - started
        checked_status(dict(stdout=result.stdout, stderr=result.stderr), desktop_credentials())
        json.loads(result.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        return None
    return elapsed if result.returncode == 0 else None


def oom_evidence(pid):
    """The kernel's or systemd-oomd's record of killing the pressure source, and its scope's systemd result."""
    kernel = run('journalctl', '-k', '-o', 'cat', '--no-pager', '-n', '3000')['stdout'].splitlines()
    oomd = run('journalctl', '-u', 'systemd-oomd.service', '-o', 'cat', '--no-pager', '-n', '200')['stdout']
    unit = run(*AS_ARES, '/usr/bin/systemctl', '--user', 'show', PRESSURE_UNIT, '-p', 'Result')['stdout'].strip()
    kernel = [line for line in kernel if f'Killed process {pid} ' in line
              or (f'/{PRESSURE_UNIT},' in line and f'pid={pid},' in line)]
    oomd = [line for line in oomd.splitlines() if PRESSURE_UNIT in line]
    return dict(kernel=kernel, oomd=oomd, unit=unit,
                proven=bool(kernel or oomd or unit == 'Result=oom-kill'))


def memory_pressure():
    """Package 23 (review 1 finding 9, review 2 finding 9): exhaust memory from a scope next to the game's. The
    source must enter that scope, allocate, and be killed for memory (kernel or systemd-oomd evidence for exactly
    that scope or process); the supervisor answers throughout, and the compositor, the supervisor, its keeper and
    the recovery terminal survive."""
    before = survivors()
    assert set(before) == {'labwc', 'supervisor', 'keeper', 'recovery terminal'}, before
    hog = subprocess.Popen(pressure_command(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True)
    lines = []

    def read():
        for line in hog.stdout:
            lines.append(line.rstrip('\n'))
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    answers = []
    deadline = time.monotonic() + 600
    while hog.poll() is None and time.monotonic() < deadline:
        if any(line.startswith('ALLOCATED ') for line in lines):
            answers.append(timed_status())
        time.sleep(0.5)
    if hog.poll() is None:
        hog.kill()
        hog.wait()
        raise AssertionError(('the pressure source was not stopped within 600 s', lines[-5:]))
    reader.join(10)
    hog.stdout.close()
    scope = [line.split(' ', 2) for line in lines if line.startswith('SCOPE ')]
    assert scope, ('the pressure source never ran in its scope', hog.returncode, lines[-5:])
    pid, cgroup = int(scope[0][1]), scope[0][2]
    assert cgroup.endswith(f'/aresos.slice/{PRESSURE_UNIT}'), ('the pressure source ran elsewhere', cgroup)
    allocated = max([int(line.split()[1]) for line in lines if line.startswith('ALLOCATED ')], default=0)
    assert allocated >= PRESSURE_MIN_MIB, ('the pressure source ended before it made pressure', allocated,
                                           hog.returncode, lines[-5:])
    assert hog.returncode in (128 + 9, -9), ('the pressure source was not killed', hog.returncode, lines[-5:])
    evidence = oom_evidence(pid)
    assert evidence['proven'], ('no kernel or systemd-oomd record of killing the pressure source', evidence)
    assert answers and all(answer is not None for answer in answers), (
        'the supervisor did not answer within %d s during the pressure' % RESPONSIVE, answers)
    after = survivors()
    assert after == before, ('a protected process did not survive', before, after)
    state = desktop_status()
    return dict(hog_exit=hog.returncode, pid=pid, cgroup=cgroup, allocated_mib=allocated, status_seconds=answers,
                survivors=after, supervisor_state=state['state'], evidence=evidence)


# Package 23b: the startup cover in the real session. A fresh VM is in SETUP (no account, no hub), where the
# supervisor never shows it, so the check starts it by hand as ares in the labwc session, over the SETUP view and
# the recovery terminal; the host takes the screenshot between 'cover' and 'cover-stop'. Before that, 'cover'
# requires fontconfig to give the cover Space Grotesk as ares in the session (review 1, finding 1).
COVER = {}
COVER_TOP, COVER_BOTTOM = (26, 25, 30), (13, 13, 16)  # #1a191e, #0d0d10
SPACE_GROTESK = '/usr/share/fonts/aresos/SpaceGrotesk-Variable.ttf'


def ppm_corners(path):
    """Top-left and bottom-right pixels of a binary PPM (grim -t ppm)."""
    data = pathlib.Path(path).read_bytes()
    fields, offset = [], 0
    while len(fields) < 4:
        while data[offset:offset + 1].isspace():
            offset += 1
        end = offset
        while not data[end:end + 1].isspace():
            end += 1
        fields.append(data[offset:end])
        offset = end
    width, height, pixels = int(fields[1]), int(fields[2]), data[offset + 1:]
    last = ((height - 1) * width + width - 1) * 3
    return tuple(pixels[0:3]), tuple(pixels[last:last + 3])


def near(pixel, expected):
    return all(abs(a - b) <= 3 for a, b in zip(pixel, expected))


def session_fonts(env):
    """Review 1, finding 1: the file fontconfig gives the cover's two faces as ares in the real session. In the
    deployed image /usr has mtime 0, so a font cache made before /usr/share/fonts/aresos existed would hide package
    31's font here (the image check's container cannot see that); build.sh rebuilds the cache."""
    found = {}
    for pattern in ('Space Grotesk:bold', 'Space Grotesk'):
        result = run(*env, '/usr/bin/fc-match', '-f', '%{file}', pattern)
        assert result['returncode'] == 0, result
        found[pattern] = result['stdout']
    if set(found.values()) != {SPACE_GROTESK}:
        mtimes = run('stat', '-c', '%n %Y', '/usr/share/fonts', '/usr/share/fonts/aresos')
        raise AssertionError(f'fontconfig does not give the cover Space Grotesk: {found}; {mtimes}')
    return found


def cover_start():
    supervisor = [r for r in processes() if r['uid'] == 1001
                  and r['cmdline'][1:3] == ['/usr/libexec/aresos-desktop', 'supervise']]
    assert len(supervisor) == 1, process_commands(supervisor)
    display = supervisor[0]['env'].get('WAYLAND_DISPLAY')
    assert display, 'the supervisor has no WAYLAND_DISPLAY'
    env = [*AS_ARES, f'WAYLAND_DISPLAY={display}']
    fonts = session_fonts(env)
    COVER['process'] = subprocess.Popen([*env, '/usr/libexec/aresos-cover'], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    shot = pathlib.Path('/tmp/aresos-ci-cover.ppm')
    corners = None
    for _ in range(60):
        time.sleep(0.5)
        assert COVER['process'].poll() is None, COVER['process'].communicate()[0]
        # grim writes the picture to stdout as bytes (run() would decode it as text).
        result = subprocess.run([*env, '/usr/bin/grim', '-t', 'ppm', '-'], capture_output=True, timeout=60)
        if result.returncode == 0:
            shot.write_bytes(result.stdout)
            corners = ppm_corners(shot)
            if near(corners[0], COVER_TOP) and near(corners[1], COVER_BOTTOM):
                break
    else:
        raise AssertionError(f'the cover never covered the screen (corners {corners})')
    pids = [r['pid'] for r in processes() if r['uid'] == 1001 and r['cmdline'][1:2] == ['/usr/libexec/aresos-cover']]
    assert len(pids) == 1, pids
    COVER['pid'] = pids[0]
    row = next(r for r in processes() if r['pid'] == pids[0])
    assert row['env'].get('WAYLAND_DISPLAY') == display, process_commands([row])
    return dict(returncode=0, pid=pids[0], corners=corners, display=display, fonts=fonts,
                stdout='COVER_UP corners %s; fontconfig as ares: %s' % (corners, fonts))


def cover_stop():
    process, pid = COVER.pop('process'), COVER.pop('pid')
    started = time.monotonic()
    os.kill(pid, 15)

    def ended():
        try:
            return pathlib.Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0] == 'Z'
        except OSError:
            return True
    while not ended() and time.monotonic() - started < 10:
        time.sleep(0.02)
    took = time.monotonic() - started
    # runuser hands on the cover's own exit status.
    output = process.communicate(timeout=10)[0].decode(errors='replace')
    assert process.returncode == 0 and took < 2.0, (process.returncode, took, output)
    assert not pathlib.Path(f'/proc/{pid}').exists()
    return dict(returncode=0, seconds=round(took, 3), output=output[-2000:],
                stdout=f'COVER_STOPPED by SIGTERM in {took:.3f} s, exit 0')


def shortcut_reached_the_supervisor():
    """Package 23b, PLAN-GAP 2: Super+Ctrl+Escape (sent by the host before 'shortcut') also ran the supervisor's
    hide-cover as ares in the session. The VM is in SETUP, never covered, so the supervisor logs that no cover is up;
    the command itself answers the same and changes nothing."""
    log = pathlib.Path('/var/home/ares/.local/state/aresos/desktop.log')
    for _ in range(40):
        excerpt = checked_excerpt('supervisor_log', log.read_text(errors='replace'), desktop_credentials())
        if 'hide-cover (Super+Ctrl+Escape): no startup cover is up' in excerpt:
            break
        time.sleep(0.25)
    else:
        raise AssertionError('Super+Ctrl+Escape never reached the supervisor: ' + excerpt[-2000:])
    before = desktop_status()
    result = run(*AS_ARES, '/usr/libexec/aresos-desktop', 'hide-cover')
    assert (result['returncode'], result['stdout'].strip()) == (0, 'No startup cover is up.'), result
    after = desktop_status()
    assert (after['state'], after['reason'], after['cover']) == (before['state'], before['reason'], False), after
    return dict(state=after['state'], reason=after['reason'], answer=result['stdout'].strip())


NATIVE_HOME = ['/usr/bin/python3', '/usr/libexec/aresos-home']
HOME_END = ('the native home ', '; retry in ')
# Package 366: the lines Super leaves, where each lands. The supervisor's in desktop.log (also the journal), the
# helper's in shell.log; the native home's stderr is not readable here.
SUPER_LINES = {'signalled': ('desktop.log', 'search (Super): signalled the helper'),
               'not signalled': ('desktop.log', 'search (Super): no live, acknowledged helper could be signalled'),
               'asked': ('shell.log', 'Super: asked the native search'),
               'keyboard': ('shell.log', 'Super: the native search has the keyboard'),
               'closed': ('shell.log', 'Super: the native search closed'),
               'ignored': ('shell.log', 'Super ignored: ')}
SUPER_WAIT = 30.0
# The supervisor logs the home's end once the recovery key's kill lands (B365 E waits up to 60 s for a home).
HOME_END_WAIT = 60.0


def super_lines():
    """How many of each Super line the logs hold. A line counts once, for the message it ends with (`asked` is not
    `asked ... again`) or, for `ignored`, the reason it starts."""
    counts = {}
    for key, (name, message) in SUPER_LINES.items():
        try:
            lines = (ARES_STATE / name).read_text(errors='replace').splitlines()
        except FileNotFoundError:
            lines = []
        counts[key] = sum((message in line) if message.endswith(': ') else line.endswith(message) for line in lines)
    return counts


def logs_excerpt():
    credentials = desktop_credentials()
    return {name: checked_excerpt(name, (ARES_STATE / name).read_text(errors='replace')[-2000:], credentials)
            for name in ('desktop.log', 'shell.log') if (ARES_STATE / name).exists()}


def native_home_up():
    """Package 366: one native home, as ares in aresos-home.scope, that stayed the same process for HOME_STEADY with
    no end logged. The host waits for it before any key: the recovery key's first action ends that scope, and Super
    needs the home's view connected (a home seen just after its start may not have said hello yet)."""
    deadline = time.monotonic() + 120
    while True:
        home = [r for r in processes() if r['cmdline'] == NATIVE_HOME and r['uid'] == 1001
                and r['cgroup'].endswith('/aresos.slice/aresos-home.scope')]
        if len(home) == 1 and (identity := process_identity(home[0]['pid'])) is not None:
            ends = logged('desktop.log', *HOME_END)
            time.sleep(HOME_STEADY)
            if process_identity(home[0]['pid']) == identity and logged('desktop.log', *HOME_END) == ends:
                return dict(returncode=0, pid=home[0]['pid'], started=identity[1], home_ends=ends,
                            lines=super_lines(), stdout=f'the native home is up and steady (pid {home[0]["pid"]})')
        if time.monotonic() >= deadline:
            raise AssertionError(('no steady native home as ares in aresos-home.scope', len(home), logs_excerpt()))
        time.sleep(1)


def wait_lines(before, done):
    """The Super lines once done(counts, before) gives a result other than None; an AssertionError after SUPER_WAIT."""
    deadline = time.monotonic() + SUPER_WAIT
    while True:
        counts = super_lines()
        if (result := done(counts, before)) is not None:
            return result, counts
        if time.monotonic() >= deadline:
            raise AssertionError(('no Super line came', before, counts, logs_excerpt()))
        time.sleep(0.25)


def super_opened(request):
    """Package 366, the VM check of Super (fresh, SETUP): the host has sent a lone meta_l. The supervisor signals its
    helper, the helper asks the native search, and the search reports that it has the keyboard. `opened` is False,
    for the host to press Super again, only while the helper or the home's view was not ready yet: the supervisor had
    no acknowledged helper to signal, or the helper had no native search to ask (route 3's `Super ignored`)."""
    before = request['lines']

    def grew(key):
        return lambda counts, old: True if counts[key] > old[key] else None

    signalled, counts = wait_lines(before, lambda counts, old: (
        True if counts['signalled'] > old['signalled'] else False if counts['not signalled'] > old['not signalled']
        else None))
    if not signalled:
        return dict(returncode=0, opened=False, lines=counts, stdout='Super: no acknowledged helper yet')
    asked, counts = wait_lines(before, lambda counts, old: (
        True if counts['asked'] > old['asked'] else False if counts['ignored'] > old['ignored'] else None))
    if not asked:
        return dict(returncode=0, opened=False, lines=counts, stdout='Super: no native search to ask yet')
    # A late answer still counts (the helper logs it whenever it comes).
    _, counts = wait_lines(before, grew('keyboard'))
    return dict(returncode=0, opened=True, lines=counts,
                stdout='Super reached the supervisor, the helper and the native search, which has the keyboard')


def super_closed(request):
    """Escape (sent by the host) closed the native search, and the home that showed it is still the same process: the
    search's beat ended nothing. Returns the home's end count for the recovery key's wait."""
    _, counts = wait_lines(request['lines'], lambda counts, old: True if counts['closed'] > old['closed'] else None)
    assert process_identity(request['pid']) is not None, 'the native home ended while its search was open'
    assert process_identity(request['pid'])[1] == request['started'], 'the native home was replaced'
    return dict(returncode=0, lines=counts, home_ends=logged('desktop.log', *HOME_END),
                stdout='Escape closed the native search; the same home still runs')


def recovery_key_ended_the_home(home_ends):
    """Package 366: Super+Ctrl+Escape's first action, the real `systemctl --user kill --signal=SIGKILL
    aresos-home.scope`, ended the home: the supervisor logs its end. labwc starts the kill without waiting, so this
    comes before desktop_session's home wait, which could otherwise see the old home just before the kill lands."""
    assert isinstance(home_ends, int), home_ends
    deadline = time.monotonic() + HOME_END_WAIT
    while (ends := logged('desktop.log', *HOME_END)) <= home_ends:
        if time.monotonic() >= deadline:
            raise AssertionError(('the recovery key did not end the native home', logs_excerpt()))
        time.sleep(0.25)
    return dict(home_ends_before=home_ends, home_ends=ends)


def check(action, request):
    if action == 'world-switch':
        present = request['present']
        if present is True:
            assert WORLD_SWITCH.is_file(), 'Picture boot is missing the world switch'
        else:
            assert present is False and not os.path.lexists(WORLD_SWITCH), 'guardian boot has the world switch'
        return dict(returncode=0, present=present)
    if action == 'console-keymap':
        return console_keymap.check()
    if action == 'after-update-probe':
        # Package 370. Imported here: a layer that carries this file without the probe loses only this action.
        import after_update_probe
        return after_update_probe.check()
    if action == 'policy':
        wait_session()
        regressions = run('python3', str(HERE / 'updater_regressions.py'))
        assert regressions['returncode'] == 0, regressions
        print(regressions['stdout'], flush=True)
        return run('bash', str(HERE / 'guest.sh'))
    if action == 'recovery':
        for _ in range(100):
            if pathlib.Path('/sys/class/tty/tty0/active').read_text().strip() == 'tty3':
                break
            time.sleep(0.1)
        else:
            raise TimeoutError('Recovery shortcut did not select tty3')
        getty = run('systemctl', 'show', 'getty@tty3.service', '-p', 'ActiveState', '-p', 'MainPID')
        assert 'ActiveState=active\n' in getty['stdout'], getty
        pid = int(next(line.split('=', 1)[1] for line in getty['stdout'].splitlines() if line.startswith('MainPID=')))
        assert pid > 0, getty
        cmdline = pathlib.Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0', b' ').decode()
        tty = os.readlink(f'/proc/{pid}/fd/0')
        assert 'agetty' in cmdline and tty == '/dev/tty3', (cmdline, tty)
        assert pathlib.Path('/sys/class/tty/tty0/active').read_text().strip() == 'tty3'
        result = run('python3', str(HERE / 'pam_check.py'), input=json.dumps({'password': request['password']}))
        result.update(getty=getty, getty_cmdline=cmdline, getty_tty=tty)
        return result
    if action == 'power-events':
        return run('python3', str(HERE / 'power-events.py'))
    if action == 'native-home':
        return native_home_up()
    if action == 'super-open':
        return super_opened(request)
    if action == 'super-closed':
        return super_closed(request)
    if action == 'shortcut':
        result = wait_session(extra_terminal=True)
        result['hide_cover'] = shortcut_reached_the_supervisor()
        result['home_end'] = recovery_key_ended_the_home(request.get('home_ends'))
        # Package 21 review 5: the session, its terminal and the recovery
        # terminal started although broken copies of every startup command
        # head the daily account's ~/.local/bin; none of them may have run.
        names = (HERE / 'shadow-names.txt').read_text().split()
        missing = [name for name in names if not os.access(f'/var/home/ares/.local/bin/{name}', os.X_OK)]
        assert names and not missing, ('shadowing programs missing', missing)
        result['terminals'] = terminal_shells(result['stdout'].split())
        result['desktop'] = desktop_session()
        result['memory_protection'] = memory_protection()
        result['game_scope'] = desktop_jvm()
        result['pressure'] = memory_pressure()
        # greetd's wrapper (non-interactive, not a login shell) sources
        # /etc/profile before the session: its profile scripts keep the system PATH.
        # Review 6: a missing probe or no wrapper record fails instead of passing.
        probe = pathlib.Path('/tmp/aresos-ci-profile-path')
        assert probe.is_file(), 'the profile probe recorded nothing'
        lines = probe.read_text().splitlines()
        wrappers = []
        for line in lines:
            arg0, flags, login, path = line.split('|', 3)
            if 'i' not in flags and not arg0.startswith('-') and not login:
                wrappers.append(path)
        assert wrappers, ('no non-interactive, non-login profile run (greetd wrapper) recorded', lines)
        for path in wrappers:
            assert '/var/home/ares/.local/bin' not in path.split(':'), ('session wrapper got the daily PATH', lines)
        result['profile_paths'] = lines
        ran = pathlib.Path('/tmp/aresos-ci-shadow-ran')
        assert not ran.exists(), ('a shadowing program ran', ran.read_text())
        result['shadowed'] = names
        return result
    if action == 'cover':
        return cover_start()
    if action == 'cover-stop':
        return cover_stop()
    if action == 'guardian-arm':
        # Package 25: the stand-in game, the seeded home and the watchers for the power key that follows. Imported
        # here: a layer that carries this file without guardian.py loses only this action.
        import guardian
        return guardian.arm(request)
    if action.startswith('world-'):
        import world_off
        return world_off.check(action, request)
    if action == 'export':
        return dict(returncode=0, files={name: export_bytes(pathlib.Path(path).read_bytes())
                                       for name, path in EXPORTS.items() if pathlib.Path(path).exists()})
    if action == 'prepare-poweroff':
        # A separate cgroup without shutdown dependencies keeps the follower
        # alive after this check service stops. A cursor closes the startup gap.
        command = functools.partial(run, timeout=POWEROFF_COMMAND_WAIT)
        journal = command('journalctl', '--lines=1', '--show-cursor', '--no-pager', '--output=cat')
        assert journal['returncode'] == 0, journal
        cursor = journal['stdout'].rsplit('-- cursor: ', 1)[1].strip()
        assert cursor and '\n' not in cursor, journal
        follower = command('systemd-run', '--quiet', '--unit=aresos-ci-journal',
                           '--property=DefaultDependencies=no', '--property=IgnoreOnIsolate=yes',
                           '--property=Type=exec', '--property=StandardOutput=tty',
                           '--property=TTYPath=/dev/ttyS0', '/usr/bin/journalctl',
                           '--follow', f'--after-cursor={cursor}', '--no-pager', '--output=short-monotonic')
        assert follower['returncode'] == 0, follower
        assert command('logger', '--tag', 'aresos-ci', 'ARESOS_JOURNAL_READY')['returncode'] == 0
        boot_id = pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip().replace('-', '')
        assert command('logger', '--tag', 'aresos-ci', 'ARESOS_POWER_KEY_ARMED')['returncode'] == 0
        for operation in ('--flush', '--sync'):
            result = command('journalctl', operation)
            assert result['returncode'] == 0, result
        persistent = pathlib.Path('/var/log/journal')
        files = [str(path.relative_to(persistent)) for path in persistent.rglob('*.journal')]
        assert files, 'No persistent journal files before poweroff'
        config = command('systemd-analyze', 'cat-config', 'systemd/journald.conf')
        assert config['returncode'] == 0, config
        return dict(returncode=0, journal_unit='aresos-ci-journal.service', after_cursor=cursor,
                    boot_id=boot_id, persistent_files=files, journald_config=config['stdout'])
    layer = layer_actions()
    if action in layer:
        return layer[action](request)
    raise ValueError(f'Unknown check: {action}')


@functools.cache
def layer_actions():
    """Package 18c (agreed change 8): a test layer above this one adds its own
    actions as files in actions.d, each with ACTIONS = {name: function(request)}.
    The fixed actions above come first; a layer can add actions, never replace one."""
    actions = {}
    for path in sorted((HERE / 'actions.d').glob('*.py')):
        spec = importlib.util.spec_from_file_location(f'aresos_ci_layer_{path.stem}', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert not actions.keys() & module.ACTIONS.keys(), f'{path} repeats an action'
        actions.update(module.ACTIONS)
    return actions


def reply(request):
    try:
        result = check(request['action'], request)
    except Exception as error:
        result = dict(returncode=1, stderr=traceback.format_exc())
        if files := getattr(error, 'files', None):
            result['files'] = files
    return dict(id=request['id'], **result)


def main():
    port = pathlib.Path('/dev/virtio-ports/org.aresos.ci')
    deadline = time.monotonic() + 60
    while not port.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError('CI virtio port absent')
        time.sleep(0.2)
    with port.open('r+b', buffering=0) as stream:
        incoming = Frames(stream.read)

        def send(value):
            data = frame(value)
            while data:
                written = stream.write(data)
                if not written:
                    raise EOFError('CI virtio port stopped accepting data')
                data = data[written:]

        send(dict(ready=True, protocol=1))
        while True:
            send(reply(incoming.receive()))


if __name__ == '__main__':
    main()
