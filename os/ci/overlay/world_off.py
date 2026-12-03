"""Gate 2's disposable guest actions. The host checks both boots' journals after power-off."""
import contextlib
import fcntl
import json
import os
import pathlib
import pwd
import re
import select
import signal
import subprocess
import sys
import tempfile
import time

import after_update_probe
import checks
import guardian

STATE = pathlib.Path(guardian.STATE) / 'desktop.json'
SETTINGS = pathlib.Path(guardian.HOME) / '.config/aresos/settings.json'
LOCK = pathlib.Path(guardian.RUNTIME) / 'aresos/desktop.lock'
STOP_BLOCK = LOCK.with_name('desktop-stopping.json')
LAUNCH_LOG = STATE.with_name('desktop.log')
BOOT = pathlib.Path('/proc/sys/kernel/random/boot_id')
PRISM = '/usr/bin/prismlauncher'
LAUNCHER = guardian.HERE / 'world-launch.sh'
PRESSURE = pathlib.Path('/proc/pressure/memory')
PRESSURE_PORTION = 6  # observe at least one of the supervisor's five-second sampler intervals
PICTURE_HEALTH_WAIT = 90  # HOME_HEALTHY is one minute, plus time to bring up the scope and helper.
OFF_REPLY = 'Stopped: the home was saved first; Minecraft closed. Picture is now your home.'
ON_REPLY = 'Minecraft is starting.'
WAIT_REPLY = 'Memory is nearly full. The world starts when there is room.'
LOGOUT_REPLY = 'Logged out: Minecraft was not running.'
STATUS_FIELDS = ('ok', 'state', 'reason', 'ready', 'jvm_pid', 'helper', 'labwc', 'lifecycle', 'stopping', 'latched',
                 'home_healthy')
STOP_FIELDS = ('open', 'kind', 'phase', 'save', 'sigterm', 'close', 'status', 'style')


def wait(what, seconds, observe, interval=0.25):
    deadline = time.monotonic() + seconds
    while True:
        if result := observe():
            return result
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError(f'{what} did not happen within {seconds} s')
        time.sleep(min(interval, left))


def require_command(result, what):
    assert result['returncode'] == 0, (what, result['returncode'])
    return result['stdout'].strip()


def cli(*words):
    return guardian.run(*guardian.AS_ARES, guardian.DESKTOP, *words, timeout=75)


def status():
    result = guardian.run(*guardian.AS_ARES, guardian.DESKTOP, 'status', timeout=12)
    if result['returncode'] != 0:
        return None  # keeper hand-off, or a not-yet-started session
    reply = json.loads(result['stdout'])
    assert reply.get('ok') is True, 'status did not give a successful reply'
    return {key: reply[key] for key in STATUS_FIELDS}


def boot_id():
    return BOOT.read_text().strip().replace('-', '')


def read_record(path, key):
    value = json.loads(path.read_text())
    assert isinstance(value, dict) and type(value.get(key)) is int and value[key] == 1, (
        f'{path.name}: expected a version 1 object')
    return value


def disk():
    settings = read_record(SETTINGS, 'version')
    desktop = read_record(STATE, 'schema')
    stop = desktop.get('stop')
    assert stop is None or isinstance(stop, dict), 'desktop.json has an invalid stop'
    if stop is not None:
        assert type(stop.get('open')) is bool, 'desktop.json has no stop open flag'
    choice = desktop.get('choice')
    assert choice is None or isinstance(choice, dict) and choice.get('what') in ('closed', 'waits'), (
        'desktop.json has an invalid choice')
    return dict(settings=dict(version=settings['version'], home=settings['home']),
                desktop=dict(schema=desktop['schema'], choice=choice and choice['what'],
                             stop={key: stop.get(key) for key in STOP_FIELDS} if stop else None))


def starts():
    log = LAUNCH_LOG.read_text()
    assert log.strip(), 'the desktop log is empty'
    return dict(launcher=len(re.findall(r' launch [0-9a-f]+: Prism started \(', log)),
                jvm=len(re.findall(r' launch [0-9a-f]+: the game is starting\b', log)))


def labwc_signals():
    return LAUNCH_LOG.read_text().count('SIGTERM sent to labwc; waiting for the session to end')


def lock_state():
    # An absent lock path is a fixture error. Opening with O_CREAT would turn this into a false green.
    with LOCK.open('rb') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 'held'
        return 'free'


def process_stat(pid):
    try:
        fields = pathlib.Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    except FileNotFoundError:
        return None
    state, parent, ticks = fields[0], fields[1], fields[19]
    return None if state == 'Z' else (state, int(parent), int(ticks))


def identity(pid):
    found = process_stat(pid)
    return [pid, found[2]] if found else None


def signal_process(process, number):
    pid, _ = process
    fd = os.pidfd_open(pid)
    try:
        if identity(pid) != process:
            raise ProcessLookupError(f'PID {pid} changed before signalling it')
        signal.pidfd_send_signal(fd, number)
    finally:
        os.close(fd)


def is_stopped(process):
    found = process_stat(process[0])
    return found is not None and found[0] == 'T' and found[2] == process[1]


def resume(process):
    with contextlib.suppress(ProcessLookupError):
        signal_process(process, signal.SIGCONT)


def session():
    rows = [r for r in checks.processes() if r['uid'] == 1001]
    matches = dict(
        labwc=[r for r in rows if r['exe'] == '/usr/bin/labwc'],
        keeper=[r for r in rows if r['cmdline'][1:3] == [guardian.DESKTOP, 'session']],
        supervisor=[r for r in rows if r['cmdline'][1:3] == [guardian.DESKTOP, 'supervise']],
        helper=[r for r in rows if r['cmdline'][1:2] == ['/usr/libexec/aresos-shell']],
    )
    if any(len(found) != 1 for found in matches.values()):
        return None
    processes = {key: identity(found[0]['pid']) for key, found in matches.items()}
    if not all(processes.values()):
        return None
    scope = matches['labwc'][0]['cgroup'].rsplit('/', 1)[-1]
    assert re.fullmatch(r'session-[0-9a-z]+\.scope', scope), 'labwc has no login scope'
    parent = process_stat(processes['supervisor'][0])
    if not parent or parent[1] != processes['keeper'][0]:
        return None
    return dict(processes, scope=scope)


def java_path():
    value = json.loads(pathlib.Path('/usr/share/aresos/minecraft/desktop.lock.json').read_text())
    return value['java']['path']


def game_command():
    return ['/usr/libexec/aresos-desktop-java', java_path(), str(guardian.GAME), 'world', str(guardian.SAVE_MS)]


def still_in_world():
    reply = status()
    if not reply or reply['state'] != 'IN_WORLD' or not reply['lifecycle'] or not reply['ready']:
        return None
    jvm = reply['jvm_pid']
    assert type(jvm) is int and jvm > 0, 'IN_WORLD gave no JVM PID'
    java = os.path.realpath(java_path())
    assert os.path.realpath(os.readlink(f'/proc/{jvm}/exe')) == java, 'IN_WORLD did not use the pinned Java'
    command = pathlib.Path(f'/proc/{jvm}/cmdline').read_bytes().split(b'\0')
    assert os.fsencode(guardian.GAME) in command and b'world' in command, 'the wrapper started a different JVM'
    process = identity(jvm)
    assert process and lock_state() == 'held', 'the game did not hold the wrapper lock'
    return dict(status=reply, jvm=process, lock='held', starts=starts())


def running_game():
    return wait('pinned fixture JVM, accepted lifecycle and IN_WORLD', 120, still_in_world)


def arm():
    def setup_ready():
        if not pathlib.Path(guardian.INSTANCE, 'minecraft').is_dir() or not session():
            return None
        reply = status()
        return reply and reply['state'] in ('SETUP', 'AUTH_REQUIRED') and reply['helper'] and reply['labwc']

    wait('the real session and initial launcher setup', 120, setup_ready)
    require_command(guardian.run(*guardian.AS_ARES, '/usr/bin/python3', str(guardian.HERE / 'guardian.py'),
                                 'seed', timeout=20), 'seed the disposable world')
    # The first game comes in through the wrapper as the guardian's game does. Real Prism can remain until reboot.
    guardian.detached('aresos-ci-world-game', 'aresos-ci-world-game', *game_command(), user=pwd.getpwuid(1001).pw_name,
                      properties=['--property=SuccessExitStatus=143', '--setenv=INST_ID=AresDesktop',
                                  f'--setenv=INST_DIR={guardian.INSTANCE}',
                                  f'--working-directory={guardian.INSTANCE}/minecraft'])
    return dict(boot_id=boot_id(), **running_game())


def prism_memory(pids):
    rows = []
    for pid in pids:
        try:
            lines = pathlib.Path(f'/proc/{pid}/status').read_text().splitlines()
        except FileNotFoundError:
            continue
        except OSError:
            lines = []
        if any(line.startswith(('State:\tZ', 'State:\tX')) for line in lines):
            continue
        rss = next((int(line.split()[1]) for line in lines if line.startswith('VmRSS:')), None)
        rows.append(dict(pid=pid, rss_kib=rss))
    return dict(count=len(rows), rss_kib=sum(row['rss_kib'] or 0 for row in rows), processes=rows)


def world_off(jvm):
    assert still_in_world()['jvm'] == jvm, 'the fixture changed before world off'
    result = cli('world', 'off')
    said = require_command(result, 'world off')
    assert said == OFF_REPLY, 'world off did not report a saved close and Picture'
    wait('the original JVM to end and the wrapper lock to be free', 15,
         lambda: identity(jvm[0]) != jvm and lock_state() == 'free')
    reply = status()
    return dict(boot_id=boot_id(), status=reply, files=disk(), starts=starts(), lock=lock_state(),
                jvm_gone=True, command=dict(returncode=result['returncode'], stdout=said),
                prism=prism_memory(guardian.ours(guardian.is_prism)))


def home_snapshot():
    home = checks.native_home_up()
    current = wait('the session process identities', 15, session)
    scope = guardian.show('aresos-home.scope', 'ActiveState', user=True)
    assert scope['ActiveState'] == 'active', 'the home scope is not active'
    return dict(boot_id=boot_id(), session=current, status=status(), files=disk(), starts=starts(),
                home={k: home[k] for k in ('pid', 'started', 'lines')}, home_scope=scope['ActiveState'],
                prism=guardian.ours(guardian.is_prism),
                java=guardian.ours(lambda exe, _: pathlib.Path(exe).name == 'java'))


def picture_boot():
    unit = after_update_probe.own_run()
    program = after_update_probe.shipped()
    wait('after-update to judge the Picture session healthy', PICTURE_HEALTH_WAIT,
         lambda: program.ask_desktop() == program.HEALTHY, interval=1)
    return dict(home_snapshot(), after_update_unit=unit, health=program.HEALTHY)


def handoff(old):
    before = wait('old supervisor and its keeper', 15, session)
    assert before['supervisor'] == old, 'the supervisor changed before SIGKILL'
    signal_process(old, signal.SIGKILL)
    return await_replacement(before)


def await_replacement(before):
    old = before['supervisor']

    def replaced():
        current = session()
        if current and current['supervisor'] != old and identity(old[0]) != old:
            return current
        return None

    new = wait('a new supervisor after SIGKILL', 60, replaced)
    for name in ('keeper', 'labwc', 'scope'):
        assert new[name] == before[name], f'{name} changed with the supervisor'
    return new


def install_launcher():
    # The second boot first proves zero real Prism processes. Then substitute only the executable at door 1.
    # No account or game content is added. Every JVM still goes through the shipped wrapper and helper.
    require_command(guardian.run('mount', '--bind', str(LAUNCHER), PRISM, timeout=15), 'bind the CI launcher')
    assert os.path.samefile(LAUNCHER, PRISM), 'the launcher substitution is missing'


def launch(args):
    # Runs as the guest session user inside the supervisor's real Prism scope.
    assert args[:4] == ['--launch', 'AresDesktop', '--world', 'AresHub'], 'expected the seeded home launch'
    files = disk()
    assert files['settings']['home'] == 'minecraft' and files['desktop']['choice'] is None, (
        'the launcher arrived before the admitted choice was consumed on disk')
    require_command(guardian.run('/usr/bin/logger', '--tag', 'aresos-ci-world-launch',
                                 'WORLD_OFF_LAUNCH settings=minecraft choice=consumed', timeout=10),
                    'record the launcher entry')
    os.environ.update(INST_ID='AresDesktop', INST_DIR=guardian.INSTANCE)
    os.chdir(guardian.INSTANCE + '/minecraft')
    command = ['/usr/bin/systemd-cat', '--identifier=aresos-ci-world-game', *game_command()]
    os.execv(command[0], command)


def psi():
    line, = [line for line in PRESSURE.read_text().splitlines() if line.startswith('some ')]
    value = float(dict(word.split('=', 1) for word in line.split()[1:])['avg10'])
    assert 0 <= value <= 100, 'unusable guest PSI avg10'
    return value


def clear_pressure(while_high=lambda: None):
    def observe():
        value = psi()
        if value <= 10:
            return [value]  # 0.0 is a valid sample.
        while_high()
        return None

    return wait('free memory (PSI avg10 <= 10)', 60, observe)[0]


def world_on():
    reading = clear_pressure()
    before = starts()
    result = cli('world', 'on')
    said = require_command(result, 'world on')
    assert said == ON_REPLY, 'world on did not report a start'
    return dict(boot_id=boot_id(), **running_game(), files=disk(), before=before, psi=reading,
                command=dict(returncode=result['returncode'], stdout=said))


@contextlib.contextmanager
def pressure_source():
    # Reuse the touch-every-page allocator, recycling its chunks above MemoryHigh. The capped scope
    # supplies real reclaim pressure without asking the kernel to OOM the source or the session.
    command = checks.pressure_command(chunk_limit=4,
                                      properties=['--property=MemoryHigh=64M', '--property=MemoryMax=768M'])
    with tempfile.TemporaryFile(dir='/run') as output:
        hog = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT)
        try:
            yield hog, output
        finally:
            if hog.poll() is None:
                stopped = guardian.run(*guardian.AS_ARES, 'systemctl', '--user', 'stop', checks.PRESSURE_UNIT, timeout=15)
                if hog.poll() is None:
                    require_command(stopped, 'stop the memory-pressure scope')
            hog.wait(timeout=15)


def pressure_allocation(output):
    lines = os.pread(output.fileno(), 65536, 0).decode(errors='replace').splitlines()
    scope = [line.split(' ', 2) for line in lines if line.startswith('SCOPE ')]
    if not scope:
        return None  # not in its scope yet
    assert scope[0][2].endswith(f'/aresos.slice/{checks.PRESSURE_UNIT}'), 'the memory hog ran outside its scope'
    return max((int(line.split()[1]) for line in lines if line.startswith('ALLOCATED ')), default=0)


def pressure_exit_note(returncode, output):
    output.seek(0)
    lines = output.read().decode(errors='replace').splitlines()
    last = lines[-1] if lines else '(no output)'
    return f'the memory-pressure source ended with return code {returncode}: {last}'


def pressure_wait():
    before, samples, allocated = starts(), [], None
    with pressure_source() as (hog, output):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and hog.poll() is None:
            samples.append(psi())
            allocated = pressure_allocation(output)
            # Not a size: MemoryHigh holds the source back so hard that it may never finish its second chunk.
            if allocated is not None and len(samples) >= 3 and min(samples[-3:]) > 10:
                break
            time.sleep(0.5)
        else:
            assert starts() == before, 'the game started without world on during the pressure attempt'
            returncode = hog.poll()
            if returncode is not None:
                why = pressure_exit_note(returncode, output)
            elif allocated is None:
                why = 'the memory-pressure source did not report its scope'
            else:
                why = 'PSI avg10 did not stay above 10 for three samples'
            return dict(outcome='unavailable', why=why, samples=samples, allocated_mib=allocated)

        result = cli('world', 'on')
        said = require_command(result, 'world on under pressure')
        command = dict(returncode=result['returncode'], stdout=said)
        reading = psi()
        if said == ON_REPLY and reading <= 10:
            proof = dict(why='PSI dropped during the world on request', psi=reading, command=command)
        else:
            assert said == WAIT_REPLY, 'world on did not report that it would wait for memory'
            waiting, files = status(), disk()
            waiting_on_disk = waiting and (waiting['state'], waiting['reason']) == ('OFF', 'waits') and (
                files['desktop']['choice'] == 'waits')
            if not waiting_on_disk:
                reading = psi()
                assert reading <= 10, 'the waiting state or choice was absent while pressure stayed high'
                proof = dict(why='PSI dropped before the waiting state could be sampled', psi=reading, command=command)
            else:
                proof = observe_wait(hog, before) | dict(waited=dict(status=waiting, files=files, command=command))
        if proof['why'] and (returncode := hog.poll()) is not None:
            proof['why'] = pressure_exit_note(returncode, output)
    if 'waited' in proof:
        def no_start():
            assert starts() == before, 'a launch was attempted before the pressure cleared'

        proof['clear_psi'] = clear_pressure(no_start)
    return dict(outcome='unavailable' if proof['why'] else 'passed', boot_id=boot_id(), **running_game(),
                before=before, files=disk(), samples=samples, allocated_mib=allocated, **proof)


def observe_wait(hog, before):
    began = time.monotonic()
    samples = []
    while True:
        reading = psi()
        if hog.poll() is not None or reading <= 10:
            return dict(why='PSI avg10 fell before one sampling interval',
                        hold_seconds=round(time.monotonic() - began, 2), hold_samples=samples)
        assert starts() == before, 'a launch was attempted during high pressure'
        samples.append(reading)
        duration = time.monotonic() - began
        if duration >= PRESSURE_PORTION:
            return dict(why=None, hold_seconds=round(duration, 2), hold_samples=samples)
        time.sleep(0.25)


def logout_cut(jvm):
    before = wait('session before interrupted logout', 15, session)
    helper, supervisor, labwc = (before[key] for key in ('helper', 'supervisor', 'labwc'))
    assert still_in_world()['jvm'] == jvm, 'the fixture changed before logout'
    assert checks.desktop_status(timeout=12)['windows'] == [], 'logout requires no open app windows'
    signals_before = labwc_signals()
    ended_before = LAUNCH_LOG.read_text().count('stop (logout) ended after ')
    with contextlib.ExitStack() as cleanup:
        game_fd = os.pidfd_open(jvm[0])
        cleanup.callback(os.close, game_fd)
        assert identity(jvm[0]) == jvm, 'the JVM changed before logout'
        # Holding the helper prevents the fresh windows reply that authorizes signalling labwc.
        # The cached window count still lets the real first logout begin.
        cleanup.callback(resume, helper)
        signal_process(helper, signal.SIGSTOP)
        wait('the same helper to stop', 3, lambda: is_stopped(helper), interval=0.05)
        caller = subprocess.Popen([*guardian.AS_ARES, guardian.DESKTOP, 'logout'],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        cleanup.callback(finish_caller, caller)
        readable, _, _ = select.select([game_fd], [], [], 60)
        assert readable, 'the first logout did not end its JVM within 60 s'

        def accounted():
            desktop = read_record(STATE, 'schema')
            stop = desktop.get('stop')
            launch = stop.get('launch') if stop else None
            return (bool(launch) and desktop.get('accounted') == launch
                    and stop['kind'] == 'logout' and stop['open'] is False and stop['phase'] == 'ended'
                    and stop['save'] == 'saved' and stop['close'] == 'exited' and stop['status'] == 143
                    and stop['sigterm'] is True and lock_state() == 'free')

        wait('logout close accounted and wrapper lock released', 10, accounted, interval=0.025)
        with contextlib.ExitStack() as stopped:
            # The keeper waits for exit, so stopping the supervisor buys time to read the evidence.
            stopped.callback(resume, supervisor)
            signal_process(supervisor, signal.SIGSTOP)
            supervisor_stopped = wait('the same supervisor to stop', 3, lambda: is_stopped(supervisor), interval=0.025)
            close_accounted = accounted()
            files = disk()
            caller_waiting = caller.poll() is None
            labwc_alive = identity(labwc[0]) == labwc
            labwc_unsignalled = labwc_signals() == signals_before
            helper_paused = is_stopped(helper)
            # The closed stop record describes Java. The logout itself still holds its admission block.
            block = json.loads(STOP_BLOCK.read_text()) if STOP_BLOCK.is_file() else {}
            logout_pending = (LAUNCH_LOG.read_text().count('stop (logout) ended after ') == ended_before
                              and block.get('kind') == 'logout')
            assert close_accounted, 'the accounted logout close changed before the supervisor stopped'
            assert caller_waiting and labwc_alive and labwc_unsignalled and logout_pending, (
                'missed logout cut: the first logout completed or signalled labwc before the supervisor stopped')
            assert helper_paused, 'the helper was replaced or resumed'
            signal_process(supervisor, signal.SIGKILL)
            stopped.pop_all()
        stdout, stderr = caller.communicate(timeout=10)
        assert caller.returncode == 1 and not stdout.strip() and 'supervisor did not answer' in stderr, (
            'the interrupted logout did not lose its supervisor reply')
    after = await_replacement(before)
    assert labwc_signals() == signals_before, 'the first logout signalled labwc before the cut'
    assert LAUNCH_LOG.read_text().count('stop (logout) ended after ') == ended_before, (
        'the first logout finished before the cut')
    return dict(boot_id=boot_id(), before=before, after=after, jvm=jvm, jvm_gone=True, lock='free', files=files,
                interrupted=True, labwc_signals=signals_before, supervisor_stopped=supervisor_stopped,
                close_accounted=close_accounted, caller_waiting=caller_waiting, labwc_alive=labwc_alive,
                labwc_unsignalled=labwc_unsignalled, logout_pending=logout_pending, helper_paused=helper_paused)


def finish_caller(caller):
    if caller.poll() is None:
        caller.kill()
        caller.wait(timeout=5)


def logout_again(signals_before):
    # Greetd is allowed to start a new login. Only the two explicit world-on requests use the launcher fixture.
    require_command(guardian.run('umount', PRISM, timeout=15), 'restore the real Prism executable')
    before = wait('session before the second logout', 15, session)
    result = cli('logout')
    said = require_command(result, 'second logout')
    assert said == LOGOUT_REPLY, 'second logout did not report an ended session'

    def ended():
        scopes = require_command(guardian.run('systemctl', 'list-units', '--type=scope', '--no-legend', '--plain',
                                             timeout=10), 'list active login scopes')
        units = {line.split()[0] for line in scopes.splitlines() if line.strip()}
        return identity(before['labwc'][0]) != before['labwc'] and before['scope'] not in units

    wait('the original labwc and login scope to end', 60, ended)
    assert labwc_signals() == signals_before + 1, 'the second logout did not send one SIGTERM to labwc'
    return dict(boot_id=boot_id(), session=before, labwc_gone=True, scope_gone=True,
                labwc_signals=signals_before + 1, command=dict(returncode=result['returncode'], stdout=said))


def reboot():
    for action in ('--flush', '--sync'):
        require_command(guardian.run('journalctl', action, timeout=15), 'persist the first boot journal')
    result = guardian.run('systemd-run', '--quiet', '--on-active=3s', '--unit=aresos-ci-world-reboot',
                          '/usr/bin/systemctl', '--no-block', 'reboot', timeout=15)
    require_command(result, 'schedule a guest reboot')
    return dict(boot_id=boot_id())


def check(action, request):
    after_update_probe.require_guest()
    if action == 'world-arm':
        result = arm()
    elif action == 'world-off':
        result = world_off(request['jvm'])
    elif action == 'world-reboot':
        result = reboot()
    elif action == 'world-picture':
        result = picture_boot()
    elif action == 'world-replace':
        before = request['session']
        after = handoff(before['supervisor'])
        result = dict(home_snapshot(), before=before, after=after)
    elif action == 'world-on':
        if request.get('install_launcher') is True:
            install_launcher()
        result = world_on()
    elif action == 'world-wait':
        result = pressure_wait()
    elif action == 'world-logout-cut':
        result = logout_cut(request['jvm'])
    elif action == 'world-logout-home':
        result = home_snapshot()
    elif action == 'world-logout-again':
        result = logout_again(request['labwc_signals'])
    else:
        raise ValueError(f'unknown OFF pass action: {action}')
    return dict(returncode=0, **result)


if __name__ == '__main__':
    launch(sys.argv[1:])
