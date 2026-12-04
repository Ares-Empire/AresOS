"""Run the B375 stand-in walk and write its host receipt from the repository root."""

import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'os/ci'))

import checkout_sources
import release_walk


def main():
    tests = unittest.defaultTestLoader.discover(str(ROOT / 'os/tests'), pattern='test_release_walk.py')
    result = unittest.TextTestRunner(verbosity=1).run(tests)
    if not result.wasSuccessful():
        return 1
    receipt = dict(status='passed', kind='synthetic one-password update walk', stick_across_reboot=False,
                   inherited_from=release_walk.r29.HOST_WALK_RECEIPT, tests=result.testsRun,
                   sources=checkout_sources.records(ROOT, release_walk.host_paths()))
    release_walk.check_host_receipt(receipt)
    path = ROOT / release_walk.HOST_RECEIPT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(receipt, indent=2) + '\n')
    print(f'PASS package 375 synthetic host walk with {result.testsRun} tests and {len(receipt["sources"])} sources')
    return 0


if __name__ == '__main__':
    sys.exit(main())
