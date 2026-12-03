#!/usr/bin/python3
"""Compute the mod build identity and verify the release jar. Uses no registry credentials."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

OS = Path(__file__).resolve().parent
RECIPE = 'mod-build.sh'
QUALIFIER = 'ci/build-mod.sh'
STORE = 'ghcr.io/ares-empire/aresos'
JAR = 'aresos.jar'
IDENTITY_FIELDS = {'mod_tree': r'[0-9a-f]{40}', 'recipe_sha256': r'[0-9a-f]{64}',
                   'build_mod_sha256': r'[0-9a-f]{64}', 'builder': r'\S+@sha256:[0-9a-f]{64}'}
RENEW = 'Run check_build=mod-store and renew the aresos.jar row in os/minecraft/desktop.lock.json.'


class Refusal(ValueError):
    pass


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mod_row(os_dir):
    lock = os_dir / 'desktop.lock.json'  # The release stage copies it beside this script.
    if not lock.exists():
        lock = os_dir / 'minecraft/desktop.lock.json'
    rows = [row for row in json.loads(lock.read_text())['mods'] if row['file'] == JAR]
    if len(rows) != 1:
        raise Refusal('desktop.lock.json must contain exactly one aresos.jar row')
    return rows[0]


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def builder(os_dir, row):
    stages = re.findall(r'^FROM\s+(\S+)\s+AS mod-throwaway$', (os_dir / 'Containerfile').read_text(), re.M)
    if stages != [row.get('builder')] or not matches(IDENTITY_FIELDS['builder'], stages[0]):
        raise Refusal('builder: the mod-throwaway FROM must match the digest-pinned builder in desktop.lock.json')
    return stages[0]


def identity(revision):
    """Use the archive's Git revision for mod/ and require its recipe bytes in the build context."""
    if not matches(IDENTITY_FIELDS['mod_tree'], revision):
        raise Refusal('the mod build identity requires a full commit')

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=OS.parent)

    for name in (RECIPE, QUALIFIER, 'Containerfile'):
        if (OS / name).read_bytes() != git('show', f'{revision}:os/{name}'):
            raise Refusal(f'os/{name} differs from {revision}; build from the exact checkout')
    return {'mod_tree': git('rev-parse', '--verify', f'{revision}:mod').decode().strip(),
            'recipe_sha256': sha(OS / RECIPE), 'build_mod_sha256': sha(OS / QUALIFIER),
            'builder': builder(OS, mod_row(OS))}


def release_pin(row, current=None):
    if 'prebuilt' not in row:
        raise Refusal(f'desktop.lock.json has no prebuilt pin for aresos.jar. {RENEW}')
    pin = row['prebuilt']
    if not isinstance(pin, dict) or set(pin) != {'image', 'revision', 'run', 'identity'}:
        raise Refusal(f'invalid aresos.jar prebuilt pin. {RENEW}')
    for name, value, pattern in (
        ('sha256', row.get('sha256'), r'[0-9a-f]{64}'),
        ('image', pin['image'], re.escape(STORE) + r'@sha256:[0-9a-f]{64}'),
        ('revision', pin['revision'], r'[0-9a-f]{40}'),
        ('run', pin['run'], r'[1-9][0-9]*'),
    ):
        if not matches(pattern, value):
            raise Refusal(f'invalid aresos.jar {name}. {RENEW}')
    pinned = pin['identity']
    if not isinstance(pinned, dict) or pinned.keys() - IDENTITY_FIELDS.keys():
        raise Refusal(f'invalid aresos.jar prebuilt identity. {RENEW}')
    for name, pattern in IDENTITY_FIELDS.items():
        if not matches(pattern, pinned.get(name)):
            raise Refusal(f'invalid prebuilt identity {name}. {RENEW}')
        if current is not None and pinned[name] != current.get(name):
            raise Refusal(f'identity {name} differs: pinned {pinned[name]}, build has {current.get(name)}. {RENEW}')
    return pin


def verify_jar(folder, expected):
    jar = folder / JAR
    if not jar.is_file() or jar.is_symlink():
        raise Refusal(f'{folder} is missing a regular {JAR}. Pull the pinned mod store again.')
    if set(folder.iterdir()) != {jar}:
        raise Refusal(f'{folder} must hold only {JAR}. {RENEW}')
    actual = sha(jar)
    if actual != expected:
        raise Refusal(f'{JAR} SHA-256 differs: pinned {expected}, found {actual}. {RENEW}')
    return jar


def receipt(row, pin):
    return (f'MOD_JAR_PREBUILT {row["sha256"]} tree {pin["identity"]["mod_tree"]} '
            f'from {pin["revision"]} run {pin["run"]}')


def install(folder, out, revision, supplied):
    row = mod_row(OS)
    release_pin(row)
    if not supplied:
        raise Refusal('missing checkout mod identity. Use the os/ci/check-build.sh release path.')
    checkout = json.loads(supplied)
    if not isinstance(checkout, dict) or checkout.get('revision') != revision:
        raise Refusal('checkout mod identity names a different source revision. Pull and build from the release checkout.')
    current = checkout['identity'] | {'recipe_sha256': sha(OS / RECIPE), 'builder': builder(OS, row)}
    pin = release_pin(row, current)
    jar = verify_jar(folder, row['sha256'])
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(jar, out / JAR)
    print(receipt(row, pin))


def main(argv):
    match argv:
        case ['identity', revision]:
            print(json.dumps({'revision': revision, 'identity': identity(revision)}, separators=(',', ':')))
        case ['reference' | 'log' as mode, revision]:
            row = mod_row(OS)
            release_pin(row)
            pin = release_pin(row, identity(revision))
            print(pin['image'] if mode == 'reference' else receipt(row, pin))
        case ['verify', folder, expected]:
            verify_jar(Path(folder), expected)
        case ['install', folder, out, revision, supplied]:
            install(Path(folder), Path(out), revision, supplied)
        case _:
            raise Refusal('usage: mod_store.py identity|reference|log REVISION | verify DIRECTORY SHA256 | install DIRECTORY OUT REVISION IDENTITY')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f'MOD_STORE_REFUSED {error}')
