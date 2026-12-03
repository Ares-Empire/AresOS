"""Resolve the Deskflow pin against simulated DNF repositories."""
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
NEVRA = 'deskflow-0:1.27.0-1.fc44.x86_64'
DIGEST = hashlib.sha256(b'fixture').hexdigest()
RESOLVE = r'''
set -euo pipefail
source "$1"
deskflow_sha256=$2
dnf5() {
    local args=" $* "
    case "$args" in
        *" repoquery "*"%{full_nevra} %{repoid}"*)
            if [[ $fixture_repo != updates-testing || $args == *" --enable-repo=updates-testing "* ]]; then
                printf '%s %s\n' "$deskflow_nevra" "$fixture_repo"
                if [[ $ambiguous == yes ]]; then printf '%s fedora\n' "$deskflow_nevra"; fi
            fi
            ;;
        *" repoquery "*)
            if [[ $fixture_repo != updates-testing ]]; then printf '%s\n' "$deskflow_nevra"; fi
            ;;
        *" download --resolve "*)
            printf '%s\n' "$*" > download-args
            printf '%s' "$rpm_contents" > deskflow-fixture.rpm
            ;;
        *) return 99 ;;
    esac
}
rpm() { printf '%s' "$deskflow_nevra"; }
resolve_deskflow_candidate "$3" . libportal
'''


class CheckResolveTest(unittest.TestCase):
    def resolve(self, mode, repo, *, ambiguous=False, rpm_contents='fixture'):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                ['/usr/bin/bash', '-c', RESOLVE, 'fixture', ROOT / 'os/deskflow-rpm.sh', DIGEST, mode],
                cwd=directory, capture_output=True, text=True, timeout=5,
                env=dict(PATH='/usr/bin:/bin', fixture_repo=repo, ambiguous='yes' if ambiguous else 'no',
                         rpm_contents=rpm_contents),
            )
            args = pathlib.Path(directory) / 'download-args'
            return result, args.read_text().split() if args.exists() else []

    def test_normal_resolve_records_and_restricts_the_testing_repo(self):
        result, args = self.resolve('resolve', 'updates-testing')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'DESKFLOW_RESOLVED repo=updates-testing nevra={NEVRA} sha256={DIGEST}\n')
        self.assertIn('--enable-repo=updates-testing', args)
        self.assertIn('--setopt=updates-testing.skip_if_unavailable=False', args)
        self.assertIn(f'--setopt=updates-testing.includepkgs={NEVRA}', args)
        self.assertIn('--setopt=fedora.excludepkgs=deskflow', args)
        self.assertIn('--setopt=updates.excludepkgs=deskflow', args)
        self.assertEqual(args[-2:], ['libportal', NEVRA])

    def test_stable_mode_downloads_only_the_updates_pin(self):
        for mode in ('resolve', 'resolve-deskflow-stable'):
            with self.subTest(mode=mode):
                result, args = self.resolve(mode, 'updates')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f'DESKFLOW_RESOLVED repo=updates nevra={NEVRA} sha256={DIGEST}\n')
                self.assertIn('--setopt=fedora.excludepkgs=deskflow', args)
                self.assertNotIn('--enable-repo=updates-testing', args)

    def test_stable_mode_rejects_fedora_base_and_testing(self):
        for repo in ('fedora', 'updates-testing'):
            with self.subTest(repo=repo):
                result, args = self.resolve('resolve-deskflow-stable', repo)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                self.assertEqual(args, [])
                self.assertIn('requires Fedora stable updates, found fedora' if repo == 'fedora'
                              else 'absent from Fedora stable repositories', result.stderr)

    def test_ambiguous_provenance_and_wrong_hash_never_print_a_receipt(self):
        result, args = self.resolve('resolve', 'updates', ambiguous=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertEqual(args, [])
        result, args = self.resolve('resolve-deskflow-stable', 'updates', rpm_contents='wrong bytes')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertIn('download', args)


class LockRequestsTest(unittest.TestCase):
    AVAILABLE = 'lib-1:1.10-1.fc44.x86_64'
    RENEW = 'tool-1.10-1.fc44.noarch'
    MISSING = 'lib-1:1.10-1.fc44.i686'

    def probe(self, renew='', *, broken=False):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder)
            (path / 'lock.json').write_text(json.dumps({'packages': [
                {'nevra': nevra} for nevra in (self.AVAILABLE, self.RENEW, self.MISSING, NEVRA.replace('-0:', '-'))
            ]}))
            (path / 'renew.txt').write_text(renew)
            dnf = path / 'dnf5'
            dnf.write_text(r'''#!/bin/bash
printf '%s\n' "${@: -1}" >> queries
for repo in fedora updates; do
    [[ " $* " == *" --setopt=$repo.skip_if_unavailable=False "* ]] || exit 0
done
if [[ $BROKEN == yes ]]; then
    echo 'repository unavailable' >&2
    exit 42
fi
case ${@: -1} in
    *i686) echo 'lib-1:1.11-1.fc44.i686' ;;
    *) printf '%s\n' "${@: -1}" ;;
esac
''')
            dnf.chmod(0o755)
            result = subprocess.run(
                ['/usr/bin/bash', '-ec', 'source "$1"; python3 -I -B "$2" lock.json renew.txt "${fedora_repos[@]}"',
                 'fixture', ROOT / 'os/deskflow-rpm.sh', ROOT / 'os/ci/resolve_lock.py'],
                cwd=path, capture_output=True, text=True, timeout=5,
                env=dict(PATH=f'{path}:/usr/bin:/bin', BROKEN='yes' if broken else 'no'),
            )
            queries = path / 'queries'
            return result, queries.read_text().splitlines() if queries.exists() else []

    def test_exact_available_rows_stay_and_missing_or_selected_rows_renew(self):
        result, calls = self.probe(self.RENEW + '\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [self.AVAILABLE, self.MISSING])
        self.assertEqual(result.stdout.splitlines(), [self.AVAILABLE, 'tool.noarch', 'lib.i686'])
        self.assertEqual(result.stderr.splitlines(),
                         [f'available {self.AVAILABLE}', f'RENEW {self.RENEW}', f'MISSING {self.MISSING}'])
        result, calls = self.probe()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [self.AVAILABLE, 'tool-0:1.10-1.fc44.noarch', self.MISSING])
        self.assertEqual(result.stdout.splitlines(), [self.AVAILABLE, 'tool-0:1.10-1.fc44.noarch', 'lib.i686'])

    def test_a_failed_query_is_not_a_missing_package(self):
        result, calls = self.probe(broken=True)
        self.assertEqual(calls, [self.AVAILABLE])
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn('repository unavailable', result.stderr)
        self.assertIn(f'Fedora availability query failed for {self.AVAILABLE} (dnf5 exit 42)', result.stderr)
        self.assertNotIn('MISSING', result.stderr)

    def test_renew_refuses_a_typo_or_a_deskflow_pin_before_querying(self):
        for pin in ('tool-typo', NEVRA.replace('-0:', '-')):
            with self.subTest(pin=pin):
                result, calls = self.probe(pin)
                self.assertEqual((result.returncode, result.stdout, calls), (1, '', []))
                self.assertIn(f'current non-Deskflow lock rows: [{pin!r}]', result.stderr)


class CandidateTest(unittest.TestCase):
    def candidate(self, mode, *, repo='updates', failure='', chrome='pinned Chrome'):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder)
            source = path / 'tmp/aresos'
            for name in (source / 'ci', path / 'bin', path / 'evidence/resolve', path / 'tmp/chrome'):
                name.mkdir(parents=True)
            candidate = path / 'evidence/resolve/candidate-packages.lock.json'
            candidate.write_text('stale candidate')
            shutil.copy(ROOT / 'os/ci/resolve_lock.py', source / 'ci')
            shutil.copy(ROOT / 'os/locked_rpms.py', source)
            pin = (ROOT / 'os/deskflow-rpm.sh').read_text()
            (source / 'deskflow-rpm.sh').write_text(re.sub(r'^deskflow_sha256=.*$', f'deskflow_sha256={DIGEST}', pin,
                                                         flags=re.M))
            tool = {'nevra': 'tool-1.10-1.fc44.noarch', 'sha256': 'c' * 64}
            old_deskflow = {'nevra': NEVRA.replace('-0:', '-'), 'sha256': 'd' * 64}
            (source / 'packages.lock.json').write_text(json.dumps({'packages': [tool, old_deskflow]}))
            (source / 'ci/renew.txt').write_text(tool['nevra'] + '\n')
            (source / 'google-chrome.lock.json').write_text(json.dumps({
                'url': 'https://example.invalid/pinned.rpm', 'sha256': hashlib.sha256(b'pinned Chrome').hexdigest(),
            }))
            (path / 'tmp/chrome/google-chrome.rpm').write_text('newest Chrome')
            for name, script in {
                'dnf5': r'''
case " $* " in
    *" repoquery "*)
        if [[ $FAILURE == query || $FAILURE == provenance && " $* " == *'%{repoid}'* ]]; then
            echo 'fixture Fedora query failed' >&2; exit 42
        fi
        if [[ -n $FIXTURE_REPO ]]; then
            printf '%s' "${@: -1}"
            if [[ " $* " == *'%{repoid}'* ]]; then printf ' %s' "$FIXTURE_REPO"; fi
            printf '\n'
        fi
        ;;
    *" download --resolve "*)
        if [[ $FAILURE == download ]]; then echo 'fixture Deskflow download failed' >&2; exit 43; fi
        for arg; do if [[ $arg == --destdir=* ]]; then dest=${arg#*=}; fi; done
        printf 'renewed tool' > "$dest/tool.rpm"
        if [[ "${@: -1}" == deskflow-* ]]; then printf fixture > "$dest/deskflow-fixture.rpm"; fi
        ;;
    *" install "*)
        printf '%s\n' "$@" > preview-args
        test ! -e evidence/resolve/candidate-packages.lock.json || exit 98
        if [[ $FAILURE == preview ]]; then echo 'fixture DNF: nothing provides chrome-dependency' >&2; exit 44; fi
        echo 'fixture DNF: transaction solved'
        ;;
    *) exit 99 ;;
esac
''',
                'curl': r'''
test "${@: -1}" = https://example.invalid/pinned.rpm || exit 99
for arg; do if [[ $previous == -o ]]; then printf '%s' "$CHROME" > "$arg"; exit; fi; previous=$arg; done
exit 99
''',
                'rpm': r'''
case "${@: -1}" in
    */deskflow-fixture.rpm) printf '%s' "$FIXTURE_NEVRA" ;;
    */tool.rpm) printf 'tool-1.11-1.fc44.noarch' ;;
    *) exit 1 ;;
esac
''',
            }.items():
                stub = path / 'bin' / name
                stub.write_text('#!/bin/bash\n' + script)
                stub.chmod(0o755)
            # Run the resolver's gate and candidate sections. The intervening inventory,
            # latest-Chrome and Prism probes are informational and need the hosted base.
            script = (ROOT / 'os/ci/check-resolve.sh').read_text()
            script = (script.split('# Informational only:', 1)[0] + 'chrome=/tmp/chrome\n' +
                      script.split('# Candidate lock:', 1)[1].split('# Package 311:', 1)[0].split('\n', 1)[1])
            script = script.replace('/tmp/', './tmp/').replace('/evidence', './evidence')
            result = subprocess.run(['/usr/bin/bash', '-c', script, 'fixture', mode], cwd=path, capture_output=True,
                                    text=True, timeout=5,
                                    env=dict(PATH=f'{path}/bin:/usr/bin:/bin', FIXTURE_REPO=repo, FAILURE=failure,
                                             CHROME=chrome, FIXTURE_NEVRA=NEVRA))
            preview = path / 'preview-args'
            return result, json.loads(candidate.read_text()) if candidate.exists() else None, \
                preview.read_text().splitlines() if preview.exists() else []

    def test_candidate_is_published_only_after_the_offline_preview_with_pinned_chrome(self):
        result, candidate, args = self.candidate('resolve-deskflow-stable')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('DESKFLOW_RESOLVED repo=updates', result.stdout)
        self.assertEqual(args, ['--disable-repo=*', '--setopt=install_weak_deps=False', 'install', '--downloadonly', '-y',
                                './tmp/ares-rpms/deskflow-fixture.rpm', './tmp/ares-rpms/tool.rpm',
                                './tmp/chrome/pinned-google-chrome.rpm'])
        self.assertEqual(candidate['packages'][0], {'nevra': NEVRA, 'sha256': DIGEST})
        result, candidate, _ = self.candidate('resolve', failure='preview')
        self.assertEqual(result.returncode, 1)
        self.assertIn('nothing provides chrome-dependency', result.stderr)
        self.assertIsNone(candidate)
        result, candidate, args = self.candidate('resolve', chrome='wrong Chrome')
        self.assertEqual(result.returncode, 1)
        self.assertIn('pinned-google-chrome.rpm: FAILED', result.stderr)
        self.assertIsNone(candidate)
        self.assertEqual(args, [])

    def test_an_absent_deskflow_is_kept_only_in_normal_resolve_and_is_left_out_of_preview(self):
        result, candidate, args = self.candidate('resolve', repo='')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('the lock\'s Deskflow row was kept and not previewed', result.stdout)
        self.assertIn('./tmp/ares-rpms/tool.rpm', args)
        self.assertNotIn('./tmp/ares-rpms/deskflow-fixture.rpm', args)
        self.assertEqual(candidate['packages'], [
            {'nevra': NEVRA.replace('-0:', '-'), 'sha256': 'd' * 64},
            {'nevra': 'tool-1.11-1.fc44.noarch', 'sha256': hashlib.sha256(b'renewed tool').hexdigest()},
        ])  # sorted like the lock, the kept row too
        for mode, repo, failure, error in (
            ('resolve-deskflow-stable', '', '', 'absent from Fedora stable repositories'),
            ('resolve-deskflow-stable', 'fedora', '', 'requires Fedora stable updates'),
            ('resolve-deskflow-stable', '', 'query', 'fixture Fedora query failed'),
            ('resolve', '', 'query', 'fixture Fedora query failed'),
            ('resolve', '', 'provenance', 'fixture Fedora query failed'),
            ('resolve', 'updates', 'download', 'fixture Deskflow download failed'),
        ):
            with self.subTest(mode=mode, repo=repo, failure=failure):
                result, candidate, args = self.candidate(mode, repo=repo, failure=failure)
                self.assertEqual(result.returncode, 1)
                self.assertIn(error, result.stderr)
                self.assertIsNone(candidate)
                self.assertEqual(args, [])
