#!/usr/bin/python3
"""Package 368b: where the private package store's files come from.

  package_store.py pinned <Containerfile>        print the store reference the Containerfile pins, or nothing
  package_store.py fetch <folder> [old store]    put every RPM of packages.lock.json into the empty folder

os/ci/package-store.sh runs `fetch` inside the pinned base image. Each file comes from the first of these that has it:

  store             the files of the store the Containerfile pins now, mounted read-only
  fedora, updates   Fedora's live repositories, by exact NEVRA and without dependencies
  archive           Fedora's updates archive, at the labwc stage's fixed address (it has no i686 packages)
  updates-testing   only for the Deskflow pinned in os/deskflow-rpm.sh

Only a source that answered counts as not having a file: a query or download that fails stops the job. Nothing here
decides whether the bytes are right. os/locked_rpms.py does that, on the finished store image and before the push.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys

OS = pathlib.Path(__file__).resolve().parents[1]
# python3 -I leaves both folders out. stage.py is the labwc stage's: it has the archive's address and the download.
sys.path[:0] = [str(OS), str(OS / 'labwc')]
import locked_rpms
import stage
from locked_rpms import Refusal

STORE = 'ghcr.io/ares-empire/aresos-packages'
# The release of the key that locked_rpms.py accepts.
FEDORA = '44'


def pinned_store(containerfile):
    """The one store reference in the Containerfile's instructions, or None when it names no store.

    A store named in any other way than by its digest is refused: it must not look like a Containerfile without one.
    """
    text = pathlib.Path(containerfile).read_text()
    instructions = '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))
    pinned = re.findall(re.escape(STORE) + r'@sha256:[0-9a-f]{64}(?![0-9a-zA-Z])', instructions)
    if len(pinned) != instructions.lower().count(STORE) or len(set(pinned)) > 1:
        raise Refusal(f'{containerfile} must name {STORE} by exactly one digest or not at all')
    return pinned[0] if pinned else None


def dnf(repo, *arguments):
    """dnf5 with only this repository. The base's dnf.conf skips a repository that cannot be read and exits 0, which
    would look like "the file isn't there", so that is switched off for this repository itself."""
    result = subprocess.run(['dnf5', '--disable-repo=*', f'--enable-repo={repo}',
                             f'--setopt={repo}.skip_if_unavailable=False', *arguments], stdout=subprocess.PIPE, text=True)
    if result.returncode != 0:
        raise Refusal(f'dnf5 {arguments[0]} failed on {repo} (exit {result.returncode})')
    return result.stdout


def from_repository(repo, pins, folder):
    """Download the pins this repository lists, from this repository. Returns their file names."""
    if not pins:
        return []
    listed = dnf(repo, 'repoquery', '--refresh', '--qf', '%{full_nevra}\\n', *(nevra for nevra, _ in pins.values())).split()
    found = {name: nevra for name, (nevra, _) in pins.items() if nevra in listed}
    if found:
        dnf(repo, 'download', f'--destdir={folder}', *found.values())
    return list(found)


def from_store(store, pins, folder):
    present = set(os.listdir(store))
    found = [name for name in pins if name in present]
    for name in found:
        shutil.copyfile(store / name, folder / name)
    return found


def from_archive(pins, folder):
    found = []
    for name, (nevra, _) in pins.items():
        if nevra.endswith('.i686'):
            continue
        url = stage.archive_url(nevra, FEDORA)
        code, status = stage.download(url, folder / name)
        if code == 0 and status == '200':
            found.append(name)
        elif code != 22 or status != '404':
            raise Refusal(f'could not download {url} (curl exit {code}, HTTP {status})')
    return found


def deskflow_pin():
    """The NEVRA the resolve modes pin (os/deskflow-rpm.sh), the only package that may come from testing."""
    return subprocess.run(['bash', '-c', '. "$1" && printf %s "$deskflow_nevra"', 'bash', str(OS / 'deskflow-rpm.sh')],
                          stdout=subprocess.PIPE, text=True, check=True).stdout


def fetch(folder, store=None):
    folder = pathlib.Path(folder)
    if any(folder.iterdir()):
        raise Refusal(f'{folder} is not empty')
    missing = locked_rpms.load_lock(OS / 'packages.lock.json')

    def took(source, names):
        for name in names:
            nevra, _ = missing.pop(name)
            print(f'PACKAGE_STORE_SOURCE {source} {nevra}', flush=True)

    if store:
        took('store', from_store(pathlib.Path(store), missing, folder))
    for repo in ('fedora', 'updates'):
        took(repo, from_repository(repo, missing, folder))
    took('archive', from_archive(missing, folder))
    deskflow = deskflow_pin()
    testing = {name: pin for name, pin in missing.items() if pin[0] == deskflow}
    took('updates-testing', from_repository('updates-testing', testing, folder))
    if missing:
        raise Refusal('no source has ' + ', '.join(nevra for nevra, _ in missing.values()) + ': renew these pins')


def main(argv):
    if argv[1:2] == ['pinned'] and len(argv) == 3:
        command = lambda: print(pinned_store(argv[2]) or '')
    elif argv[1:2] == ['fetch'] and len(argv) in (3, 4):
        command = lambda: fetch(*argv[2:])
    else:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        command()
    except (Refusal, stage.Refusal) as refusal:
        print(f'PACKAGE_STORE_REFUSED {refusal}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
