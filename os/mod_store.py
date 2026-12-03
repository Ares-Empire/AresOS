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
                   'build_mod_sha256': r'[0-9a-f]{64}', 'builder': r'\S+@sha256:[0-9a-f]{64}',
                   'stage_sha256': r'[0-9a-f]{64}', 'attributes_sha256': r'[0-9a-f]{64}'}
RENEW = 'Run check_build=mod-store and renew the aresos.jar row in os/minecraft/desktop.lock.json.'


class Refusal(ValueError):
    pass


class IdentityMismatch(Refusal):
    pass


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mod_row(os_dir):
    lock = os_dir / 'minecraft/desktop.lock.json'
    rows = [row for row in json.loads(lock.read_text())['mods'] if row['file'] == JAR]
    if len(rows) != 1:
        raise Refusal('desktop.lock.json must contain exactly one aresos.jar row')
    return rows[0]


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def identity(revision, supplied=None):
    """Recheck the recipe and stage in both contexts; Git inputs come from the checkout."""
    if not matches(IDENTITY_FIELDS['mod_tree'], revision):
        raise Refusal('the mod build identity requires a full commit')

    if supplied is None:
        def git(*args):
            return subprocess.check_output(['git', *args], cwd=OS.parent)

        for name in (f'os/{RECIPE}', f'os/{QUALIFIER}', 'os/Containerfile', '.gitattributes'):
            if (OS.parent / name).read_bytes() != git('show', f'{revision}:{name}'):
                raise Refusal(f'{name} differs from {revision}; build from the exact checkout')
        current = {'mod_tree': git('rev-parse', '--verify', f'{revision}:mod').decode().strip(),
                   'build_mod_sha256': sha(OS / QUALIFIER), 'attributes_sha256': sha(OS.parent / '.gitattributes')}
    else:
        checkout = json.loads(supplied)
        if not isinstance(checkout, dict) or checkout.get('revision') != revision:
            raise Refusal('checkout mod identity names a different source revision. Pull and build from the release checkout.')
        current = checkout['identity']

    stage_pattern = r'(^[ \t]*FROM[ \t]+(\S+)[ \t]+AS[ \t]+mod-throwaway[ \t]*\n.*?)(?=^[ \t]*FROM[ \t]|\Z)'
    stages = re.findall(stage_pattern, (OS / 'Containerfile').read_text(), re.M | re.S | re.I)
    builder = mod_row(OS).get('builder')
    if len(stages) != 1 or stages[0][1] != builder or not matches(IDENTITY_FIELDS['builder'], builder):
        raise Refusal(f'builder: the mod-throwaway FROM must match the digest-pinned builder in desktop.lock.json. {RENEW}')
    stage = '\n'.join(line for line in stages[0][0].splitlines() if line.strip() and not line.lstrip().startswith('#'))
    return current | {'recipe_sha256': sha(OS / RECIPE), 'builder': builder,
                      'stage_sha256': hashlib.sha256(stage.encode()).hexdigest()}


def release_pin(row, current=None, source='build'):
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
    if current is not None and (not isinstance(current, dict) or current.keys() - IDENTITY_FIELDS.keys()):
        raise Refusal(f'invalid identity in {source}. {RENEW}')
    for name, pattern in IDENTITY_FIELDS.items():
        if not matches(pattern, pinned.get(name)):
            raise Refusal(f'invalid prebuilt identity {name}. {RENEW}')
        if current is not None and pinned[name] != current.get(name):
            raise IdentityMismatch(f'identity {name} differs: pinned {pinned[name]}, {source} has {current.get(name)}. {RENEW}')
    return pin


def verify_label(row, label):
    try:
        producer = json.loads(label)
    except ValueError:
        producer = None
    if (not isinstance(producer, dict) or set(producer) != {'revision', 'identity', 'sha256'}
            or not isinstance(producer['identity'], dict)):
        raise Refusal(f'missing or invalid io.aresos.mod label. {RENEW}')
    pin = release_pin(row, producer['identity'], source='store label')
    for field, expected in (('revision', pin['revision']), ('sha256', row['sha256'])):
        if producer[field] != expected:
            raise Refusal(f'{field} differs: pinned {expected}, store label has {producer[field]}. {RENEW}')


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
    pin = release_pin(row, identity(revision, supplied))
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
        case ['verify-label', label]:
            verify_label(mod_row(OS), label)
        case ['check-source', revision]:
            row = mod_row(OS)
            if 'prebuilt' in row:
                try:
                    release_pin(row, identity(revision))
                except IdentityMismatch:
                    return
                raise Refusal(f'MOD_JAR_UNPINNED for the pinned build identity: the source build produced different bytes. {RENEW}')
        case ['verify', folder, expected]:
            verify_jar(Path(folder), expected)
        case ['install', folder, out, revision, supplied]:
            install(Path(folder), Path(out), revision, supplied)
        case _:
            raise Refusal('usage: mod_store.py identity|reference|log|check-source REVISION | verify-label JSON | '
                          'verify DIRECTORY SHA256 | install DIRECTORY OUT REVISION IDENTITY')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f'MOD_STORE_REFUSED {error}')
