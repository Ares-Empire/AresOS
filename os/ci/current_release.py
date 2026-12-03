"""Read the current release definition and its hash-pinned predecessor."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
DEFINITION = ROOT / 'os/ci/current-release.json'
REPOSITORY = 'Ares-Empire/AresOS'
WORKFLOW = '.github/workflows/os-image.yml'
PUBLISH_MODE = 'publish'
BUILD_MODES = ('dry-run', PUBLISH_MODE)
WALK_MODES = ('release-baseline', 'release-trial', 'release-qualify')
WALK_JOBS = dict(zip(WALK_MODES, (
    'Historical release baseline preflight', 'Release trial rehearsal', 'Release qualifying rehearsal')))
PUBLISH_JOB = 'release-publish'
SIGNER = 'https://token.actions.githubusercontent.com'
IMAGE = 'ghcr.io/ares-empire/aresos'


def read_json(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError('STOP: duplicate release JSON field')
        return result

    return json.loads(raw, object_pairs_hook=unique)


def load(path=DEFINITION):
    value = read_json(path.read_bytes())
    fields = {'number', 'package', 'branch', 'previous_record', 'previous_sha256', 'caps_file'}
    if not isinstance(value, dict) or value.keys() != fields:
        raise ValueError('STOP: unexpected current release fields')
    number, package = value['number'], value['package']
    if (type(number) is not int or number < 2 or type(package) is not int or package < 1
            or value['branch'] != f'pkg/{package}-release-{number}'
            or value['previous_record'] != f'os/manifest/releases/{number - 1:02}.json'
            or value['caps_file'] != f'os/ci/rehearsal-{package}-caps.json'
            or not isinstance(value['previous_sha256'], str)
            or not re.fullmatch('[0-9a-f]{64}', value['previous_sha256'])):
        raise ValueError('STOP: malformed current release definition')
    return value


def previous_bytes():
    release = load()
    raw = (ROOT / release['previous_record']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != release['previous_sha256']:
        raise ValueError('STOP: the previous release record hash differs')
    return raw


def previous():
    return read_json(previous_bytes())


def candidate_path():
    return ROOT / f"os/manifest/releases/{load()['number']:02}.json"


def identity():
    return f"https://github.com/{REPOSITORY}/{WORKFLOW}@refs/heads/{load()['branch']}"


def matches_context():
    release = load()
    return (os.environ.get('REHEARSAL_PACKAGE') == str(release['package'])
            or os.environ.get('GITHUB_REF_NAME') == release['branch']
            or os.environ.get('REHEARSAL_MODE') in BUILD_MODES + WALK_MODES)


def require_dispatch(modes):
    release = load()
    expected = dict(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REPOSITORY=REPOSITORY,
                    GITHUB_REF_NAME=release['branch'], GITHUB_REF='refs/heads/' + release['branch'],
                    REHEARSAL_PACKAGE=str(release['package']))
    assert all(os.environ.get(key) == value for key, value in expected.items()), 'STOP: unauthorized current release dispatch'
    assert os.environ.get('REHEARSAL_MODE') in modes, 'STOP: unauthorized current release dispatch mode'
    assert 'GHCR_READ_TOKEN' not in os.environ, 'STOP: use the job token for the current release'


def candidate():
    require_dispatch(('release-qualify',))
    record = read_json(candidate_path().read_bytes())
    assert re.fullmatch(re.escape(IMAGE) + r'@sha256:[0-9a-f]{64}', record['reference']), 'STOP: invalid candidate digest'
    assert record['visibility'] == 'private'
    assert record['signature'] == dict(method='cosign keyless', identity=identity(), issuer=SIGNER), \
        'STOP: current release signature identity differs'
    return record


def require_walk(mode):
    # The workflow calls this before runner setup. The owner VM uses the same lookup.
    import importlib.util

    if mode not in WALK_MODES:
        raise ValueError('STOP: unknown current release rehearsal mode')
    module = f"release{load()['number']}_walk"
    if importlib.util.find_spec(module) is None:
        raise SystemExit(f'STOP: {mode} has no driver yet. The release walk is delivered in step 3.')
    driver = __import__(module)
    if not callable(getattr(driver, 'dispatch', None)):
        raise SystemExit(f'STOP: {mode} has no driver entry point.')
    return driver.dispatch


if __name__ == '__main__':
    command, *args = sys.argv[1:]
    if command == 'walk-ready':
        require_walk(*args)
    elif command == 'publish-number' and not args:
        require_dispatch((PUBLISH_MODE,))
        assert os.environ.get('GITHUB_JOB') == PUBLISH_JOB, 'STOP: wrong release publish job'
        print(load()['number'])
    elif command == 'check-fill-ref' and not args:
        if os.environ.get('GITHUB_REF') == 'refs/heads/' + load()['branch']:
            raise SystemExit('STOP: a store fill cannot run on the current release branch')
    elif command == 'publish-run' and not args:
        run = candidate()['run']
        match = re.fullmatch(rf'https://github\.com/{REPOSITORY}/actions/runs/([1-9][0-9]*)', run)
        if not match:
            raise SystemExit('STOP: invalid current release publish run URL')
        print(match[1])
    else:
        raise SystemExit('usage: current_release.py publish-number | publish-run | check-fill-ref | walk-ready <mode>')
