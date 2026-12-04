"""The fake game, wrapper, session and clock used by the Gate 2 stop timelines."""

import heapq
import itertools
import math
import os
from pathlib import Path
import random
from unittest import mock

import crash_sweep as sweep
import test_aresos_guardian as guardian

desktop, wrapper = guardian.desktop, guardian.wrapper
START_TIME = 1000.0
END_TIME = 1005.0
LABWC_PID = 77


class StateDiskFull(OSError):
    """Only the failure injected by this timeline, never an exception from its fixture."""


class Timeline:
    def __init__(self, fixture, options):
        self.fixture, self.options = fixture, options
        self.paths = fixture.paths
        for path in (self.paths.runtime_file, self.paths.stop_block, self.paths.state_file, self.paths.exit_file,
                  self.paths.guard_file):
            Path(path).unlink(missing_ok=True)
        fixture.now[0], fixture.wall[0] = START_TIME, 1_800_000_000.0
        self.queue, self.sequence = [], itertools.count()
        self.log, self.failures = [], []
        self.disk_errors = []
        self.keeper_failures = 0
        self.labwc_pid = LABWC_PID
        self.processes = {LABWC_PID: (1, LABWC_PID * 10, '')}
        self.lock = None           # the wrapper that holds it
        self.supervisor = None
        self.prisms = []
        self.next_pid = 4000
        self.java = None           # the live wrapper record
        self.labwc_dead = False
        self.session_ended = False
        self.requests = []
        self.in_batch = False
        self.batch_order = random.Random(5)
        self.wrappers = []
        self.picture_at = None
        self.picture_adopted = False

    @property
    def now(self):
        return self.fixture.now[0]

    def schedule(self, time, action, *args, outside=False):
        if batch := self.options.get('batch'):
            time = max(self.now, math.ceil(round(time, 6) / batch) * batch)
        heapq.heappush(self.queue, (time, next(self.sequence), action, args, outside))

    def login_number(self):
        return sum(event[1] == 'NEW LOGIN' for event in self.log)

    def in_interval(self, name):
        span = self.options.get(name)
        return span is not None and span[0] <= self.now - END_TIME < span[1]

    def observe(self, *what):
        self.log.append((round(self.now - START_TIME, 3),) + what)

    # Supervisor and session

    def start_supervisor(self):
        if self.session_ended:
            return
        self.runner = self.fixture.runner = TimelineRunner(self)
        supervisor = self.fixture.supervisor(environ={
            'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime, 'LABWC_PID': str(self.labwc_pid)})
        if self.picture_at is not None:
            supervisor.lock = None
        self.supervisor = supervisor
        self.observe('supervisor starts')
        supervisor.start()
        self.adopt_home()
        supervisor.on_helper_status(dict(event='windows', count=0, names=[]))
        if self.options.get('mute'):
            self.runner.ack_helper = False
        if supervisor.labwc_gone:
            supervisor.end_session('labwc ended before start', lambda _: self.session_over())
        if self.java and self.java['alive'] and supervisor.launch and supervisor.launch.jvm_pid == self.java['pid']:
            if self.picture_at is not None:
                self.picture_adopted |= supervisor.launch.adopted
            self.schedule(self.now + .5, self.connect, self.java)
        self.turn()

    def set_picture(self):
        sweep.write_picture(self.paths)
        self.picture_at = self.now

    def adopt_home(self):
        if self.supervisor and getattr(self.supervisor, 'home_child', None) is not None:
            self.processes[300] = (1, 7701, '')
            self.fixture.adopt_running_home(self.supervisor)

    def lose_supervisor(self, gap=2.0):
        if self.supervisor is None or self.session_ended:
            return
        self.disconnect_supervisor()
        self.schedule(self.now + gap, self.start_supervisor)

    def disconnect_supervisor(self):
        stop = self.supervisor.stop
        self.observe('SUPERVISOR DIES', stop.phase if stop else None)
        self.supervisor = None
        for request in self.requests:
            if request['reply'] is None and request['dead'] is None:
                request['dead'] = self.now

    def session_over(self):
        self.observe('session over')
        self.session_ended, self.supervisor = True, None

    # Java and its wrapper

    def click(self, spawn_after=.05):
        if self.lock is not None or self.supervisor is None or self.session_ended:
            self.observe('click: lock held or no supervisor')
            return False
        game = dict(alive=False, pid=None)
        self.lock = game
        ok, reply = self.wrapper_request()
        self.observe('CLICK', ok, reply.get('message'))
        if not ok:
            self.lock = None
            self.turn()
            return False
        game.update(launch=reply['launch'], session=reply['session'], sup=self.supervisor)
        self.turn()
        if spawn_after is not None:
            self.schedule(self.now + spawn_after, self.spawn, game, outside=True)
        return game

    def wrapper_request(self, **fields):
        try:
            return self.supervisor.on_jvm_start(self.fixture.jvm_request(**fields))
        except StateDiskFull:
            return False, {'message': 'the request failed; see desktop.log'}

    def spawn(self, game):
        self.next_pid += 10
        game.update(pid=self.next_pid + 1, wpid=self.next_pid, alive=True, status=None)
        self.processes[game['pid']] = (game['wpid'], game['pid'] * 7, '')
        self.java = game
        self.wrappers.append(game)
        game['spawned'] = self.now
        game['login'] = self.login_number()
        if game.get('fail_spawn'):
            self.java_ends(game, game['fail_spawn'], reason='Java ended before it was handed to AresOS')
            return
        if game['sup'] is self.supervisor and self.supervisor is not None:
            ok, why = self.supervisor.on_jvm_started(game['wpid'], game['pid'], game['launch'])
            self.observe('java', ok, why)
            if game.get('lose_reply'):
                self.lose_supervisor(game['lose_reply'])
                ok = False
            if ok:
                self.schedule(self.now + .3, self.connect, game)
            else:
                self.failed_handoff(game)
        else:
            self.failed_handoff(game)
        self.turn()

    def failed_handoff(self, game):
        game['failed_handoff'] = True
        self.schedule(self.now + self.options.get('stop_java', .3),
                      self.java_ends, game, 143, 'hand-off lost', outside=True)

    def connect(self, game):
        launch = self.supervisor.launch if self.supervisor else None
        if not game['alive'] or launch is None or launch.jvm_pid != game['pid']:
            return
        peer = guardian.FakePeer(game['pid'])
        game['peer'] = peer
        game['answered'] = 0
        assert self.supervisor.on_lifecycle_hello(peer, self.fixture.hello(self.supervisor))
        game.setdefault('connected_at', self.now)
        if launch.mode != 'setup':
            self.fixture.ready(self.supervisor)
        self.turn()

    def signal_java(self):
        game = self.java
        self.observe('SIGTERM to java')
        if game and game['alive'] and not game.get('term') and self.options.get('java_exits', 1.5) is not None:
            game['term'] = True
            self.schedule(self.now + self.options.get('java_exits', 1.5), self.java_ends, game, 143, outside=True)

    def java_ends(self, game, status, reason=None):
        if not game['alive']:
            return
        game['alive'], game['status'], game['ended'] = False, status, self.now
        self.processes.pop(game['pid'], None)
        own_login = game['login'] == self.login_number()
        self.observe('JAVA ENDS', status, reason, own_login)
        self.java = None
        record = self.options.get('record', .05)
        if game.get('failed_handoff'):
            self.schedule(self.now + (record or 0), self.report_handoff, game, reason, record is not None,
                          outside=True)
        else:
            if record is not None:
                self.schedule(self.now + record, self.report, game, reason)
            self.schedule(self.now + (record or 0) + self.options.get('unlock', .05),
                          self.unlock, game, outside=True)
        delay = self.options.get('pidfd', 0)
        supervisor = self.supervisor

        def gone():
            if self.supervisor is supervisor and supervisor is not None and self.runner.fd == game['pid']:
                self.runner.fd = None
                supervisor.on_jvm_gone()
                self.turn()

        if delay or self.options.get('batch'):
            self.schedule(self.now + delay, gone)
        else:
            gone()

    def report_handoff(self, game, reason, recorded):
        # Reporting and closing belong to the same wrapper, in that order even in a batch.
        if recorded:
            self.report(game, reason)
        if self.supervisor is not None and self.supervisor is game['sup']:
            self.supervisor.on_wrapper_gone(game['launch'])
            self.turn()
        self.schedule(self.now + self.options.get('unlock', .05), self.unlock, game, outside=True)

    def report(self, game, reason):
        facts, _ = wrapper.end_report(game['launch'], game['session'], reason, game['status'],
                                      game['pid'], game['pid'] * 7, [])
        wrapper.write_exit(self.paths.exit_file, facts)
        self.observe('exit record', reason)
        if self.supervisor is None or self.options.get('lost_report'):
            return
        try:
            if reason is not None:
                self.supervisor.on_jvm_failed(game['launch'], desktop.End(game['status'], reason))
            else:
                self.supervisor.on_jvm_report(game['pid'], game['status'], game['launch'])
        except StateDiskFull:
            # The wrapper's report is a socket request. The loop answers an error and stays up.
            self.observe('wrapper report failed on the full disk')
        self.turn()

    def unlock(self, game):
        if self.lock is game:
            self.lock = None
            self.observe('lock free')

    def labwc_term(self):
        self.observe('SIGTERM to labwc')
        if self.options.get('labwc_exits', 1.0) is not None:
            self.schedule(self.now + self.options.get('labwc_exits', 1.0), self.labwc_ends, self.labwc_pid)

    def labwc_ends(self, login=None):
        if self.labwc_dead or login not in (None, self.labwc_pid):
            return
        self.labwc_dead = True
        self.processes.pop(self.labwc_pid, None)
        self.observe('LABWC ENDS')
        if self.supervisor is not None:
            self.supervisor.on_labwc_gone()
            self.supervisor.end_session('labwc ended', lambda _: self.session_over())
            self.turn()

    def signal(self):
        if self.supervisor is not None:
            self.observe('SIGNAL')
            self.supervisor.end_session('SIGTERM', lambda _: self.session_over())
            self.turn()

    # requests
    def login_again(self):
        if self.supervisor is not None:
            self.disconnect_supervisor()
        self.queue = [event for event in self.queue if event[2] != self.start_supervisor]
        heapq.heapify(self.queue)
        self.labwc_pid += 11
        self.processes[self.labwc_pid] = (1, self.labwc_pid * 10, '')
        self.labwc_dead = self.session_ended = False
        self.observe('NEW LOGIN')
        self.start_supervisor()

    def request(self, op):
        if self.session_ended:
            return
        if op == 'click':
            self.click()
            return
        if op == 'relogin':
            self.labwc_ends()
            self.schedule(self.now + self.options.get('away', 5), self.login_again)
            return
        if op == 'badclick':
            if self.lock is None and self.supervisor is not None:
                self.lock = {'foreign': True}
                ok, reply = self.wrapper_request(instance='Other')
                self.lock = None
                self.observe('BAD CLICK', ok, reply.get('message'))
                self.turn()
            return
        if op == 'signal':
            self.signal()
            return
        if op == 'die':
            self.lose_supervisor(self.options.get('gap', 2.0))
            return
        index = len(self.requests)
        entry = dict(op=op, at=self.now, reply=None, dead=None, done=None, answers=0)
        self.requests.append(entry)
        if self.supervisor is None:
            entry['dead'] = self.now
            self.observe('ask', op, index, 'no supervisor')
            return
        self.observe('ask', op, index)
        if op == 'retry':
            try:
                ok, message = self.supervisor.retry()
                reply = dict(ok=ok, message=message)
            except StateDiskFull:
                reply = dict(ok=False, error='internal', message='the request failed; see desktop.log')
            entry.update(reply=reply, done=self.now)
            self.observe('retry', reply['ok'], reply['message'])
        else:
            def done(reply):
                entry['answers'] += 1
                entry.update(reply=reply, done=self.now)
                self.observe('answer', op, index, reply)
            try:
                if op == 'world on':
                    self.supervisor.request_world('on', None, done)
                elif op == 'world off':
                    self.supervisor.request_world('off', 'picture', done)
                else:
                    self.supervisor.request_stop(op, done)
            except StateDiskFull:
                done(dict(ok=False, error='internal', message='the request failed; see desktop.log'))
        self.turn()

    def prism_exits(self):
        launch = self.supervisor.launch if self.supervisor else None
        if launch and launch.prism is not None and launch.prism_exit is None:
            self.observe('PRISM EXITS')
            self.supervisor.on_prism_exit(0)
            self.turn()

    def system_answer(self, answer):
        self.options['system'] = answer
        self.observe('systemd', answer)

    def state_write(self, write, path, *args, **kwargs):
        if str(path).startswith(self.paths.state_dir + '/') and self.in_interval('disk'):
            self.disk_errors.append(round(self.now - START_TIME, 3))
            raise StateDiskFull(28, 'The fake state disk is full')
        return write(path, *args, **kwargs)

    # Event loop

    def dispatch(self, action, *args):
        try:
            action(*args)
        except StateDiskFull:
            # A helper or timer exception can exit the supervisor. Limit 12 bounds the keeper's retries.
            self.keeper_failures += 1
            if self.keeper_failures == 5:
                self.session_over()
            else:
                self.lose_supervisor(self.options.get('gap', 2.0))
    def heartbeat(self):
        game = self.java
        launch = self.supervisor.launch if self.supervisor else None
        if (launch and launch.mode != 'setup' and game and game['alive'] and game.get('peer')
                and launch.jvm_pid == game['pid']):
            self.fixture.heartbeat(self.supervisor)

    def turn(self):
        supervisor = self.supervisor
        if supervisor is None or self.session_ended or self.in_batch:
            return
        for _ in range(4):
            if self.supervisor is not supervisor:
                return
            self.heartbeat()
            game = self.java
            if game and game.get('peer') and len(game['peer'].sent) > game['answered']:
                packet = game['peer'].sent[game['answered']]
                game['answered'] += 1
                how = self.options.get('save', .2)
                if how is not None:
                    self.schedule(self.now + abs(how), self.save_answer, game, game['peer'], packet['id'], how >= 0)
            if supervisor.helper_state and self.runner.window_request:
                request, self.runner.window_request = self.runner.window_request, None
                if not self.options.get('silent_windows'):
                    self.schedule(self.now + .05, self.windows, supervisor, request)
            self.adopt_home()
            supervisor.tick()
        due = [(t, a.__name__) for t, a in supervisor.pending() if t <= self.now]
        if due and self.supervisor is supervisor:
            self.failures.append('spin ' + due[0][1])

    def windows(self, supervisor, request):
        if self.supervisor is supervisor:
            supervisor.on_helper_status(dict(event='windows', count=0, names=[], request=request))
            self.turn()

    def save_answer(self, game, peer, ident, ok):
        if not game['alive'] or self.supervisor is None or game.get('peer') is not peer:
            return
        self.observe('save answer', ok)
        if ok:
            game['saved'] = True
            self.supervisor.on_lifecycle_message(peer, self.fixture.saved(ident))
        else:
            self.supervisor.on_lifecycle_message(peer, self.fixture.refused(ident, 'error'))
        self.turn()

    def run_batch(self):
        """External process events happen first. Ready callbacks can come off select in any order."""
        def due_events():
            events = []
            while self.queue and self.queue[0][0] <= self.now:
                events.append(heapq.heappop(self.queue))
            return events

        self.in_batch = True
        callbacks = []
        for event in due_events():
            _, _, action, args, outside = event
            if outside:
                self.dispatch(action, *args)
            else:
                callbacks.append(event)
        callbacks.extend(due_events())
        self.batch_order.shuffle(callbacks)
        for _, _, action, args, _ in callbacks:
            self.dispatch(action, *args)
        self.in_batch = False

    def run_until(self, until):
        ignored = {'sample_pressure'}
        if not self.options.get('mute'):
            ignored.update(('heartbeats_stopped', 'beat_helper', 'check_helper'))
        for _ in range(9000):
            if self.failures:
                return
            if self.session_ended and not any(event[2] == self.login_again for event in self.queue):
                return
            times = [self.queue[0][0]] if self.queue else []
            if self.supervisor is not None:
                times.extend(at for at, action in self.supervisor.pending() if action.__name__ not in ignored)
            when = min(min(times, default=until), until)
            if when > self.now:
                self.fixture.advance(when - self.now)
            if self.queue and self.queue[0][0] <= self.now:
                if self.options.get('batch'):
                    self.run_batch()
                else:
                    _, _, action, args, _ = heapq.heappop(self.queue)
                    self.dispatch(action, *args)
            elif self.now >= until:
                return
            self.dispatch(self.turn)
        self.failures.append('the event loop did not settle')


class TimelineRunner(sweep.Runner):
    """The sweep's fake processes, tied to the timeline's process events and clock."""

    def __init__(self, timeline):
        super().__init__(timeline.labwc_pid, timeline.options.get('system'))
        self.timeline = timeline
        self.processes = timeline.processes
        self.on_signal = timeline.signal_java
        self.on_logout = timeline.labwc_term
        self.fd = None

    def jvm_lock_state(self):
        if self.timeline.in_interval('badlock'):
            return 'unreadable'
        return 'free' if self.timeline.lock is None else 'held'

    def watch_jvm(self, pid, ticks):
        if pid is None:
            raise TypeError('pidfd_open needs a PID')
        if pid not in self.processes or self.timeline.in_interval('nowatch'):
            return False
        self.fd = pid
        return super().watch_jvm(pid, ticks)

    def memory_pressure(self):
        return self.timeline.options.get('pressure', 0.0)

    def system_stopping(self, timeout=desktop.SYSTEM_STATE_WAIT):
        word = self.timeline.options.get('system')
        if word is None and self.timeline.options.get('slow'):
            self.timeline.fixture.advance(timeout)
        return word

    def start_prism(self, command, env):
        timeline = self.timeline
        timeline.prisms.append(timeline.now)
        timeline.observe('PRISM')
        if timeline.lock is not None:
            timeline.failures.append('Prism started over a held wrapper lock')
        return object()


SYSTEM_ANSWERS = {'system stopping': True, 'system running': False, 'system silent': None}
CLOSE_REQUESTS = ('stop', 'restart', 'logout', 'shutdown', 'world off')
EXIT_STATUSES = {'quit': 0, 'crash': 1, 'kill': -9, 'external SIGTERM': 143}


def play(fixture, options, ending, events):
    """Run the initial launch, a chosen game ending, and requests at offsets from END_TIME."""
    timeline = Timeline(fixture, dict(options))

    def initial_game():
        game = timeline.click(spawn_after=None)
        if not game:
            return
        if ending == 'lost hand-off':
            game['lose_reply'] = options.get('gap', 2.0)
            spawn_at = END_TIME - .3
        elif ending == 'failed hand-off':
            game['fail_spawn'] = 1
            spawn_at = END_TIME
        else:
            spawn_at = timeline.now + .05
        timeline.schedule(spawn_at, timeline.spawn, game, outside=True)

    def initial_exit():
        if timeline.java:
            timeline.java_ends(timeline.java, EXIT_STATUSES[ending])

    def validate(supervisor, inputs=True):
        return None, 'setup' if options.get('setup') and not supervisor.persisted.hub_seen else 'hub'

    replace = os.replace

    def observe_rename(source, target):
        if options.get('world_switch') and Path(target).name == 'settings.json':
            if timeline.lock is not None or any(game['alive'] for game in timeline.wrappers):
                timeline.failures.append('Picture was published before Java exited and the lock was released')
            timeline.picture_at = timeline.now
        return replace(source, target)

    atomic, durable = desktop.write_atomic, desktop.write_durable
    with (mock.patch.object(desktop, 'write_atomic', lambda *args, **kw: timeline.state_write(atomic, *args, **kw)),
          mock.patch.object(desktop, 'write_durable', lambda *args, **kw: timeline.state_write(durable, *args, **kw)),
          mock.patch.object(desktop.Supervisor, 'validate', validate),
          mock.patch.object(desktop.Supervisor, 'preflight', validate),
          mock.patch.object(os, 'replace', observe_rename),
          mock.patch.object(desktop.os, 'fsync', lambda fd: None)):
        if options.get('picture') == 'boot':
            timeline.set_picture()
        timeline.dispatch(timeline.start_supervisor)
        if options.get('picture') == 'adopted':
            initial_game()
            timeline.run_until(START_TIME + 2)
            timeline.set_picture()
            timeline.disconnect_supervisor()
            timeline.dispatch(timeline.start_supervisor)
        elif options.get('picture') != 'boot' and not options.get('no_initial_game'):
            timeline.schedule(START_TIME + 1, initial_game)
        if ending in EXIT_STATUSES:
            timeline.schedule(END_TIME, initial_exit, outside=True)
        elif ending in CLOSE_REQUESTS:
            timeline.schedule(END_TIME - 1.7, timeline.request, ending)
        for offset, operation in events:
            when = END_TIME + offset
            if operation == 'prism_exit':
                timeline.schedule(when, timeline.prism_exits)
            elif operation in SYSTEM_ANSWERS:
                timeline.schedule(when, timeline.system_answer, SYSTEM_ANSWERS[operation], outside=True)
            else:
                timeline.schedule(when, timeline.request, operation)
        timeline.run_until(END_TIME + 200)
    return timeline


class StartExpectations:
    """Track permission to start using what happened in the session and what callers heard."""

    def __init__(self):
        self.choice = 'open'
        self.can_start = True
        self.prism_waits = False
        self.owes_start = None
        self.pending = {}
        self.live = False

    def observe(self, timeline, failures):
        for at, event, *facts in timeline.log:
            if event == 'PRISM':
                self.prism_started(failures)
            elif event == 'NEW LOGIN':
                self.choice, self.can_start, self.prism_waits = 'open', True, False
                self.owes_start = None if self.live else 'new login'
                self.pending.clear()
            elif event == 'PRISM EXITS':
                self.prism_waits, self.owes_start = False, None
            elif event == 'SUPERVISOR DIES':
                # Limit 4: a failed state write leaves the replacement with the earlier choice.
                disk_failed = any(write_at <= at for write_at in timeline.disk_errors)
                self.supervisor_died(facts[0], disk_failed)
            elif event == 'JAVA ENDS':
                status, reason, own_login = facts
                self.live, self.can_start, self.prism_waits = False, True, False
                if status == 0 and reason is None and own_login:
                    self.choice = 'quit'
            elif event == 'CLICK' and facts[0]:
                # Limit 6: a switchless wrapper's pending launch and a new Play click look alike.
                self.choice, self.live, self.prism_waits, self.owes_start = 'open', True, False, None
                self.can_start = False
            elif event == 'ask' and len(facts) == 2:
                operation, index = facts
                self.pending[index] = operation
            elif event == 'retry':
                self.retry_answer(*facts)
            elif event == 'answer':
                self.stop_answer(*facts, failures)
            elif event in ('LABWC ENDS', 'SIGNAL', 'session over'):
                self.owes_start, self.choice = None, 'session end'

    def prism_started(self, failures):
        explicit_start = any(op in ('restart', 'retry') for op in self.pending.values())
        if self.choice != 'open' and not explicit_start:
            failures.append(f'Prism started against the choice after {self.choice}')
        if not self.can_start and not explicit_start:
            failures.append('Prism started twice')
        if self.live:
            failures.append('Prism started over a live game')
        self.can_start, self.prism_waits, self.owes_start = False, True, None
        if explicit_start:
            self.choice = 'open'

    def supervisor_died(self, phase, disk_failed):
        self.can_start = True
        for operation in self.pending.values():
            if operation not in ('restart', 'retry') and self.choice == 'open':
                # A stop in prior holds even though its caller lost the connection. Elsewhere an unanswered
                # stop may have been called off on adoption (section 5, row 5).
                if phase == 'prior' and not disk_failed:
                    self.choice = 'an unanswered ' + operation + ' in prior'
        self.pending.clear()
        self.owes_start = None

    def retry_answer(self, ok, message):
        self.pending = {index: op for index, op in self.pending.items() if op != 'retry'}
        if ok and 'still running' not in message:
            self.choice, self.can_start = 'open', not self.prism_waits
            self.owes_start = None if self.prism_waits else 'retry'

    def stop_answer(self, operation, index, reply, failures):
        self.pending.pop(index, None)
        if operation == 'world off' and not reply.get('close'):
            return
        if reply.get('error') or reply.get('close') == 'called_off':
            return
        if operation == 'restart':
            outcome = reply.get('restart')
            if outcome in ('started', 'starting'):
                self.choice, self.can_start = 'open', not self.prism_waits
                self.owes_start = None if self.prism_waits else 'restart ' + outcome
                return
            if reply.get('ok'):
                failures.append('restart said OK without a start')
            if reply.get('close') == 'none':
                return
        # Limit 4: a failed write cannot promise what survives. In this supervisor the choice still holds.
        self.choice = operation
        self.prism_waits = self.prism_waits and reply.get('close') == 'none'
        self.owes_start = None


def judge_answers(timeline, failures):
    for request in timeline.requests:
        reply, operation = request['reply'], request['op']
        if operation not in CLOSE_REQUESTS:
            continue
        if reply is None:
            if request['dead'] is None and not timeline.session_ended:
                failures.append(f'{operation} never answered')
            continue
        if request['answers'] != 1:
            failures.append(f"{operation} answered {request['answers']} times")
        if request['done'] - request['at'] > 60.001:
            failures.append(f'{operation} answered after 60 seconds')
        if operation == 'world off' and ('Picture is now your home.' in reply['message']
                                         or 'Your home changes when Minecraft has closed.' in reply['message']):
            if timeline.picture_at is None and timeline.lock is None and not timeline.session_ended:
                failures.append('the promised Picture was lost after the lock was released')
        games = [game for game in timeline.wrappers
                 if game['spawned'] <= request['at'] < game.get('ended', float('inf'))]
        if reply.get('save') == 'saved' and not any(game.get('saved') for game in timeline.wrappers):
            failures.append('reported a save that never happened')
        if reply.get('save') == 'nothing' and any(game.get('connected_at', float('inf')) <= request['at']
                                                   for game in games):
            failures.append('reported nothing to save over a connected game')
        if (operation == 'stop' and reply.get('result') == 'confirmed'
                and reply.get('close') in ('exited', 'none') and reply.get('recorded', True) and not reply.get('ok')):
            failures.append('a confirmed stop returned failure')
        if reply.get('ok') and reply.get('save') not in ('saved', 'nothing'):
            failures.append('a stop returned OK without a confirmed save')
        if (operation == 'stop' and reply.get('close') == 'called_off'
                and not any(game.get('ended', float('inf')) > request['done'] for game in timeline.wrappers)):
            # Limits 16 and 17: the unseen writer or an unreadable lock need a new stop after release.
            last_unlock = (timeline.options.get('record') or 0) + timeline.options.get('unlock', .05)
            unknown_lock = reply.get('save') == 'lock_unknown'
            long_lock = reply.get('save') == 'unseen' and last_unlock >= desktop.LOST_HANDOFF_WAIT
            # Limit 4 and section 5 row 15: the open write can fail before the exit event in this batch.
            failed_open_at_exit = (reply.get('recorded') is False and timeline.options.get('batch')
                                   and any(game.get('ended') == request['at'] for game in timeline.wrappers))
            if not (unknown_lock or long_lock or failed_open_at_exit):
                failures.append('reported that Minecraft kept running after Java ended')


def judge(timeline):
    """Judge from observed events, replies, public status, due timers and one final retry."""
    failures = list(dict.fromkeys(timeline.failures))
    if failures:
        return failures
    if timeline.picture_at is not None:
        return judge_picture(timeline)
    starts = StartExpectations()
    starts.observe(timeline, failures)
    judge_answers(timeline, failures)
    if timeline.session_ended:
        return failures
    supervisor = timeline.supervisor
    if supervisor is None:
        return failures + ['the replacement never started']
    status = supervisor.status()
    options = timeline.options
    if starts.owes_start == 'new login' and status['latched']:
        starts.owes_start = None
    if starts.owes_start and status['state'] != 'STOPPING':
        failures.append('accepted start never came: ' + starts.owes_start)
    # Limits 14 and 22: systemd can change without another request or timed query.
    if not options.get('toggles') and options.get('system') is False and status['state'] == 'STOPPING':
        failures.append('the session stayed in STOPPING')
    if status['stopping']:
        failures.append('the stop did not settle')
    if status['state'] != 'STOPPING' and (timeline.runner.black_up or timeline.runner.lid_up):
        failures.append('the black screen or lid block stayed after the stop')

    if len(timeline.wrappers) == 1 and not options.get('toggles'):
        game, = timeline.wrappers
        if (game.get('saved') and game.get('status') == 143 and game.get('term')
                and status['latched'] and status['reason'] == 'unsaved'):
            failures.append('the save was confirmed but the window says unsaved')
        end_at = game.get('ended', float('inf'))
        stopped = (any(request['op'] in CLOSE_REQUESTS and request['at'] <= end_at + .03
                       for request in timeline.requests) or any(entry[1] == 'SIGNAL' for entry in timeline.log))
        retried = any(entry[1] == 'retry' and entry[2] for entry in timeline.log)
        if game.get('status') == 1 and not stopped and not retried and options.get('record') is not None:
            # Limit 15: a later latch or retry can displace an unresolved end before its report comes back.
            if (status['consecutive'], status['failures']) != (1, 1):
                failures.append(f"the crash count was {(status['consecutive'], status['failures'])}")

    # A launcher already on its way or an active JVM can legitimately satisfy retry without a new Prism.
    # Limit 21 only concerns restart before Prism's exit event. Here its event has already been delivered.
    launch = supervisor.launch
    launching = (launch is not None and launch.prism is not None and launch.prism_exit is None
                 and status['state'] in ('STARTING', 'SETUP') and not launch.failed)
    if not supervisor.live() and not launching and supervisor.lock_at is None and supervisor.retry_at is None:
        timeline.system_answer(False)
        before = len(timeline.prisms)
        for _ in range(16):
            timeline.run_until(timeline.now + 5)
            supervisor.sample_pressure()
        timeline.request('retry')
        if len(timeline.prisms) != before + 1:
            failures.append(f"retry at rest did not start Prism: {timeline.requests[-1]['reply']!r}")
    return failures


def judge_picture(timeline):
    failures = []
    judge_answers(timeline, failures)
    if any(at >= timeline.picture_at for at in timeline.prisms):
        failures.append('Prism started under Picture')
    if any(event[0] + START_TIME >= timeline.picture_at and event[1] == 'CLICK' and event[2]
           for event in timeline.log):
        failures.append('a wrapper was accepted under Picture')
    if timeline.options.get('picture') == 'adopted' and not timeline.picture_adopted:
        failures.append('the live game was not adopted under Picture')
    if timeline.session_ended:
        return failures
    supervisor = timeline.supervisor
    if supervisor is None:
        return failures + ['the replacement never started']
    if supervisor.stop is not None or supervisor.retry_at is not None or supervisor.lock_at is not None:
        failures.append('a stop or start timer stayed armed under Picture')
    if not supervisor.live() and not supervisor.ending():
        status = supervisor.status()
        if (status['state'], status['reason'], status['ready'], supervisor.view, supervisor.helper_state()[2]) \
                != ('OFF', 'off', False, None, 'view'):
            failures.append('Picture did not return to OFF with the native view')
        before = len(timeline.prisms)
        timeline.request('retry')
        reply = timeline.requests[-1]['reply']
        if len(timeline.prisms) != before or reply['ok'] or 'Picture' not in reply['message']:
            failures.append('retry did not give the Picture refusal')
    return failures
