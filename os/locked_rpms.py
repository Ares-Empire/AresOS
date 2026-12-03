#!/usr/bin/python3
"""Package 368b: are these RPM files exactly the ones packages.lock.json locks, signed by Fedora?

  python3 -I locked_rpms.py <packages.lock.json> <folder> [release|throwaway]
  python3 -I locked_rpms.py transaction <packages.lock.json> <google-chrome.lock.json> <before> <after>

The job that fills our private package store runs this on the store image before it pushes it, and the image build runs
it on the files it is about to install. It stands alone in the image build context (os/ci is not there) and needs only
Python and the pinned base's rpm and rpmkeys. It holds only when all of this is true:

- the folder has one plain file for each row of the lock and nothing else (no link, no folder, no hidden file);
- every file has the locked SHA-256. This is checked for all of them before an RPM tool opens the first one;
- every file is the locked package, with its epoch and its architecture;
- every file has a valid signature by Fedora 44's primary key, in a keyring made here that holds only that key.

Anything else stops with one line that starts with LOCKED_RPMS_REFUSED.
"""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from collections import Counter

# Fedora's own file (fedora-gpg-keys): one primary key, no subkeys. The fingerprint is the one Fedora publishes. Both
# values are public; the secret scanner takes them for credentials.
KEY = pathlib.Path(__file__).resolve().with_name('keys') / 'fedora-44-primary.pub'
KEY_SHA256 = '93642aec521a1e5e96dd715f7ae0ec0850ebc9de09a94ce03cae5263f26cc18a'  # gitleaks:allow
KEY_FINGERPRINT = '36f612dcf27f7d1a48a835e4dbfcf71c6d9f90a6'  # gitleaks:allow
SHA256 = re.compile(r'[0-9a-f]{64}')
NEVRA = re.compile(r'([A-Za-z0-9._+-]+)-(?:([0-9]+):)?([A-Za-z0-9._+~^]+)-([A-Za-z0-9._+~^]+)\.(x86_64|i686|noarch)')


class Refusal(Exception):
    """The files are not what the lock says."""


def full_nevra(nevra):
    """The NEVRA with its epoch written out: the lock leaves out epoch 0, other places write it."""
    match = NEVRA.fullmatch(nevra)
    if not match:
        raise Refusal(f'{nevra!r} is not an exact NEVRA')
    name, epoch, version, release, arch = match.groups()
    return f'{name}-{int(epoch or 0)}:{version}-{release}.{arch}'


def file_name(nevra):
    """Fedora's file for a package: its name carries no epoch."""
    return re.sub(r'-[0-9]+:', '-', nevra, count=1) + '.rpm'


def load_lock(path):
    """The lock as {file name: (full NEVRA, SHA-256)}, in its own order."""
    pins = {}
    try:
        for row in json.loads(pathlib.Path(path).read_text())['packages']:
            nevra, digest = full_nevra(row['nevra']), row['sha256']
            if not SHA256.fullmatch(digest):
                raise Refusal(f'{nevra}: {digest!r} is not a SHA-256')
            if file_name(nevra) in pins:
                raise Refusal(f'the lock has two rows for {file_name(nevra)}')
            pins[file_name(nevra)] = nevra, digest
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refusal(f'{path} is not a package lock: {error!r}') from error
    if not pins:
        raise Refusal(f'{path} locks no package')
    return pins


def sha256(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def rpm_tool(*command):
    """(exit code, stdout) of rpm or rpmkeys. Their errors stay on stderr, where the log shows them."""
    result = subprocess.run(command, stdout=subprocess.PIPE, text=True, env=dict(os.environ, LC_ALL='C'))
    return result.returncode, result.stdout


def require_exact_files(pins, folder):
    if folder.is_symlink():
        raise Refusal(f'{folder} is a link')
    entries = list(os.scandir(folder))
    names = {entry.name for entry in entries}
    if names != set(pins):
        raise Refusal(f'{folder} does not hold exactly the locked files: not in the lock {sorted(names - set(pins))}, '
                      f'missing {sorted(set(pins) - names)}')
    odd = sorted(entry.name for entry in entries
                 if not entry.is_file(follow_symlinks=False) or entry.stat(follow_symlinks=False).st_nlink != 1)
    if odd:
        raise Refusal(f'{folder} holds something that is not a plain file (a link, for example): {odd}')


def require_signature(path, nevra, keyring):
    """A valid signature by the one key in this keyring, and every digest and signature in the file valid.

    The level makes rpmkeys fail on a file that has no signature at all; by default that only shows as a missing line.
    """
    code, output = rpm_tool('rpmkeys', '--dbpath', keyring, '--define', '_pkgverify_level all', '--checksig', '--verbose',
                            str(path))
    # rpm 6 names the whole fingerprint, older versions only its end.
    signers = re.findall(r'^ +Header .*signature, key (?:fingerprint:|ID) ([0-9a-f]{8,}): OK$', output, re.M | re.I)
    if code != 0 or not signers or not all(KEY_FINGERPRINT.endswith(signer) for signer in signers):
        raise Refusal(f'{nevra} has no valid signature by Fedora 44\'s primary key {KEY_FINGERPRINT} '
                      f'(rpmkeys exit {code}):\n{output}')


def check(lock, folder, kind=None):
    pins = load_lock(lock)
    folder = pathlib.Path(folder)
    require_exact_files(pins, folder)
    for name, (nevra, digest) in pins.items():
        actual = sha256(folder / name)
        if actual != digest:
            raise Refusal(f'{name} has SHA-256 {actual}, the lock says {digest} for {nevra}')
    if sha256(KEY) != KEY_SHA256:
        raise Refusal(f'{KEY} is not Fedora 44\'s reviewed key file')
    with tempfile.TemporaryDirectory(prefix='aresos-fedora-key-') as keyring:
        if rpm_tool('rpmkeys', '--dbpath', keyring, '--import', str(KEY))[0] != 0:
            raise Refusal(f'rpmkeys did not import {KEY}')
        for name, (nevra, digest) in pins.items():
            code, actual = rpm_tool('rpm', '--dbpath', keyring, '-qp', '--nosignature', '--qf',
                                    '%{NAME}-%{EPOCHNUM}:%{VERSION}-%{RELEASE}.%{ARCH}', str(folder / name))
            if code != 0 or actual != nevra:
                raise Refusal(f'{name} is really {actual!r}, the lock says {nevra} (rpm exit {code})')
            require_signature(folder / name, nevra, keyring)
            print(f'LOCKED_RPM {nevra} {digest}', flush=True)
    build_kind = f' kind={kind}' if kind else ''
    print(f'LOCKED_RPMS_CHECKED {len(pins)} files, all signed by {KEY_FINGERPRINT}{build_kind}', flush=True)
    return pins


def require_stable_deskflow(pins, receipt, kind):
    deskflow = [pin for pin in pins.values() if NEVRA.fullmatch(pin[0])[1] == 'deskflow']
    try:
        proof = json.loads(receipt.read_text())
        if (proof['repo'] == 'updates' and re.fullmatch(r'[1-9][0-9]*', proof['run'])
                and deskflow == [(full_nevra(proof['nevra']), proof['sha256'])]):
            print(f'DESKFLOW_STABLE_RECEIPT run={proof["run"]} nevra={deskflow[0][0]} sha256={deskflow[0][1]}')
            return
    except (OSError, ValueError, KeyError, TypeError, Refusal):
        pass
    message = (f'{receipt.name} has no stable updates receipt for the locked Deskflow RPM. '
               'Run check_build=resolve-deskflow-stable and review the receipt.')
    if kind == 'release':
        raise Refusal(message)
    print(f'DESKFLOW_STABLE_UNCONFIRMED {message} Continuing throwaway build.')


def check_transaction(lock, chrome_lock, before, after):
    base, installed = (Counter(pathlib.Path(path).read_text().splitlines()) for path in (before, after))
    expected = Counter(nevra for nevra, _ in load_lock(lock).values())
    expected[full_nevra(json.loads(pathlib.Path(chrome_lock).read_text())['nevra'])] += 1
    added = Counter(full_nevra(nevra) for nevra in (installed - base).elements())
    if added != expected:
        raise Refusal(f'install did not add {sorted((expected - added).elements())}; '
                      f'unexpected additions {sorted((added - expected).elements())}')
    versions = {}
    for nevra in added:
        name, epoch, version, release, arch = NEVRA.fullmatch(nevra).groups()
        versions.setdefault((name, arch), []).append(f'{epoch}:{version}-{release}')
    removed = sorted((base - installed).elements())
    for nevra in removed:
        match = NEVRA.fullmatch(nevra)
        if match:
            name, epoch, version, release, arch = match.groups()
            old = f'{epoch or 0}:{version}-{release}'
            if any(rpm_tool('rpm', '--eval', f'%{{lua:print(rpm.vercmp("{old}", "{new}"))}}') == (0, '-1\n')
                   for new in versions.get((name, arch), [])):
                continue
        raise Refusal(f'unexpected removal {nevra}: only older versions of added packages of the same architecture may go')
    print(f'LOCKED_RPM_TRANSACTION {added.total()} additions (including Chrome), {len(removed)} older replacements')


def main(argv):
    try:
        if len(argv) == 6 and argv[1] == 'transaction':
            check_transaction(*argv[2:])
        elif len(argv) == 3:
            check(*argv[1:])
        elif len(argv) == 4 and argv[3] in ('release', 'throwaway'):
            lock, folder, kind = argv[1:]
            try:
                pins = check(lock, folder, kind)
            except (Refusal, OSError) as error:
                raise Refusal(f'{error}. Check the pinned store; see os/ci/pull-package-store.sh and os/README.md.') from error
            require_stable_deskflow(pins, pathlib.Path(lock).with_name('deskflow-stable.json'), kind)
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except (Refusal, OSError) as refusal:
        print(f'LOCKED_RPMS_REFUSED {refusal}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
