"""Check image additions in the unmerged overlay directories, including deleted files."""
import hashlib
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from locked_rpms import load_lock

EXCLUDED_COMPONENTS = frozenset({'.cargo', '.rustup', 'Cargo.lock', 'Cargo.toml',
                                 'cargo', 'rustc', 'rustup', 'wl-harness',
                                 'build-script-build', 'invoked.timestamp', '.rustc_info.json'})
BUILDER_PATHS = {'src', 'out', 'source/os/input-portal', 'tmp/aresos/input-portal'}
RUST_FILE_SUFFIXES = ('.rs', '.rlib', '.rmeta', '.d')
# Cargo's hashed target artifacts include native executables and proc-macro libraries.
CARGO_ARTIFACT = re.compile(r'[\w-]+-[0-9a-f]{16}(?:\.so)?')


def added_layers(base, image):
    def layers(value):
        driver = value['GraphDriver']
        assert driver['Name'] == 'overlay', driver['Name']
        data = driver['Data']
        return [data['UpperDir'], *filter(None, data.get('LowerDir', '').split(':'))]

    ancestors, full = layers(base), layers(image)
    assert len(full) > len(ancestors) and full[-len(ancestors):] == ancestors, 'base overlay chain differs'
    return [pathlib.Path(path) for path in full[:-len(ancestors)]]


def is_locked_rpm(path, digests):
    if path.is_symlink() or not path.is_file():
        return False
    with path.open('rb') as rpm:
        # A relocated RPM still has the RPM lead, whatever it was named.
        if rpm.read(4) != b'\xed\xab\xee\xdb':
            return False
        rpm.seek(0)
        return hashlib.file_digest(rpm, 'sha256').hexdigest() in digests


def scan(layers, locked):
    def fail(error):
        raise error

    digests = {digest for _, digest in locked.values()}
    for layer in layers:
        assert layer.is_dir(), layer
        for directory, dirs, files in os.walk(layer, onerror=fail):
            excluded = EXCLUDED_COMPONENTS | {name for name in files if name.endswith(RUST_FILE_SUFFIXES)
                                             or CARGO_ARTIFACT.fullmatch(name)}
            if 'target' in dirs:
                excluded |= {'target'}
            for name in dirs + files:
                path = (pathlib.Path(directory) / name).relative_to(layer)
                if name in excluded or path.as_posix() in BUILDER_PATHS:
                    raise ValueError(f'Input portal build or harness material in {layer.parent.name}: {path}')
                if (name in locked or path.parent.is_relative_to('run/aresos-package-store')
                        or is_locked_rpm(layer / path, digests)):
                    raise ValueError(f'Locked RPM store material in {layer.parent.name}: {path}')


def main(base, image, lock):
    layers = added_layers(*(json.loads(pathlib.Path(name).read_text())[0] for name in (base, image)))
    scan(layers, load_lock(lock))
    print(f'INPUT_PORTAL_LAYERS_PASSED {len(layers)} added layers')
    print(f'LOCKED_RPM_LAYERS_PASSED {len(layers)} added layers')


if __name__ == '__main__':
    main(*sys.argv[1:])
