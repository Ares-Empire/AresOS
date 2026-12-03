"""Host walk and receipts for the Gate 2 pass on the throwaway VM."""
import json
import re
import time

from guardian_host import stamp, text


GAME_ID = 'aresos-ci-world-game'
UNIT_FAILED = 'd9b373ed55a64feb8242e02dbe79a49c'
OFF_REPLY = 'Stopped: the home was saved first; Minecraft closed. Picture is now your home.'
ON_REPLY = 'Minecraft is starting.'
WAIT_REPLY = 'Memory is nearly full. The world starts when there is room.'
LOGOUT_REPLY = 'Logged out: Minecraft was not running.'


def reboot_event(events):
    shutdowns = [event for event in events if event['event'] == 'SHUTDOWN']
    assert len(shutdowns) == 1 and shutdowns[0]['data'] == {'guest': True, 'reason': 'guest-reset'}, (
        'QEMU did not exit on a guest reboot', shutdowns)
    assert not any(event['event'] in ('SUSPEND', 'GUEST_PANICKED', 'WATCHDOG') for event in events)
    return shutdowns[0]


def boot_rows(path, boot_id):
    assert re.fullmatch(r'[0-9a-f]{32}', boot_id), 'invalid kernel boot ID'
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    assert rows and all(row.get('_BOOT_ID') == boot_id for row in rows), 'empty or wrong offline boot'
    return sorted(rows, key=stamp)


def failed_units(rows):
    failures = []
    for row in rows:
        unit = row.get('UNIT') or row.get('USER_UNIT') or ''
        if unit.startswith('aresos-') and row.get('_COMM') == 'systemd' and (
                row.get('MESSAGE_ID') == UNIT_FAILED
                or row.get('JOB_RESULT') in ('failed', 'dependency', 'timeout', 'start-limit-hit', 'invalid', 'assert')
                or row.get('UNIT_RESULT', 'success') != 'success'):
            failures.append((unit, row.get('UNIT_RESULT', row.get('JOB_RESULT', 'failed'))))
    return failures


def game_events(rows, jvm):
    prefix = f'GUARDIAN_GAME pid={jvm[0]} '
    game = [(row, text(row).removeprefix(prefix)) for row in rows
            if row.get('SYSLOG_IDENTIFIER') == GAME_ID and row.get('_UID') == '1001' and text(row).startswith(prefix)]
    streams = {row.get('_STREAM_ID') for row, _ in game}
    assert len(streams) == 1 and all(streams), ('expected one journal stream from the known fixture JVM', jvm)
    starts = [(stamp(row), message) for row, message in game if message.startswith('started ')]
    saves = [(stamp(row), message) for row, message in game if message.startswith(('save_', 'sigterm'))]
    assert len(starts) == 1 and starts[0][1] == 'started mode=world', ('missing or duplicate fixture start', jvm)
    assert len(saves) == 3, ('expected one save request, answer and SIGTERM', jvm, saves)
    (asked, ask), (answered, answer), (terminated, term) = saves
    request = re.fullmatch(r'save_asked id=([0-9]+)', ask)
    assert request and answer == 'save_answered id=' + request[1] and term == 'sigterm', (jvm, saves)
    assert starts[0][0] <= asked <= answered <= terminated, ('save and SIGTERM out of order', jvm)
    return dict(pid=jvm[0], started_us=starts[0][0], asked_us=asked, answered_us=answered, terminated_us=terminated)


def game_starts(rows):
    pids = []
    for row in rows:
        if row.get('SYSLOG_IDENTIFIER') == GAME_ID and row.get('_UID') == '1001':
            match = re.fullmatch(r'GUARDIAN_GAME pid=([0-9]+) started mode=world', text(row))
            if match:
                pids.append(int(match[1]))
    return pids


def launcher_entries(rows):
    return [stamp(row) for row in rows if row.get('SYSLOG_IDENTIFIER') == 'aresos-ci-world-launch'
            and row.get('_UID') == '1001' and text(row) == 'WORLD_OFF_LAUNCH settings=minecraft choice=consumed']


def command(result, said):
    assert result['command'] == {'returncode': 0, 'stdout': said}, ('unexpected CLI answer', result.get('command'))


def status(result, state, reason=None):
    reply = result['status']
    assert reply['ok'] is True and reply['labwc'] is True and reply['helper'] is True, reply
    assert (reply['state'], reply['reason']) == (state, reason), reply
    assert reply['stopping'] is False and reply['latched'] is False, reply
    return reply


def files(result, style):
    files = result['files']
    assert files['settings'] == {'version': 1, 'home': style}, files
    desktop = files['desktop']
    assert desktop['schema'] == 1, desktop
    assert desktop['stop'] is None or desktop['stop']['open'] is False, desktop
    return desktop


def saved_close(result, kind, **fields):
    stop = result['files']['desktop']['stop']
    expected = dict(open=False, kind=kind, phase='ended', save='saved', sigterm=True, close='exited', status=143,
                    **fields)
    assert stop is not None and all(stop[key] == value for key, value in expected.items()), ('wrong close record', stop)


def picture(result, before, *, stopped=False):
    reply = status(result, 'OFF', 'off')
    assert reply['jvm_pid'] is None and reply['ready'] is False and reply['lifecycle'] is False, reply
    desktop = files(result, 'picture')
    assert result['starts'] == before['starts'], 'a launcher or JVM start appeared while Picture held'
    if stopped:
        command(result, OFF_REPLY)
        saved_close(result, 'stop', style='picture')
        assert desktop['choice'] is None, desktop  # Picture has replaced this login's temporary choice.
        assert result['jvm_gone'] is True and result['lock'] == 'free', 'the game or its lock survived world off'
    else:
        assert result['home_scope'] == 'active' and result['home']['pid'] > 0, 'no home in the active scope'
        assert result['prism'] == [] and result['java'] == [], 'Prism or Java appeared in Picture'


def running(result, *, admitted=False, before=None):
    reply = status(result, 'IN_WORLD')
    assert reply['ready'] is True and reply['lifecycle'] is True and result['lock'] == 'held', reply
    jvm = result['jvm']
    assert len(jvm) == 2 and jvm[0] > 0 and jvm[1] > 0 and jvm[0] == reply['jvm_pid'], jvm
    if admitted:
        assert files(result, 'minecraft')['choice'] is None, 'the waiting choice survived admission'
        assert result['before'] == before['starts'], 'a start appeared between requests'
        assert result['starts'] == {key: count + 1 for key, count in before['starts'].items()}, (
            'world on did not yield one launcher invocation and one wrapper authorization', result['starts'], before['starts'])


def replaced(before, after):
    assert before['supervisor'] != after['supervisor'], 'the old supervisor is still there'
    assert all(before[key] == after[key] for key in ('keeper', 'labwc', 'scope')), 'the session changed during replacement'


def search(home, request, keys, label):
    lines = home['lines']
    for attempt in range(1, 6):
        keys(['meta_l'])
        opened = request('super-open', label=f'{label}-super-open-{attempt}', limit=30, lines=lines)
        lines = opened['lines']
        if opened['opened'] is True:
            break
        assert opened['opened'] is False, 'invalid Super reply'
        time.sleep(3)
    else:
        raise AssertionError('Super never opened the native search')
    keys(['esc'])
    request('super-closed', label=f'{label}-super-closed', limit=20, lines=lines, pid=home['pid'],
            started=home['started'])


def run_pass(evidence, request, keys, screenshot, reboot, poweroff, *, began):
    armed = request('world-arm', limit=280)
    running(armed)
    off = request('world-off', label='world-off-first', limit=105, jvm=armed['jvm'])
    assert off['boot_id'] == armed['boot_id']
    picture(off, armed, stopped=True)
    print(f'WORLD_OFF_PRISM count={off["prism"]["count"]} rss_kib={off["prism"]["rss_kib"]}', flush=True)

    scheduled = request('world-reboot', limit=50)
    assert scheduled['boot_id'] == armed['boot_id']
    reboot()
    booted = request('world-picture', limit=235)
    boot2 = booted['boot_id']
    assert boot2 != armed['boot_id'], 'guest boot ID did not change'
    picture(booted, off)
    saved_close(booted, 'stop', style='picture')
    assert booted['health'] == 'healthy', 'after-update did not judge the Picture session healthy'
    assert booted['after_update_unit']['Result'] == 'success' and booted['after_update_unit']['ExecMainStatus'] == '0'
    screenshot('picture-home.png')
    search(booted['home'], request, keys, 'picture')

    new = request('world-replace', limit=220, session=booted['session'])
    assert new['boot_id'] == boot2 and new['before'] == booted['session'] and new['after'] == new['session']
    replaced(new['before'], new['after'])
    picture(new, booted)
    assert new['files'] == booted['files'], 'Picture records changed during keeper replacement'

    on = request('world-on', label='world-on-free', limit=270, install_launcher=True)
    assert on['boot_id'] == boot2 and 0 <= on['psi'] <= 10
    command(on, ON_REPLY)
    running(on, admitted=True, before=new)
    off_again = request('world-off', label='world-off-second', limit=105, jvm=on['jvm'])
    assert off_again['boot_id'] == boot2
    picture(off_again, on, stopped=True)
    pressure = request('world-wait', limit=340)
    assert pressure['outcome'] in ('passed', 'unavailable'), pressure
    last = pressure
    if 'waited' in pressure:
        waited = pressure['waited']
        command(waited, WAIT_REPLY)
        waiting = status(waited, 'OFF', 'waits')
        assert waiting['jvm_pid'] is None and waiting['ready'] is False and waiting['lifecycle'] is False, waiting
        assert files(waited, 'minecraft')['choice'] == 'waits', 'the wait was absent from disk'
        assert 0 <= pressure['clear_psi'] <= 10, 'there was no clear kernel sample after the pressure source ended'
    elif 'jvm' in pressure:
        assert pressure['outcome'] == 'unavailable' and 0 <= pressure['psi'] <= 10
        assert pressure['command'] in (dict(returncode=0, stdout=ON_REPLY), dict(returncode=0, stdout=WAIT_REPLY))
    else:
        assert pressure['outcome'] == 'unavailable', 'missing pressure wait evidence'
        last = request('world-on', label='world-on-after-pressure-attempt', limit=265)
        command(last, ON_REPLY)
    if pressure['outcome'] == 'passed':
        assert type(pressure['allocated_mib']) is int and pressure['hold_seconds'] >= 5 and min(pressure['hold_samples']) > 10, (
            'pressure did not cover a sample')
    else:
        assert pressure['why']
    assert last['boot_id'] == boot2 and last['jvm'] != on['jvm']
    running(last, admitted=True, before=off_again)
    print(f'WORLD_OFF_PRESSURE {pressure["outcome"]}: {pressure.get("why") or "waited and started once"}', flush=True)

    cut = request('world-logout-cut', limit=170, jvm=last['jvm'])
    assert cut['boot_id'] == boot2 and cut['before']['supervisor'] == new['session']['supervisor']
    assert cut['jvm'] == last['jvm'] and cut['jvm_gone'] is True and cut['lock'] == 'free'
    saved_close(cut, 'logout')
    for field in ('interrupted', 'supervisor_stopped', 'close_accounted', 'caller_waiting', 'labwc_alive',
                  'labwc_unsignalled', 'logout_pending', 'helper_paused'):
        assert cut[field] is True, ('missing proof of a logout cut after accounting and before signalling labwc', field)
    replaced(cut['before'], cut['after'])
    home = request('world-logout-home', limit=160)
    assert home['boot_id'] == boot2 and home['session'] == cut['after']
    rest = status(home, 'OFF', 'quit')
    assert rest['jvm_pid'] is None and home['java'] == home['prism'] == [] and home['starts'] == last['starts']
    assert home['home_scope'] == 'active' and home['home']['pid'] > 0
    search(home['home'], request, keys, 'logout')
    ended = request('world-logout-again', limit=155, labwc_signals=cut['labwc_signals'])
    assert ended['boot_id'] == boot2 and ended['session'] == cut['after']
    command(ended, LOGOUT_REPLY)
    assert ended['labwc_gone'] is True and ended['scope_gone'] is True
    assert ended['labwc_signals'] == cut['labwc_signals'] + 1

    poweroff(boot2, armed['boot_id'])
    first = boot_rows(evidence / 'boot-1/offline-boot.jsonl', armed['boot_id'])
    second = boot_rows(evidence / 'offline-boot.jsonl', boot2)
    failures = failed_units(first) + failed_units(second)
    assert not failures, ('failed AresOS units in the disk journal', failures)
    assert game_starts(first) == [armed['jvm'][0]] and game_starts(second) == [on['jvm'][0], last['jvm'][0]], (
        'missing or unexpected fixture JVM start in the guest journal')
    games = [game_events(first, armed['jvm']), game_events(second, on['jvm']), game_events(second, last['jvm'])]
    entries = launcher_entries(second)
    assert not launcher_entries(first) and len(entries) == 2, 'expected exactly two launcher entries on boot two'
    assert entries[0] <= games[1]['started_us'] <= games[1]['terminated_us'] <= entries[1] <= games[2]['started_us'], (
        'the fixture starts did not follow their launcher entries and the previous stop')
    receipt = dict(boot_ids=[armed['boot_id'], boot2], elapsed_seconds=round(time.monotonic() - began, 1),
                   prism=off['prism'], pressure=pressure['outcome'], pressure_note=pressure.get('why'),
                   games=games, launcher_entries_us=entries, failed_units=failures)
    (evidence / 'world-off.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(f'WORLD_OFF_VM_PASSED in {receipt["elapsed_seconds"]} s', flush=True)
    return receipt
