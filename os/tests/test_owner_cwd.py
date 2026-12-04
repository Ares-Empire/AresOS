"""The launcher resolves its own path before leaving the caller's directory."""
import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[2]


class DirectoryTest(unittest.TestCase):
    def test_at_changes_directory_before_starting_the_program(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            payload = root / 'payload'
            payload.mkdir()
            (payload / 'at').write_bytes((ROOT / 'os/owner-tools/at').read_bytes())
            (payload / 'owner.py').write_text('import os, sys\nprint(os.getcwd())\nprint(sys.argv[1:])\n')
            (root / 'at').symlink_to('payload/at')
            result = subprocess.run(['/usr/bin/bash', './at', 'fixture'], cwd=root,
                                    text=True, capture_output=True, check=True)
            self.assertEqual(result.stdout.splitlines(), ['/', "['fixture']"])
