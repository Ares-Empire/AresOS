"""Run the desktop against a fake session and replay what survives its death."""

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch
import json
import os
import random
import signal
import stat

import test_aresos_desktop as base
import test_aresos_guardian as guardian


desktop, wrapper = guardian.desktop, guardian.wrapper
LABWC, NEXT_LABWC = 77, 88
JAVA, WRAPPER = 4001, 4000
HOME = 300


def write_picture(paths):
    settings = Path(paths.home, '.config/aresos/settings.json')
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text('{"version": 1, "home": "picture"}\n')
    return settings


@dataclass(frozen=True)
class Case:
    operation: str
    start: str = 'world'
    join: str = ''
    when: str = ''
    variant: str = ''

    @property
    def name(self):
        return '/'.join(filter(None, (self.operation, self.start, self.join, self.when, self.variant)))

    @property
    def callers(self):
        if self.variant == 'after-stop':
            return ('stop',)
        return (self.operation, self.join) if self.join else (self.operation,)


@dataclass(frozen=True)
class Login:
    name: str
    system: bool | None = False
    new: bool = False
    reboot: bool = False
    labwc: int = LABWC


SAME = Login('same')
UNKNOWN = Login('unknown', None)
STOPPING = Login('stopping', True)
NEXT = Login('next', new=True, labwc=NEXT_LABWC)
REBOOT = Login('reboot', new=True, reboot=True, labwc=NEXT_LABWC)


@dataclass(frozen=True)
class Facts:
    """Events observed during the live operation, outside the copied records."""

    accepted: bool = False
    stop_opened: bool = False
    save_marked: bool = False
    exit_accounted: bool = False
    unexplained: bool = False
    newer_closed: bool = False
    joined: bool = False
    overrun: bool = False
    restart_accepted: bool = False
    dropped: bool = False
    stop_kind: str | None = None
    launch_accepted: bool = False
    on_rest: str | None = None


@dataclass(frozen=True)
class Wrapper:
    launch: str
    instance: str
    pid: int | None
    status: int | None = None
    exit_at: float | None = None
    record_at: float | None = None
    unlock_at: float | None = None
    reported: bool = False
    exit_published: bool = False
    exit_durable: bool = False
    lost_pid_reply: bool = False


@dataclass(frozen=True)
class Cut:
    files: tuple
    durable: tuple
    times: tuple
    processes: tuple
    lock: bool
    wrapper: Wrapper | None
    labwc_exit_at: float | None
    prisms: tuple
    admissions: tuple
    signals: int
    answers: tuple
    facts: Facts
    durable_facts: Facts
    asking_wrapper: bool
    unsafe_starts: int
    replacement_save_marked: bool
    guard_answer: tuple | None


@dataclass(frozen=True)
class Ending:
    state: str
    reason: str | None
    window: bool
    home: bool
    search: str
    starts: int
    admissions: int
    game: bool
    lock: bool
    latch: str | None
    consecutive: int
    failures: int
    answers: tuple
    signals: int
    blocked: bool
    unsafe_starts: int
    before_labwc_exit: tuple | None
    deferred_start: bool
    before_guard: tuple | None
    save_requests: int
    stop_called_off: bool
    has_closed_choice: bool
    waited_for_restart: bool
    guard_answer: tuple | None


@dataclass(frozen=True)
class Replay:
    """Inputs the surviving session supplies after a cut."""

    guard: bool = False
    save: str | None = None


class Runner(guardian.StopRunner):
    """Only a process with the watched PID and ticks can receive a fake signal."""

    def __init__(self, labwc, system):
        super().__init__()
        self.processes[labwc] = (1, labwc * 10, '')
        self.system = system
        self.labwc_identity = None
        self.window_request = None
        self.on_signal = None
        self.on_logout = None
        self.view_visible = False

    def show_view(self, text):
        super().show_view(text)
        self.view_visible = True

    def close_view(self, wait=False):
        super().close_view(wait)
        self.view_visible = False

    def watch_labwc(self, pid, runtime):
        self.labwc_watches.append((pid, runtime))
        identity = self.identify(pid)
        if identity is None:
            return 'gone'
        self.labwc_identity = (pid, identity[1])
        return 'watched'

    def signal_labwc(self):
        if self.labwc_identity is None or not self.alive(*self.labwc_identity):
            return False
        self.on_logout()
        return super().signal_labwc()

    def signal_jvm(self):
        if not self.watched or self.watched[-1] not in self.processes:
            return False
        self.on_signal()
        return super().signal_jvm()

    def request_windows(self, request):
        self.window_request = request
        return True


def methods(obj):
    return [name for name in dir(obj) if not name.startswith('_') and callable(getattr(obj, name))
            and name not in ('on_status', 'on_signal', 'on_logout', 'shutdown_checked')]


class Sweep:
    """The observer runs after fixture setup and only records external effects."""

    def __init__(self, fixture, case):
        self.fixture, self.case = fixture, case
        self.paths = fixture.paths
        self.roots = (Path(self.paths.state_dir), Path(self.paths.run_dir), Path(self.paths.home) / '.config')
        self.live = False
        self.recording = True
        self.stage = 'entry'
        self.labels = defaultdict(int)
        self.cuts = {}
        self.aliases = defaultdict(list)
        self.files = {}
        self.durable = {}
        self.facts = self.durable_facts = Facts()
        self.wrapper = None
        self.labwc_exit_at = None
        self.answers = []
        self.prisms = []
        self.admissions = []
        self.signals = 0
        self.finished_session = False
        self.asking_wrapper = False
        self.unsafe_starts = 0
        self.before_labwc_exit = None
        self.deferred_start = False
        self.replacement_save_marked = False
        self.before_guard = None
        self.guard_at = None
        self.replay_save = None
        self.save_requests = 0
        self.waited_for_restart = False
        self.guard_answer = None

    @property
    def now(self):
        return self.fixture.now[0]

    def read_files(self):
        return {p: p.read_bytes() for root in self.roots for p in root.rglob('*')
                if p.is_file() and not p.name.startswith('.') and p != Path(self.paths.log_file)}

    def cut(self, label):
        if not self.recording:
            return
        self.labels[label] += 1
        name = f'{label}#{self.labels[label]}'
        image = Cut(tuple(sorted(self.files.items())), tuple(sorted(self.durable.items())),
                    (self.now, self.fixture.wall[0]), tuple(sorted(self.runner.processes.items())),
                    self.runner.lock_held, self.wrapper, self.labwc_exit_at, tuple(self.prisms),
                    tuple(self.admissions), self.signals, tuple(self.answers), self.facts, self.durable_facts,
                    self.asking_wrapper, self.unsafe_starts, self.replacement_save_marked, self.guard_answer)
        # Read-only calls often leave exactly the same world. Replay it once, recording all the aliases.
        first = self.cuts.setdefault(image, name)
        self.aliases[first].append(name)

    def record_milestone(self, path):
        if path == self.paths.state_file and self.stage == 'replacement save answer':
            self.replacement_save_marked = True
        if not self.live:
            return
        facts = self.facts
        if path == self.paths.runtime_file and self.asking_wrapper:
            self.facts = replace(facts, launch_accepted=True)
        elif path == self.paths.state_file:
            if self.stage == 'request' and self.case.variant == 'after-stop':
                self.facts = replace(facts, newer_closed=True)
            elif self.stage == 'request' and self.case.operation in ('stop', 'restart', 'logout', 'shutdown', 'world off'):
                self.facts = replace(facts, accepted=True, stop_opened=self.wrapper is not None,
                                     stop_kind=self.case.operation if self.wrapper is not None else None)
            elif self.stage == 'join' and self.case.join == 'shutdown' and facts.stop_opened:
                self.facts = replace(facts, stop_kind='shutdown')
            elif self.stage == 'save answer':
                self.facts = replace(facts, save_marked=True)
            elif (self.case.operation in ('quit', 'crash') and self.wrapper and self.wrapper.status is not None
                  and JAVA not in self.runner.processes):
                # The wrapper owns the timeline. A save before it has written facts can only record an unexplained end.
                explained = self.wrapper.exit_published
                self.facts = replace(facts, exit_accounted=explained, unexplained=not explained)
        elif path == self.paths.stop_block and self.stage == 'request':
            # Publishing an admission block commits to the close in the event table (section 5).
            self.facts = replace(facts, accepted=True)

    def record_restart(self, previous, current):
        """A restart's new start is accepted, and owed from then on, by the write that consumes his choice or the window
        that waited for him: before anything is launched, and after the old game's end is closed (section 5, the event
        table and row 8). A choice that is missing already when the stop closes was lost, not consumed, and so is one that
        goes while the old wrapper still holds the lock: that stop can still overrun and drop the restart."""
        def waits_for_him(data):
            record = json.loads(data) if data else {}
            window = record.get('disposition') or {}
            closed = not (record.get('stop') or {}).get('open')
            return closed, bool(record.get('choice') or (window and window.get('retry_after') is None))

        if (self.live and self.case.operation == 'restart' and not self.facts.dropped and not self.runner.lock_held
                and waits_for_him(previous) == (True, True) and waits_for_him(current) == (True, False)):
            self.facts = replace(self.facts, restart_accepted=True)

    @contextmanager
    def observe(self):
        original_replace, original_unlink, original_fsync = os.replace, os.unlink, os.fsync

        def rename(source, destination, *args, **kwargs):
            path = Path(destination)
            self.cut('rename before ' + path.name)
            if self.case.operation == 'world off' and path.name == 'settings.json':
                assert not self.runner.lock_held and JAVA not in self.runner.processes, 'Picture before exit and unlock'
                if self.case.start in ('world', 'handoff'):
                    assert (self.facts.save_marked and self.case.variant != 'save-refused'
                            or self.replacement_save_marked), 'Picture without a confirmed save'
            result = original_replace(source, destination, *args, **kwargs)
            previous, self.files[path] = self.files.get(path), path.read_bytes()
            if str(path) == self.paths.exit_file and self.wrapper is not None:
                self.wrapper = replace(self.wrapper, exit_published=True)
            self.record_milestone(str(path))
            if str(path) == self.paths.state_file:
                self.record_restart(previous, self.files[path])
            self.cut('rename after ' + path.name)
            return result

        def unlink(filename, *args, **kwargs):
            path = Path(filename)
            self.cut('unlink before ' + path.name)
            result = original_unlink(filename, *args, **kwargs)
            self.files.pop(path, None)
            self.cut('unlink after ' + path.name)
            return result

        def fsync(fd):
            folder = None
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                folder = Path(os.readlink(f'/proc/self/fd/{fd}'))
                self.cut('fsync before ' + self.folder_name(folder))
            else:
                self.cut('fsync before temporary file')
            result = original_fsync(fd)
            if folder is not None:
                self.durable = {p: data for p, data in self.durable.items() if p.parent != folder}
                self.durable.update((p, data) for p, data in self.files.items() if p.parent == folder)
                if folder == self.roots[0]:
                    self.durable_facts = self.facts
                    if self.wrapper is not None and self.wrapper.exit_published:
                        self.wrapper = replace(self.wrapper, exit_durable=True)
                self.cut('fsync after ' + self.folder_name(folder))
            else:
                self.cut('fsync after temporary file')
            return result

        def watch(name, function):
            def call(*args, **kwargs):
                self.cut('runner before ' + name)
                result = function(*args, **kwargs)
                if name == 'start_prism':
                    self.prisms.append(self.login.name)
                    self.unsafe_starts += self.runner.lock_held
                    if self.live and self.case.operation == 'restart' and not self.facts.dropped:
                        self.facts = replace(self.facts, restart_accepted=True)
                self.cut('runner after ' + name)
                return result
            return call

        with patch.object(os, 'replace', rename), patch.object(os, 'unlink', unlink), patch.object(os, 'fsync', fsync):
            names = methods(self.runner) if self.recording else ('start_prism',)
            for name in names:
                setattr(self.runner, name, watch(name, getattr(self.runner, name)))
            try:
                yield
            finally:
                for name in names:
                    delattr(self.runner, name)  # the class's own again: a second observe() must not count a call twice

    def folder_name(self, folder):
        return 'state' if folder == self.roots[0] else folder.name

    def new_supervisor(self, login):
        self.login = login
        self.fixture.runner = self.runner = Runner(login.labwc, login.system)
        self.runner.on_signal = self.signal_java
        self.runner.on_logout = self.signal_labwc
        self.sup = base.Base.supervisor(self.fixture, environ={
            'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime, 'LABWC_PID': str(login.labwc)})
        self.runner.shutdown_checked = getattr(self.sup, 'on_off_shutdown_checked', None)
        if self.case.start in ('picture', 'picture-adopted'):
            self.sup.lock = None

    def signal_java(self):
        self.signals += 1
        if self.wrapper is not None and self.wrapper.exit_at is None:
            late = self.case.when == 'overrun' or self.case.variant == 'late-exit'
            delay = 64 if late and self.replay_save is None else 2
            self.wrapper = replace(self.wrapper, status=143, exit_at=self.now + delay)

    def signal_labwc(self):
        self.labwc_exit_at = self.now + 1

    def answer(self, index, reply):
        self.answers.append((index, tuple(sorted((k, v) for k, v in (reply or {}).items() if k != 'seconds'))))
        if index == 0:
            self.facts = replace(self.facts, accepted=True, overrun=reply.get('close') == 'overrun',
                                 newer_closed=self.case.variant == 'after-stop',
                                 restart_accepted=self.facts.restart_accepted or
                                 (reply.get('restart') in ('started', 'starting') and not self.facts.dropped))
        self.cut(f'answer {index + 1}')

    def request(self, operation, index):
        self.stage = 'request' if index == 0 else 'join'
        if index:
            self.facts = replace(self.facts, joined=True, dropped=(
                self.case.operation == 'restart' and operation in ('stop', 'logout', 'shutdown')))
            self.cut('join received')
        joining_pick = index and self.case.operation == 'world off'
        if joining_pick:
            # All three join points share one launch, save and budget; a late caller
            # has no remaining wait. Only shutdown can change the kind.
            fields = ('launch', 'login', 'style', 'started', 'save', 'sigterm')
            previous = tuple(self.sup.open_stop()[key] for key in fields)
            saves = len(self.peer.sent)
        def done(reply):
            self.answer(index, reply)
        if operation == 'world off':
            self.sup.request_world('off', 'picture', done)
        else:
            self.sup.request_stop(operation, done)
        if joining_pick:
            assert previous == tuple(self.sup.open_stop()[key] for key in fields), 'join replaced the close'
            assert len(self.peer.sent) == saves, 'join asked for a second save'
            answered = any(number == index for number, _ in self.answers)
            assert answered == (self.case.when == 'overrun'), 'join did not use the original deadline'
        self.stage = 'step'

    def admit(self, report_pid):
        assert not self.runner.lock_held, 'a fake wrapper cannot take a held lock'
        self.runner.lock_held = True
        self.asking_wrapper = True
        self.facts = replace(self.facts, launch_accepted=False)
        ok, reply = self.sup.on_jvm_start(self.fixture.jvm_request())
        self.asking_wrapper = False
        if not ok:
            self.runner.lock_held = False
            return False
        self.admissions.append(self.login.name)
        self.wrapper = Wrapper(reply['launch'], reply['session'], None)
        if report_pid:
            self.report_java()
        return True

    def report_java(self):
        self.runner.processes[JAVA] = (WRAPPER, JAVA * 7, '')
        self.wrapper = replace(self.wrapper, pid=JAVA)
        if self.live:
            self.cut('wrapper reports Java PID')
        assert self.sup.on_jvm_started(WRAPPER, JAVA, self.wrapper.launch) == (True, '')
        self.wrapper = replace(self.wrapper, reported=True)
        self.connect()
        if self.case.start != 'setup':
            self.fixture.ready(self.sup)

    def connect(self):
        self.peer = guardian.FakePeer(JAVA)
        self.sup.on_lifecycle_hello(self.peer, self.fixture.hello(self.sup))

    def saved(self):
        self.stage = 'save answer'
        self.cut('save answer received')
        self.fixture.confirm(self.sup, self.peer, self.peer.sent[-1]['id'])
        self.stage = 'step'

    def java_exit(self):
        self.cut('before Java exit')
        facts = self.wrapper
        self.runner.processes.pop(JAVA)
        delay = 4 if self.case.variant in ('late-report', 'after-stop') else .25
        self.wrapper = replace(facts, exit_at=None, record_at=self.now + delay, unlock_at=self.now + delay + 1)
        if self.sup.launch is not None and self.sup.launch.jvm_pid == JAVA:
            self.sup.on_jvm_gone()
        self.cut('Java exit')

    def record_exit(self):
        facts = self.wrapper
        reason = ('lost the supervisor during the hand-off' if facts.lost_pid_reply else
                  'Java could not be started' if facts.pid is None else None)
        signals = [signal.SIGTERM] if facts.lost_pid_reply else []
        record, _ = wrapper.end_report(facts.launch, facts.instance, reason, facts.status,
                                       facts.pid, facts.pid * 7 if facts.pid is not None else None, signals)
        wrapper.write_exit(self.paths.exit_file, record)
        self.wrapper = replace(self.wrapper, record_at=None)
        self.cut('wrapper exit record')
        if reason is not None:
            self.sup.on_jvm_failed(facts.launch, desktop.End(facts.status, reason))
        elif self.case.variant != 'after-stop':
            self.sup.on_jvm_report(facts.pid, facts.status, facts.launch)

    def release_lock(self):
        self.cut('before wrapper released lock')
        self.wrapper = replace(self.wrapper, unlock_at=None)
        self.runner.lock_held = False
        self.cut('wrapper released lock')

    def labwc_exit(self):
        self.labwc_exit_at = None
        self.runner.processes.pop(self.login.labwc, None)
        self.cut('labwc exit')
        self.sup.on_labwc_gone()
        self.sup.end_session('labwc ended', lambda _: self.session_ended())

    def session_ended(self):
        self.finished_session = True
        self.cut('session ended')

    def guard_stop(self):
        self.guard_at = None
        self.before_guard = (self.sup.state, self.sup.reason, self.runner.view_visible,
                             self.sup.home_wanted(), self.sup.helper_state()[2], self.sup.open_stop() is not None)
        self.cut('guard shutdown received')
        self.sup.request_stop('shutdown', self.answer_guard)
        self.cut('guard shutdown returned')

    def answer_guard(self, reply):
        self.guard_answer = (reply.get('ok'), reply.get('save'), reply.get('close'))
        self.cut('guard shutdown answered')

    def answer_replacement_save(self):
        if self.peer is None or len(self.peer.sent) <= self.save_requests:
            return
        packet = self.peer.sent[self.save_requests]
        self.save_requests += 1
        if self.replay_save == 'silent':
            return
        if self.replay_save == 'refused':
            self.cut('replacement save refused')
            self.sup.on_lifecycle_message(self.peer, self.fixture.refused(packet['id'], 'error'))
        else:
            self.stage = 'replacement save answer'
            self.cut('replacement save answered')
            self.fixture.confirm(self.sup, self.peer, packet['id'])
            self.stage = 'startup'

    def run_until(self, until, *, live=False):
        """Deliver process events and the supervisor's timers in clock order."""
        for _ in range(250):
            if self.finished_session:
                break
            facts = self.wrapper
            events = [(self.labwc_exit_at, self.labwc_exit), (self.guard_at, self.guard_stop)]
            if facts:
                events.extend(((facts.exit_at, self.java_exit), (facts.record_at, self.record_exit),
                               (facts.unlock_at, self.release_lock)))
            if self.runner.window_request and live:
                request = self.runner.window_request
                self.runner.window_request = None
                self.cut('window report received')
                self.sup.on_helper_status(dict(event='windows', count=0, names=[], request=request))
                continue
            if getattr(self.sup, 'home_child', None) is not None:
                # The native home starts separately. Give it a scope and a stable fake process, as in Base.
                self.runner.processes[HOME] = (1, self.login.labwc * 10 + 1, '')
                self.fixture.adopt_running_home(self.sup)
            deadlines = [(time, action) for time, action in events if time is not None]
            # Acknowledged helper pings and periodic pressure samples don't change the endpoint in this fake.
            # A system answer that stays positive or unknown also leaves the shutdown block in force.
            # Let tick() run these checks, but don't drive the clock solely to repeat an unchanged result.
            deadlines.extend((time, self.sup.tick) for time, action in self.sup.pending()
                             if action.__name__ not in ('beat_helper', 'sample_pressure', 'check_unresolved',
                                                        'heartbeats_stopped')
                             and (action.__name__ != 'check_off_shutdown' or self.runner.system is False))
            if isinstance(self.sup.persisted.unresolved, dict) and Path(self.paths.exit_file) in self.files \
                    and facts and facts.record_at is None:
                checked = self.sup.unresolved_checked
                deadlines.append((self.now if checked is None else checked + desktop.UNRESOLVED_CHECK,
                                  self.sup.check_unresolved))
            if not deadlines:
                break
            time, action = min(deadlines, key=lambda item: item[0])
            if time > until:
                break
            self.advance_to(time)
            if action == self.sup.tick:
                self.keep_ready()
            action()
            if self.replay_save is not None:
                self.answer_replacement_save()
            self.keep_ready()
            self.sup.tick()
            self.waited_for_restart |= self.sup.retry_at is not None
        else:
            raise AssertionError(f'{self.case.name}: did not settle at {self.now}: '
                                 f'{self.sup.state}/{self.sup.reason}; {self.sup.pending()}')
        self.advance_to(until)

    def advance_to(self, time):
        if time > self.now:
            self.fixture.advance(time - self.now)

    def keep_ready(self):
        if self.wrapper is not None and self.wrapper.lost_pid_reply:
            return  # its wrapper is ending it, seconds after it was started: no world is open that early
        if (self.case.start != 'setup' and JAVA in self.runner.processes
                and self.sup.launch is not None and self.sup.launch.jvm_pid == JAVA):
            self.fixture.heartbeat(self.sup)

    def seed(self):
        start = self.case.start
        picture = start in ('picture', 'picture-adopted')
        settings = None
        if start == 'picture':
            settings = write_picture(self.paths)
        if start == 'picture-adopted':
            start = 'world'
        if start == 'setup':
            Path(self.paths.worlds, self.fixture.lock['world']).rename(Path(self.paths.home, 'unused-test-world'))
        self.new_supervisor(STOPPING if 'shutdown' in self.case.callers else SAME)
        self.sup.start()
        self.runner.processes[HOME] = (1, self.login.labwc * 10 + 1, '')
        self.fixture.adopt_running_home(self.sup)
        self.sup.on_helper_status(dict(event='windows', count=0, names=[]))
        if start in ('world', 'due', 'quit', 'setup', 'almost-latched'):
            if start == 'almost-latched':
                self.sup.persisted.consecutive = 2
                self.sup.persisted.failures = [self.fixture.wall[0] - 2, self.fixture.wall[0] - 1]
                self.sup.save()
            assert self.admit(report_pid=True)
            if start in ('due', 'quit', 'setup'):
                status = 1 if start == 'due' else 0
                self.runner.processes.pop(JAVA)
                self.runner.lock_held = False
                self.fixture.end_game(self.sup, JAVA, status)
                self.wrapper = None
        elif start in ('loading', 'handoff'):
            if self.case.variant == 'third-handoff':
                self.sup.persisted.consecutive = 2
                self.sup.persisted.failures = [self.fixture.wall[0] - 2, self.fixture.wall[0] - 1]
                self.sup.save()
            self.sup.on_prism_output(b'aresos-prism-start: starting Prism\n')
            if start == 'handoff':
                assert self.admit(report_pid=False)
        elif start == 'auth':
            self.sup.on_prism_exit(0)
            self.fixture.advance(desktop.PRISM_GRACE)
            self.sup.tick()
        elif start == 'latch':
            self.sup.latch('crashes', 'Three unexpected ends')
            self.sup.persisted.consecutive = 3
            self.sup.persisted.failures = [self.fixture.wall[0] - i for i in (3, 2, 1)]
            self.sup.save()
        if self.case.start == 'picture-adopted':
            settings = write_picture(self.paths)
            login, processes = self.login, self.runner.processes
            self.new_supervisor(login)
            self.runner.processes, self.runner.lock_held = processes, True
            self.sup.start()
            assert self.sup.launch is not None and self.sup.launch.jvm_pid == JAVA
            self.connect()
            self.keep_ready()
            self.sup.on_helper_status(dict(event='windows', count=0, names=[]))
        if picture:
            assert not self.runner.prisms, 'Picture startup invoked Prism'
        self.files = self.read_files()
        self.durable = {p: data for p, data in self.files.items() if p.is_relative_to(self.roots[0])}
        if settings is not None:
            self.durable[settings] = self.files[settings]
        self.admissions.clear()

    def trace(self):
        self.seed()
        initial_prisms = len(self.prisms)
        self.live = True
        with self.observe():
            self.cut('entry')
            op, start = self.case.operation, self.case.start
            if op in ('quit', 'crash'):
                if start in ('due', 'loading', 'handoff', 'quit'):
                    if start == 'due':
                        self.run_until(self.now + desktop.MAX_BACKOFF, live=True)
                    if start != 'handoff':
                        assert self.admit(report_pid=False)
                        self.cut('wrapper accepted')
                    self.report_java()
                    self.cut('Java reported')
                self.wrapper = replace(self.wrapper, status=0 if op == 'quit' else 1, exit_at=self.now)
                self.cut('Java exit pending')
                if self.case.variant == 'after-stop':
                    # The wrapper wrote its facts and released the lock. The old socket report is lost, and the
                    # polling deadline has yet to read that file when the owner asks for another stop.
                    self.run_until(self.now + 5.25, live=True)
                    self.request('stop', 0)
            elif op != 'idle':
                self.request(op, 0)
                if self.case.when == 'before-save':
                    self.request(self.case.join, 1)
                if start == 'handoff':
                    self.report_java()
                    self.cut('Java reported')
                    self.run_until(self.now + desktop.STOP_ASK_AGAIN, live=True)
                if self.wrapper is not None and self.sup.stop is not None and self.peer.sent:
                    if self.case.variant == 'save-refused':
                        self.stage = 'save answer'
                        self.sup.on_lifecycle_message(self.peer, self.fixture.refused(self.peer.sent[-1]['id'], 'error'))
                        self.sup.tick()
                        self.stage = 'step'
                    else:
                        self.saved()
                if self.case.when == 'after-signal':
                    self.request(self.case.join, 1)
                if self.case.when == 'overrun':
                    self.run_until(self.now + desktop.STOP_BUDGET, live=True)
                    self.request(self.case.join, 1)
                if self.case.variant == 'late-wrapper':
                    self.cut('late wrapper at the door')
                    if self.admit(report_pid=True):
                        self.cut('late wrapper admitted')
            self.run_until(self.now + desktop.HEALTHY_RESET + 1, live=True)
            self.cut('at rest')
        return self.ending(initial_prisms, 0)

    def restore(self, image, login, *, durable=False, same_context=False):
        files = dict(image.durable if durable else image.files)
        reboot = login.reboot and not same_context
        if reboot:
            files = {p: data for p, data in files.items() if not p.is_relative_to(self.roots[1])}
        for path in self.files.keys() - files.keys():
            path.unlink(missing_ok=True)
        for path, data in files.items():
            if self.files.get(path) != data or not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                path.chmod(0o600)
        self.files, self.durable = files, dict(files if reboot else image.durable)
        self.fixture.now[0], self.fixture.wall[0] = image.times
        self.live, self.stage, self.finished_session = False, 'startup', False
        self.facts, self.durable_facts = image.facts, image.durable_facts
        self.before_labwc_exit = None
        self.deferred_start = False
        self.replacement_save_marked = image.replacement_save_marked
        self.before_guard = self.guard_at = self.replay_save = self.peer = None
        self.save_requests = 0
        self.waited_for_restart = False
        self.guard_answer = image.guard_answer
        self.answers = list(image.answers)
        self.prisms, self.admissions, self.signals = list(image.prisms), list(image.admissions), image.signals
        self.unsafe_starts = image.unsafe_starts
        self.wrapper = None if reboot else image.wrapper
        self.labwc_exit_at = None if login.new and not same_context else image.labwc_exit_at
        self.new_supervisor(login)
        self.asking_wrapper = False
        if not reboot:
            self.runner.processes = dict(image.processes)
            if login.new and not same_context:
                self.runner.processes.pop(LABWC, None)
                self.runner.processes[login.labwc] = (1, login.labwc * 10, '')
            self.runner.lock_held = image.lock and not image.asking_wrapper
        if self.wrapper and self.wrapper.pid is None and self.wrapper.unlock_at is None and self.runner.lock_held:
            # The old socket died before the JVM hand-off. The surviving wrapper reports that start failed.
            self.wrapper = replace(self.wrapper, record_at=self.now + 3, unlock_at=self.now + 4)
        elif self.wrapper and not self.wrapper.reported and self.wrapper.pid is not None:
            self.wrapper = replace(self.wrapper, status=143, exit_at=self.now + 2, reported=True,
                                   lost_pid_reply=True)

    def replay(self, image, login, *, durable=False, observe=False, same_context=False, horizon=None,
               inputs=Replay()):
        self.restore(image, login, durable=durable, same_context=same_context)
        self.replay_save = inputs.save
        if inputs.guard:
            self.guard_at = self.now + 1
        self.labels, self.cuts, self.aliases = defaultdict(int), {}, defaultdict(list)
        self.recording = observe
        # Independent replays can use the same generated identities. The two generations use different seeds
        # so they cannot mistake a replacement's launch for the one already on disk.
        ids = random.Random(2 if same_context else 1)
        with patch.object(desktop.secrets, 'token_bytes', ids.randbytes), \
                self.observe(), self.unchanged_inputs():
            self.sup.start()
            self.deferred_start = self.sup.retry_at is not None
            self.waited_for_restart = self.deferred_start
            if inputs.save and JAVA in self.runner.processes and self.sup.launch is not None:
                self.connect()
            self.keep_ready()
            self.cut('started')
            if self.labwc_exit_at is not None and login.system is not True:
                self.before_labwc_exit = (self.sup.state, self.sup.reason, self.runner.view_visible,
                                          self.sup.home_wanted(), self.sup.helper_state()[2])
            if self.sup.labwc_gone:
                self.sup.end_session('labwc ended before start', lambda _: self.session_ended())
            self.run_until(self.now + (desktop.HEALTHY_RESET + 1 if horizon is None else horizon))
            if observe:
                self.cut('at rest')
        return self.ending(len(image.prisms), len(image.admissions))

    def continue_with_retry(self):
        self.recording = False
        starts, admissions = len(self.prisms), len(self.admissions)
        with self.observe(), self.unchanged_inputs():
            reply = self.sup.retry()
            ending = self.ending(starts, admissions)
            record = self.sup.open_stop()
            self.run_until(self.now + desktop.HEALTHY_RESET + 1)
        return reply, ending, self.ending(starts, admissions), record

    @contextmanager
    def unchanged_inputs(self):
        # Every replay uses the same provisioned image and world as the live fixture. Cache these reads across
        # cuts, without caching the gate, guard, lock or any of the supervisor's state.
        if not hasattr(self, 'input_checks'):
            verify, instance, world = desktop.verify_inputs, desktop.check_instance, desktop.check_world
            lock, paths = self.fixture.lock, self.paths
            verified = verify(lock, paths.share, java_check=False)
            instance_result = instance(paths, lock)

            @lru_cache(maxsize=None)
            def world_result(name):
                return world(paths, lock, name)

            self.input_checks = dict(verify_inputs=lambda *args, **kwargs: verified,
                                     check_instance=lambda *args: instance_result,
                                     check_world=lambda paths, lock, name=None: world_result(name))
        with patch.multiple(desktop, **self.input_checks):
            yield

    def ending(self, prisms, admissions):
        sup = self.sup
        data = self.files.get(Path(self.paths.state_file))
        choice = json.loads(data).get('choice') if data is not None else None
        return Ending(sup.state, sup.reason, self.runner.view_visible, sup.home_wanted(), sup.helper_state()[2],
                      len(self.prisms) - prisms, len(self.admissions) - admissions, JAVA in self.runner.processes,
                      self.runner.lock_held, sup.persisted.reason if sup.persisted.latched else None,
                      sup.persisted.consecutive, len(sup.persisted.failures), tuple(self.answers), self.signals,
                      sup.blocked(), self.unsafe_starts, self.before_labwc_exit, self.deferred_start,
                      self.before_guard, self.save_requests,
                      (sup.persisted.stop or {}).get('close') == 'called_off',
                      isinstance(choice, dict) and choice.get('what') == 'closed',
                      self.waited_for_restart, self.guard_answer)
