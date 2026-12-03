"""B370's reader, over the owner tools' outcome and the boot check's health writers."""
import contextlib
import datetime
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest import mock

import test_after_update as after
import test_owner_change as changes

result = changes.common.module('result')
R30 = after.R30
R29 = json.loads((after.ROOT / 'os/manifest/releases/29.json').read_text())['reference'].split('@')[1]


class ResultTest(after.Case):
    def setUp(self):
        super().setUp()
        self.new = self.deployment
        self.old = self.deployments / ('c' * 64 + '.1')
        origin = self.origin_of(self.old)
        origin.write_text(origin.read_text().replace(after.R29, R29))
        stock = self.install('e' * 64 + '.2', changes.owner.BASE)
        self.stock_origin = self.origin_of(stock)
        self.stock_origin.write_text('[origin]\ncontainer-image-reference='
                                     'ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable\n')
        self.outcome = self.changes / 'outcome.json'
        self.health_path = self.changes / self.program.HEALTH
        history = dict(releases=[dict(reference='ghcr.io/ares-empire/aresos@' + digest) for digest in (R29, R30)])
        (self.root / 'history.json').write_text(json.dumps(history))
        self.enterContext(mock.patch.object(result, 'TOOLS', self.root))
        self.enterContext(mock.patch.object(result, 'load_after_update', return_value=self.program))

    def boot(self, name):
        return changes.AfterUpdateTest.boot(name)

    def use_outcome(self, value, boot=None):
        # Feed the exact record the model's Tools.publish wrote, to the reader and to the one-shot's private input.
        self.publish(self.outcome.name, value)
        self.latest.write_bytes(self.outcome.read_bytes())
        self.latest.chmod(0o600)
        pathlib.Path(self.program.BOOT_ID).write_text((boot or value['boot']) + '\n')

    def confirmed(self):
        scenario = changes.SCENARIOS['check confirms an update']
        with scenario.opened(self.boot) as (tools, host, _):
            scenario.closing(tools, host)
            self.use_outcome(changes.shown(), self.boot(tools.boot[0]))
        self.assertEqual(self.start()[0], 0)
        self.assertEqual(self.health()['result'], 'pass')

    def says(self, code, answer, reason, *, announced=R30, running=R30):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(result.main([announced]), code, output.getvalue())
        first, detail = output.getvalue().splitlines()
        self.assertEqual(first, answer)
        self.assertIn(reason, detail)
        self.assertTrue(detail.endswith(f'The running release digest is {running}.'))

    def test_confirmed_uses_both_writers_and_stays_confirmed_on_a_second_start(self):
        yesterday = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)
        first_start = SimpleNamespace(datetime=SimpleNamespace(now=lambda tz: yesterday), timezone=datetime.timezone)
        with mock.patch.object(self.program, 'datetime', first_start), \
                mock.patch.object(changes.owner, 'utc_now', return_value=yesterday.strftime('%Y-%m-%dT%H:%M:%SZ')):
            self.confirmed()
        self.assertTrue(self.health()['time'].startswith(yesterday.date().isoformat()))
        self.says(0, 'confirmed', 'outcome and health pass agree')
        pathlib.Path(self.program.BOOT_ID).write_text(self.boot('boot-3'))
        # The one-shot keeps the same health record when the change and running digest still match.
        before = self.health_path.read_bytes()
        self.assertTrue(any('nothing due' in line for line in self.start()[1]))
        self.assertEqual(self.health_path.read_bytes(), before)
        self.says(0, 'confirmed', 'outcome and health pass agree')

    def test_finish_error_needs_a_health_pass_like_any_confirmation(self):
        scenario = changes.SCENARIOS['check confirms an update']
        failure = changes.FinishTest()
        with scenario.opened(self.boot) as (tools, host, _):
            with failure.readings(host, [failure.FAILED]), self.assertRaises(changes.owner.Stop):
                changes.run(tools, 'check')
            self.use_outcome(changes.shown(), self.boot(tools.boot[0]))
            self.check_does('echo "STOP check refused"; exit 1')
            self.assertEqual(self.start()[0], 0)
            self.says(5, 'not confirmed yet', 'earlier boot has no closing outcome')
            changes.restart(tools, host)
            changes.run(tools, 'check')
            self.use_outcome(changes.shown())
        self.says(5, 'not confirmed yet', 'health.json reports stop')
        self.check_does(after.PASSED)
        self.assertEqual(self.start()[0], 0)
        self.says(1, 'runs, but the finish reported an error', 'shutdown finish error')

    def test_open_in_its_own_boot_then_a_return_to_release_29_without_health(self):
        scenario = changes.SCENARIOS['check confirms an update']
        with scenario.opened(self.boot):
            self.use_outcome(changes.shown())
        self.starts(self.old)
        self.says(2, 'under way, or waiting for the restart', 'still open', running=R29)
        pathlib.Path(self.program.BOOT_ID).write_text(self.boot('boot-3'))
        self.says(5, 'not confirmed yet', 'installed but the earlier release is running', running=R29)
        shutil.rmtree(self.new)
        self.origin_of(self.new).unlink()
        self.says(3, 'did not finish', 'announced release is missing', running=R29)
        history = self.root / 'history.json'
        original_history = history.read_text()
        history.write_text(json.dumps(dict(releases=[])))
        self.says(5, 'not confirmed yet', 'history cannot establish the order', running=R29)
        history.write_text(original_history)
        # If any installed origin is untrustworthy, the reader cannot infer that the target is missing.
        original_origin = self.stock_origin.read_text()
        self.stock_origin.write_text('[origin]\nno-image=present\n')
        self.says(5, 'not confirmed yet', 'no readable origin reference', running=R29)
        self.stock_origin.write_text(original_origin)
        self.stock_origin.chmod(0o666)
        self.says(5, 'not confirmed yet', 'the installed releases could not be checked', running=R29)
        self.origin_of(self.old).unlink()
        self.says(5, 'not confirmed yet', 'running deployment could not be identified', running='unknown')

    def test_closed_failures_are_reported_on_release_29_without_health(self):
        self.starts(self.old)
        for scenario_name, code, word, reason in (
            ('an update lost at the shutdown', 3, 'did not finish', 'not applied'),
            ('an update that stopped cleanly', 4, 'stopped before any change', 'stopped and left'),
        ):
            with self.subTest(scenario=scenario_name):
                scenario = changes.SCENARIOS[scenario_name]
                with scenario.opened(self.boot) as (tools, host, _):
                    scenario.closing(tools, host)
                    self.use_outcome(changes.shown())
                self.says(code, word, reason, running=R29)

    def test_release_29_running_beside_release_30s_confirming_files(self):
        self.confirmed()
        self.starts(self.old)
        self.says(5, 'not confirmed yet', 'running deployment has a different digest', running=R29)

    def test_previous_replaces_the_confirmed_update_even_before_the_restart(self):
        scenario = changes.SCENARIOS['check confirms an update']
        with scenario.opened(self.boot) as (tools, host, _):
            scenario.closing(tools, host)
            self.use_outcome(changes.shown())
            self.assertEqual(self.start()[0], 0)
            self.says(0, 'confirmed', 'outcome and health pass agree')
            changes.run(tools, 'previous')
            self.use_outcome(changes.shown())
            self.says(5, 'not confirmed yet', 'latest change is previous')
            changes.restart(tools, host)
            changes.run(tools, 'check')
            self.use_outcome(changes.shown())
            self.starts(self.old)
            self.says(5, 'not confirmed yet', 'latest change is previous', running=R29)

    def test_old_health_and_another_release_or_change_never_count(self):
        self.confirmed()
        health = self.health()
        for fields, reason in ((dict(digest=R29), 'different release digest'),
                               (dict(change=after.OLDER), 'different change'),
                               (dict(result='not-yet'), 'a pass is missing'),
                               (dict(digest=None), 'field digest')):
            with self.subTest(fields=fields):
                self.program.write_health(dict(health, **fields))
                self.says(5, 'not confirmed yet', reason)
        self.says(5, 'not confirmed yet', 'outcome.json names a different release digest', announced=R29)

    def test_either_record_must_be_present_well_formed_and_root_owned(self):
        self.confirmed()
        for path in (self.outcome, self.health_path):
            body = path.read_bytes()
            foreign = path.with_suffix('.foreign')
            foreign.write_bytes(body)
            mode = path.stat().st_mode
            for kind, reason in (('missing', 'is missing'), ('malformed', 'is not JSON'), ('schema', 'another schema'),
                                 ('link', 'cannot be opened'), ('writable', 'not only root'),
                                 ('huge', 'too large'), ('uid', 'not only root')):
                with self.subTest(file=path.name, kind=kind), contextlib.ExitStack() as stack:
                    path.unlink()
                    if kind == 'link':
                        path.symlink_to(foreign)
                    elif kind == 'malformed':
                        path.write_text('{broken')
                    elif kind == 'schema':
                        path.write_text(json.dumps(dict(json.loads(body), schema='previous-schema')))
                    elif kind == 'huge':
                        path.write_bytes(b' ' * (self.program.FILE_LIMIT + 1))
                    elif kind in ('writable', 'uid'):
                        path.write_bytes(body)
                        if kind == 'writable':
                            path.chmod(0o664)
                        else:
                            inode = path.stat().st_ino
                            real_fstat = os.fstat

                            def foreign_owner(descriptor):
                                info = real_fstat(descriptor)
                                return (SimpleNamespace(st_mode=info.st_mode, st_uid=self.program.ROOT + 1)
                                        if info.st_ino == inode else info)

                            stack.enter_context(mock.patch.object(os, 'fstat', side_effect=foreign_owner))
                    self.says(5, 'not confirmed yet', path.name)
                    self.says(5, 'not confirmed yet', reason)
                    path.unlink(missing_ok=True)
                    path.write_bytes(body)
                    path.chmod(mode)

    def test_cli_loads_the_checkout_program_even_from_another_directory(self):
        path = after.ROOT / 'os/owner-tools/result.py'
        cli = subprocess.run([sys.executable, str(path), 'bad-digest'], cwd=self.root,
                             text=True, capture_output=True, timeout=10)
        self.assertEqual(cli.returncode, 5, cli.stderr)
        self.assertEqual(cli.stderr, '')
        self.assertTrue(cli.stdout.startswith('not confirmed yet\ngive one announced digest'))
        self.assertFalse((path.parent / 'payload/result.py').exists())
