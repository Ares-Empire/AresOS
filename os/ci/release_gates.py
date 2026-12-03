"""Evidence gates for the current release build, comparison and publish.

The read-only dry run and the publishing job run the same two evidence gates on the runner:

    python3 -B os/ci/release_gates.py guardian evidence
    python3 -B os/ci/release_gates.py prospective evidence

`guardian` requires the check build's two guardian boot receipts. `prospective` validates the source trees and the
Control manifest extracted from the checked image, dry-runs the release record checks on the record the publish
would write (every field but the registry's) and tries the prospective Chrome shipment with record_build.py add on
a temporary copy of the ledger. It requires the row for this job's source commit and checked build hash; a refusal
or a row for another commit stops the job. publish.sh repeats `prospective` before logging in. After signing and
removing the registry credentials, the workflow runs `record`. It completes evidence/release.json with the checked
Control revision and Chrome build, the source trees and `daily_wheel`, and records the shipment in
evidence/chrome-builds.json for the pinning PR.
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import build_tools
import current_release
import guardian_host
import registry_auth

JOBS = {'dry-run': 'release-dry-run', current_release.PUBLISH_MODE: current_release.PUBLISH_JOB}
LEDGER = pathlib.Path('control/chrome/builds.json')
RECORD_BUILD = pathlib.Path('control/chrome/record_build.py')
RUN = 'https://github.com/Ares-Empire/AresOS/actions/runs/'
ISSUER = 'https://token.actions.githubusercontent.com'
COMMIT = re.compile('[0-9a-f]{40}')
BUILD = re.compile('[0-9a-f]{64}')
REFERENCE = re.compile(re.escape(registry_auth.BASELINE_IMAGE) + '@sha256:[0-9a-f]{64}')
# What publish.sh writes into evidence/release.json, and the order of the completed record.
PUBLISHED = ('reference', 'tag', 'source_commit', 'base', 'visibility', 'signature', 'run', 'image_diff', 'job_token_read')
REGISTRY = ('reference', 'signature', 'job_token_read')
ORDER = PUBLISHED + ('control', 'source_trees', 'daily_wheel')
# guardian_host.check writes these fields only after every assertion of its scenario has passed.
PASSED = {'save': ('save_answered', 'lid', 'peer_dropped'), 'hang': ('sigterm_ignored', 'console_switched', 'tty3_seen')}


def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')


def require_job(modes=tuple(JOBS)):
    """The exact release dispatch and the job that belongs to its mode, before any evidence is read."""
    current_release.require_dispatch(modes)
    mode = os.environ['REHEARSAL_MODE']
    assert os.environ.get('GITHUB_JOB') == JOBS[mode], 'STOP: release gates run only in the release job of their mode'
    assert os.environ.get('GITHUB_SERVER_URL') == 'https://github.com', 'STOP: release records name github.com'
    sha, run = os.environ.get('GITHUB_SHA', ''), os.environ.get('GITHUB_RUN_ID', '')
    assert COMMIT.fullmatch(sha) and re.fullmatch('[1-9][0-9]*', run), 'STOP: missing run source revision or run ID'
    return mode, sha


def checkout_changes():
    paths = git('diff', '--name-only', 'HEAD', '--', *build_tools.image_sources()).splitlines()
    paths += git('ls-files', '--others', '--exclude-standard', '--', *build_tools.image_sources()).splitlines()
    return sorted(set(paths))


def require_checkout(sha):
    assert git('rev-parse', 'HEAD') == sha, 'STOP: the checkout is not the run source revision'
    changed = checkout_changes()
    assert not changed, 'STOP: image sources differ from the run source revision: ' + ', '.join(changed)


def guardian(evidence):
    """Both boots of the check build: pass 1 saves within the deadline, pass 2 outlasts a game that never answers."""
    require_job()
    rows = []
    for vm_pass, kind in sorted(guardian_host.SCENARIOS.items()):
        folder = evidence / f'vm-pass-{vm_pass}'
        assert (folder / 'guardian.json').is_file() and (folder / 'poweroff.json').is_file(), \
            f'STOP: guardian boot {vm_pass} ({kind}) left no receipt'
        raw = (folder / 'guardian.json').read_bytes()
        receipt, poweroff = json.loads(raw), json.loads((folder / 'poweroff.json').read_text())
        assert receipt.get('scenario') == kind, f'STOP: guardian boot {vm_pass} is not the {kind} scenario'
        missing = [key for key in PASSED[kind] if receipt.get(key) is None or receipt.get(key) is False]
        assert not missing, f'STOP: guardian boot {vm_pass} ({kind}) has no passing receipt: ' + ', '.join(missing)
        assert poweroff.get('qemu_exit') == 0 and poweroff.get('journal_ready') is True, \
            f'STOP: guardian boot {vm_pass} did not power off cleanly'
        seconds = receipt.get('power_off_seconds')
        assert isinstance(seconds, (int, float)) and seconds <= guardian_host.POWER_OFF_BOUND, \
            f'STOP: guardian boot {vm_pass} power-off is outside its bound'
        stop = (receipt.get('record') or {}).get('stop') or {}
        if kind == 'save':
            recorded = stop.get('save') == 'saved' and stop.get('close') == 'exited'
        else:
            recorded = stop.get('close') == 'overrun'
        assert recorded, f'STOP: guardian boot {vm_pass} recorded another stop'
        rows.append(dict(vm_pass=vm_pass, scenario=kind, power_off_seconds=seconds,
                         guard_stop_seconds=receipt.get('guard_stop_seconds'), stop=stop,
                         receipt_sha256=hashlib.sha256(raw).hexdigest()))
    save(evidence / 'release-guardian-receipts.json', dict(status='passed', boots=rows))
    print('RELEASE_GUARDIAN_RECEIPTS_PASS ' + ' '.join(f"{row['scenario']}={row['receipt_sha256']}" for row in rows))


def control_manifest(evidence, sha):
    # check-image.sh extracts the checked image's manifest; build_tools copies the diffed image's after the diff.
    raw = (evidence / 'image/manifest/control.json').read_bytes()
    assert (evidence / 'control.json').read_bytes() == raw, \
        'STOP: the diffed image carries another Control manifest than the checked image'
    control = json.loads(raw)
    assert type(control) is dict and type(control.get('format')) is int and control['format'] == 1, \
        'STOP: unexpected Control manifest format'
    assert control.get('source_revision') == sha, 'STOP: Control in the image is not from the run source revision'
    assert type(control.get('chrome_build')) is str and BUILD.fullmatch(control['chrome_build']), \
        'STOP: the Control manifest has no checked Chrome build'
    assert control.get('files') and control.get('vendor') and control.get('wheels'), 'STOP: incomplete Control manifest'
    return control


def expected_record(evidence, sha):
    """Every field of the release record except the registry's, from this job's checked evidence and checkout."""
    control = control_manifest(evidence, sha)
    return dict(tag=f"{current_release.load()['number']}-{sha}", source_commit=sha,
                base=json.loads(pathlib.Path('os/manifest/base.json').read_text())['reference'],
                visibility='private', run=RUN + os.environ['GITHUB_RUN_ID'],
                image_diff=json.loads((evidence / 'image-diff/result.json').read_text()),
                control=dict(source_revision=sha, chrome_build=control['chrome_build']),
                source_trees=[dict(tree=git('rev-parse', f'{sha}:{path}'), path=path) for path in build_tools.image_sources()],
                daily_wheel=True)


def check_record(release, sha, published, run_id):
    """verify_release.py's release record rules, before the upload (published=False) and after signing."""
    keys = set(ORDER) - (set() if published else set(REGISTRY))
    assert set(release) == keys, 'STOP: release record fields differ: ' + ', '.join(sorted(set(release) ^ keys))
    base = json.loads(pathlib.Path('os/manifest/base.json').read_text())['reference']
    assert release['tag'] == f"{current_release.load()['number']}-{sha}" and release['source_commit'] == sha, 'STOP: release record source differs'
    assert release['visibility'] == 'private' and release['base'] == base and release['daily_wheel'] is True
    assert release['run'] == RUN + run_id, 'STOP: release record names another run'
    diff = release['image_diff']
    previous = current_release.previous()
    assert diff.get('status') == 'passed' and diff.get('unexplained') == [] and diff.get('problems') == [], \
        'STOP: the release image diff did not pass'
    assert diff.get('unexplained_count') == 0 and diff.get('base_ancestry_verified') is True, \
        'STOP: the release image diff left differences or base ancestry unverified'
    assert diff.get('previous') == previous['reference'] and diff.get('previous_source') == previous['source_commit'], \
        'STOP: the release image diff compared another release than the pinned predecessor'
    assert diff.get('pinned_base') == base, 'STOP: the release image diff names another base'
    control = release['control']
    assert set(control) == {'source_revision', 'chrome_build'} and control['source_revision'] == sha \
        and BUILD.fullmatch(control['chrome_build']), 'STOP: release record Control differs'
    trees = release['source_trees']
    assert sorted(row.get('path') for row in trees) == sorted(build_tools.image_sources()), 'STOP: release image source paths differ'
    for row in trees:
        assert set(row) == {'tree', 'path'} and COMMIT.fullmatch(row['tree'])
        assert row['tree'] == git('rev-parse', f"{sha}:{row['path']}"), 'STOP: release recorded source differs at ' + row['path']
    if published:
        reference = release['reference']
        assert REFERENCE.fullmatch(reference), 'STOP: release reference is not an immutable private digest'
        assert release['signature'] == dict(method='cosign keyless', identity=current_release.identity(), issuer=ISSUER), \
            'STOP: release signature identity differs'
        assert release['job_token_read'] == dict(status='passed', reference=reference, secret='GITHUB_TOKEN',
                                                 owner_token_used=False, visibility='private', manifest_read=True), \
            'STOP: release job-token read differs'


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def add_row(sha, build, registry):
    """record_build.py add for this commit and checked build; only this commit's row counts."""
    done = subprocess.run([sys.executable, '-B', str(RECORD_BUILD), 'add', '--commit', sha, '--shipped-at', now(),
                           '--expect', build, '--registry', str(registry)], capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, 'STOP: record_build.py refused the release Chrome shipment: ' + \
        (done.stderr.strip() or done.stdout.strip())
    first, _, outcome = done.stdout.partition('\n')
    row = json.loads(first)
    assert type(row) is dict and row.get('commit') == sha and row.get('build') == build, \
        'STOP: the Chrome ledger returned a row for another commit or build: ' + first
    assert row in json.loads(pathlib.Path(registry).read_text())['builds'], 'STOP: the Chrome ledger lacks the returned row'
    return row, outcome.strip()


def record_check(release, ledger):
    """record_build.py check as the pinning PR will run it: release active and recorded, with this ledger."""
    with tempfile.TemporaryDirectory(prefix='aresos-release-record-check-') as folder:
        root = pathlib.Path(folder)
        (root / 'control/chrome').mkdir(parents=True)
        (root / 'control/chrome/builds.json').write_bytes(ledger)
        shutil.copytree('os/manifest/releases', root / 'os/manifest/releases')
        text = json.dumps(release, indent=2) + '\n'
        (root / current_release.candidate_path().relative_to(current_release.ROOT)).write_text(text)
        (root / 'os/manifest/release.json').write_text(text)
        done = subprocess.run([sys.executable, '-B', str(RECORD_BUILD), 'check', '--root', str(root)],
                              capture_output=True, text=True, timeout=120)
    control = release['control']
    match = f"info: os/manifest/release.json: {control['source_revision']} {control['chrome_build']} matches builds.json"
    assert done.returncode == 0 and match in done.stdout.splitlines(), \
        'STOP: the release record check failed: ' + (done.stdout.strip() + ' ' + done.stderr.strip()).strip()
    return done.stdout.splitlines()


def trial_shipment(sha, release):
    """The prospective shipment on a temporary ledger copy; the checkout's ledger stays as it is."""
    before = LEDGER.read_bytes()
    with tempfile.TemporaryDirectory(prefix='aresos-release-ledger-') as folder:
        copy = pathlib.Path(folder) / 'builds.json'
        copy.write_bytes(before)
        row, outcome = add_row(sha, release['control']['chrome_build'], copy)
        lines = record_check(release, copy.read_bytes())
    assert LEDGER.read_bytes() == before, 'STOP: the trial changed the Chrome ledger in the checkout'
    return row, outcome, lines


def prospective(evidence):
    mode, sha = require_job()
    require_checkout(sha)
    release = expected_record(evidence, sha)
    check_record(release, sha, published=False, run_id=os.environ['GITHUB_RUN_ID'])
    row, outcome, lines = trial_shipment(sha, release)
    summary = {key: value for key, value in release.items() if key != 'image_diff'}
    summary['image_diff_sha256'] = hashlib.sha256((evidence / 'image-diff/result.json').read_bytes()).hexdigest()
    save(evidence / 'release-prospective.json', dict(status='passed', mode=mode, record=summary,
                                                        shipment=row, ledger_outcome=outcome, record_check=lines))
    print(f"RELEASE_PROSPECTIVE_RECORD_PASS {sha} chrome_build={release['control']['chrome_build']}")
    print('RELEASE_CHROME_SHIPMENT_TRIAL_PASS ' + json.dumps(row, separators=(',', ':')))


def record(evidence):
    _, sha = require_job((current_release.PUBLISH_MODE,))
    require_checkout(sha)
    path = evidence / 'release.json'
    published = json.loads(path.read_text())
    assert type(published) is dict and set(published) == set(PUBLISHED), 'STOP: publish.sh wrote other record fields'
    expected = expected_record(evidence, sha)
    for key in set(PUBLISHED) - set(REGISTRY):
        assert published[key] == expected[key], f'STOP: the published release record {key} differs from the checked job'
    digest = (evidence / 'published-digest.txt').read_text().strip()
    assert published['reference'] == registry_auth.BASELINE_IMAGE + '@' + digest, \
        'STOP: the release record names another digest than the upload'
    release = {key: published[key] if key in published else expected[key] for key in ORDER}
    check_record(release, sha, published=True, run_id=os.environ['GITHUB_RUN_ID'])
    save(path, release)
    ledger = evidence / 'chrome-builds.json'
    assert not ledger.exists() and not ledger.is_symlink(), 'STOP: the shipment ledger exists already'
    ledger.write_bytes(LEDGER.read_bytes())
    row, outcome = add_row(sha, release['control']['chrome_build'], ledger)
    save(evidence / 'chrome-shipment.json', dict(row=row, outcome=outcome, ledger='chrome-builds.json'))
    print('RELEASE_RECORD ' + release['reference'])
    print('RELEASE_CHROME_SHIPMENT_RECORDED ' + json.dumps(row, separators=(',', ':')))


def main():
    assert len(sys.argv) == 3, 'usage: release_gates.py guardian|prospective|record <evidence folder>'
    command, evidence = sys.argv[1], pathlib.Path(sys.argv[2])
    assert evidence.is_dir() and not evidence.is_symlink(), 'STOP: evidence folder missing'
    if command == 'guardian':
        guardian(evidence)
    elif command == 'prospective':
        prospective(evidence)
    elif command == 'record':
        record(evidence)
    else:
        raise SystemExit('usage: release_gates.py guardian|prospective|record <evidence folder>')


if __name__ == '__main__':
    main()
