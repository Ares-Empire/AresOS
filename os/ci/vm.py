"""Boot a CI-only file disk; use virtio checks, QMP events and a passive console."""
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import time

from PIL import Image
from channel import Frames, frame, import_bytes
from qmp import QMP, assert_guest_poweroff
from offline_journal import check_offline_poweroff
from journal_ready import follower_ready
import guardian_host

work = pathlib.Path('vm-work').resolve()
evidence = pathlib.Path('evidence').resolve() / f'vm-pass-{os.environ["ARESOS_VM_PASS"]}'
evidence.mkdir(parents=True, exist_ok=True)
camera = evidence / 'guardian-camera.log'
password = json.loads((work / 'credentials.json').read_text())['password']
disks = list((work / 'output').rglob('disk.raw'))
assert len(disks) == 1, disks
disk = disks[0]
assert disk.is_file() and disk.is_relative_to(work)
overlay = work / f'pass-{os.environ["ARESOS_VM_PASS"]}.qcow2'
assert not overlay.exists(), 'Each VM pass requires a fresh overlay'
subprocess.run(['qemu-img', 'create', '-f', 'qcow2', '-F', 'raw', '-b', str(disk), str(overlay)], check=True)
firmware = pathlib.Path('/usr/share/OVMF/OVMF_CODE_4M.fd')
variables = pathlib.Path('/usr/share/OVMF/OVMF_VARS_4M.fd')
shutil.copyfile(variables, work / 'vars.fd')
for name in ('qmp.sock', 'checks.sock'):
    path = work / name
    if path.is_socket():
        path.unlink()
accel = ['-accel', 'kvm', '-cpu', 'host'] if os.access('/dev/kvm', os.R_OK | os.W_OK) else ['-accel', 'tcg,thread=multi', '-cpu', 'max']
(evidence / 'vm-acceleration.txt').write_text(' '.join(accel) + '\n')
qemu = subprocess.Popen([
    'qemu-system-x86_64', '-machine', 'q35', *accel, '-smp', str(min(4, len(os.sched_getaffinity(0)))), '-m', '6144',
    '-drive', f'if=pflash,format=raw,readonly=on,file={firmware}',
    '-drive', f'if=pflash,format=raw,file={work / "vars.fd"}',
    '-drive', f'file={overlay},format=qcow2,if=virtio',
    '-device', 'virtio-vga', '-device', 'qemu-xhci', '-device', 'usb-kbd', '-device', 'usb-tablet',
    '-display', 'none', '-nic', 'user,model=virtio-net-pci',
    '-qmp', f'unix:{work / "qmp.sock"},server=on,wait=off',
    '-serial', f'file:{evidence / "serial.log"}',
    '-device', 'virtio-serial-pci',
    '-chardev', f'socket,id=checks,path={work / "checks.sock"},server=on,wait=off',
    '-device', 'virtserialport,chardev=checks,name=org.aresos.ci',
    '-chardev', f'file,id=camera,path={camera}',
    '-device', 'virtserialport,chardev=camera,name=org.aresos.guardian', '-no-reboot',
], stdout=open(evidence / 'qemu.log', 'w'), stderr=subprocess.STDOUT)
monitor = None
checks = None
sequence = 0


def connect(path):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        sock = socket.socket(socket.AF_UNIX)
        try:
            sock.connect(str(path))
            return sock
        except OSError:
            sock.close()
            if qemu.poll() is not None:
                raise RuntimeError(f'QEMU exited: {qemu.returncode}')
            time.sleep(0.2)
    raise TimeoutError(f'Socket did not appear: {path}')


def request(action, **arguments):
    global sequence
    sequence += 1
    checks.sendall(frame(dict(id=sequence, action=action, **arguments)))
    result = incoming.receive()
    assert result.get('id') == sequence, result
    (evidence / f'{action}-result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(f'Guest {action}: {result.get("returncode")}', flush=True)
    if result.get('stdout'):
        print(result['stdout'], flush=True)
    assert result.get('returncode') == 0, result
    return result


def export():
    result = request('export')
    for name, value in result['files'].items():
        assert name in ('backend.json', 'runtime-updaters.json', 'power-events.json', 'updater-regressions.json'), name
        raw = import_bytes(value)
        json.loads(raw)
        (evidence / name).write_bytes(raw)
    return result['files']


def keys(names):
    monitor.command('send-key', {'keys': [{'type': 'qcode', 'data': name} for name in names], 'hold-time': 100})


def screenshot(name):
    ppm = work / 'screen.ppm'
    monitor.command('screendump', {'filename': str(ppm)})
    with Image.open(ppm) as image:
        image.save(evidence / name)


try:
    qmp_socket = connect(work / 'qmp.sock')
    monitor = QMP(qmp_socket)
    monitor.command('qmp_capabilities')
    checks = connect(work / 'checks.sock')
    checks.settimeout(900)
    incoming = Frames(checks.recv)
    assert incoming.receive() == {'ready': True, 'protocol': 1}
    request('policy')
    request('console-keymap')
    request('after-update-probe')
    assert {'backend.json', 'runtime-updaters.json', 'updater-regressions.json'} <= export().keys()
    request('power-events')
    assert 'power-events.json' in export()
    assert monitor.command('query-status')['status'] == 'running', 'Ignored power events stopped the VM'
    # Package 366: the native home is up before any key; the recovery key's first action ends its scope. Then a lone
    # Super in the fresh session (SETUP) opens the native search, and Escape closes it before the next keys. Super is
    # pressed again only while the helper or the home's view was not ready yet.
    home = request('native-home')
    lines = home['lines']
    for _ in range(5):
        keys(['meta_l'])
        opened = request('super-open', lines=lines)
        lines = opened['lines']
        if opened['opened']:
            break
        time.sleep(3)
    else:
        raise AssertionError('Super never opened the native search')
    screenshot('aresos-search.png')
    keys(['esc'])
    closed = request('super-closed', lines=lines, pid=home['pid'], started=home['started'])
    keys(['ctrl', 'meta_l', 'esc'])
    request('shortcut', home_ends=closed['home_ends'])
    screenshot('aresos-labwc.png')
    # Package 23b: the startup cover over the session (SETUP view, recovery terminal), then the session again.
    request('cover')
    screenshot('aresos-cover.png')
    with Image.open(evidence / 'aresos-cover.png') as image:
        rgb = image.convert('RGB')
        corners = rgb.getpixel((0, 0)), rgb.getpixel((rgb.width - 1, rgb.height - 1))
    assert all(abs(a - b) <= 3 for a, b in zip(corners[0], (26, 25, 30))), corners
    assert all(abs(a - b) <= 3 for a, b in zip(corners[1], (13, 13, 16))), corners
    request('cover-stop')
    screenshot('aresos-cover-stopped.png')
    keys(['ctrl', 'alt', 'f3'])
    request('recovery', password=password)
    screenshot('aresos-tty3-getty.png')
    keys(['ctrl', 'alt', 'f1'])
    # Package 25: pass 1 is the power key with a save that takes 5 s, pass 2 a game that never answers and ignores
    # SIGTERM. The guest seeds a home, starts the stand-in game and its watchers; the proof is read offline below.
    guardian = guardian_host.scenario(os.environ['ARESOS_VM_PASS'])
    armed = request('guardian-arm', scenario=guardian)
    journal_start = (evidence / 'serial.log').stat().st_size
    prepared = request('prepare-poweroff')
    deadline = time.monotonic() + 60
    while True:
        # Only a complete follower record whose message is exactly the token.
        if follower_ready((evidence / 'serial.log').read_bytes()[journal_start:].decode(errors='replace')):
            break
        if qemu.poll() is not None or time.monotonic() >= deadline:
            raise TimeoutError('Journal follower did not forward its readiness record')
        time.sleep(0.1)
    screenshot('last-vm-frame.png')
    shutdown_start = (evidence / 'serial.log').stat().st_size
    event_start = len(monitor.events)
    before_lit = guardian_host.lit_share(evidence / 'last-vm-frame.png')
    assert camera.read_bytes() == b'ready\n', 'the fixture must be ready with no save requested before the key'
    monitor.command('system_powerdown')
    powered = time.monotonic()
    watched = guardian_host.watch(guardian, camera, lambda: qemu.poll() is None, screenshot, keys, evidence)
    qemu.wait(timeout=max(1, guardian_host.POWER_OFF_BOUND - (time.monotonic() - powered)))
    power_off_seconds = time.monotonic() - powered
    monitor.reader.join(timeout=5)
    offline = check_offline_poweroff(overlay, work, evidence, prepared['boot_id'])
    assert qemu.returncode == 0, 'Power key did not shut the guest down cleanly'
    shutdown_event = assert_guest_poweroff(monitor.events[event_start:])
    shutdown = (evidence / 'serial.log').read_bytes()[shutdown_start:].decode(errors='replace')
    assert re.search(r'Reached target[^\n]*(?:Power-Off|System Power Off|poweroff.target)', shutdown), 'Missing poweroff target evidence'
    (evidence / 'poweroff.txt').write_text('QMP ACPI button -> poweroff.target -> guest SHUTDOWN -> QEMU exit 0\n'
                                         + f'Offline logind path: {offline["status"]}\n' + shutdown)
    (evidence / 'poweroff.json').write_text(json.dumps(dict(qemu_exit=0, journal_ready=True,
                                                         boot_id=offline['boot_id'],
                                                         offline_journal=offline,
                                                         shutdown=shutdown_event), indent=2) + '\n')
    guardian_host.check(evidence, guardian, {key: value for key, value in armed.items() if key not in ('id', 'stdout')},
                        watched, power_off_seconds, before_lit)
    print('UEFI VM checks passed: session, updater/sleep policy, Super and the native search, recovery shortcut, tty3 getty, password authentication via login PAM, ignored lid/sleep events, clean ACPI poweroff', flush=True)
finally:
    if monitor:
        if qemu.poll() is None:
            try:
                screenshot('last-vm-frame.png')
            except Exception:
                pass
        (evidence / 'qmp-events.json').write_text(json.dumps(monitor.events, indent=2) + '\n')
    if checks:
        checks.close()
    if qemu.poll() is None:
        qemu.terminate()
        try:
            qemu.wait(timeout=15)
        except subprocess.TimeoutExpired:
            qemu.kill()
            qemu.wait()
    if monitor:
        qmp_socket.close()
