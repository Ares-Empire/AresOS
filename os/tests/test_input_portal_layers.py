"""The input portal source exclusion covers files hidden by later layers."""
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

OS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OS / 'ci/deskflow'))
from check_layers import added_layers, scan  # noqa: E402


def inspect(*chain):
    return {'GraphDriver': {'Name': 'overlay',
                            'Data': {'UpperDir': str(chain[0]), 'LowerDir': ':'.join(map(str, chain[1:]))}}}


class ImageCheckLayersTest(unittest.TestCase):
    def check_image(self, lock_text, *, leak=False):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            for name in ('base', 'middle', 'final', 'bin'):
                (root / name).mkdir()
            for name in ('Containerfile', 'ci/check-image.sh', 'ci/deskflow/check_layers.py', 'locked_rpms.py',
                         'input-portal/toolchain.env'):
                target = root / 'os' / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(OS / name, target)
            (root / 'base.json').write_text(json.dumps([inspect(root / 'base')]))
            (root / 'image.json').write_text(json.dumps([inspect(root / 'final', root / 'middle', root / 'base')]))
            lock = root / 'os/packages.lock.json'
            if lock_text is not None:
                lock.write_text(lock_text)
            if leak:
                (root / 'middle/renamed').write_bytes(b'\xed\xab\xee\xdbstore file')
                (root / 'final/.wh.renamed').touch()
            for name, body in (('jq', 'echo fixture-base'), ('tar', 'exit 0'),
                               ('sudo', r'''case "$1 $2 $3" in
    'podman image inspect') if [ "$4" = fixture-base ]; then cat base.json; else cat image.json; fi ;;
    'python3 -I -B') exec "$@" ;;
    'podman run --rm') echo REACHED_MERGED_IMAGE_CHECK >&2; exit 73 ;;
    *) exit 99 ;;
esac''')):
                stub = root / 'bin' / name
                stub.write_text('#!/bin/sh\n' + body + '\n')
                stub.chmod(0o755)

            return subprocess.run(['bash', 'os/ci/check-image.sh', 'fixture-image', 'release'], cwd=root,
                                  env={'PATH': f'{root}/bin:/usr/bin:/bin'}, capture_output=True, text=True, timeout=5)

    def test_image_check_refuses_an_rpm_hidden_by_a_later_layer(self):
        rpm = b'\xed\xab\xee\xdbstore file'
        lock = json.dumps({'packages': [{'nevra': 'lib-1.10-1.fc44.x86_64', 'sha256': hashlib.sha256(rpm).hexdigest()}]})
        result = self.check_image(lock, leak=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('Locked RPM store material', result.stderr)
        self.assertIn(': renamed', result.stderr)
        self.assertNotIn('REACHED_MERGED_IMAGE_CHECK', result.stdout + result.stderr)
        # A clean chain reaches the next check, where the Podman stand-in stops it.
        result = self.check_image(lock)
        self.assertEqual(result.returncode, 73, result.stdout + result.stderr)
        self.assertIn('LOCKED_RPM_LAYERS_PASSED 2 added layers', result.stdout)
        self.assertIn('REACHED_MERGED_IMAGE_CHECK', result.stdout)

    def test_image_check_refuses_an_empty_or_unreadable_lock(self):
        for lock, message in (('{"packages": []}', 'locks no package'), (None, 'is not a package lock')):
            with self.subTest(lock=lock):
                result = self.check_image(lock)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)
                self.assertNotIn('LOCKED_RPM_LAYERS_PASSED', result.stdout)


class InputPortalLayersTest(unittest.TestCase):
    def test_scan_only_reads_layers_added_to_the_pinned_base(self):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            base, image = root / 'base', root / 'image'
            base.mkdir()
            image.mkdir()
            (base / 'rustc').touch()
            installed = image / 'usr/libexec/aresos-input-portal'
            installed.parent.mkdir(parents=True)
            installed.touch()
            (image / 'usr/libexec/config.d').mkdir()
            layers = added_layers(inspect(base), inspect(image, base))
            self.assertEqual(layers, [image])
            scan(layers, {})

    def test_hidden_source_and_toolchain_are_refused(self):
        for leak in ('tmp/aresos/input-portal', 'usr/local/bin/rustc', 'opt/crates/Cargo.lock',
                     'usr/share/aresos/input-portal/main.rs', 'opt/project/Cargo.toml',
                     'opt/build/libportal.rlib', 'opt/build/libportal.rmeta', 'opt/build/portal.d',
                     'opt/project/target/portal', 'opt/relocated/libserde_derive-43ae5d4e1341043d.so',
                     'opt/relocated/build-script-build', 'opt/relocated/build_script_build-43ae5d4e1341043d',
                     'opt/relocated/portal-43ae5d4e1341043d', 'opt/relocated/invoked.timestamp'):
            with self.subTest(leak=leak), tempfile.TemporaryDirectory() as folder:
                root = pathlib.Path(folder)
                base, intermediate, final = (root / name for name in ('base', 'intermediate', 'final'))
                for layer in (base, intermediate, final):
                    layer.mkdir()
                layers = added_layers(inspect(base), inspect(final, intermediate, base))
                path = intermediate / leak
                path.parent.mkdir(parents=True)
                path.touch()
                if path.name == 'main.rs' or path.parent.name == 'relocated':
                    # The final overlay's opaque directory hides relocated build material.
                    hidden = final / path.parent.relative_to(intermediate)
                    hidden.mkdir(parents=True)
                    (hidden / '.wh..wh..opq').touch()
                scan([final], {})
                rejected = 'opt/project/target' if 'target' in path.parts else leak
                with self.assertRaisesRegex(ValueError, rejected):
                    scan(layers, {})

    def test_locked_rpms_are_refused_in_an_intermediate_layer(self):
        rpm = b'\xed\xab\xee\xdbstore file'
        name = 'lib-1.10-1.fc44.x86_64.rpm'
        locked = {name: ('lib-0:1.10-1.fc44.x86_64', hashlib.sha256(rpm).hexdigest())}
        for leak, data in ((f'var/cache/{name}', rpm), ('tmp/renamed', rpm),
                           ('run/aresos-package-store/file', b'extra')):
            with self.subTest(leak=leak), tempfile.TemporaryDirectory() as folder:
                root = pathlib.Path(folder)
                base, intermediate, final = (root / name for name in ('base', 'intermediate', 'final'))
                for layer in (base, intermediate, final):
                    layer.mkdir()
                path = intermediate / leak
                path.parent.mkdir(parents=True)
                path.write_bytes(data)
                labwc = final / 'labwc-0.9.6-1.fc44.aresos3.x86_64.rpm'
                labwc.write_bytes(b'\xed\xab\xee\xdblocal build')
                scan([final], locked)
                with self.assertRaisesRegex(ValueError, 'Locked RPM store material.*' + leak):
                    scan(added_layers(inspect(base), inspect(final, intermediate, base)), locked)

    def test_rejects_an_unexpected_base_chain(self):
        with self.assertRaisesRegex(AssertionError, 'base overlay chain differs'):
            added_layers(inspect('/correct/base'), inspect('/new/layer', '/wrong/base'))
