"""Guest-only probes for the package 331 qualifying walk."""

import hashlib
import json
import pathlib
import re
import secrets
import shlex
import time

import release28_walk as r28

CONTROL_CHECKER = r28.CONTROL_CHECKER
SERVICE_CHECKS = r28.CONTROL_CHECKS
CHROME_CHECKS = ('chrome_links', 'chrome_bundle', 'chrome_other_ids', 'chrome_sites', 'gh', 'chrome_polkit')
CHROME_FIRST_USE = 'os/ci/release29_chrome_probe.py'
POLKIT_REVIEW = 'os/ci/polkit-review.json'
GH_LOCK = 'os/gh.lock.json'
SHELL_HELPER = '/usr/libexec/aresos-shell'
SHELL_HELPER_SOURCE = 'os/config' + SHELL_HELPER
# The helper's bytes when the host receipt in os/manifest/ci/331 was last taken. Not what release 29 ships. Fixed,
# because release 29's walk doesn't run again and later packages change the helper.
SHELL_HELPER_RECEIPT_SHA256 = 'b8bf7507e9c824f3ff4e959c5e230cdb7ac4b34ac43a357292b8ea1e1759a24c'
GUEST_HOSTNAME = 'aresos-rehearsal'
SITES = r28.SITES
STAGED_SITES = '/var/lib/aresos-r29-rehearsal-sites.json'
SYNTHETIC_SITES = r28.SITES_LIST.encode() + b'\n'
PLACEHOLDER = b'{"format":0,"hosts":[]}'
SITE_METADATA = dict(regular=True, owner=[0, 250], mode='0640')
REFUSALS = dict.fromkeys(('tabs', 'read', 'open', 'take'), 'chrome_settings_unavailable')
THEMES = {'28': r28.THEME, '29': 'AresOS'}
PRISM_MIME = 'x-scheme-handler/prismlauncher'
PRISM_DESKTOP = 'org.prismlauncher.PrismLauncher.desktop'
FONTS = {'Space Grotesk': r28.SPACE_GROTESK, 'Space Grotesk:bold': r28.SPACE_GROTESK}
FONTS_29 = FONTS | {'JetBrains Mono': '/usr/share/fonts/aresos/JetBrainsMono-Variable.ttf',
                    'Jersey 10': '/usr/share/fonts/aresos/Jersey10-Regular.ttf'}


def gh_version():
    nevra = json.loads(pathlib.Path(GH_LOCK).read_bytes())['nevra']
    return re.fullmatch(r'gh-(\d+\.\d+\.\d+)-[^-]+\.x86_64', nevra)[1]


def shell_helper_expected():
    return dict(regular=True, owner=[0, 0], mode='0755', sha256=SHELL_HELPER_RECEIPT_SHA256)


def receipt_settings():
    return dict(control_checker=CONTROL_CHECKER, control_checks={
        '28': list(SERVICE_CHECKS), '29': list(SERVICE_CHECKS + CHROME_CHECKS)},
        chrome_first_use=CHROME_FIRST_USE, chrome_first_use_refusals=REFUSALS,
        chrome_sites_sha256=hashlib.sha256(SYNTHETIC_SITES).hexdigest(), guest_hostname=GUEST_HOSTNAME,
        themes=THEMES, fonts={'28': FONTS, '29': FONTS_29}, prism_handler={PRISM_MIME: PRISM_DESKTOP},
        polkit_review=POLKIT_REVIEW, gh_version=gh_version(), shell_helper=shell_helper_expected(),
        game_memory_high=r28.MEMORY_HIGH)


def capture(guest, stage, vm, source):
    value = guest.capture_json(stage, vm.sw.framed('python3 -c ' + shlex.quote(source)))
    vm.td.save(stage, value)
    return value


HOSTNAME = '''import json, os, pathlib, subprocess
command=['/usr/bin/hostnamectl']
out=dict(initialized=@INITIALIZE@)
try:
    assert os.getuid()==0, 'expected the installed guest root console'
    if @INITIALIZE@:
        subprocess.run(command+['--static','--transient','set-hostname',@HOSTNAME@],
                       capture_output=True, check=True, timeout=20)
    for kind in ('static','transient'):
        out[kind]=subprocess.check_output(command+['--'+kind,'hostname'],text=True,timeout=20).strip()
    out['file']=pathlib.Path('/etc/hostname').read_text()
except (AssertionError, OSError, subprocess.SubprocessError) as error:
    out['error']=str(error)
print(json.dumps(out))
'''


def installed_hostname(guest, stage, vm):
    # Set it on the first reachable boot of the installed stock. Each later
    # deployment must inherit it through /etc without a repair masking drift.
    initialize = stage == 'stock'
    source = r28.program(HOSTNAME, initialize=initialize, hostname=GUEST_HOSTNAME)
    value = capture(guest, stage + '-hostname', vm, source)
    assert value == dict(initialized=initialize, static=GUEST_HOSTNAME, transient=GUEST_HOSTNAME,
                         file=GUEST_HOSTNAME + '\n'), 'STOP: installed guest hostname differs at ' + stage + ': ' + json.dumps(value)


DESKTOP_RECOVERY = '''import json, subprocess
AS_ARES=@AS_ARES@
DESKTOP=AS_ARES+['/usr/libexec/aresos-desktop']

def recovery_evidence(state):
    if state.get('state')!='RECOVERY' or state.get('reason')=='quit':
        return None
    limit=4096
    files={
        'explain': DESKTOP+['explain'],
        'desktop.log': AS_ARES+['/usr/bin/tail','-c',str(limit),'--','/var/home/ares/.local/state/aresos/desktop.log'],
        'journal': ['/usr/bin/journalctl','--boot=0','--no-pager','--lines=120','--output=short-monotonic','_UID=1001'],
        'PrismLauncher-0.log': AS_ARES+['/usr/bin/tail','-c',str(limit),'--',
            '/var/home/ares/.local/share/PrismLauncher/logs/PrismLauncher-0.log'],
    }
    result={}
    for name, command in files.items():
        try:
            done=subprocess.run(command,capture_output=True,timeout=10)
            result[name]=dict(status=done.returncode,output=done.stdout[-limit:].decode(errors='ignore'),
                              stderr=done.stderr[-512:].decode(errors='ignore'))
        except (OSError, subprocess.SubprocessError) as error:
            result[name]=dict(error=str(error)[-512:])
    return result
'''


def recovery_source():
    return r28.program(DESKTOP_RECOVERY, as_ares=r28.AS_ARES)


def desktop_health(guest, stage, vm):
    value = capture(guest, stage + '-desktop-status', vm, recovery_source() + '''
state=json.loads(subprocess.check_output(DESKTOP+['status'],text=True,timeout=20))
out=dict(state=state.get('state'),reason=state.get('reason'))
if evidence:=recovery_evidence(state):
    out['recovery']=evidence
print(json.dumps(out))
''')
    assert 'recovery' not in value, f"STOP: desktop recovery at {stage} ({value['reason']})"


def control(guest, stage, vm, *, expected_sites=None):
    names = SERVICE_CHECKS if expected_sites is None else SERVICE_CHECKS + CHROME_CHECKS
    source = pathlib.Path(CONTROL_CHECKER).read_text()
    probe = r28.program(r28.CHECK_CONTROL + 'print(json.dumps(release_checks))', checker=source, checks=names)
    checked = capture(guest, stage + '-control', vm, probe)
    lines = checked['stdout'].splitlines()
    assert checked['status'] == 0 and lines and lines[-1] == 'CONTROL_RELEASE_CHECKS_PASS', \
        'STOP: Control release checker failed: ' + json.dumps(checked)
    results = json.loads(lines[0])
    assert set(results) == set(names) and all(row['ok'] is True for row in results.values()), \
        'STOP: Control checks missing or failed at ' + stage
    r28.validate_control_service(results)
    if expected_sites is not None:
        digest = 'CONTROL_CHROME_SITES_SHA256 ' + expected_sites
        assert lines[1:-1] == [digest] and results['chrome_sites']['value'] == SITE_METADATA | {'sha256': expected_sites}, \
            'STOP: Chrome sites hash or metadata changed at ' + stage
        gh = results['gh']['value']
        assert gh['version'] == gh['pinned_version'] == gh_version(), 'STOP: shipped gh version differs at ' + stage
    else:
        assert len(lines) == 2, 'STOP: unexpected Control service checker output'
    # Save the checker result before starting any systemd graph queries.
    probe = 'import json, subprocess\n' + r28.login_graph(include_wants=True) + 'print(json.dumps(login))'
    login = capture(guest, stage + '-control-login', vm, probe)
    r28.validate_login(login, strict_requirements=True, include_wants=True)
    return results


SITES_STATE = '''import json, os, pathlib, stat, subprocess
live=pathlib.Path(@LIVE@)
staged=pathlib.Path(@STAGED@)
operation=@OPERATION@
out={}
try:
    assert os.getuid()==0, 'expected a root read'
    path=staged if operation=='stage' else live
    if operation=='stage':
        assert not live.exists() and not live.is_symlink(), 'Chrome live list already exists before R29'
        with staged.open('xb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(@CONTENTS@)
    info=path.lstat()
    out=dict(regular=stat.S_ISREG(info.st_mode), owner=[info.st_uid,info.st_gid], mode=f'{stat.S_IMODE(info.st_mode):04o}')
    assert out['regular'], 'Chrome sites is not a regular file'
    if operation=='placeholder':
        out['placeholder']=path.read_bytes()==@PLACEHOLDER@
    with path.open('rb') as stream:
        out['sha256']=subprocess.check_output(['/usr/bin/sha256sum'],stdin=stream,text=True,timeout=20).split()[0]
except Exception as error:
    out['error']=f'{type(error).__name__}: {error}'
print(json.dumps(out))
'''


def sites_state(guest, stage, vm, operation):
    source = r28.program(SITES_STATE, live=SITES, staged=STAGED_SITES, contents=SYNTHETIC_SITES,
                         operation=operation, placeholder=PLACEHOLDER)
    value = capture(guest, stage + '-sites-' + operation, vm, source)
    assert 'error' not in value and re.fullmatch('[0-9a-f]{64}', value.get('sha256', '')), \
        'STOP: Chrome sites ' + operation + ' failed: ' + json.dumps(value)
    return value


def stage_sites(guest, stage, vm):
    value = sites_state(guest, stage, vm, 'stage')
    assert all(value[k] == v for k, v in (SITE_METADATA | {'owner': [0, 0], 'mode': '0600'}).items()), \
        'STOP: staged Chrome list has unexpected metadata'
    return value['sha256']


def checked_sites(guest, stage, vm, expected):
    value = sites_state(guest, stage, vm, 'hash')
    assert value == SITE_METADATA | {'sha256': expected}, 'STOP: Chrome sites hash or metadata changed at ' + stage
    return value


# Guest probes read the supervisor's environment. The compositor sets its
# display name after startup, so its own initial /proc environ cannot supply it.
# daily() runs a harness command as ares from the serial root shell: it keeps the
# recovery login's audit identity (login uid 1000), so it never stands in for
# something the owner starts in his session. That goes through the hub (TERMINAL).
DESKTOP_ENV = r'''import os, pathlib, subprocess
HOME='/var/home/ares'
RUNTIME='/run/user/1001'
SUPERVISOR=b'/usr/bin/python3\0/usr/libexec/aresos-desktop\0session\0'
SESSION_KEYS=('WAYLAND_DISPLAY','XDG_RUNTIME_DIR','DBUS_SESSION_BUS_ADDRESS')

def pids(name):
    return subprocess.run(['pgrep','-u','ares','-x',name],capture_output=True,text=True).stdout.split()

def environ(pid):
    return dict(item.split('=',1) for item in pathlib.Path('/proc',str(pid),'environ').read_text().split('\0') if '=' in item)

def identity(pid):
    # What a process inherits from whoever started it: the kernel's audit login and session, its cgroup, and the
    # session variables of its initial environment.
    folder=pathlib.Path('/proc',str(pid))
    cgroup=[line[3:] for line in (folder/'cgroup').read_text().splitlines() if line.startswith('0::')]
    env=environ(pid)
    return dict(pid=pid,loginuid=(folder/'loginuid').read_text().strip(),sessionid=(folder/'sessionid').read_text().strip(),
                cgroup=cgroup[0] if len(cgroup)==1 else None,env={key:env.get(key) for key in SESSION_KEYS})

def supervisor_pid():
    found=[]
    for pid in pids('aresos-desktop'):
        try:
            if pathlib.Path('/proc',pid,'cmdline').read_bytes()==SUPERVISOR:
                found.append(pid)
        except FileNotFoundError:
            continue
    assert len(found)==1, f'expected one desktop supervisor, found {len(found)}'
    return found[0]

def supervisor():
    env=environ(supervisor_pid())
    assert env.get('HOME')==HOME, 'desktop supervisor HOME differs from the daily home'
    assert env.get('WAYLAND_DISPLAY') and env.get('XDG_RUNTIME_DIR')==RUNTIME, 'desktop supervisor has no Wayland display'
    return env

def graphical_session():
    # labwc and the supervisor its autostart runs: the audit session and environment his own programs carry.
    labwc=pids('labwc')
    assert len(labwc)==1, f'expected one labwc, found {len(labwc)}'
    return dict(labwc=identity(labwc[0]),supervisor=identity(supervisor_pid()))

def daily(env):
    keep=('HOME','USER','LOGNAME','LANG','XDG_RUNTIME_DIR','WAYLAND_DISPLAY','DBUS_SESSION_BUS_ADDRESS',
          'XDG_SESSION_ID','XDG_SEAT','XDG_SESSION_TYPE','XDG_CURRENT_DESKTOP')
    return ['runuser','-u','ares','--','env','-i']+[k+'='+env[k] for k in keep if k in env]+[
        'PATH=/usr/local/bin:/usr/local/sbin:/usr/bin:/usr/sbin']

def active_vt():
    return pathlib.Path('/sys/class/tty/tty0/active').read_text().strip()
'''

# The owner opens the Terminal from the hub: the mod asks the app helper (aresos-shell) over its socket, and the
# helper, a child of the desktop supervisor in his greetd session, starts the app with `systemd-run --user --scope`
# in app.slice. So foot inherits his login uid (1001) and audit session, as on the laptop (2026-12-01:
# app-aresos-terminal-<id>.scope, login uid 1001, the session's audit id). Rehearsal 2 (run 46692312313) started
# foot with runuser from the serial root shell instead; it kept ares-recovery's login uid 1000, and so did every
# command typed in it, which stopped the tools caller. In the VM no mod runs, so the walk stands in for it on the
# same socket: as ares (the helper checks only the peer uid), with the desktop instance and launch nonce from the
# helper's environment, then open_app. The client's own audit identity never reaches the app.
HUB_CLIENT = r'''import json,socket,sys
p=json.load(sys.stdin)
pending=[b'']
def send(connection,message):
    connection.sendall((json.dumps(dict(protocol='aresos-shell/1.0',**message))+'\n').encode())
def answer(connection,wanted):
    while True:
        while b'\n' in pending[0]:
            line,pending[0]=pending[0].split(b'\n',1)
            message=json.loads(line)
            if message.get('id')==wanted:
                return message
        data=connection.recv(65536)
        if not data:
            raise SystemExit('the app helper closed the connection')
        pending[0]+=data
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as connection:
    connection.settimeout(20)
    connection.connect(p['socket'])
    # 1.0: the reviewed registry only, and the helper's window tracking stays as it was before this connection.
    send(connection,dict(id=p['id']+'-hello',op='hello',major=1,minor=0,instance=p['instance'],nonce=p['nonce']))
    hello=answer(connection,p['id']+'-hello')
    out=dict(hello={key:hello.get(key) for key in ('ok','minor','error','message')})
    if hello.get('ok') is True:
        send(connection,dict(id=p['id'],op='open_app',app_id=p['app']))
        out['opened']=answer(connection,p['id'])
print(json.dumps(out))
'''

HUB_OPEN = r'''HELPER=b'/usr/bin/python3\0/usr/libexec/aresos-shell\0'

def hub_helpers():
    helpers=[]
    for pid in pids('aresos-shell'):
        try:
            if pathlib.Path('/proc',pid,'cmdline').read_bytes()==HELPER:
                helpers.append(pid)
        except FileNotFoundError:
            continue
    return helpers

def hub_helper():
    helpers=hub_helpers()
    assert len(helpers)==1, f"expected the hub's one app helper (aresos-shell), found {len(helpers)}"
    return helpers[0]

def hub_credentials(helper):
    """The desktop instance and launch nonce the supervisor gave the helper, and the helper's socket."""
    env=environ(helper)
    credentials=dict(instance=env.get('ARESOS_DESKTOP_INSTANCE'),nonce=env.get('ARESOS_LAUNCH_NONCE'))
    assert all(credentials.values()) and env.get('XDG_RUNTIME_DIR')==RUNTIME, "the hub's app helper has no desktop credentials"
    return credentials,env.get('ARESOS_SHELL_SOCKET') or RUNTIME+'/aresos/shell.sock'

def as_ares_python(source,*args):
    return ['runuser','-u','ares','--','/usr/bin/env','-i','HOME='+HOME,'PATH=/usr/bin:/usr/sbin',
            '/usr/bin/python3','-I','-c',source,*args]

def hub_open(helper,app_id,request):
    credentials,path=hub_credentials(helper)
    # The instance and nonce go on stdin, never into an argument list or the evidence.
    done=subprocess.run(as_ares_python(@CLIENT@),input=json.dumps(dict(credentials,socket=path,id=request,app=app_id)),
                        cwd='/',capture_output=True,text=True,timeout=30)
    try:
        reply=json.loads(done.stdout)
    except ValueError:
        reply=None
    return dict(socket=path,status=done.returncode,reply=reply,stderr=done.stderr[-500:])
'''

# Readiness only: connect to the helper's socket as ares and close again. The helper accepts a connection of its
# own uid and forgets it when it closes; nothing is asked or opened.
HUB_PING = r'''import socket,sys
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as connection:
    connection.settimeout(5)
    connection.connect(sys.argv[1])
'''

# The seat turns active before the supervisor has run its preflight and started the helper (it starts the helper,
# then enters SETUP and opens the SETUP foot). Ending the SETUP foot or asking the helper before then raced it (fix
# check 3 of rehearsal 2's fix). So the walk first waits, bounded, for SETUP and a helper that takes connections.
HUB_READY = r'''import json,time
out=dict(polls=0,ready=False)
state=None
try:
    deadline=time.monotonic()+@SECONDS@
    while (left:=deadline-time.monotonic())>0:
        out['polls']+=1
        seen=out['last']=dict()
        try:
            state=None
            done=subprocess.run(DESKTOP+['status'],capture_output=True,text=True,timeout=min(20,left))
            if done.returncode==0 and isinstance(answer:=json.loads(done.stdout),dict):
                state=answer
                seen['status']={key:state.get(key) for key in ('state','reason','launch','helper')}
            else:
                seen['status']=(done.stderr or done.stdout).strip()[-300:]
            if isinstance(state,dict) and state.get('state')=='SETUP':
                helpers=hub_helpers()
                seen['helpers']=len(helpers)
                if len(helpers)==1 and (left:=deadline-time.monotonic())>0:
                    _,path=hub_credentials(helpers[0])
                    ping=subprocess.run(as_ares_python(@PING@,path),cwd='/',capture_output=True,text=True,timeout=min(20,left))
                    seen['connect']=dict(socket=path,status=ping.returncode,stderr=ping.stderr.strip()[-300:])
                    if ping.returncode==0:
                        out.update(ready=True,helper=identity(helpers[0]))
                        break
        except (AssertionError,OSError,ValueError,subprocess.SubprocessError) as error:
            seen['problem']=f'{type(error).__name__}: {error}'
        if time.monotonic()>=deadline:
            break
        time.sleep(1)
    if not out['ready'] and isinstance(state,dict) and (evidence:=recovery_evidence(state)):
        out['recovery']=evidence
except Exception as error:
    out['error']=f'{type(error).__name__}: {error}'
print(json.dumps(out))
'''
HUB_READY_SECONDS = 300

TERMINAL = r'''import json,re,time
out=dict(attempts=[],pid=None,route="the hub's launch path: aresos-shell open_app terminal")
try:
    for _ in range(60):
        out['vt']=active_vt()
        if out['vt']=='tty1':
            break
        time.sleep(1)
    assert out['vt']=='tty1', 'Terminal requires tty1'
    env=supervisor()
    out['session']=graphical_session()
    # The walk's own shell, for the record: the serial console's recovery login.
    out['walk_shell']=identity('self')
    app=json.loads(pathlib.Path('/usr/share/aresos/apps/terminal.json').read_text())
    assert app['argv']==@ARGV@ and app['working_directory']=='~', 'Terminal app command or cwd differs'
    assert not pids('java'), "the hub's game runs; the walk does not take over its desktop connection"
    helper=hub_helper()
    out['helper']=identity(helper)
    for attempt in range(1,6):
        assert active_vt()=='tty1', 'Terminal requires tty1'
        # Before every launch: a foot that came up after an earlier launch's wait would be a second Terminal.
        assert not pids('foot'), 'an earlier foot is still running'
        row=dict(attempt=attempt)
        out['attempts'].append(row)
        opened=hub_open(helper,'terminal',@REQUEST@+'-'+str(attempt))
        row.update(opened)
        reply=(opened['reply'] or {}).get('opened') or {}
        assert opened['status']==0 and reply.get('ok') is True and reply.get('state') in ('starting','running') \
            and re.fullmatch('[0-9a-f]{16}',str(reply.get('launch_id'))), 'the hub did not open the Terminal'
        row['unit']='app-aresos-terminal-'+reply['launch_id']+'.scope'
        # The helper's reply comes before systemd-run has made the scope and started foot. The survival interval
        # starts when the requested foot first appears, however late within 30 s (fix check 3).
        found=[]
        deadline=time.monotonic()+30
        while True:
            found=pids('foot')
            if found or time.monotonic()>=deadline:
                break
            time.sleep(.25)
        row['started']=found
        if found:
            time.sleep(3)
            row['survived']=pids('foot')
        else:
            row['survived']=[]
        if len(found)==1 and found==row['survived']:
            pid=found[0]
            row['foot']=identity(pid)
            # foot drops its own cwd after spawning the shell.
            row['foot_cwd']=os.readlink('/proc/'+pid+'/cwd')
            shell=os.path.realpath(app['argv'][2])
            for _ in range(20):
                children=subprocess.run(['pgrep','-P',pid],capture_output=True,text=True)
                assert children.returncode in (0,1), 'Terminal child lookup failed: '+children.stderr.strip()
                row['children']=children.stdout.split()
                row['shell_exe']=None
                if len(row['children'])==1:
                    child='/proc/'+row['children'][0]
                    try:
                        row['shell_exe']=os.readlink(child+'/exe')
                        if row['shell_exe']==shell:
                            row['shell_cwd']=os.readlink(child+'/cwd')
                            row['shell']=identity(row['children'][0])
                            break
                    except FileNotFoundError:
                        pass
                time.sleep(.25)
            assert row['children'], 'Terminal foot has no shell child'
            assert len(row['children'])==1, f"Terminal foot has {len(row['children'])} children; expected one shell"
            assert 'shell_cwd' in row, 'Terminal foot child did not run the app shell '+shell
            assert row['shell_cwd']==HOME, 'Terminal shell did not start in the daily home'
            assert active_vt()=='tty1', 'Terminal did not survive on tty1'
            out['pid']=int(pid)
            break
        # The helper sends foot's messages to /dev/null, so an early exit cannot be told from a missing monitor
        # (labwc's output a moment late after the VT switch). Only that is tried again, within the same five tries;
        # a second or replaced foot stops at once.
        assert not row['survived'], f"expected one Terminal foot that stays; started {found}, after 3 s {row['survived']}"
        if attempt<5:
            time.sleep(2)
    assert out['pid'] is not None, 'Terminal foot exited at once in five hub launches'
except Exception as error:
    out['error']=f'{type(error).__name__}: {error}'
print(json.dumps(out))
'''

# What every program the walk starts for the owner must share with his own Terminal (the laptop's R28, 2026-12-01).
APP_SLICE = '/user.slice/user-1001.slice/user@1001.service/app.slice/'
TERMINAL_SCOPE = re.compile(re.escape(APP_SLICE) + r'app-aresos-terminal-[0-9a-f]{16}\.scope')
SESSION_KEYS = ('WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS')


def graphical(seen, stage):
    """His graphical session as labwc and the supervisor carry it: one audit login of ares and its environment."""
    labwc, keeper = seen['labwc'], seen['supervisor']
    assert labwc['loginuid'] == keeper['loginuid'] == '1001' and labwc['sessionid'] == keeper['sessionid'] \
        and labwc['sessionid'] not in ('', '4294967295'), \
        'STOP: labwc and the desktop supervisor do not share his audit session at ' + stage + ': ' + json.dumps(seen)
    missing = [key for key in SESSION_KEYS if not keeper['env'].get(key)]
    assert not missing, 'STOP: the desktop supervisor has no ' + ', '.join(missing) + ' at ' + stage
    return dict(sessionid=labwc['sessionid'], env={key: keeper['env'][key] for key in SESSION_KEYS})


def session_problems(seen, session, cgroup):
    """Why a process does not run the way his own Terminal does; empty when it does."""
    problems = []
    if seen.get('loginuid') != '1001':
        problems.append(f"login uid {seen.get('loginuid')} is not ares's 1001")
    if seen.get('sessionid') != session['sessionid']:
        problems.append(f"audit session {seen.get('sessionid')} is not his graphical session's {session['sessionid']}")
    if seen.get('cgroup') != cgroup:
        problems.append(f"cgroup {seen.get('cgroup')} is not {cgroup}")
    env = seen.get('env') or {}
    problems.extend(key + ' differs from his session' for key in SESSION_KEYS if env.get(key) != session['env'][key])
    return problems


def hub_ready(guest, stage, vm):
    """Before the walk ends the SETUP foot: the desktop in SETUP and its one app helper taking connections."""
    source = (recovery_source() + DESKTOP_ENV + r28.program(HUB_OPEN, client=HUB_CLIENT)
              + r28.program(HUB_READY, ping=HUB_PING, seconds=HUB_READY_SECONDS))
    value = capture(guest, stage + '-hub-ready', vm, source)
    assert value.get('ready') is True and 'error' not in value, \
        f'STOP: the desktop did not reach SETUP with a connectable app helper within {HUB_READY_SECONDS} s at {stage}: ' \
        + json.dumps({key: value.get(key) for key in ('polls', 'last', 'error')})
    return value


def open_terminal(guest, stage, vm):
    guest.keys(['ctrl', 'alt', 'f1'])
    guest.command(stage + '-terminal-session', vm.ACTIVE_DESKTOP)
    time.sleep(1)
    request = 'aresos-walk-' + stage + '-' + secrets.token_hex(4)
    source = DESKTOP_ENV + r28.program(HUB_OPEN, client=HUB_CLIENT) + r28.program(TERMINAL, argv=vm.HUB_TERMINAL, request=request)
    value = capture(guest, stage + '-terminal', vm, source)
    assert value['pid'] and 'error' not in value, 'STOP: Terminal probe failed: ' + json.dumps(value)
    session = graphical(value['session'], stage)
    row = value['attempts'][-1]
    scope = APP_SLICE + row['unit']
    assert TERMINAL_SCOPE.fullmatch(scope), 'STOP: unexpected Terminal unit ' + row['unit']
    problems = [name + ': ' + problem for name in ('foot', 'shell') for problem in session_problems(row[name], session, scope)]
    assert not problems, 'STOP: the Terminal is not in his session at ' + stage + ' (' + '; '.join(problems) + ')'
    return value


# Before trusting a caller typed in the Terminal: his session and the one Terminal it ran in, read again.
CALLER_SESSION = r'''import json
feet=pids('foot')
assert len(feet)==1, f'expected the one Terminal foot, found {len(feet)}'
print(json.dumps(dict(session=graphical_session(),terminal=identity(feet[0]))))
'''


def caller_in_session(guest, stage, vm, done):
    """The caller typed in the hub's Terminal inherited his login uid, audit session, the Terminal's scope and his
    session's environment (CALLER records its own)."""
    seen = capture(guest, stage + '-caller-session', vm, DESKTOP_ENV + CALLER_SESSION)
    session = graphical(seen['session'], stage)
    terminal = seen['terminal']
    scope = terminal['cgroup'] or ''
    problems = ['Terminal: ' + problem for problem in session_problems(terminal, session, scope)]
    if not TERMINAL_SCOPE.fullmatch(scope):
        problems.append(f'Terminal: cgroup {scope} is not an app-aresos-terminal scope in his app.slice')
    problems.extend('caller: ' + problem for problem in session_problems(done.get('identity') or {}, session, scope))
    assert not problems, 'STOP: the caller did not run in his session at ' + stage + ' (' + '; '.join(problems) + ')'
    return seen


SHELL_HELPER_PROBE = '''import hashlib, json, pathlib, stat
path=pathlib.Path(@PATH@)
try:
    info=path.lstat()
    out=dict(regular=stat.S_ISREG(info.st_mode), owner=[info.st_uid,info.st_gid], mode=f'{stat.S_IMODE(info.st_mode):04o}')
    if out['regular']:
        out['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
except OSError as error:
    out=dict(error=str(error))
print(json.dumps(out))
'''


def session(guest, stage, vm, release):
    desktop_health(guest, stage, vm)
    fonts = FONTS_29 if release == '29' else FONTS
    value = capture(guest, stage + '-session', vm, r28.program(r28.SESSION, as_ares=r28.AS_ARES, fonts=list(fonts)))
    assert value['labwc'] == 1 and value['theme'] == THEMES[release] and value['themerc'], 'STOP: running labwc theme differs at ' + stage
    assert value['fonts'] == fonts, 'STOP: session fontconfig differs at ' + stage
    if release == '29':
        helper = capture(guest, stage + '-shell-helper', vm, r28.program(SHELL_HELPER_PROBE, path=SHELL_HELPER))
        assert helper == shell_helper_expected(), 'STOP: R29 shell helper differs at ' + stage + ': ' + json.dumps(helper)
        probe = r28.program("""import json
env=supervisor()
assert env.get('XDG_CURRENT_DESKTOP')=='AresOS', 'expected the AresOS desktop'
done=subprocess.run(daily(env)+['/usr/bin/xdg-mime','query','default',@MIME@],
                    cwd=env['HOME'],capture_output=True,text=True,timeout=20)
print(json.dumps(dict(status=done.returncode,handler=done.stdout.strip(),stderr=done.stderr)))
""", mime=PRISM_MIME)
        handler = capture(guest, stage + '-prism-handler', vm, DESKTOP_ENV + probe)
        assert handler['status'] == 0 and handler['handler'] == PRISM_DESKTOP, \
            'STOP: Prism callback handler differs at ' + stage + ': ' + json.dumps(handler)
    vm.release_rules(guest, stage)
    vm.terminal_path(guest, stage)
    vm.polkit_sweep(guest, stage)


def first_use(guest, stage, vm, expected):
    placeholder = sites_state(guest, stage, vm, 'placeholder')
    assert placeholder.get('placeholder') is True and all(placeholder[k] == v for k, v in SITE_METADATA.items()), \
        'STOP: Chrome first-boot placeholder bytes or metadata differ'
    print('CONTROL_CHROME_FILES_PASS')
    source = pathlib.Path(CHROME_FIRST_USE).read_text()
    call = r28.program('\nmain(@LIVE@, @STAGED@, @EXPECTED@, @REFUSED@, @PLACEHOLDER@, @CONTENTS@)\n',
                       live=SITES, staged=STAGED_SITES, expected=expected, refused=REFUSALS,
                       placeholder=PLACEHOLDER, contents=SYNTHETIC_SITES)
    value = capture(guest, stage + '-chrome-first-use', vm, DESKTOP_ENV + source + call)
    assert value.get('refusals') == REFUSALS and value.get('page_server_hits') == 0 \
        and value.get('first_use') == 'CONTROL_CHROME_SITES_FIRST_USE_PASS', \
        'STOP: Chrome first-use gate failed: ' + json.dumps(value)
    print('CONTROL_CHROME_SITES_FIRST_USE_PASS')
    assert value.get('opened') is True and value.get('start_tab') and 'error' not in value, \
        'STOP: Chrome setup failed: ' + json.dumps(value)
    checked_sites(guest, stage, vm, expected)
    return value
