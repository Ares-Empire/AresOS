#!/usr/bin/bash
set -euo pipefail

# Package 23: build the AresOS mod jar from the repository at one exact commit,
# in two of the Containerfile's stages that every image build runs (and
# os/ci/build-mod.sh, which sets or renews the pin, builds the same two):
#   source  in the pinned base (it has curl): fetch that commit, keep only mod/
#           (and the inputs for Control and the input portal)
#   mod     in the digest-pinned JDK, which has no curl or wget: Gradle only
# minecraft/builder-tools.txt lists what the JDK image has; the tests run the
# mod mode with exactly those tools. The image's configure step accepts the
# jar only with its pinned SHA-256.
exact_revision() {
    if [[ ! ${1-} =~ ^[0-9a-f]{40}$ ]]; then
        echo "The AresOS mod is built from an exact commit: pass --build-arg ARESOS_SOURCE_REVISION=<full commit> (got '${1-}')" >&2
        exit 1
    fi
}
if [[ $1 == source ]]; then
    revision=${2-} out=${3-}
    exact_revision "$revision"
    [[ $out == /* ]]
    work=$(mktemp -d)
    curl -fsSL --proto '=https' --tlsv1.2 --retry 3 -o "$work/source.tar.gz" \
        "https://codeload.github.com/Ares-Empire/AresOS/tar.gz/$revision"
    mkdir -p "$out"
    # Neither the portal harness nor its development scripts are builder inputs.
    root="AresOS-$revision"
    tar -xzf "$work/source.tar.gz" -C "$out" --strip-components=1 --no-wildcards \
        "$root/mod" "$root/control" \
        "$root/os/input-portal/"{build.sh,toolchain.env,Cargo.toml,Cargo.lock,LICENSE,data,src}
    test -x "$out/mod/gradlew"
    test -f "$out/control/launch.py"
    test -f "$out/os/input-portal/Cargo.lock"
    echo "MOD_SOURCE $revision $(sha256sum "$work/source.tar.gz" | cut -d' ' -f1)"
    rm -rf "$work"
    exit 0
fi
if [[ $1 == mod ]]; then
    src=${2-} out=${3-} revision=${4-}
    exact_revision "$revision"
    [[ $src == /* && $out == /* ]]
    cd "$src"
    version=$(sed -n 's/^version=//p' gradle.properties)
    [[ $version =~ ^[0-9A-Za-z.+-]+$ ]]
    work=$(mktemp -d)
    GRADLE_USER_HOME="$work/gradle" ./gradlew --no-daemon --console=plain jar
    mkdir -p "$out"
    cp "build/libs/aresos-$version.jar" "$out/aresos.jar"
    echo "MOD_JAR_BUILT $(sha256sum "$out/aresos.jar" | cut -d' ' -f1) from $revision"
    rm -rf "$work"
    exit 0
fi

# Package 18c: the Control tool service, its commands and Claude Code's managed
# files, from control/ of the build commit (the source stage keeps it; the
# Containerfile copies it to /tmp/aresos/control). The aresos stage runs
# `control` before `configure`, which runs the updater audit and removes
# /tmp/aresos. `control-tree OS CONTROL DEST` is the install map alone, into
# any folder, without pip or root: os/ci/check-image.sh recomputes from the
# checkout what the image must carry, and os/tests run it.
if [[ $1 == control || $1 == control-tree ]]; then
    if [[ $1 == control ]]; then
        os_dir=/tmp/aresos control_dir=/tmp/aresos/control dest=/ report=/tmp/ares-control/pip-report.json
        vendor=/usr/lib/aresos-control/vendor
        test ! -e /usr/lib/aresos-control
        mkdir -p /tmp/ares-control
        # The MCP SDK and its complete closure, wheels only and each one's SHA-256
        # pinned (pip refuses any other), never into Python's own site-packages.
        # -B on every Python run here: the base's own bytecode (pip, the standard library) is timestamp-checked
        # against sources whose mtime is 0, so an import as root would rewrite it (R28's fifth dry run, 353 files).
        env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME=/tmp/ares-control /usr/bin/python3 -I -B -m pip install --quiet \
            --disable-pip-version-check --root-user-action=ignore --no-cache-dir --no-compile --require-hashes \
            --only-binary=:all: --target "$vendor" --report "$report" \
            -r "$control_dir/requirements.lock"
        # Bytecode that stays valid on the deployed system, where every file's
        # mtime is 0: checked against the source's hash, compiled in place.
        # compileall writes the vendor tree's bytecode explicitly; -B only stops its own imports' caches.
        env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3 -I -B -m compileall -q \
            --invalidation-mode checked-hash "$vendor"
    else
        os_dir=${2-} control_dir=${3-} dest=${4-} report=
        [[ -d $os_dir && -d $control_dir && -n $dest ]]
    fi
    python3 -B - "$os_dir" "$control_dir" "$dest" $report <<'PY'
import hashlib, json, os, pathlib, re, shlex, stat, subprocess, sys
os_dir, control, dest = (pathlib.Path(arg) for arg in sys.argv[1:4])
# The image build passes pip's report of the wheels it installed; control-tree passes none.
report = pathlib.Path(sys.argv[4]) if len(sys.argv) > 4 else None
# The folders his tools may take files from and save files to (owner, board #203).
FOLDERS = ('Downloads', 'Documents')
# Installed exactly where control/launch.py and the unit look for them.
CODE, VENDOR, CONFIG = 'usr/libexec/aresos-control', 'usr/lib/aresos-control/vendor', 'usr/share/aresos/control'
DEPENDENCIES = VENDOR.rsplit('/', 1)[0]
UNIT = 'usr/lib/systemd/system/aresos-toold.service'
TREES = {f'{CODE}/aresos_control': 'aresos_control', f'{CODE}/generated': 'generated'}
FILES = {
    f'{CODE}/launch.py': ('launch.py', 0o644),
    'usr/bin/aresos': ('packaging/aresos', 0o755),
    'usr/bin/aresos-mcp': ('packaging/aresos-mcp', 0o755),
    'usr/bin/aresos-toold': ('packaging/aresos-toold', 0o755),
    UNIT: ('packaging/aresos-toold.service', 0o644),
    'usr/lib/sysusers.d/aresos-tools.conf': ('packaging/aresos-tools.sysusers', 0o644),
    'usr/lib/tmpfiles.d/aresos-tools.conf': ('packaging/aresos-tools.tmpfiles', 0o644),
    # Claude Code reads its managed files from this fixed path; no managed-mcp.json.
    'etc/claude-code/managed-settings.json': ('settings/managed-settings.draft.json', 0o644),
    'etc/claude-code/CLAUDE.md': ('settings/CLAUDE.md', 0o644),
    f'{CONFIG}/user-mcp.json': ('settings/user-mcp.json', 0o644),
    # The Chrome adapter's shipped qualification baseline, read when the service starts
    # (aresos_control/chrome/adapter.py; control/chrome/packaging/README.md).
    f'{CODE}/chrome/qualification.json': ('chrome/qualification.json', 0o644),
    f'{CODE}/chrome/host': ('chrome/packaging/host', 0o755),
    f'{CODE}/chrome/native_host.py': ('chrome/native_host.py', 0o644),
    'usr/share/polkit-1/actions/org.aresos.control.chrome-loosen.policy':
        ('chrome/packaging/org.aresos.control.chrome-loosen.policy', 0o644),
    'usr/lib/tmpfiles.d/aresos-control-chrome.conf': ('chrome/packaging/aresos-control-chrome.tmpfiles', 0o644),
}
CHROME = 'usr/share/aresos/chrome'
CHROME_LINKS = {
    'etc/opt/chrome/policies/managed/aresos.json': '/' + CHROME + '/policy.json',
    'etc/opt/chrome/native-messaging-hosts/org.aresos.chrome.json': '/' + CHROME + '/native-host.json',
}
# Folders that belong to Control alone; the record lists everything under them.
# The vendored dependencies (DEPENDENCIES) are recorded on their own.
OWN = (CODE, CONFIG, 'etc/claude-code')

# The owner values follow the image's own account declaration, never a second literal.
declaration = os_dir / 'config/usr/lib/sysusers.d/aresos.conf'
lines = [shlex.split(line) for line in declaration.read_text().splitlines() if line.strip() and not line.startswith('#')]
users = [line for line in lines if line[0] == 'u']
assert len(users) == 1, f'{declaration} declares {len(users)} accounts; Control needs exactly one owner'
_, owner, ids, _, home, _ = users[0]
uid, gid = (int(n) for n in ids.split(':'))
assert uid >= 1000 and ['g', owner, str(gid)] in lines, users[0]
# The file policy opens every component without following links, and /home is one on Fedora Atomic.
assert re.fullmatch(r'/var/home/[a-z][a-z0-9-]*', home) and home.endswith('/' + owner), home


def settings(name, **values):
    draft = json.loads((control / 'settings' / name).read_text())
    assert set(values) <= set(draft), (name, sorted(values))
    # The drafts' _comment calls them drafts; no code reads it.
    return json.dumps({**{k: v for k, v in draft.items() if k != '_comment'}, **values}, indent=2) + '\n'


folders = [f'{home}/{name}' for name in FOLDERS]


def chrome_build():
    """control/chrome/build.py's hash of this source tree: the build the Chrome adapter qualifies, which it reads
    from chrome/build-id.json when the service starts (the image has no build.py to compute it)."""
    assert control.name == 'control', f'build.py hashes <root>/control; got {control}'
    result = subprocess.run([sys.executable, '-I', '-B', str(control / 'chrome/build.py')], capture_output=True,
                            text=True, timeout=120, check=True)
    value = result.stdout.strip()
    assert re.fullmatch('[0-9a-f]{64}', value), result
    return value


# Hash the untouched inputs before settings or the bundle are generated. Outputs
# belong only to dest: packaging/ and extension/ are part of this hash.
build = chrome_build()
DERIVED = {
    f'{CONFIG}/service.json': (settings('service.json', owner_uid=uid),
                               'control/settings/service.json; owner_uid from os/config/usr/lib/sysusers.d/aresos.conf'),
    f'{CONFIG}/proxy.json': (settings('proxy.json', home=home, folders=folders),
                             'control/settings/proxy.json; home and folders from os/config/usr/lib/sysusers.d/aresos.conf'),
    # Made at boot when missing; ':' leaves a folder he already has with its own mode and owner.
    'usr/lib/tmpfiles.d/aresos-control-folders.conf': (
        '# Package 18c: the folders the Control tools take files from and save files to\n'
        '# (the owner chose them, board #203). Created for the daily account when missing;\n'
        "# ':' leaves an existing folder's mode and owner as they are.\n"
        + ''.join(f'd {folder} :0700 :{owner} :{owner} -\n' for folder in folders),
        'package 18c: FOLDERS in os/build.sh; owner from os/config/usr/lib/sysusers.d/aresos.conf'),
    f'{CODE}/chrome/build-id.json': (json.dumps({'build': build}, separators=(',', ':')) + '\n',
                                     'control/chrome/build.py over control/ of this commit'),
}


def target(rel):
    path = dest / rel
    assert not path.exists() and not path.is_symlink(), f'/{rel} exists already'
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def write(rel, data, mode):
    path = target(rel)
    path.write_bytes(data)
    path.chmod(mode)


for rel, (source, mode) in FILES.items():
    write(rel, (control / source).read_bytes(), mode)
for rel, source in TREES.items():
    for path in sorted((control / source).rglob('*')):
        if path.is_symlink():
            raise SystemExit(f'Unexpected link {path} in control/{source}')
        # A commit has no bytecode; a checkout where tests ran may.
        if path.is_file() and '__pycache__' not in path.parts:
            write(f'{rel}/{path.relative_to(control / source)}', path.read_bytes(), 0o644)
for rel, (text, _) in DERIVED.items():
    write(rel, text.encode(), 0o644)
# Enabled the way `systemctl enable` does it, from the unit's own [Install] line.
wanted = re.findall(r'^WantedBy=(\S+)$', (dest / UNIT).read_text(), re.M)
assert wanted == ['multi-user.target'], wanted
link = f'etc/systemd/system/{wanted[0]}.wants/aresos-toold.service'
target(link).symlink_to('/' + UNIT)
for name, destination in CHROME_LINKS.items():
    target(name).symlink_to(destination)
    # Chrome's policy path must be real, root-owned 0755 directories in the image.
    parent = (dest / name).parent
    while parent != dest / 'etc':
        assert not parent.is_symlink(), parent
        parent.chmod(0o755)
        parent = parent.parent
(dest / CHROME).mkdir(parents=True, exist_ok=False)
(dest / CHROME).chmod(0o755)


def walk(*roots):
    for root in roots:
        top = dest / root
        if top.is_symlink():
            raise SystemExit(f'Unexpected link /{root}')
        if top.exists():
            yield top
        if top.is_dir():
            yield from sorted(top.rglob('*'))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


sources = {**{rel: f'control/{source}' for rel, (source, _) in FILES.items()},
           **{rel: origin for rel, (_, origin) in DERIVED.items()}}
# The lock the vendored wheels must come from (checked below in the image build).
record = dict(format=1, files={}, directories={'/' + CHROME: '0755'},
              links={'/' + link: '/' + UNIT, **{'/' + name: value for name, value in CHROME_LINKS.items()}},
              requirements_lock=sha256(control / 'requirements.lock'), chrome_build=build)
gh = json.loads((os_dir / 'gh.lock.json').read_text())
gh_version = re.fullmatch(r'gh-(\d+\.\d+\.\d+)-[^-]+\.x86_64', gh['nevra']).group(1)
record['gh'] = dict(version=gh_version, binary_sha256=gh['binary_sha256'])
for path in walk(*OWN, *FILES, *DERIVED):
    rel = path.relative_to(dest).as_posix()
    if path.is_symlink():
        raise SystemExit(f'Unexpected link /{rel}')
    if path.is_dir():
        path.chmod(0o755)
        record['directories']['/' + rel] = '0755'
    else:
        tree = next((f'control/{source}/' + rel[len(top) + 1:] for top, source in TREES.items()
                     if rel.startswith(top + '/')), None)
        record['files']['/' + rel] = dict(mode=f'{stat.S_IMODE(path.stat().st_mode):04o}', sha256=sha256(path),
                                          source=sources.get(rel, tree))
record['directories'] = dict(sorted(record['directories'].items()))
record['files'] = dict(sorted(record['files'].items()))

if report:
    # One process, one fresh key, four mutually consistent files. control-tree
    # deliberately does not sign: the runner compares payload and rendered templates.
    packed = subprocess.run([sys.executable, '-I', '-B', str(control / 'chrome/packaging/pack.py'),
                             str(control / 'chrome/extension'), str(dest / CHROME)],
                            capture_output=True, text=True, timeout=120, check=True)
    extension = json.loads(packed.stdout)
    extension['files'] = {'/' + CHROME + '/' + name: dict(mode='0644', sha256=sha256(dest / CHROME / name))
                          for name in ('extension.crx', 'native-host.json', 'policy.json', 'update.xml')}
    record['chrome_extension'] = extension
    print(f'CONTROL_CHROME_EXTENSION {extension["id"]} {extension["crx_sha256"]}')
    revision = os.environ.get('ARESOS_SOURCE_REVISION', '')
    assert re.fullmatch('[0-9a-f]{40}', revision), f'Control is recorded with its exact commit (got {revision!r})'
    # Every wheel pip installed, against requirements.lock: the same set, each with one of its pinned hashes.
    normal = lambda name: re.sub(r'[-_.]+', '-', name).lower()
    lock, current = {}, None
    for line in (control / 'requirements.lock').read_text().splitlines():
        if match := re.match(r'^([A-Za-z0-9._-]+)==(\S+) \\$', line):
            current = (normal(match[1]), match[2])
            lock[current] = set()
        elif match := re.match(r'^\s+--hash=sha256:([0-9a-f]{64})', line):
            lock[current].add(match[1])
    installed = json.loads(report.read_text())['install']
    wheels = sorted((dict(name=normal(item['metadata']['name']), version=item['metadata']['version'],
                          file=item['download_info']['url'].rsplit('/', 1)[1],
                          sha256=item['download_info']['archive_info']['hashes']['sha256'])
                     for item in installed), key=lambda wheel: wheel['name'])
    assert {(w['name'], w['version']) for w in wheels} == set(lock), 'the installed wheels are not requirements.lock'
    assert all(w['sha256'] in lock[(w['name'], w['version'])] and w['file'].endswith('.whl') for w in wheels), wheels
    vendor = {}
    for path in walk(DEPENDENCIES):
        rel = '/' + path.relative_to(dest).as_posix()
        if path.is_symlink():
            raise SystemExit(f'Unexpected link {rel}')
        # pip honours the umask; keep the launcher's rule: nothing group- or world-writable.
        mode = 0o755 if path.is_dir() or path.stat().st_mode & 0o111 else 0o644
        path.chmod(mode)
        vendor[rel] = dict(mode=f'{mode:04o}', sha256=None if path.is_dir() else sha256(path))
    record = dict(record, source_revision=revision, wheels=wheels, vendor=vendor)
manifest = dest / 'usr/share/aresos/manifest/control.json'
manifest.parent.mkdir(parents=True, exist_ok=True)
manifest.write_text(json.dumps(record, indent=1) + '\n')
# For the lead's control/chrome/builds.json: the build hash this image carries.
print(f'CONTROL_CHROME_BUILD {build}')
print(f'CONTROL_INSTALLED {len(record["files"])} files' +
      (f', {len(record["wheels"])} wheels, {len(record["vendor"])} vendored paths from {record["source_revision"]}'
       if report else ''))
PY
    if [[ $1 == control-tree ]]; then
        exit 0
    fi
    python3 -B - <<'PY'
import hashlib, json, pathlib
gh = json.loads(pathlib.Path('/usr/share/aresos/manifest/control.json').read_text())['gh']
assert hashlib.sha256(pathlib.Path('/usr/bin/gh').read_bytes()).hexdigest() == gh['binary_sha256'], \
    'Installed gh binary differs from control.json'
PY
    # Self-checks: a broken tree fails the build here. The installed launcher
    # (root-owned, no symlinks, nothing writable: launch.py checks all of it)...
    # As an ordinary user, as he runs it: its Python (-I -S, no -B) can then write no bytecode into /usr.
    # setpriv, not runuser: no PAM session, which the build container refuses (dry run 6, 44524016073).
    setpriv --reuid=nobody --regid=nobody --clear-groups -- /usr/bin/aresos --help > /tmp/ares-control/help.txt
    grep -q '^usage: aresos ' /tmp/ares-control/help.txt
    # ...Chrome's startup files read the way its adapter reads them when the
    # service starts, the baseline checked by the installed code...
    env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3 -I -B - <<'PY'
import json, pathlib, re, sys
code = pathlib.Path('/usr/libexec/aresos-control')
sys.path[:0] = [str(code), '/usr/lib/aresos-control/vendor']
from aresos_control.chrome.qualification import validate_record
build = json.loads((code / 'chrome/build-id.json').read_text())['build']
assert re.fullmatch('[0-9a-f]{64}', build), build
record = validate_record(json.loads((code / 'chrome/qualification.json').read_text()))
print(f'CONTROL_CHROME_STARTUP_FILES build {build}, {len(record["entries"])} qualification entries')
PY
    # ...and the shipped generated files equal what control/'s definitions generate
    # (control/generate.py; its docs/control/TOOLS.md is not in the image and
    # control-base checks it on every pull request).
    env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3 -I -B - "$control_dir" <<'PY'
import pathlib, sys
sys.path.insert(0, sys.argv[1])
import generate
root = pathlib.Path(sys.argv[1]).parent
shipped = {name: content for name, content in generate.generated().items() if name.startswith('control/')}
drift = [name for name, content in shipped.items() if (root / name).read_text() != content]
assert not drift, f'Generated files drifted: {drift}'
print(f'CONTROL_GENERATED_MATCH {len(shipped)} files')
PY
    rm -rf /tmp/ares-control
    exit 0
fi

if [[ $1 == packages ]]; then
    source /tmp/aresos/deskflow-rpm.sh
    deskflow_repos "${2:-release}"
    mkdir -p /usr/share/aresos/manifest /tmp/ares-rpms /tmp/ares-chrome
    rpm -qa --qf '%{NEVRA}\n' | sort > /tmp/base-packages.txt
    mapfile -t packages < <(python3 - <<'PY'
import json
lock = json.load(open('/tmp/aresos/packages.lock.json'))
assert lock['packages'], 'An exact package lock is required'
print('\n'.join(p['nevra'] for p in lock['packages']))
PY
    )
    dnf5 "${fedora_repos[@]}" download --resolve --destdir=/tmp/ares-rpms "${packages[@]}"
    check_deskflow_rpm /tmp/ares-rpms
    python3 - <<'PY'
import hashlib, json, pathlib, subprocess
packages = []
for path in sorted(pathlib.Path('/tmp/ares-rpms').glob('*.rpm')):
    nevra = subprocess.check_output(['rpm', '-qp', '--qf', '%{NEVRA}', str(path)], text=True)
    packages.append({'nevra': nevra, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
actual = {'packages': packages}
lock = json.loads(pathlib.Path('/tmp/aresos/packages.lock.json').read_text())
if actual != lock:
    print(json.dumps(actual, indent=2))
    raise SystemExit('Package resolution differs from reviewed packages.lock.json')
pathlib.Path('/usr/share/aresos/manifest/packages.lock.json').write_text(json.dumps(actual, indent=2) + '\n')
PY
    # Google Chrome is not in Fedora's repositories. Take Google's exact RPM
    # from its pin and accept it only when the bytes, the name and Google's
    # pinned signing key all match. No repository is added for it.
    chrome_url=$(python3 -c 'import json; print(json.load(open("/tmp/aresos/google-chrome.lock.json"))["url"])')
    curl -fsSL --proto '=https' --tlsv1.2 --retry 3 -o /tmp/ares-chrome/google-chrome.rpm "$chrome_url"
    python3 - <<'PY'
import hashlib, json, pathlib, subprocess
pin = json.loads(pathlib.Path('/tmp/aresos/google-chrome.lock.json').read_text())
key = pathlib.Path('/tmp/aresos') / pin['signing_key']['file']
assert hashlib.sha256(key.read_bytes()).hexdigest() == pin['signing_key']['sha256'], 'Google signing key differs from its pin'
package = pathlib.Path('/tmp/ares-chrome/google-chrome.rpm')
assert hashlib.sha256(package.read_bytes()).hexdigest() == pin['sha256'], 'Google Chrome RPM differs from its pin'
nevra = subprocess.check_output(['rpm', '-qp', '--nosignature', '--qf', '%{NEVRA}', str(package)], text=True)
assert nevra == pin['nevra'], f'Google Chrome RPM is {nevra}, pinned {pin["nevra"]}'
PY
    rpmkeys --list | sort > /tmp/ares-chrome/keys-before.txt
    rpmkeys --import /tmp/aresos/keys/google-linux-signing-key.pub
    chrome_key=$(python3 -c 'import json; print(json.load(open("/tmp/aresos/google-chrome.lock.json"))["signing_key"]["fingerprint"])')
    rpmkeys --checksig --verbose /tmp/ares-chrome/google-chrome.rpm | tee /tmp/ares-chrome/checksig.txt
    grep -Eq "^[[:space:]]+Header OpenPGP .*signature, key fingerprint: $chrome_key: OK$" /tmp/ares-chrome/checksig.txt
    if grep -Eqv '^/tmp/ares-chrome/google-chrome\.rpm:$|: OK$' /tmp/ares-chrome/checksig.txt; then
        echo 'Google Chrome signature check reported a line that is not OK' >&2
        exit 1
    fi
    # Its install script adds Google's repository unless this file says not to.
    printf '# AresOS: Chrome updates arrive with AresOS releases, not from a repository.\nrepo_add_once="false"\nrepo_reenable_on_distupgrade="false"\n' \
        > /etc/default/google-chrome
    mkdir -p /var/opt
    # Fedora's Deskflow entry opens the stock window and its own core (Exec=deskflow), past the guarded
    # launcher. RPM leaves that one file out for this install (it records it as net shared, so rpm -V stays
    # clean), and the image's entry with the same desktop ID takes its place from config/ (brief 321).
    deskflow_entry=/usr/share/applications/org.deskflow.deskflow.desktop
    test -z "$(rpm --eval '%{?_netsharedpath}')"
    printf '%%_netsharedpath %s\n' "$deskflow_entry" > /etc/rpm/macros.aresos-deskflow-entry
    dnf5 --disable-repo='*' --setopt=install_weak_deps=False --setopt=localpkg_gpgcheck=True install -y \
        /tmp/ares-rpms/*.rpm /tmp/ares-chrome/google-chrome.rpm
    rm /etc/rpm/macros.aresos-deskflow-entry
    test ! -e "$deskflow_entry"
    test "$(rpm -q --qf '[%{FILESTATES:fstate}|%{FILENAMES}\n]' deskflow | grep -c '^net shared|')" = 1
    rpm -q --qf '[%{FILESTATES:fstate}|%{FILENAMES}\n]' deskflow | grep -Fxq "net shared|$deskflow_entry"
    # The key was needed only to verify this RPM; the image trusts no new key.
    rpmkeys --list | sort > /tmp/ares-chrome/keys-imported.txt
    while read -r fingerprint rest; do
        rpmkeys --delete "$fingerprint"
    done < <(comm -13 /tmp/ares-chrome/keys-before.txt /tmp/ares-chrome/keys-imported.txt)
    rpmkeys --list | sort > /tmp/ares-chrome/keys-after.txt
    cmp /tmp/ares-chrome/keys-before.txt /tmp/ares-chrome/keys-after.txt
    # /opt is /var/opt on bootc and is not replaced by an image update. Keep
    # Chrome in the image under /usr/lib/opt, as rpm-ostree does, with direct
    # commands; tmpfiles links /opt/google there at boot for anything else.
    test ! -e /usr/lib/opt/google
    mkdir -p /usr/lib/opt
    mv /var/opt/google /usr/lib/opt/google
    rmdir /var/opt
    update-alternatives --remove-all google-chrome
    ln -sfn /usr/lib/opt/google/chrome/google-chrome /usr/bin/google-chrome-stable
    ln -sfn google-chrome-stable /usr/bin/google-chrome
    # No side updater: Google's daily job re-adds its repository and key.
    rm -f /etc/cron.daily/google-chrome
    rmdir --ignore-fail-on-non-empty /etc/cron.daily
    if compgen -G '/etc/yum.repos.d/*google*' > /dev/null; then
        echo 'Google Chrome added a package repository' >&2
        exit 1
    fi
    cp /tmp/aresos/google-chrome.lock.json /usr/share/aresos/manifest/google-chrome.lock.json
    # gh's RPM depends on git, which the verifier does not need. Verify the
    # package, then take only its binary; never install the RPM or run scripts.
    python3 - /tmp/aresos /tmp/ares-gh / <<'PY'
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def output(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT)


def keyring():
    return sorted(output('rpmkeys', '--list').splitlines())


def check_key(key, fingerprint, work):
    # A throwaway home avoids the builder's keyring, config and key discovery.
    with tempfile.TemporaryDirectory(dir=work) as home:
        rows = output('gpg', '--no-options', '--homedir', home, '--batch', '--no-autostart',
                      '--no-auto-key-retrieve', '--auto-key-locate', 'clear', '--with-colons',
                      '--import-options', 'show-only', '--import', str(key)).splitlines()
    primary, kind = [], None
    for row in rows:
        fields = row.split(':')
        if fields[0] in ('pub', 'sub'):
            kind = fields[0]
        elif fields[0] == 'fpr' and kind == 'pub':
            primary.append(fields[9].lower())
    assert primary == [fingerprint], 'gh key file must hold exactly the pinned primary key'


def check_signature(text, package, fingerprint):
    lines = text.splitlines()
    assert lines and lines[0] == str(package) + ':', 'gh signature output has no package header'
    assert len(lines) > 1 and all(re.fullmatch(r'\s+.+: OK', line) for line in lines[1:]), \
        'gh signature check reported a line that is not OK'
    assert any(re.fullmatch(r'\s+Header OpenPGP .*signature, key fingerprint: ' + fingerprint + r': OK', line)
               for line in lines[1:]), 'gh header was not signed by the pinned fingerprint'


def verify_rpm(pin, key, package, work):
    assert digest(package) == pin['sha256'], 'gh RPM differs from its pin'
    assert digest(key) == pin['signing_key']['sha256'], 'gh key differs from its pin'
    fingerprint = pin['signing_key']['fingerprint']
    check_key(key, fingerprint, work)
    nevra = output('rpm', '-qp', '--nosignature', '--qf', '%{NEVRA}', str(package)).strip()
    assert nevra == pin['nevra'], 'gh RPM NEVRA differs from its pin'
    scripts = output('rpm', '-qp', '--nosignature', '--scripts', '--triggers', '--filetriggers', str(package))
    assert not scripts.strip(), 'gh RPM carries scripts or triggers'
    before = keyring()
    try:
        subprocess.run(['rpmkeys', '--import', str(key)], check=True)
        signed = output('rpmkeys', '--checksig', '--verbose', str(package))
        check_signature(signed, package, fingerprint)
    finally:
        # Imports may add more than one key. Never assume deleting one key ID
        # restores trust; compare the complete key list even after a failure.
        for row in sorted(set(keyring()) - set(before)):
            added = row.split()[0]
            assert re.fullmatch('[0-9a-f]{40,64}', added), 'Unrecognized RPM key fingerprint'
            subprocess.run(['rpmkeys', '--delete', added], check=True)
        assert keyring() == before, 'gh import left a changed RPM keyring'
    paths = output('rpm', '-qp', '--nosignature', '--qf', '[%{FILENAMES}\n]', str(package)).splitlines()
    assert paths == pin['payload_paths'], 'gh RPM payload paths differ from its pin'
    print(f'CONTROL_GH_PAYLOAD_PASS {len(paths)} paths')
    print('CONTROL_GH_RPM_PASS ' + pin['nevra'] + ' ' + fingerprint)


def install_gh(os_dir, work, dest):
    pin = json.loads((os_dir / 'gh.lock.json').read_text())
    work.mkdir()
    try:
        package = work / 'gh.rpm'
        subprocess.run(['curl', '-fsSL', '--proto', '=https', '--proto-redir', '=https', '--tlsv1.2',
                        '--retry', '3', '-o', str(package), pin['url']], check=True)
        verify_rpm(pin, os_dir / pin['signing_key']['file'], package, work)
        binary = work / 'gh'
        # cpio writes only the requested member to stdout, never RPM paths to
        # the filesystem. Both processes must succeed before the hash check.
        with binary.open('xb') as stream, subprocess.Popen(['rpm2cpio', str(package)], stdout=subprocess.PIPE) as rpm:
            extracted = subprocess.run(['cpio', '--extract', '--to-stdout', '--quiet', './usr/bin/gh'],
                                       stdin=rpm.stdout, stdout=stream)
            rpm.stdout.close()
            assert rpm.wait() == 0, 'gh rpm2cpio failed'
            extracted.check_returncode()
        assert digest(binary) == pin['binary_sha256'], 'gh binary differs from its pin'
        license = os_dir / 'config/usr/share/licenses/gh/LICENSE'
        assert digest(license) == pin['license_sha256'], 'gh licence differs from its pin'
        target = dest / 'usr/bin/gh'
        assert not target.exists() and not target.is_symlink(), 'gh already exists in the base'
        shutil.copyfile(binary, target)
        target.chmod(0o755)
        os.chown(target, 0, 0)
        assert digest(target) == pin['binary_sha256'], 'Installed gh differs from its pin'
        manifest = dest / 'usr/share/aresos/manifest/gh.lock.json'
        shutil.copyfile(os_dir / 'gh.lock.json', manifest)
        manifest.chmod(0o644)
        os.chown(manifest, 0, 0)
        print('CONTROL_GH_INSTALL_PASS ' + pin['nevra'] + ' ' + pin['binary_sha256'])
    finally:
        shutil.rmtree(work)


if __name__ == '__main__':
    install_gh(*(pathlib.Path(arg) for arg in sys.argv[1:]))
PY
    rpmkeys --list | sort > /tmp/ares-chrome/keys-final.txt
    cmp /tmp/ares-chrome/keys-before.txt /tmp/ares-chrome/keys-final.txt
    echo 'CONTROL_GH_KEYRING_PASS: RPM key list equals the base before Chrome and gh imports'
    # Package 23: Prism Launcher's official Linux bundle and the desktop's
    # Fabric inputs, each from its pinned URL and accepted only with its pinned
    # SHA-256 and size (os/minecraft/desktop.lock.json). The AresOS mod jar is
    # built by the Containerfile's mod stage and installed by the configure
    # step below. Minecraft itself is never in the image: Prism downloads it
    # after the owner signs in.
    python3 - <<'PY'
import hashlib, json, os, pathlib, shutil, subprocess, tarfile
lock = json.loads(pathlib.Path('/tmp/aresos/minecraft/desktop.lock.json').read_text())
share = pathlib.Path('/usr/share/aresos/minecraft')
downloads = pathlib.Path('/tmp/ares-minecraft')
downloads.mkdir()

def fetch(entry, target):
    subprocess.run(['curl', '-fsSL', '--proto', '=https', '--tlsv1.2', '--retry', '3', '-o', str(target), entry['url']],
                   check=True)
    check(entry, target)

def check(entry, target):
    data = target.read_bytes()
    assert hashlib.sha256(data).hexdigest() == entry['sha256'], f'{target.name} differs from its pin'
    if 'size' in entry:
        assert len(data) == entry['size'], f'{target.name} has the wrong size'

prism = downloads / 'prism.tar.gz'
fetch(lock['prism'], prism)
root = pathlib.Path('/usr/lib/prismlauncher')
assert not root.exists()
with tarfile.open(prism) as archive:
    archive.extractall(root, filter='data')
# The bundle's own updater and portable mode stay out: updates come with AresOS
# releases, and Prism keeps his data in ~/.local/share/PrismLauncher.
for name in ('portable.txt', 'bin/prismlauncher_updater', 'shared/bin/prismlauncher_updater'):
    (root / name).unlink()
assert not list(root.rglob('*updater*')), list(root.rglob('*updater*'))
assert not (root / 'UserData').exists()
os.symlink('/usr/lib/prismlauncher/bin/prismlauncher', '/usr/bin/prismlauncher')
for folder in ('libraries', 'mods'):
    (share / folder).mkdir(parents=True)
for library in lock['fabric_loader']['libraries']:
    _, artifact, version = library['name'].split(':')
    fetch(library, share / 'libraries' / f'{artifact}-{version}.jar')
for mod in lock['mods']:
    if 'url' in mod:
        fetch(mod, share / 'mods' / mod['file'])
# Prism's own metadata for Minecraft and LWJGL, as local components (versions, natives and hashes fixed).
(share / 'patches').mkdir()
for component in lock['components']:
    fetch(component, share / 'patches' / component['file'])
shutil.copyfile('/tmp/aresos/minecraft/desktop.lock.json', share / 'desktop.lock.json')
manifest = []
for path in sorted(p for p in root.rglob('*') if p.is_file() and not p.is_symlink()):
    manifest.append(f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path}')
pathlib.Path('/usr/share/aresos/manifest/prism-files.sha256').write_text('\n'.join(manifest) + '\n')
shutil.rmtree(downloads)
print(f'Prism {lock["prism"]["version"]}, Fabric Loader {lock["fabric_loader"]["version"]} and '
      f'{len(lock["mods"])} mods installed from their pins')
PY
    rpm -qa --qf '%{NEVRA}\n' | sort > /usr/share/aresos/manifest/packages.txt
    grep -E '^(kernel|kmod-nvidia|akmod-nvidia|nvidia|libnvidia|xorg-x11-drv-nvidia)' /tmp/base-packages.txt > /tmp/drivers-before
    grep -E '^(kernel|kmod-nvidia|akmod-nvidia|nvidia|libnvidia|xorg-x11-drv-nvidia)' /usr/share/aresos/manifest/packages.txt > /tmp/drivers-after
    diff -u /tmp/drivers-before /tmp/drivers-after
    cp /tmp/drivers-after /usr/share/aresos/manifest/kernel-nvidia.txt
    dnf5 clean all
    rm -rf /tmp/ares-rpms /tmp/ares-chrome
    exit 0
fi

# Package 23: the mod jar the `mod` stage built from this commit. A release
# build (ARESOS_BUILD_KIND=release, the Containerfile's default) accepts it only
# with its pinned SHA-256; without it, or with other bytes, it stops here. A
# throwaway check build (ARESOS_BUILD_KIND=throwaway: only os/ci/check-build.sh
# sets it, in the workflow's check-build job, which cannot push, sign or
# publish) says in one line that the jar is not its pin and goes on; the
# image's copy of the desktop lock then names the jar it carries, which the
# desktop checks before every start. Both record the jar the image carries in
# /usr/share/aresos/manifest/aresos-mod.json (os/ci/image-checks.sh checks it).
python3 - /tmp/aresos /usr/share/aresos <<'PY'
import hashlib, json, os, pathlib, re, shutil, sys
source, share = (pathlib.Path(arg) for arg in sys.argv[1:])
kind = os.environ.get('ARESOS_BUILD_KIND', 'release')
assert kind in ('release', 'throwaway'), f'ARESOS_BUILD_KIND is {kind!r}: release or throwaway'
revision = os.environ.get('ARESOS_SOURCE_REVISION', '')
assert re.fullmatch('[0-9a-f]{40}', revision), f'The mod jar is recorded with its exact commit (got {revision!r})'
lock = json.loads((source / 'minecraft/desktop.lock.json').read_text())
mod = next(mod for mod in lock['mods'] if mod['file'] == 'aresos.jar' and 'url' not in mod)
pin = mod['sha256']
jar = source / 'minecraft/aresos.jar'
assert jar.is_file(), 'The AresOS mod jar is missing: the Containerfile mod stage builds it'
digest = hashlib.sha256(jar.read_bytes()).hexdigest()
if digest != pin:
    assert kind == 'throwaway', f'The AresOS mod jar built from this commit is {digest}; desktop.lock.json pins {pin}'
    print(f'MOD_JAR_UNPINNED pin {pin}, built {digest} from {revision}: '
          'allowed in a throwaway build; a release build stops here')
    mod['sha256'] = digest
    (share / 'minecraft/desktop.lock.json').write_text(json.dumps(lock, indent=2) + '\n')
target = share / 'minecraft/mods/aresos.jar'
assert not target.exists()
shutil.copyfile(jar, target)
target.chmod(0o644)
record = dict(sha256=digest, source_revision=revision, pinned_sha256=pin)
(share / 'manifest/aresos-mod.json').write_text(json.dumps(record, indent=2) + '\n')
if digest == pin:
    print(f'MOD_JAR_PINNED {digest}')
PY

# Package 31: config has been copied by the Containerfile. Compile the desktop
# defaults now; a bad schema or override must fail the image build.
glib-compile-schemas --strict /usr/share/glib-2.0/schemas
# Package 23b, review 1 finding 1: rebuild the system font cache now that config/ added /usr/share/fonts/aresos
# (package 31's Space Grotesk, which labwc's titles and the startup cover draw with). On the deployed image every
# directory under /usr has mtime 0, and fontconfig then takes any cache it has for /usr/share/fonts as valid: an
# older cache, made before aresos/ existed, would hide the font at runtime (the VM drew Noto Sans).
fc-cache --system-only --really-force

# Use the same declaration at build and boot: local /etc/passwd changes from
# the installer otherwise hide new accounts in the image's /usr/etc/passwd.
systemd-sysusers /usr/lib/sysusers.d/aresos.conf
passwd --lock ares
passwd --lock root
chmod 0755 /usr/bin/aresos-session /usr/bin/aresos-terminal /usr/bin/brew /usr/libexec/aresos-audit \
    /usr/libexec/aresos-keyboard /usr/libexec/aresos-shell /usr/libexec/aresos-subids \
    /usr/libexec/aresos-desktop /usr/libexec/aresos-desktop-java /usr/libexec/aresos-cover
# The owner's command for the desktop (retry, status, reset-instance, forget-hub).
ln -sfn ../libexec/aresos-desktop /usr/bin/aresos-desktop
chmod 0440 /etc/sudoers.d/aresos-everyday
# cp -a of os/config gives /etc/sudoers.d the checkout's 0755; keep Fedora's
# root-only directory (package 27's image diff found this).
chown root:root /etc/sudoers.d
chmod 0750 /etc/sudoers.d
/usr/libexec/aresos-subids
systemctl enable aresos-subids.service

while read -r unit; do
    systemctl disable "$unit" 2>/dev/null || true
    ln -sfn /dev/null "/etc/systemd/system/$unit"
done < /usr/share/aresos/policy/masked-system-units.txt
mkdir -p /etc/systemd/user
while read -r unit; do
    systemctl --global disable "$unit" 2>/dev/null || true
    ln -sfn /dev/null "/etc/systemd/user/$unit"
done < /usr/share/aresos/policy/masked-user-units.txt

# Keep desktop packages to avoid disturbing the upstream graphics dependency set.
# Remove their launch definitions and mask their session/power services instead.
for dir in /usr/lib/systemd/user /usr/lib/systemd/system; do
    for file in "$dir"/plasma-* "$dir"/gnome-session* "$dir"/org.gnome.SettingsDaemon.Power*; do
        [[ -f $file ]] || continue
        scope=system
        [[ $dir == */user ]] && scope=user
        ln -sfn /dev/null "/etc/systemd/$scope/$(basename "$file")"
    done
done
rm -f /etc/systemd/system/display-manager.service
systemctl enable greetd.service getty@tty3.service
systemctl enable aresos-console-keymap.service
# Package 25: the shutdown guard, whose stop saves the Minecraft home before the session is torn down.
systemctl enable aresos-guardian.service
# Package 370: the check after an update's restart. Nothing waits for it.
systemctl enable aresos-after-update.service
systemctl set-default graphical.target
rm -f /usr/share/wayland-sessions/*.desktop /usr/share/xsessions/*.desktop

mkdir -p /etc/xdg/autostart
for dir in /etc/xdg/autostart /usr/etc/xdg/autostart /usr/share/autostart /etc/skel/.config/autostart; do
    [[ -d $dir ]] || continue
    for file in "$dir"/*.desktop; do
        [[ -f $file ]] || continue
        printf '[Desktop Entry]\nType=Application\nHidden=true\n' > "/etc/xdg/autostart/$(basename "$file")"
    done
done
rm -rf /etc/skel/Desktop /etc/skel/.config/autostart

# Ares is in wheel behind its own password (owner, 2026-11-09). Remove the
# upstream NOPASSWD update grants as before, then refuse any passwordless rule
# that is left: admin rights need his password.
python3 - <<'PY'
import pathlib, re
paths = [pathlib.Path('/etc/sudoers'), *sorted(pathlib.Path('/etc/sudoers.d').glob('*'))]
for path in paths:
    if path.is_file():
        lines = path.read_text().splitlines(keepends=True)
        if any('NOPASSWD' in line and re.search(r'uupd|update|upgrade|bootc|ostree|topgrade|flatpak|brew', line, re.I) for line in lines):
            if path.name == 'sudoers':
                raise SystemExit('Unexpected updater grant in main sudoers; review required')
            path.unlink()
left = [f'{path}: {line.strip()}' for path in paths if path.is_file()
        for line in path.read_text().splitlines()
        if not line.lstrip().startswith('#') and re.search(r'NOPASSWD|!\s*authenticate', line)]
if left:
    raise SystemExit('Passwordless sudo rule needs review: ' + '; '.join(left))
PY
visudo --check
# No cached admin authorization (review 2): polkit lets the same process reuse
# an auth_*_keep authorization for a while, even with other parameters. Make
# every installed default uncached, for every account, and refuse leftovers.
python3 - <<'PY'
import pathlib, re
actions = pathlib.Path('/usr/share/polkit-1/actions')
cached = re.compile(r'(<allow_(?:any|inactive|active)>\s*)auth_(admin|self)_keep(\s*</allow_)')
changed = 0
for path in sorted(actions.glob('*.policy')):
    text = path.read_text()
    new, count = cached.subn(r'\1auth_\2\3', text)
    if count:
        path.write_text(new)
        changed += count
left = [path.name for path in actions.glob('*.policy') if re.search(r'_keep\s*</allow_', path.read_text())]
if left or not changed:
    raise SystemExit(f'polkit defaults still cached in {left} (changed {changed})')
print(f'polkit: {changed} cached defaults made uncached')
# Flatpak's passwordless app-update implies runtime-install, so an app update
# could install any system-wide runtime without the password (review 3). Keep
# the implied runtime-update: updates of installed apps stay passwordless and
# a new runtime asks for the password like any other system-wide install.
flatpak = actions / 'org.freedesktop.Flatpak.policy'
text = flatpak.read_text()
update = re.search(r'<action id="org\.freedesktop\.Flatpak\.app-update">.*?</action>', text, re.S)
imply = re.compile(r'(<annotate key="org\.freedesktop\.policykit\.imply">)([^<]*)(</annotate>)')
found = imply.findall(update.group(0)) if update else []
# Exactly the reviewed targets (Flatpak 1.18.4), or the build stops for review.
reviewed = ['org.freedesktop.Flatpak.runtime-install', 'org.freedesktop.Flatpak.runtime-update']
if len(found) != 1 or found[0][1].split() != reviewed:
    raise SystemExit(f'Flatpak app-update implication changed upstream; review required: {found}')
kept = 'org.freedesktop.Flatpak.runtime-update'
edited = text.replace(update.group(0), imply.sub(lambda m: m.group(1) + kept + m.group(3), update.group(0)))
after = re.search(r'<action id="org\.freedesktop\.Flatpak\.app-update">.*?</action>', edited, re.S)
if ([targets for _, targets, _ in imply.findall(after.group(0))] != [kept]
        or edited.replace(after.group(0), '') != text.replace(update.group(0), '')):
    raise SystemExit('Flatpak app-update implication edit did not leave exactly runtime-update')
flatpak.write_text(edited)
print(f'polkit: Flatpak app-update now implies only: {kept}')
PY
# The OS image, firmware and app store stay out of the daily account's reach.
# Flatpak and Homebrew are his apps now and stay executable.
for command in uupd ujust topgrade bazzite-updater bazzite-portal bazaar plasma-discover gnome-software; do
    path=$(command -v "$command" || true)
    [[ -z $path ]] || chmod 0700 "$(readlink -f "$path")"
done
# aresos.sh sets the daily account's PATH, Homebrew's included. Upstream's
# interactive setup would append Homebrew a second time.
sed -i '1a if [ "$(id -u)" = 1001 ]; then return 0; fi' /etc/profile.d/brew.sh
for entry in /usr/share/applications/*.desktop; do
    if grep -Eiq '(^Exec=.*(uupd|ujust|topgrade|bazzite-(updater|portal)|bazaar|plasma-discover|gnome-software)|update|upgrade|rebase)' "$entry"; then
        rm -f "$entry"
    fi
done
python3 /usr/libexec/aresos-audit --output /usr/share/aresos/manifest/updaters.json
rm -rf /tmp/aresos /tmp/base-packages.txt /tmp/drivers-before /tmp/drivers-after
