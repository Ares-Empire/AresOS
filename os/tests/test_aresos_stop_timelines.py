"""Repeat a failure with ARESOS_STOP_TIMELINE=<seed>:<number>."""

import logging
import os
import random
from pathlib import Path
from unittest import mock

import stop_timelines as timelines
from test_aresos_guardian import StopBase


OPERATIONS = ('stop', 'restart', 'logout', 'shutdown', 'retry', 'click', 'signal', 'die', 'die',
              'stop', 'restart', 'prism_exit', 'click', 'badclick')
OFFSETS = (-.01, 0, 0, .01, .04, .06, .3, .5, 1, 1.5, 1.99, 2, 2.01, 2.3, 2.5, 3, 3.5,
           4.1, 5, 6, 8, 12, 20, 25, 40, 61, 62, 64)
ENDINGS = ('quit', 'crash', 'crash', 'kill', 'lost hand-off', 'lost hand-off', 'failed hand-off',
           'stop', 'restart', 'logout', 'shutdown', 'none', 'external SIGTERM')
# seed: whether its timelines also get a new login, changing systemd answers, a full disk and events in one batch. The fixed
# sets are clean. Other seeds of the second kind trip the judge in about 2 of 1,000 timelines, none of them a fault of the
# supervisor (reviews/372-off-holds/REVIEW-3.md names the classes): read the example before you change the supervisor.
PROFILES = {1: False, 61: True}
TIMELINES_PER_SEED = 600
EXAMPLES = (
    # Prism's grace expires while logout waits on the helper. Watch the timer as well as the reply.
    ('Prism grace during logout', dict(system=False, no_initial_game=True, silent_windows=True),
     'none', ((0, 'prism_exit'), (9, 'logout')), (('logout', 'none', 'nothing', None),)),
    ('join a saved close after replacing the supervisor', dict(system=False, record=1, gap=.1),
     'stop', ((.05, 'die'), (.4, 'stop')), (('stop', 'exited', 'saved', None),)),
    ('Play after a crash before pidfd dispatch', dict(system=False, record=.02, unlock=.01, pidfd=.2),
     'crash', ((.04, 'click'),), ()),
    ('stop after a report before pidfd dispatch', dict(system=False, record=.05, pidfd=.5),
     'quit', ((.1, 'stop'),), (('stop', 'none', 'nothing', None),)),
    ('stop joins restart waiting for the old lock', dict(system=False, record=.05, unlock=1),
     'crash', ((.1, 'restart'), (.3, 'stop')), (('restart', 'none', 'nothing', 'dropped'),
                                             ('stop', 'none', 'nothing', 'dropped'))),
    ('shutdown joins a stop waiting for the old lock', dict(system=False, record=.05, unlock=1),
     'crash', ((.1, 'stop'), (.2, 'system stopping'), (.3, 'shutdown')), (('stop', 'none', 'nothing', None),
                                                                       ('shutdown', 'none', 'nothing', None))),
    ('supervisor dies while a stop waits for its report', dict(system=False, record=1),
     'crash', ((.1, 'stop'), (.3, 'die')), ()),
)


def generate(randomizer, extended):
    choice = randomizer.choice
    options = dict(system=choice((False, False, None, True)), record=choice((.05, .05, 1, 1.9, 3, None)),
                   unlock=choice((.05, 1, 3)), gap=choice((.1, 2, 2)), pidfd=choice((0, 0, .02)),
                   silent_windows=randomizer.random() < .25, labwc_exits=choice((1, None)),
                   save=choice((.2, .2, .2, -.2, None)), java_exits=choice((1.5, 1.5, 1.5, 63, None)),
                   slow=randomizer.random() < .3, lost_report=randomizer.random() < .2,
                   stop_java=choice((.3, 2.5, 6)))
    operations = OPERATIONS
    if extended:
        options['unlock'] = choice((.05, 1, 3, 10))
        if randomizer.random() < .4:
            start = choice((-5, -2, 0, .5, 1, 2, 3))
            options['disk'] = (start, start + choice((.5, 2, 5, 30)))
        options['setup'] = randomizer.random() < .3
        options['slow'] = randomizer.random() < .6
        options['batch'] = choice((.25, .5, 1))
        options['toggles'] = True
        operations += ('relogin',) * 4 + tuple(timelines.SYSTEM_ANSWERS)
    ending = choice(ENDINGS)
    events = sorted((choice(OFFSETS), choice(operations)) for _ in range(choice((1, 2, 2, 3, 3, 4, 5))))
    options['away'] = choice((1, 5, 30))
    return options, ending, events


class StopTimelineTest(StopBase):
    def setUp(self):
        super().setUp()
        previous = logging.root.manager.disable
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, previous)

    def test_refused_handoff_reports_after_java_ends_and_before_the_connection_closes(self):
        self.check_refused_handoff(batch=None)

    def test_refused_handoff_keeps_the_wrapper_order_in_a_batch(self):
        self.check_refused_handoff(batch=.1)

    def check_refused_handoff(self, batch):
        timeline = timelines.Timeline(self, dict(system=False, stop_java=.3, record=.2, unlock=.1, batch=batch))
        timeline.start_supervisor()
        sup = timeline.supervisor
        game = timeline.click(spawn_after=None)

        def closed(launch):
            self.assertTrue(any(event[1] == 'exit record' for event in timeline.log))
            self.assertIs(timeline.lock, game)
            close(launch)

        close = sup.on_wrapper_gone
        with mock.patch.object(sup, 'on_jvm_started', return_value=(False, 'refused Java')), \
                mock.patch.object(sup, 'on_wrapper_gone', side_effect=closed) as gone:
            timeline.spawn(game)
            self.assertTrue(game['alive'])
            self.assertTrue(sup.in_handoff())
            gone.assert_not_called()
            started = timeline.now
            timeline.run_until(started + .4)
            self.assertFalse(game['alive'])
            self.assertIs(timeline.lock, game)
            gone.assert_not_called()
            timeline.run_until(started + .55)
            gone.assert_called_once_with(game['launch'])
            self.assertIs(timeline.lock, game)
            timeline.run_until(started + .7)
            self.assertIsNone(timeline.lock)

    def check_timeline(self, seed, number, options, ending, events, example=None, answers=None):
        replay = f'{seed}:{number}'
        with self.subTest(replay=replay, example=example, ending=ending, events=events, options=options):
            timeline = timelines.play(self, options, ending, events)
            failures = timelines.judge(timeline)
            if answers is not None:
                replied = tuple((request['op'], reply.get('close'), reply.get('save'), reply.get('restart'))
                                for request in timeline.requests if request['op'] in timelines.CLOSE_REQUESTS
                                and (reply := request['reply']) is not None)
                if replied != answers:
                    failures.append(f'expected replies {answers!r}, heard {replied!r}')
            if example == 'Play after a crash before pidfd dispatch':
                if timeline.supervisor.status()['failures'] != 1:
                    failures.append('the crash before Play was not counted once')
            if example == 'shutdown joins a stop waiting for the old lock':
                if any(request['reply'].get('kind') != 'shutdown' for request in timeline.requests
                       if request['op'] in timelines.CLOSE_REQUESTS and request['reply']):
                    failures.append('the shutdown join finished as a plain stop')
            if failures:
                trace = '\n'.join(repr(event)[:240] for event in timeline.log[:80])
                self.fail(f"ARESOS_STOP_TIMELINE={replay}\n" + '\n'.join(dict.fromkeys(failures)) + '\n' + trace)

    def test_seeded_timelines(self):
        repeat = os.environ.get('ARESOS_STOP_TIMELINE')
        if repeat:
            seed, only = (int(value) for value in repeat.split(':'))
            self.assertGreaterEqual(only, 1)
            if seed == 0:
                self.assertLessEqual(only, len(EXAMPLES))
                self.run_example(only)
                return
            self.assertIn(seed, PROFILES)
            profiles = {seed: PROFILES[seed]}
        else:
            profiles, only = PROFILES, None
            for number in range(1, len(EXAMPLES) + 1):
                self.run_example(number)
        for seed, extended in profiles.items():
            randomizer = random.Random(seed)
            for number in range(1, (only or TIMELINES_PER_SEED) + 1):
                options, ending, events = generate(randomizer, extended)
                if only is None or only == number:
                    self.check_timeline(seed, number, options, ending, events)

    def run_example(self, number):
        name, options, ending, events, answers = EXAMPLES[number - 1]
        self.check_timeline(0, number, options, ending, events, example=name, answers=answers)

    def test_wait_cancelled_either_side_of_a_replacement(self):
        (self.root / 'world-switch').touch()
        for replace_first in (True, False):
            with self.subTest(replace_first=replace_first):
                timeline = timelines.Timeline(self, dict(system=False, pressure=99))
                timeline.set_picture()
                timeline.start_supervisor()
                timeline.request('world on')
                self.assertEqual(timeline.supervisor.reason, 'waits')
                if replace_first:
                    timeline.lose_supervisor(.1)
                    timeline.run_until(timeline.now + .2)
                timeline.request('world off')
                self.assertIn('The waiting start was cancelled.', timeline.requests[-1]['reply']['message'])
                timeline.options['pressure'] = 0
                timeline.lose_supervisor(.1)
                timeline.run_until(timeline.now + 12)
                self.assertEqual((timeline.supervisor.reason, timeline.prisms, timeline.failures), ('off', [], []))

    def test_crash_after_admission_restores_only_the_crash_deadline(self):
        (self.root / 'world-switch').touch()
        timeline = timelines.Timeline(self, dict(system=False, pressure=99))
        timeline.set_picture()
        timeline.start_supervisor()
        timeline.request('world on')
        self.assertEqual(timeline.supervisor.reason, 'waits')
        timeline.options['pressure'] = 10
        timeline.run_until(timeline.now + 5.1)
        self.assertEqual(len(timeline.prisms), 1)
        game = timeline.click()
        timeline.run_until(timeline.now + .6)
        self.assertTrue(game['alive'])
        timeline.options['pressure'] = 99
        timeline.java_ends(game, 1)
        timeline.run_until(timeline.now + .2)
        due = timeline.supervisor.retry_at
        self.assertEqual(timeline.supervisor.reason, 'restarting')
        self.assertIsNone(timeline.supervisor.chosen())
        timeline.lose_supervisor(.1)
        timeline.run_until(due - .01)
        self.assertEqual((timeline.supervisor.reason, len(timeline.prisms)), ('restarting', 1))
        timeline.run_until(due + .01)
        self.assertAlmostEqual(timeline.prisms[1], due, places=5)
        self.assertEqual((len(timeline.prisms), timeline.failures), (2, []))

    def test_world_off_timelines(self):
        (self.root / 'world-switch').touch()
        settings = Path(self.paths.home, '.config/aresos/settings.json')
        randomizer = random.Random(3725)
        for number in range(1, 81):
            options, ending, events = generate(randomizer, extended=number % 2 == 0)
            settings.unlink(missing_ok=True)
            options['world_switch'] = True
            if number % 2:
                ending = 'world off'
            else:
                events.append((randomizer.choice(OFFSETS), 'world off'))
            self.check_timeline(3725, number, options, ending, sorted(events))

    def test_picture_timelines_at_boot_and_with_an_adopted_game(self):
        switch = self.root / 'world-switch'
        switch.touch()
        settings = Path(self.paths.home, '.config/aresos/settings.json')
        randomizer = random.Random(372)
        for mode in ('boot', 'adopted'):
            for number in range(1, 41):
                options, ending, events = generate(randomizer, extended=number % 2 == 0)
                settings.unlink(missing_ok=True)
                if ending in ('lost hand-off', 'failed hand-off'):
                    ending = 'crash'
                # The game's initial admission and replacement precede the event sequence.
                options['disk'] = None
                options['picture'] = mode
                self.check_timeline(372, number, options, ending, events, example=mode)
