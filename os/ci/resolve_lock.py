"""Print the Fedora requests for a candidate lock. Diagnostics go to the resolve evidence."""
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from locked_rpms import NEVRA, Refusal, full_nevra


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


if __name__ == '__main__':
    try:
        for request in requests(sys.argv[1], sys.argv[2], sys.argv[3:]):
            print(request)
    except (Refusal, OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f'RESOLVE_REFUSED {error}')
