"""Resolve the Deskflow pin against simulated DNF repositories."""
import hashlib
import json
import pathlib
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
                              else 'Cannot identify one Fedora repository', result.stderr)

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
