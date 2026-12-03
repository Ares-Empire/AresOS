"""Print Fedora requests or write the candidate lock after the transaction preview."""
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from locked_rpms import NEVRA, Refusal, full_nevra, sha256


def requests(lock, renew_file, repo_args):
    rows = json.loads(pathlib.Path(lock).read_text())['packages']
    renew = set(pathlib.Path(renew_file).read_text().split())
    allowed = {row['nevra'] for row in rows if NEVRA.fullmatch(full_nevra(row['nevra']))[1] != 'deskflow'}
    invalid = renew - allowed
    if invalid:
        raise Refusal(f'renew.txt must list current non-Deskflow lock rows: {sorted(invalid)}. '
                      'Change the Deskflow pin in os/deskflow-rpm.sh.')
    for row in rows:
        nevra = row['nevra']
        exact = full_nevra(nevra)
        name, _, _, _, arch = NEVRA.fullmatch(exact).groups()
        if name == 'deskflow':
            continue
        if nevra in renew:
            print(f'RENEW {nevra}', file=sys.stderr)
        else:
            probe = subprocess.run(['dnf5', *repo_args, 'repoquery', '-q', '--available',
                                    '--qf', '%{full_nevra}\\n', exact], stdout=subprocess.PIPE, text=True)
            if probe.returncode:
                raise Refusal(f'Fedora availability query failed for {nevra} (dnf5 exit {probe.returncode}). '
                              'Restore repository access and rerun resolve.')
            if exact in probe.stdout.splitlines():
                print(f'available {nevra}', file=sys.stderr)
                yield exact
                continue
            print(f'MISSING {nevra}', file=sys.stderr)
        yield f'{name}.{arch}'


def write_candidate(lock, folder, output, keep_deskflow=False):
    packages = []
    for path in sorted(pathlib.Path(folder).glob('*.rpm')):
        nevra = subprocess.check_output(['rpm', '-qp', '--qf', '%{NEVRA}', str(path)], text=True)
        name = NEVRA.fullmatch(full_nevra(nevra))[1]
        if keep_deskflow and name == 'deskflow':
            raise Refusal('the download unexpectedly included a Deskflow RPM')
        installed = subprocess.run(['rpm', '-q', name], capture_output=True, text=True)
        packages.append({'nevra': nevra, 'sha256': sha256(path)})
        print(('UPGRADES-BASE ' + installed.stdout.strip()) if installed.returncode == 0 else 'new', nevra)
    if keep_deskflow:
        rows = [row for row in json.loads(pathlib.Path(lock).read_text())['packages']
                if NEVRA.fullmatch(full_nevra(row['nevra']))[1] == 'deskflow']
        if len(rows) != 1:
            raise Refusal('the lock must contain one Deskflow row to keep')
        packages.extend(rows)
    packages.sort(key=lambda row: row['nevra'])  # the lock's order
    pathlib.Path(output).write_text(json.dumps({'packages': packages}, indent=2) + '\n')


if __name__ == '__main__':
    try:
        if sys.argv[1] == 'candidate':
            write_candidate(*sys.argv[2:5], keep_deskflow=sys.argv[5:] == ['--keep-deskflow'])
        else:
            for request in requests(sys.argv[1], sys.argv[2], sys.argv[3:]):
                print(request)
    except (Refusal, OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        sys.exit(f'RESOLVE_REFUSED {error}')
