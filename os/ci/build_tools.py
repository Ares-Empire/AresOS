"""Resolve host tools before sudo; privileged work never searches PATH."""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys

import current_release

NAMES = ('bash', 'python3', 'sudo', 'cosign', 'podman', 'skopeo')


def validate(tools):
    if not isinstance(tools, dict) or set(tools) != set(NAMES):
        raise RuntimeError('STOP: build tool manifest must contain exactly ' + ', '.join(NAMES))
    for name, value in tools.items():
        if not isinstance(value, str) or not pathlib.Path(value).is_absolute():
            raise RuntimeError('STOP: missing or relative executable path for ' + name)
        path = pathlib.Path(value)
        if not path.is_file() or not os.access(path, os.X_OK):
            raise RuntimeError('STOP: missing or non-executable tool path for ' + name + ': ' + value)
    return tools


def resolve():
    tools = {}
    for name in NAMES:
        value = shutil.which(name)
        if value is None:
            raise RuntimeError('STOP: cannot resolve required build tool before credentials: ' + name)
        tools[name] = str(pathlib.Path(value).resolve(strict=True))
    return validate(tools)


def load(path):
    path = pathlib.Path(path)
    if not path.is_absolute() or not path.is_file():
        raise RuntimeError('STOP: absolute existing build tool manifest required')
    return validate(json.loads(path.read_text()))


def build(tools):
    # Validation is deliberately first: even auth_file() must not be reached
    # with an invalid executable, and no fallback to the privileged PATH exists.
    tools = validate(tools)
    assert os.environ['GITHUB_REPOSITORY'] == 'Ares-Empire/AresOS'
    assert os.environ['GITHUB_REF_NAME'] == 'pkg/13-keyboard-layout'
    assert os.environ['REHEARSAL_MODE'] == 'release-13'
    assert 'GHCR_READ_TOKEN' not in os.environ, 'Owner secret must stay in the auth-file creation step'
    release = json.loads(pathlib.Path('os/manifest/releases/06.json').read_text())
    previous = release['reference']
    from rehearsal_auth import auth_file
    auth = auth_file()
    registry = pathlib.Path(os.environ['RUNNER_TEMP']) / 'aresos-13-old-cosign'
    registry.mkdir(mode=0o700)
    try:
        (registry / 'config.json').symlink_to(auth)
        with pathlib.Path('evidence/previous-release-signature.json').open('w') as stream:
            subprocess.run([tools['cosign'], 'verify', '--certificate-identity', release['signature']['identity'],
                '--certificate-oidc-issuer', release['signature']['issuer'], previous], check=True,
                env=dict(os.environ, DOCKER_CONFIG=str(registry)), stdout=stream)
        subprocess.run([tools['podman'], 'pull', '--authfile', str(auth), previous], check=True)
        subprocess.run([tools['podman'], 'build', '--pull=never', '--format=oci', '--build-arg',
            'ARESOS_SOURCE_REVISION=' + os.environ['GITHUB_SHA'], '--tag', 'localhost/aresos:ci',
            '--file', 'os/Containerfile.keyboard', 'os'], check=True)
        import image_diff
        image_diff.main(tools)
        # These executables run inside the exact pinned image, not on the host.
        copy = "import pathlib,shutil; [(shutil.copyfile(p, pathlib.Path('/evidence')/p.name)) for p in pathlib.Path('/usr/share/aresos/manifest').iterdir() if p.is_file()]"
        subprocess.run([tools['podman'], 'run', '--rm', '--network=none', '--read-only',
            '--entrypoint=/usr/bin/python3', '-v', str(pathlib.Path('evidence').resolve()) + ':/evidence',
            'localhost/aresos:ci', '-c', copy], check=True)
        raw = subprocess.check_output([tools['skopeo'], 'inspect', '--raw', 'containers-storage:localhost/aresos:ci'])
        pathlib.Path('evidence/image-oci-manifest.json').write_bytes(raw)
        pathlib.Path('evidence/image-inspect.json').write_bytes(subprocess.check_output(
            [tools['podman'], 'image', 'inspect', 'localhost/aresos:ci']))
        pathlib.Path('evidence/image-digest.txt').write_text(hashlib.sha256(raw).hexdigest() + '  evidence/image-oci-manifest.json\n')
    finally:
        (registry / 'config.json').unlink(missing_ok=True)
        registry.rmdir()


# The release jobs that build the reviewed Containerfile and diff it against
# the release before: their branch, the modes their steps run with, and the
# previous release they read with the job token. Package 42's dry run builds
# and diffs exactly like its publishing job; only that job can publish.
RELEASE_BUILDS = {
    '27': dict(branch='pkg/27-first-update-release', modes=('release-27',), previous='os/manifest/releases/13.json'),
    '28': dict(branch='pkg/42-release-28', modes=('publish-28', 'dry-run-28'), previous='os/manifest/releases/27.json'),
    '29': dict(branch='pkg/331-release-29', modes=('publish-29', 'dry-run-29'), previous='os/manifest/releases/28.json'),
}
RELEASE_MODES = {mode: release for release, build in RELEASE_BUILDS.items() for mode in build['modes']}


def image_sources():
    import release_diff

    number = current_release.load()['number']
    paths = getattr(release_diff, f'IMAGE_SOURCES_{number}', None)
    if not paths or str(number) not in release_diff.RELEASES:
        raise SystemExit(f'STOP: release {number} comparison profile is unavailable')
    return paths


def build_release(tools, release):
    """Verify and pull the previous release with the job token, then diff it."""
    tools = validate(tools)
    from registry_auth import auth_file, r29_previous
    if current_release.matches_context():
        current_release.require_dispatch(current_release.BUILD_MODES)
        assert release == str(current_release.load()['number']), 'STOP: wrong comparison profile'
        image_sources()
        previous = current_release.previous()
    else:
        build = RELEASE_BUILDS[release]
        assert os.environ['GITHUB_REF_NAME'] == build['branch']
        assert os.environ['REHEARSAL_MODE'] in build['modes']
        previous = r29_previous() if release == '29' else json.loads(pathlib.Path(build['previous']).read_text())
    assert os.environ['GITHUB_REPOSITORY'] == 'Ares-Empire/AresOS'
    assert 'GHCR_READ_TOKEN' not in os.environ, 'The previous release is read with the job token; no owner secret'
    auth = auth_file()
    registry = pathlib.Path(os.environ['RUNNER_TEMP']) / f'aresos-{release}-previous-cosign'
    registry.mkdir(mode=0o700)
    try:
        (registry / 'config.json').symlink_to(auth)
        with pathlib.Path('evidence/previous-release-signature.json').open('w') as stream:
            subprocess.run([tools['cosign'], 'verify', '--certificate-identity', previous['signature']['identity'],
                '--certificate-oidc-issuer', previous['signature']['issuer'], previous['reference']], check=True,
                env=dict(os.environ, DOCKER_CONFIG=str(registry)), stdout=stream)
        subprocess.run([tools['podman'], 'pull', '--authfile', str(auth), previous['reference']], check=True)
        import release_diff
        release_diff.main(tools, release=release)
        copy = "import pathlib,shutil; [(shutil.copyfile(p, pathlib.Path('/evidence')/p.name)) for p in pathlib.Path('/usr/share/aresos/manifest').iterdir() if p.is_file()]"
        subprocess.run([tools['podman'], 'run', '--rm', '--network=none', '--read-only',
            '--entrypoint=/usr/bin/python3', '-v', str(pathlib.Path('evidence').resolve()) + ':/evidence',
            'localhost/aresos:ci', '-c', copy], check=True)
        raw = subprocess.check_output([tools['skopeo'], 'inspect', '--raw', 'containers-storage:localhost/aresos:ci'])
        pathlib.Path('evidence/image-oci-manifest.json').write_bytes(raw)
        pathlib.Path('evidence/image-digest.txt').write_text(hashlib.sha256(raw).hexdigest() + '  evidence/image-oci-manifest.json\n')
    finally:
        (registry / 'config.json').unlink(missing_ok=True)
        registry.rmdir()


def main():
    if sys.argv[1:] == ['ready']:
        current_release.require_dispatch(current_release.BUILD_MODES)
        image_sources()
        current_release.previous()
        return
    mode, manifest, *extra = sys.argv[1:]
    if mode == 'resolve':
        assert not extra
        tools = resolve()
        pathlib.Path(manifest).write_text(json.dumps(tools, indent=2) + '\n')
        print('BUILD_TOOLS_RESOLVED_BEFORE_CREDENTIALS ' + json.dumps(tools, sort_keys=True))
        return
    tools = load(manifest)
    if mode == 'launch':
        assert not extra
        wrapper = pathlib.Path(__file__).with_name('build-keyboard-release.sh').resolve()
        subprocess.run([tools['sudo'], '-E', tools['bash'], str(wrapper), tools['python3'],
                        str(pathlib.Path(manifest).resolve())], check=True)
    elif mode == 'privileged':
        assert extra in ([], ['--check-tools'])
        if extra:
            print('BUILD_TOOLS_VALIDATED_WITHOUT_CREDENTIALS ' + json.dumps(tools, sort_keys=True))
        elif current_release.matches_context():
            build_release(tools, str(current_release.load()['number']))
        elif os.environ.get('REHEARSAL_MODE') in RELEASE_MODES:
            build_release(tools, RELEASE_MODES[os.environ['REHEARSAL_MODE']])
        else:
            build(tools)
    else:
        raise RuntimeError('STOP: unrecognized build tool operation')


if __name__ == '__main__':
    main()
