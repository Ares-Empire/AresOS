"""Verify the current publish and preserve checks for historical signed releases."""
import json
import os
import pathlib
import re
import subprocess
import sys

import current_release


def verify_current(run_id):
    from build_tools import image_sources
    from rehearsal_guard import completed_release_run, completed_step, PUBLISH_STEP
    import release_gates as gates

    record = current_release.candidate()
    folder = pathlib.Path('.work/release-publish')
    raw = (folder / 'release.json').read_bytes()
    assert raw == current_release.candidate_path().read_bytes(), 'STOP: publish artifact differs from candidate record'
    source = record['source_commit']
    jobs = completed_release_run(run_id, source, current_release.PUBLISH_MODE)
    completed_step(jobs, source, current_release.PUBLISH_JOB, PUBLISH_STEP)
    head = os.environ['GITHUB_SHA']
    assert gates.git('rev-parse', 'HEAD') == head, 'STOP: checkout is not the qualifying head'
    subprocess.run(['git', 'merge-base', '--is-ancestor', source, head], check=True)
    gates.check_record(record, source, published=True, run_id=run_id)
    ledger = 'control/chrome/builds.json'
    shipment = (folder / 'chrome-builds.json').read_bytes()
    assert (gates.git('ls-tree', head, '--', ledger).startswith('100644 blob ')
            and shipment == subprocess.check_output(['git', 'show', head + ':' + ledger])), \
        'STOP: qualifying head must carry the exact Chrome shipment ledger'
    rows = json.loads(shipment)['builds']
    assert sum(row['commit'] == source and row['build'] == record['control']['chrome_build'] for row in rows) == 1, \
        'STOP: Chrome shipment lacks the checked source and build'
    changed = gates.git('diff', '--name-only', '--no-renames', source, head, '--', *image_sources()).splitlines()
    assert set(changed) <= {ledger}, 'STOP: candidate image sources changed after publishing'
    print(f'Qualified current private publish {source}; testing {record["reference"]}')


# Integrator verified PR12's squash binding on 2026-10-25 (briefs 14e/14g).
# These are reviewed historical facts, not a live API claim.
SQUASH_BINDING = (12, True, '775be05b7f0d6971cbdc8a3bd1aea617fc008c4d',
                  'pkg/13-keyboard-layout', 'main')
assert SQUASH_BINDING == (12, True, '775be05b7f0d6971cbdc8a3bd1aea617fc008c4d',
                          'pkg/13-keyboard-layout', 'main'), 'STOP: reviewed squash binding constants differ'
if subprocess.check_output(['git', 'rev-parse', '--is-shallow-repository']).decode().strip() != 'false':
    sys.exit('STOP: release verification requires full history; shallow repository (checkout fetch-depth: 0)')

run_id = sys.argv[1]
assert run_id.isdigit(), 'A numeric workflow run ID is required'
if current_release.matches_context():
    verify_current(run_id)
    sys.exit(0)
is_r29 = os.environ.get('REHEARSAL_PACKAGE') == '331'
artifact = pathlib.Path('.work/r29-publish/release.json' if is_r29 else 'evidence/release.json')
release = json.loads(artifact.read_text())
source = release['source_commit']
assert re.fullmatch(r'[0-9a-f]{40}', source), source
assert re.fullmatch(r'ghcr\.io/(carlsenares|ares-empire)/aresos@sha256:[0-9a-f]{64}', release['reference'])
assert release['visibility'] == 'private'
assert release['base'] == json.loads(pathlib.Path('os/manifest/base.json').read_text())['reference']
repository = os.environ['GITHUB_REPOSITORY']
assert repository in ('carlsenares/AresOS', 'Ares-Empire/AresOS')
org = release['reference'].startswith('ghcr.io/ares-empire/')
release_repository = 'Ares-Empire/AresOS' if org else 'carlsenares/AresOS'
assert release['run'] == f'https://github.com/{release_repository}/actions/runs/{run_id}'


def api(suffix):
    return json.loads(subprocess.check_output(['gh', 'api', f'repos/{repository}/actions/runs/{run_id}{suffix}']))


run = api('')
assert run['head_sha'] == source and run['path'] == '.github/workflows/os-image.yml', 'Original release run identity differs'
if is_r29:
    assert org and run['head_branch'] == 'pkg/331-release-29', 'STOP: package 331 requires its own candidate publish'
job_listing = api('/jobs?per_page=100')
assert job_listing['total_count'] == len(job_listing['jobs']) <= 100, 'Incomplete release job listing'
jobs = job_listing['jobs']
# Package 27 built and published in its own reviewed job (release_27).
RELEASE27 = 'Package 27 release build, image diff, VM and publish'
RELEASE28 = 'Package 28 release build, image diff, VM and publish'
RELEASE29 = 'release-29'
job_name = (RELEASE29 if run.get('head_branch') == 'pkg/331-release-29' else
            RELEASE28 if run.get('head_branch') == 'pkg/42-release-28' else
            RELEASE27 if run.get('head_branch') == 'pkg/27-first-update-release' else 'image')
qualified = [job for job in jobs if job['name'] == job_name and job['conclusion'] == 'success']
assert len(qualified) == 1, 'Original image build/two-VM/publish job must have succeeded'
if run.get('head_branch') == 'pkg/331-release-29':
    from registry_auth import historical_records, r29_candidate
    from release_diff import IMAGE_SOURCES_29
    assert repository == release_repository == 'Ares-Empire/AresOS'
    candidate = r29_candidate()
    assert candidate['reference'] == release['reference'], 'STOP: R29 candidate digest differs from the named publish artifact'
    assert candidate == release, 'STOP: verified artifact differs from the R29 record'
    assert run['event'] == 'workflow_dispatch' and run['display_title'] == 'Package 29 image release'
    assert run['run_attempt'] == 1 and run['status'] == 'completed' and run['conclusion'] == 'success'
    job, = qualified
    assert job['head_sha'] == source
    step, = [step for step in job['steps']
             if step['name'] == 'Publish the tested private release and sign with GitHub OIDC']
    assert step['status'] == 'completed' and step['conclusion'] == 'success', 'STOP: R29 publish did not pass'
    assert release['tag'] == '29-' + source and release['daily_wheel'] is True
    diff = release['image_diff']
    previous = json.loads(historical_records()['28'])
    assert diff['status'] == 'passed' and diff['unexplained'] == diff['problems'] == []
    assert diff['unexplained_count'] == 0 and diff['base_ancestry_verified'] is True
    assert diff['previous'] == previous['reference'] and diff['previous_source'] == previous['source_commit']
    assert diff['pinned_base'] == release['base']
    read = release['job_token_read']
    assert read == dict(status='passed', reference=release['reference'], secret='GITHUB_TOKEN',
                        owner_token_used=False, visibility='private', manifest_read=True)
    control = release['control']
    assert set(control) == {'source_revision', 'chrome_build'}
    assert control['source_revision'] == source and re.fullmatch('[0-9a-f]{64}', control['chrome_build'])
    trees = release['source_trees']
    assert sorted(row['path'] for row in trees) == sorted(IMAGE_SOURCES_29), 'STOP: R29 image source paths differ'
    if subprocess.run(['git', 'cat-file', '-e', source + '^{commit}'], capture_output=True).returncode != 0:
        subprocess.run(['git', 'fetch', '--no-tags', 'origin', source], check=True)
    for row in trees:
        assert set(row) == {'tree', 'path'} and re.fullmatch('[0-9a-f]{40}', row['tree'])
        actual = subprocess.check_output(['git', 'rev-parse', source + ':' + row['path']]).decode().strip()
        assert actual == row['tree'], 'STOP: R29 recorded source differs at ' + row['path']
    print(f'Qualified R29 private publish {source}; testing {release["reference"]}')
    sys.exit(0)
if org and run['head_branch'] == 'pkg/42-release-28':
    from release_diff import IMAGE_SOURCES
    assert repository == 'Ares-Empire/AresOS'
    assert run['event'] == 'workflow_dispatch' and run['display_title'] == 'Package 28 image release' and run['run_attempt'] == 1
    assert release['signature'] == dict(method='cosign keyless',
        identity='https://github.com/Ares-Empire/AresOS/.github/workflows/os-image.yml@refs/heads/pkg/42-release-28',
        issuer='https://token.actions.githubusercontent.com')
    assert release['image_diff']['status'] == 'passed' and not release['image_diff']['unexplained']
    assert release['job_token_read']['status'] == 'passed' and not release['job_token_read']['owner_token_used']
    assert release['control'] == dict(source_revision=source), 'Control source differs from release source'
    trees = release['source_trees']
    assert isinstance(trees, list) and all(isinstance(row, dict) and list(row) == ['tree', 'path'] for row in trees)
    assert sorted(row['path'] for row in trees) == sorted(IMAGE_SOURCES), 'Release 28 image source paths differ'
    for row in trees:
        assert re.fullmatch(r'[0-9a-f]{40}', row['tree'])
        actual = subprocess.check_output(['git', 'rev-parse', 'HEAD:' + row['path']]).decode().strip()
        assert actual == row['tree'], 'Release 28 runtime payload changed: ' + row['path']
    print(f'Qualified private org release {source}; OS, mod and Control payload unchanged; testing {release["reference"]}')
    sys.exit(0)
if org and run['head_branch'] == 'pkg/27-first-update-release':
    assert repository == 'Ares-Empire/AresOS'
    assert run['event'] == 'workflow_dispatch' and run['display_title'] == 'Package 27 image release' and run['run_attempt'] == 1
    assert release['signature'] == dict(method='cosign keyless',
        identity='https://github.com/Ares-Empire/AresOS/.github/workflows/os-image.yml@refs/heads/pkg/27-first-update-release',
        issuer='https://token.actions.githubusercontent.com')
    assert release['image_diff']['status'] == 'passed' and not release['image_diff']['unexplained']
    assert release['job_token_read']['status'] == 'passed' and not release['job_token_read']['owner_token_used']
    # The image source is bound by Git tree identity, so a squash merge keeps it.
    # Rows put the Git object ID before the path (repository convention).
    trees = release['source_trees']
    assert isinstance(trees, list) and all(isinstance(row, dict) and list(row) == ['tree', 'path'] for row in trees)
    assert sorted(row['path'] for row in trees) == sorted(['os/Containerfile', 'os/.containerignore', 'os/build.sh',
        'os/packages.lock.json', 'os/google-chrome.lock.json', 'os/config', 'os/policy', 'os/manifest/base.json', 'os/keys',
        'os/tests/audit.py'])
    if (os.environ.get('GITHUB_REF_NAME'), os.environ.get('REHEARSAL_PACKAGE'), os.environ.get('REHEARSAL_MODE')) in \
            (('pkg/22d-tools-without-stick', '22d', 'tools-local'), ('pkg/42-release-28', '42', 'release-28')):
        # Package 22d's tools-local rehearsal (integrator, 2026-11-15): the VM runs the pinned, signed release 27
        # image, while this branch's image sources already hold the next release's unreleased changes (packages
        # 23, 30, 31 and others). Release 27's trees are bound to its own source commit, not to HEAD; the harness
        # reads none of them from the checkout (reviews/22d-tools-without-stick/PROGRESS.md, step 6c). Package 42's
        # release-28 rehearsal starts on release 27 too, while this branch's sources are release 28's.
        def tree_at(commit, path):
            found = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', commit + ':' + path],
                                   capture_output=True, text=True)
            return found.stdout.strip() if found.returncode == 0 else None
        if subprocess.run(['git', 'cat-file', '-e', source + '^{commit}'], capture_output=True).returncode != 0:
            subprocess.run(['git', 'fetch', '--no-tags', 'origin', source], check=True)
        differing = []
        for row in trees:
            assert re.fullmatch(r'[0-9a-f]{40}', row['tree'])
            assert tree_at(source, row['path']) == row['tree'], \
                'Release 27 source commit ' + source + ' does not hold its recorded tree: ' + row['path']
            if tree_at('HEAD', row['path']) != row['tree']:
                differing.append(row['path'])
        print(f'Qualified private org release {source}; the image under test is release 27 built from {source} '
              f'(every recorded tree is there); this checkout\'s image sources differ in '
              f'{", ".join(differing) or "no path"} because they hold unreleased changes; testing {release["reference"]}')
        sys.exit(0)
    for row in trees:
        assert re.fullmatch(r'[0-9a-f]{40}', row['tree'])
        actual = subprocess.check_output(['git', 'rev-parse', 'HEAD:' + row['path']]).decode().strip()
        assert actual == row['tree'], 'Release 27 runtime payload changed: ' + row['path']
    print(f'Qualified private org release {source}; runtime payload unchanged; testing {release["reference"]}')
    sys.exit(0)
if org:
    assert repository == 'Ares-Empire/AresOS'
    assert run['head_branch'] == 'pkg/13-keyboard-layout' and run['event'] == 'workflow_dispatch'
    assert run['display_title'] == 'Package 13 image release' and run['run_attempt'] == 1
    assert release['signature'] == dict(method='cosign keyless',
        identity='https://github.com/Ares-Empire/AresOS/.github/workflows/os-image.yml@refs/heads/pkg/13-keyboard-layout',
        issuer='https://token.actions.githubusercontent.com')
    subprocess.run(['git', 'fetch', '--no-tags', 'origin', source], check=True)
    # Bind the signed source to the retained PR head and reachable squash.
    number, _, merged, _, _ = SQUASH_BINDING
    subprocess.run(['git', 'fetch', '--no-tags', 'origin', f'refs/pull/{number}/head'], check=True)
    subprocess.run(['git', 'merge-base', '--is-ancestor', source, 'FETCH_HEAD'], check=True)
    subprocess.run(['git', 'fetch', '--no-tags', 'origin', merged], check=True)
    subprocess.run(['git', 'merge-base', '--is-ancestor', merged, 'HEAD'], check=True)
    payload = ['os/Containerfile.keyboard', 'os/.containerignore', 'os/packages.lock.json',
               'os/config', 'os/policy', 'os/manifest/base.json', 'os/keys', 'os/tests/audit.py']
    subprocess.run(['git', 'diff', '--exit-code', source, 'HEAD', '--', *payload], check=True)
    subprocess.run(['git', 'diff', '--exit-code', source, merged, '--', *payload], check=True)
    assert release['image_diff']['status'] == 'passed' and release['image_diff']['packages_equal'] and release['image_diff']['units_equal']
    assert release['job_token_read']['status'] == 'passed' and not release['job_token_read']['owner_token_used']
    print(f'Qualified private org release {source}; runtime payload unchanged; testing {release["reference"]}')
    sys.exit(0)
# Original signed image labels and run SHAs stay historical. Fetch only the
# rewritten, reachable main commit; pin its runtime tree to the original source.
rewritten = 'f5bb5d35dac73e95ce2bc6680ae61f20d042f5b7'
assert source == '5578ab21b880091f26bfdc2eda22dd4f304a602b'
subprocess.run(['git', 'fetch', '--no-tags', '--depth=1', 'origin', rewritten], check=True)
# A retry can change the test harness or documentation, never the release's
# runtime payload, package lock, base, policy or verification key.
payload = ['os/Containerfile', 'os/.containerignore', 'os/build.sh', 'os/packages.lock.json',
           'os/config', 'os/policy', 'os/tests/audit.py', 'os/manifest/base.json', 'os/keys']
pinned = [
    ('389ad38b7e11cc132d09510ab3431a306553770d', 'os/.containerignore'),
    ('4b8a122a21cb2b1b0545c3cbde8bdb27ca236ff6', 'os/Containerfile'),
    ('ec6420fcd3dbd2bf2b2060169264a4ad97670a62', 'os/build.sh'),
    ('7ddab5392a26d83f96a59cc5e3737df3fab511d4', 'os/config'),
    ('3724e0c06f4a3acab0811376fb928e47f2d4c11d', 'os/keys'),
    ('27035216a9fd195de36f9408c907a808848186cb', 'os/manifest/base.json'),
    ('089309ef0e197abd494d061bbc740c1e57b623db', 'os/packages.lock.json'),
    ('28504512e84ae8b65559942c33bfe08eae8d9c42', 'os/policy'),
    ('4e16353ea8fd006d0ac03b9be0b1359249b7c140', 'os/tests/audit.py'),
]
for expected, path in pinned:
    assert subprocess.check_output(['git', 'rev-parse', rewritten + ':' + path]).decode().strip() == expected
subprocess.run(['git', 'diff', '--exit-code', rewritten, 'HEAD', '--', *payload], check=True)
print(f'Qualified release source {source}; runtime payload unchanged; testing {release["reference"]}')

if '--registry-preflight' in sys.argv[2:]:
    from rehearsal_auth import preflight
    preflight(release)
