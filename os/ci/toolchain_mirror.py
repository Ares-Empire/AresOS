"""Package 367: the signed tool mirror.

One copy of exactly the files install-tools.sh needs from the pinned Ubuntu
snapshot, kept as a workflow artifact and served to apt as a local `file:`
mirror. The copy is untrusted storage, like the network: nothing in this file
makes it genuine. apt checks every file against the Ubuntu keyring and
InRelease's hashes, and the three InRelease files must be the ones
os/ci/toolchain.json pins. The manifest only shows a copy is complete.

Commands (install-tools.sh, toolchain-fill.sh and the workflows use them):
  name                          the artifact's name for this toolchain.json
  retention                     days a mirror artifact is kept
  sources network|mirror [DIR]  a route's sources.list
  fetch DIR                     the token step: list the artifacts and download at most three zips, open none
  open FETCHED DEST             without a token: unpack the first candidate that passes every check
  pins mirror|lists DIR         the three InRelease pins, on a mirror or on apt's lists
  indexes LISTS                 the fill: each compressed index a mirror serves, with its sha256 from the pinned InRelease
  minimal-status STATUS DEST    the fill: keep the base and its installed dependencies, then print the counts
  dropped-deps RUNNER MINIMAL    the fill: show dropped stanzas in the apt-cache depends listing on stdin
  closure-added REAL LEARNED OUT the fill: list the archives added by the closure and print the total
  build LISTS INSTALLED CLOSURE SOURCE INDEXES DEST   the fill: lay the learned files out as a mirror
  used MIRROR URIS              the mirror files a proof's apt calls read
  complete MIRROR USED...       the union of the proofs read exactly the mirror's pool
  subset MIRROR USED            the proof used only files from the mirror's pool
  same-policy A B               the fill: both routes' policy for the pinned packages
  negative MIRROR WORK REPORT   the fill: damaged copies must be refused
  due OPENED                    exit 0 when the opened mirror's artifact should be uploaded again
  pack MIRROR TAR               the tar an upload carries
"""
from collections import defaultdict
import datetime
import difflib
import hashlib
import itertools
import json
import operator
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.parse
import zipfile
import zlib

# Format 3 requires the package closure. It keeps format 2's compressed indexes.
FORMAT = 3
# A standing copy of Ubuntu's packages, downloadable from the public repository: the owner said yes in his board
# tab (T669, 2026-11-30, "Yes, standing copy"), so 90 days, GitHub's most for a public repository. The workflows
# read it from here, and a mirror with less than half of it left is uploaded again without the snapshot server.
RETENTION_DAYS = 90
CONFIG = pathlib.Path('os/ci/toolchain.json')
KEYRING = '/usr/share/keyrings/ubuntu-archive-keyring.gpg'
# The runners' one architecture. Every source line names it, so a foreign architecture a later runner image
# adds asks for no index the mirror lacks (review 1, N8); the fill lays out this architecture's Packages.
ARCH = 'amd64'
TAR_MEMBER = 'toolchain-mirror.tar'
# Only runs of these workflows, started by these events, may have made a candidate (the lead's decision 5).
WORKFLOWS = ('.github/workflows/os-image.yml', '.github/workflows/tool-mirror.yml')
EVENTS = ('workflow_dispatch', 'schedule')
MAX_CANDIDATES = 3
MAX_RUN_LOOKUPS = 10
MAX_PAGES = 10
MAX_MEMBERS = 5000
MAX_FILE = 512 << 20
MAX_TOTAL = 2 << 30
MAX_MANIFEST = 4 << 20
CHUNK = 1 << 20


class Refused(Exception):
    """A copy, a file or an answer that does not pass a check."""


def clean(text):
    """One printable line: reasons end up in a route line and in workflow commands."""
    return re.sub(r'[^\x20-\x7e]', '?', str(text))[:400]


def describe(error):
    """A refusal says what it refused; any other error also names its type."""
    return str(error) if isinstance(error, Refused) else f'{type(error).__name__}: {error}'


def load_config(path=CONFIG):
    raw = pathlib.Path(path).read_bytes()
    config = json.loads(raw)
    suites, components, pins = config['suites'], config['components'], config['inrelease_sha256']
    assert all(re.fullmatch(r'[a-z][a-z0-9-]*', word) for word in suites + components), 'unsafe suite or component'
    assert sorted(pins) == sorted(suites), 'every suite needs its InRelease pin, and only suites have one'
    assert all(isinstance(pin, str) and re.fullmatch(r'[0-9a-f]{64}', pin) for pin in pins.values()), 'a pin is a sha256'
    assert config['source_components'] and set(config['source_components']) <= set(components), 'unknown source component'
    assert re.fullmatch(r'https://[A-Za-z0-9./-]+/', config['repository']), 'unsafe repository URL'
    return config, hashlib.sha256(raw).hexdigest()


def artifact_name(config_sha):
    # The pins and the package versions live in toolchain.json, so any change to them is a new name.
    return f'toolchain-mirror-v{FORMAT}-{config_sha}'


def sha256_file(path):
    digest, size = hashlib.sha256(), 0
    with open(path, 'rb') as stream:
        while chunk := stream.read(CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def sources_list(config, mirror=None):
    """A route's sources.list. Only Packages and Sources are fetched, on both routes (design 6).

    Translation-en, command-not-found, DEP-11 and whatever a later runner image enables are never asked for:
    `target=` is an allow-list, and `arch=` keeps out a foreign architecture's indexes. The mirror holds no
    by-hash tree, so that route asks for the plain paths.
    """
    if mirror is None:
        uri, extra = config['repository'], ''
    else:
        if not re.fullmatch(r'/[A-Za-z0-9_./+-]+', str(mirror)) or '/../' in f'{mirror}/':
            raise Refused(f'unsafe mirror directory {str(mirror)!r}')
        uri, extra = 'file:' + str(mirror).rstrip('/') + '/', ' by-hash=no'
    lines = []
    for suite in config['suites']:
        lines.append(f'deb [signed-by={KEYRING} check-valid-until=no target=Packages arch={ARCH}{extra}] {uri} {suite} '
                     + ' '.join(config['components']))
        lines.append(f'deb-src [signed-by={KEYRING} check-valid-until=no target=Sources arch={ARCH}{extra}] {uri} {suite} '
                     + ' '.join(config['source_components']))
    return '\n'.join(lines) + '\n'


# The InRelease pins.

def mirror_inrelease(mirror, config):
    return {suite: pathlib.Path(mirror) / 'dists' / suite / 'InRelease' for suite in config['suites']}


def lists_inrelease(lists, config):
    """apt's own copies after `apt-get update`, in a lists directory that only our sources.list fills."""
    lists = pathlib.Path(lists)
    names = sorted(os.listdir(lists))
    loose = [name for name in names if name.endswith(('_Release', '_Release.gpg'))]
    if loose:
        # apt falls back to Release + Release.gpg when InRelease is missing. Only InRelease is pinned.
        raise Refused(f"apt's lists hold {loose[0]}: only InRelease is pinned")
    found = {}
    for suite in config['suites']:
        matches = [name for name in names if name.endswith(f'_dists_{suite}_InRelease')]
        if len(matches) != 1:
            raise Refused(f"apt's lists hold {len(matches)} InRelease files for {suite}")
        found[suite] = lists / matches[0]
    extra = [name for name in names if name.endswith('_InRelease') and lists / name not in found.values()]
    if extra:
        raise Refused(f"apt's lists hold an InRelease no suite of toolchain.json names: {extra[0]}")
    return found


def check_pins(found, config, where):
    """Each suite's InRelease must be the pinned bytes. Returns the evidence lines, or refuses with them."""
    lines, wrong = [], []
    for suite in config['suites']:
        pin, path = config['inrelease_sha256'][suite], found[suite]
        actual = sha256_file(path)[0] if os.path.isfile(path) else 'missing'
        verdict = 'ok' if actual == pin else 'MISMATCH'
        lines.append(f'{where} {suite} pinned={pin} found={actual} {verdict}')
        if actual != pin:
            wrong.append(suite)
    if wrong:
        refusal = Refused(f"{where}: InRelease of {', '.join(wrong)} is not the pinned file")
        refusal.lines = lines
        raise refusal
    return lines


# The manifest: which files a copy holds. It shows a copy is complete and undamaged, never that it is genuine.

def safe_path(name, directory=False):
    """A relative path under manifest.json, dists/ or pool/, as the tar reader and the manifest accept it."""
    if not isinstance(name, str) or len(name) > 400 or not re.fullmatch(r'[A-Za-z0-9_.+~/-]+', name):
        raise Refused(f'unsafe path {name!r}')
    parts = name.split('/')
    if any(part in ('', '.', '..') for part in parts):
        raise Refused(f'unsafe path {name!r}')
    if name == 'manifest.json' and not directory:
        return name
    if parts[0] not in ('dists', 'pool') or len(parts) < 2 and not directory:
        raise Refused(f'path outside manifest.json, dists/ and pool/: {name!r}')
    return name


def tree_files(root):
    """Every file under root, relative; anything that is not a regular file or a directory is refused."""
    root, files = pathlib.Path(root), []
    for directory, names, leaves in os.walk(root):
        for name in names + leaves:
            path = pathlib.Path(directory) / name
            mode = os.lstat(path).st_mode
            if not (stat.S_ISDIR(mode) if name in names else stat.S_ISREG(mode)):
                raise Refused(f'{path.relative_to(root)} is neither a regular file nor a directory')
        files += [(pathlib.Path(directory) / leaf).relative_to(root).as_posix() for leaf in leaves]
    return sorted(files)


def write_manifest(root, config, config_sha, built):
    root, entries = pathlib.Path(root), []
    for path in tree_files(root):
        if path != 'manifest.json':
            digest, size = sha256_file(root / safe_path(path))
            entries.append(dict(path=path, size=size, sha256=digest))
    manifest = dict(format=FORMAT, toolchain_sha256=config_sha, repository=config['repository'],
                    snapshot=config['snapshot'], built=built, files=entries)
    (root / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n', encoding='utf-8')
    return manifest


def verify_manifest(root, config_sha):
    root = pathlib.Path(root)
    try:
        if os.path.getsize(root / 'manifest.json') > MAX_MANIFEST:
            raise Refused('the manifest is too large')
        manifest = json.loads((root / 'manifest.json').read_bytes())
    except (OSError, ValueError) as error:
        raise Refused(f'no readable manifest: {error}') from None
    if not isinstance(manifest, dict) or type(manifest.get('format')) is not int or manifest['format'] != FORMAT:
        raise Refused('the manifest has another format')
    if manifest.get('toolchain_sha256') != config_sha:
        raise Refused('the manifest is for another toolchain.json')
    listed = {}
    entries = manifest.get('files')
    if not isinstance(entries, list) or not entries:
        raise Refused('the manifest lists no files')
    for entry in entries:
        if not isinstance(entry, dict) or sorted(entry) != ['path', 'sha256', 'size']:
            raise Refused('a manifest entry is not path, size and sha256')
        path, size, digest = safe_path(entry['path']), entry['size'], entry['sha256']
        if (path == 'manifest.json' or path in listed or type(size) is not int or size < 0
                or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)):
            raise Refused(f'bad manifest entry for {path}')
        listed[path] = (digest, size)
    present = set(tree_files(root)) - {'manifest.json'}
    missing, unlisted = sorted(set(listed) - present), sorted(present - set(listed))
    if missing:
        raise Refused(f'{len(missing)} listed files are missing, first {missing[0]}')
    if unlisted:
        raise Refused(f'{len(unlisted)} files are not in the manifest, first {unlisted[0]}')
    for path in sorted(listed):
        if os.path.getsize(root / path) != listed[path][1]:
            raise Refused(f'{path} has another size than the manifest says')
    for path in sorted(listed):
        if sha256_file(root / path) != listed[path]:
            raise Refused(f'{path} has another sha256 than the manifest says')
    return manifest


# The tar an artifact carries, and its strict readers. Nothing else ever unpacks a candidate.

def pack(root, tar_path):
    """The mirror as one plain tar: sorted, our own modes, no owners or times."""
    root, files = pathlib.Path(root), tree_files(root)
    directories = {parent.as_posix() for name in files for parent in pathlib.PurePosixPath(name).parents} - {'.'}
    with tarfile.open(tar_path, 'w', format=tarfile.PAX_FORMAT) as archive:
        for name in sorted(directories | set(files)):
            info = tarfile.TarInfo(safe_path(name, directory=name in directories))
            if name in directories:
                info.type, info.mode = tarfile.DIRTYPE, 0o755
                archive.addfile(info)
            else:
                info.size, info.mode = os.path.getsize(root / name), 0o644
                with open(root / name, 'rb') as stream:
                    archive.addfile(info, stream)
    return sha256_file(tar_path)


def read_zip_member(zip_path, tar_path):
    """Copy the one expected member out of an artifact zip, with a size cap. Returns the tar's sha256."""
    digest, copied = hashlib.sha256(), 0
    try:
        with zipfile.ZipFile(zip_path) as archive:
            members = [info for info in archive.infolist() if info.filename == TAR_MEMBER]
            if len(members) != 1:
                raise Refused(f'the zip holds {len(members)} members named {TAR_MEMBER}')
            if members[0].file_size > MAX_TOTAL:
                raise Refused(f'{TAR_MEMBER} is larger than {MAX_TOTAL} bytes')
            with archive.open(members[0]) as source, open(tar_path, 'xb') as target:
                while chunk := source.read(CHUNK):
                    copied += len(chunk)
                    if copied > members[0].file_size:
                        raise Refused(f'{TAR_MEMBER} is longer than its header says')
                    digest.update(chunk)
                    target.write(chunk)
            if copied != members[0].file_size:
                raise Refused(f'{TAR_MEMBER} is shorter than its header says')
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError,
            OSError) as error:
        raise Refused(f'unreadable zip: {type(error).__name__}: {error}') from None
    return digest.hexdigest()


def unpack_tar(tar_path, dest):
    """Unpack a candidate's tar into the new directory dest.

    Regular files and directories only, with relative paths under manifest.json, dists/ and pool/, each once,
    with size and count caps and our own modes. No links, devices, sparse members or compressed tars.
    """
    dest, seen, total = pathlib.Path(dest), set(), 0
    os.mkdir(dest, 0o755)
    try:
        with tarfile.open(tar_path, mode='r:') as archive:
            for member in archive:
                if len(seen) >= MAX_MEMBERS:
                    raise Refused(f'more than {MAX_MEMBERS} members')
                is_directory = member.type == tarfile.DIRTYPE
                if not is_directory and (member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.issparse()):
                    raise Refused(f'member {member.name!r} is not a regular file or a directory')
                name = safe_path(member.name, directory=is_directory)
                if name in seen:
                    raise Refused(f'member {name!r} comes twice')
                seen.add(name)
                if is_directory:
                    os.makedirs(dest / name, mode=0o755, exist_ok=True)
                    continue
                if member.size > MAX_FILE:
                    raise Refused(f'member {name!r} is larger than {MAX_FILE} bytes')
                total += member.size
                if total > MAX_TOTAL:
                    raise Refused(f'the members are larger than {MAX_TOTAL} bytes together')
                os.makedirs((dest / name).parent, mode=0o755, exist_ok=True)
                source, left = archive.extractfile(member), member.size
                descriptor = os.open(dest / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
                with os.fdopen(descriptor, 'wb') as target:
                    os.fchmod(descriptor, 0o644)
                    while left and (chunk := source.read(min(CHUNK, left))):
                        target.write(chunk)
                        left -= len(chunk)
                if left:
                    raise Refused(f'member {name!r} is cut short')
    except (tarfile.TarError, OSError, EOFError, ValueError) as error:
        raise Refused(f'unreadable tar: {type(error).__name__}: {error}') from None
    return dest


# The fetch step. It holds the job token, makes GET calls only and never opens what it downloads.

def api_get(path, target=None):
    """One GET with the job token (actions: read): the body as bytes, or written to target."""
    command = ['gh', 'api', '--method', 'GET', path]
    for wait in (2, 5, None):
        if target is None:
            result = subprocess.run(command, capture_output=True)
        else:
            with open(target, 'wb') as stream:
                result = subprocess.run(command, stdout=stream, stderr=subprocess.PIPE)
        if result.returncode == 0:
            return result.stdout
        if wait is None:
            raise Refused(f'GET {path} failed: ' + result.stderr.decode(errors='replace').strip()[-300:])
        time.sleep(wait)


def parse_time(text):
    return datetime.datetime.fromisoformat(str(text).replace('Z', '+00:00'))


def list_artifacts(repository, name, get):
    items = []
    for page in range(1, MAX_PAGES + 1):
        batch = json.loads(get(f'repos/{repository}/actions/artifacts?name={name}&per_page=100&page={page}'))['artifacts']
        items += batch
        if len(batch) < 100:
            break
    return items


def artifact_reason(item, name, repository_id, now):
    """Why a listed artifact cannot be a candidate, or None."""
    run = item.get('workflow_run') or {}
    if item.get('name') != name:
        return 'it has another name'
    if type(item.get('id')) is not int or type(run.get('id')) is not int:
        return 'it has no id or no run'
    if item.get('expired') is not False or parse_time(item.get('expires_at')) <= now:
        return 'it has expired'
    if run.get('repository_id') != repository_id or run.get('head_repository_id') != repository_id:
        return "its run is another repository's"
    if type(item.get('size_in_bytes')) is not int or not 0 < item['size_in_bytes'] <= MAX_TOTAL:
        return 'its size is zero or over the cap'
    return None


def run_reason(run, repository_id):
    """Why a candidate's producing run is not one of ours, or None."""
    if (run.get('repository') or {}).get('id') != repository_id or (run.get('head_repository') or {}).get('id') != repository_id:
        return "its run is another repository's"
    if run.get('path') not in WORKFLOWS:
        return f"its run's workflow is {run.get('path')!r}"
    if run.get('event') not in EVENTS:
        return f"its run's event is {run.get('event')!r}"
    return None


def fetch(directory, name, repository, repository_id, get=api_get, now=None):
    """Download the newest candidates (at most three) into the new directory; returns the outcome."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    directory = pathlib.Path(directory)
    directory.mkdir(parents=True)
    listed = list_artifacts(repository, name, get)
    # Newest first by our own sort, whatever order the API answered in.
    ordered = sorted(listed, key=lambda item: (str(item.get('created_at')), str(item.get('id'))), reverse=True)
    candidates, dropped, runs, incomplete = [], [], {}, None
    for item in ordered:
        if len(candidates) == MAX_CANDIDATES:
            break
        reason = artifact_reason(item, name, repository_id, now)
        if reason is None:
            run_id = item['workflow_run']['id']
            if run_id not in runs and len(runs) == MAX_RUN_LOOKUPS:
                reason = 'too many runs to look up'
            else:
                if run_id not in runs:
                    try:
                        runs[run_id] = json.loads(get(f'repos/{repository}/actions/runs/{run_id}'))
                    except Exception as error:
                        if not candidates:
                            raise
                        # As for a failed download below (CodeRabbit on PR190): the candidates already downloaded
                        # still serve, and nothing older is tried after a failed lookup.
                        incomplete = clean(f'the lookup of run {run_id} failed: {describe(error)}')[:200]
                        dropped.append(dict(artifact=item.get('id'), created_at=item.get('created_at'), reason=incomplete))
                        break
                reason = run_reason(runs[run_id], repository_id)
        if reason is None:
            artifact_id, file = item['id'], f'candidate-{len(candidates) + 1}.zip'
            try:
                get(f'repos/{repository}/actions/artifacts/{artifact_id}/zip', directory / file)
            except Exception as error:
                if not candidates:
                    raise
                # The candidates already downloaded still serve (review 1, N3). The outcome says that one more
                # was meant to follow them, and nothing older is tried after a failed download.
                (directory / file).unlink(missing_ok=True)
                incomplete = clean(f'the download of artifact {artifact_id} failed: {describe(error)}')[:200]
                dropped.append(dict(artifact=artifact_id, created_at=item.get('created_at'), reason=incomplete))
                break
            digest, size = sha256_file(directory / file)
            reported = item.get('digest')
            if isinstance(reported, str) and reported.startswith('sha256:') and reported != 'sha256:' + digest:
                (directory / file).unlink()
                reason = 'the download is not the zip GitHub reports (digest)'
        if reason is not None:
            dropped.append(dict(artifact=item.get('id'), created_at=item.get('created_at'), reason=reason))
            continue
        left = (parse_time(item['expires_at']) - now).total_seconds() / 86400
        candidates.append(dict(file=file, artifact=artifact_id, run=run_id, created_at=item['created_at'],
                               expires_at=item['expires_at'], days_left=round(left, 2), size=size, sha256=digest,
                               workflow=runs[run_id]['path'], event=runs[run_id]['event'],
                               branch=runs[run_id].get('head_branch'), head_sha=runs[run_id].get('head_sha')))
    return dict(status='found' if candidates else 'none', name=name, listed=len(listed), candidates=candidates,
                dropped=dropped[:20], incomplete=incomplete)


def command_fetch(directory):
    directory = pathlib.Path(directory)
    try:
        _, config_sha = load_config()
        repository, repository_id = os.environ.get('GITHUB_REPOSITORY', ''), os.environ.get('GITHUB_REPOSITORY_ID', '')
        if not re.fullmatch(r'[\w.-]+/[\w.-]+', repository) or not repository_id.isdigit():
            raise Refused('GITHUB_REPOSITORY and GITHUB_REPOSITORY_ID are not set: not a workflow run')
        outcome = fetch(directory, artifact_name(config_sha), repository, int(repository_id))
    except Exception as error:
        # This step never fails its job, whatever went wrong: the install step reads this outcome, says so in
        # its route line and uses the snapshot server. A failed lookup must not read as "no artifact".
        outcome = dict(status='error', message=clean(f'{type(error).__name__}: {error}'), candidates=[])
    directory.mkdir(parents=True, exist_ok=True)
    (directory / 'outcome.json').write_text(json.dumps(outcome, indent=1) + '\n', encoding='utf-8')
    if outcome['status'] == 'error':
        print('::warning title=Tool mirror lookup failed::' + outcome['message'])
    else:
        print(f"{outcome['status']}: {len(outcome['candidates'])} candidates of {outcome['listed']} listed artifacts named "
              f"{outcome['name']}; {len(outcome['dropped'])} dropped")
        for row in outcome['dropped']:
            print('dropped ' + clean(json.dumps(row)))
        if outcome.get('incomplete'):
            print('::warning title=Tool mirror download failed::' + outcome['incomplete'])
    return 0


# The install step's side: no token. It unpacks and checks what the fetch step left.

def open_mirror(fetched, dest, config, config_sha):
    """Unpack the first candidate that passes the strict readers, the manifest and the pins into dest."""
    fetched, dest = pathlib.Path(fetched), pathlib.Path(dest)
    result = dict(mirror=None, refused=[], reason=None)
    try:
        outcome = json.loads((fetched / 'outcome.json').read_bytes())
        status, candidates = outcome['status'], outcome['candidates']
    except (OSError, ValueError, KeyError, TypeError):
        result['reason'] = 'the fetch step left no outcome'
        return result
    if status == 'error':
        result['reason'] = clean('the artifact lookup failed: ' + str(outcome.get('message')))
        return result
    if status != 'found' or not candidates:
        dropped = outcome.get('dropped') or []
        detail = f"; {len(dropped)} dropped, the newest because {dropped[0].get('reason')}" if dropped else ''
        result['reason'] = clean(f"no mirror artifact named {outcome.get('name')} can be used "
                                 f"({outcome.get('listed')} listed{detail})")
        return result
    for index, candidate in enumerate(candidates[:MAX_CANDIDATES], 1):
        # The zip's name is ours, never a path read from a file.
        tar_path, attempt = fetched / f'candidate-{index}.tar', dest.with_name(f'{dest.name}.candidate-{index}')
        try:
            tar_sha = read_zip_member(fetched / f'candidate-{index}.zip', tar_path)
            unpack_tar(tar_path, attempt)
            manifest = verify_manifest(attempt, config_sha)
            check_pins(mirror_inrelease(attempt, config), config, 'mirror')
        except Exception as error:
            # Refused is the normal way out. Any other error a crafted candidate can raise in the readers, the
            # manifest or the pins (an LZMA member with corrupt data, a manifest nested too deep for the JSON
            # reader) refuses that candidate too, so the next one is still tried (review 1, S1).
            # KeyboardInterrupt and SystemExit are not Exceptions and still stop the step.
            result['refused'].append(dict(artifact=candidate.get('artifact'), reason=clean(describe(error))))
            shutil.rmtree(attempt, ignore_errors=True)
            continue
        finally:
            tar_path.unlink(missing_ok=True)
        os.rename(attempt, dest)
        result.update(mirror=str(dest), artifact=candidate, tar_sha256=tar_sha, built=manifest.get('built'),
                      files=len(manifest['files']))
        return result
    # When a later download failed, the route line says so: the refused candidates were not all there were.
    incomplete = outcome.get('incomplete')
    head = f'every downloaded candidate was refused ({incomplete}): ' if incomplete else 'every candidate was refused: '
    result['reason'] = clean(head + '; '.join(
        f"artifact {row['artifact']}: {row['reason']}" for row in result['refused']))
    return result


def command_open(fetched, dest):
    config, config_sha = load_config()
    result = open_mirror(fetched, dest, config, config_sha)
    for row in result['refused']:
        # A refused candidate is a decoy or a damaged copy: it belongs on the run page, not only in a notice.
        print(f"::warning title=Tool mirror candidate refused::artifact {row['artifact']}: {row['reason']}", file=sys.stderr)
    pathlib.Path(fetched).mkdir(parents=True, exist_ok=True)
    (pathlib.Path(fetched) / 'opened.json').write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')
    if result['mirror'] is None:
        print(result['reason'])
        return 1
    artifact = result['artifact']
    print(clean(f"artifact={artifact.get('artifact')} run={artifact.get('run')} created={artifact.get('created_at')} "
                f"days_left={artifact.get('days_left')} tar_sha256={result['tar_sha256']}"))
    return 0


def renewal_due(days_left):
    # Renew once less than half the retention remains, so a daily run always has a second try.
    return type(days_left) in (int, float) and days_left < RETENTION_DAYS / 2


# The fill: lay the files apt fetched from the snapshot server out as a mirror.

# A mirror serves each index compressed, byte for byte as the snapshot publishes it, like any other mirror. apt
# asks a file: mirror for the form it prefers among those InRelease names, .xz on the runners, and does not fall
# back to an uncompressed copy (the first fill, run 46426930440, failed its proof on exactly that).
COMPRESSED = '.xz'


def index_files(config):
    """Every index both routes fetch, by its uncompressed name under dists/<suite>/: (kind, name)."""
    return ([('deb', f'{component}/binary-{ARCH}/Packages') for component in config['components']]
            + [('source', f'{component}/source/Sources') for component in config['source_components']])


def inrelease_hashes(text):
    """The SHA256 section of an InRelease file: path -> (sha256, size)."""
    entries, inside = {}, False
    for line in text.splitlines():
        if line == 'SHA256:':
            inside = True
        elif inside and line.startswith(' '):
            digest, size, path = line.split()
            entries[path] = (digest, int(size))
        elif inside:
            break
    return entries


def find_list(lists, suffix):
    matches = [name for name in os.listdir(lists) if name.endswith(suffix)]
    if len(matches) != 1:
        raise Refused(f"apt's lists hold {len(matches)} files ending in {suffix}")
    return pathlib.Path(lists) / matches[0]


def scan_packages(path, wanted, found):
    """Pool paths of the wanted sha256s, from one checked Packages file."""
    filename = digest = None
    with open(path, encoding='utf-8', errors='replace') as stream:
        for line in itertools.chain(stream, ['\n']):
            if line.startswith('Filename: '):
                filename = line[10:].strip()
            elif line.startswith('SHA256: '):
                digest = line[8:].strip()
            elif line == '\n':
                if digest in wanted and filename:
                    found.setdefault(digest, set()).add(filename)
                filename = digest = None


def scan_sources(path, wanted, found):
    """Pool paths of the wanted sha256s, from one checked Sources file."""
    directory, sums, inside = None, [], False
    with open(path, encoding='utf-8', errors='replace') as stream:
        for line in itertools.chain(stream, ['\n']):
            if line == '\n':
                for digest, name in sums:
                    if digest in wanted and directory:
                        found.setdefault(digest, set()).add(f'{directory}/{name}')
                directory, sums, inside = None, [], False
            elif line.startswith('Directory: '):
                directory, inside = line[11:].strip(), False
            elif line.startswith('Checksums-Sha256:'):
                inside = True
            elif inside and line.startswith(' ') and len(line.split()) == 3:
                sums.append((line.split()[0], line.split()[2]))
            else:
                inside = False


def compressed_indexes(lists, config):
    """The compressed indexes a mirror serves, from the pinned InRelease files in apt's lists: (path, sha256, size)."""
    inrelease = lists_inrelease(lists, config)
    check_pins(inrelease, config, 'lists')
    rows = []
    for suite in config['suites']:
        hashes = inrelease_hashes(inrelease[suite].read_bytes().decode('utf-8', errors='replace'))
        for _, name in index_files(config):
            if name + COMPRESSED not in hashes:
                raise Refused(f'the pinned InRelease of {suite} names no {name}{COMPRESSED}')
            rows.append((f'dists/{suite}/{name}{COMPRESSED}', *hashes[name + COMPRESSED]))
    return rows


def status_stanzas(status):
    """Read deb822 fields alongside the original bytes, including the paragraph separators."""
    stanzas = []
    for separator, lines in itertools.groupby(status.splitlines(keepends=True),
                                               key=lambda line: line in (b'\n', b'\r\n')):
        raw = b''.join(lines)
        if separator:
            if stanzas:
                previous, fields = stanzas[-1]
                stanzas[-1] = (previous + raw, fields)
        else:
            fields = {}
            for match in re.finditer(rb'(?m)^([a-zA-Z0-9-]+):([^\r\n]*(?:\r?\n[ \t][^\r\n]*)*)', raw):
                name = match[1].decode('ascii').lower()
                fields[name] = ' '.join(match[2].decode('utf-8', errors='replace').split())
            stanzas.append((raw, fields))
    return stanzas


RELATION = re.compile(r'([a-z0-9][a-z0-9+.-]*)(?::([a-z0-9-]+))?(?:\s*\(\s*(<<|<=|=|>=|>>)\s*([^\s()]+)\s*\))?')
VERSION_OPERATORS = {'<<': operator.lt, '<=': operator.le, '=': operator.eq, '>=': operator.ge, '>>': operator.gt}


def version_parts(version):
    epoch, colon, rest = version.partition(':')
    if not colon:
        epoch, rest = '0', version
    upstream, dash, revision = rest.rpartition('-')
    if not dash:
        upstream, revision = rest, '0'
    return int(epoch), upstream, revision


def version_runs(part):
    for letters, digits in re.findall(r'([^0-9]*)([0-9]*)', part):
        # End of a nondigit run sorts after '~' and before letters. Punctuation goes after letters.
        order = tuple(-1 if char == '~' else ord(char) + (0 if char.isalpha() else 256) for char in letters)
        yield order + (0,), int(digits or '0')


def compare_versions(first, second):
    """Compare epoch, upstream version and revision using Debian's version ordering."""
    first_epoch, *first_parts = version_parts(first)
    second_epoch, *second_parts = version_parts(second)
    if first_epoch != second_epoch:
        return first_epoch - second_epoch
    for left, right in zip(first_parts, second_parts):
        runs = itertools.zip_longest(version_runs(left), version_runs(right), fillvalue=((0,), 0))
        for left_run, right_run in runs:
            if left_run != right_run:
                return -1 if left_run < right_run else 1
    return 0


# dpkg's states in which a package satisfies a dependency: configured, or configured with triggers still to run.
INSTALLED_STATES = ('installed', 'triggers-pending', 'triggers-awaited')


def status_installed(fields):
    """Whether a status stanza is an installed package. A removed one that keeps its configuration files
    ("deinstall ok config-files") or a half-installed one is not, though it keeps its Priority and Depends."""
    return fields.get('status', '').split()[-1:] in [[state] for state in INSTALLED_STATES]


def status_providers(stanzas, selected):
    direct, virtual = defaultdict(list), defaultdict(list)
    for index in selected:
        _, fields = stanzas[index]
        if not status_installed(fields):
            continue
        name = fields['package']
        direct[name].append((index, None, fields.get('version')))
        for provides in fields.get('provides', '').split(','):
            match = RELATION.fullmatch(provides.strip())
            if match and match[3] in (None, '='):
                provided, qualifier, _, version = match.groups()
                virtual[provided].append((index, qualifier, version))
    return direct, virtual


def architecture_matches(wanted, provided, dependent, provider):
    if wanted == 'any':
        return provided == 'any' or (provided is None and provider.get('multi-arch') == 'allowed')
    arch = provider.get('architecture', ARCH)
    if arch == 'all':
        arch = ARCH
    if wanted:
        return (provided or arch) == (ARCH if wanted == 'native' else wanted)
    dependent_arch = dependent.get('architecture', ARCH)
    if dependent_arch == 'all':
        dependent_arch = ARCH
    if provided:
        return provided == dependent_arch
    return arch == dependent_arch or provider.get('multi-arch') == 'foreign'


def status_dependency(stanzas, providers, fields, field, group):
    direct, virtual = providers
    for alternative in group.split('|'):
        match = RELATION.fullmatch(alternative.strip())
        if not match:
            break
        name, arch, relation, version = match.groups()
        for index, provided_arch, installed_version in itertools.chain(direct.get(name, ()), virtual.get(name, ())):
            if not architecture_matches(arch, provided_arch, fields, stanzas[index][1]):
                continue
            if relation is None or (installed_version and
                                    VERSION_OPERATORS[relation](compare_versions(installed_version, version), 0)):
                return index
    raise Refused(f"minimal dpkg status: {fields['package']} has unsatisfied {field} group: {group}")


def status_dependencies(fields):
    for field in ('Pre-Depends', 'Depends'):
        for group in fields.get(field.lower(), '').split(','):
            if group.strip():
                yield field, group.strip()


def minimal_status(status):
    """Close the base set under installed dependencies, then check the reduced status on its own."""
    stanzas = status_stanzas(status)
    # Only installed packages seed the base (B367c's fix check, K1; linux-desktop's read): a removed `important`
    # package that keeps its configuration files has lost its dependencies, and apt ignores it.
    pending = [index for index, (_, fields) in enumerate(stanzas) if status_installed(fields)
               and (fields.get('essential') == 'yes' or fields.get('priority') in ('required', 'important'))]
    kept = set(pending)
    providers = status_providers(stanzas, range(len(stanzas)))
    for index in pending:
        _, fields = stanzas[index]
        for field, group in status_dependencies(fields):
            dependency = status_dependency(stanzas, providers, fields, field, group)
            if dependency not in kept:
                kept.add(dependency)
                pending.append(dependency)

    reduced = b''.join(raw for index, (raw, _) in enumerate(stanzas) if index in kept)
    reduced_stanzas = status_stanzas(reduced)
    reduced_providers = status_providers(reduced_stanzas, range(len(reduced_stanzas)))
    for _, fields in reduced_stanzas:
        for field, group in status_dependencies(fields):
            status_dependency(reduced_stanzas, reduced_providers, fields, field, group)
    return reduced, len(kept), len(stanzas) - len(kept)


def dropped_dependencies(runner, minimal, depends):
    """Intersect the recursive dependency listing (including providers) with dropped stanzas."""
    def package_names(status):
        names = set()
        for _, fields in status_stanzas(status):
            name, arch = fields['package'], fields.get('architecture', ARCH)
            names.add(name if arch in (ARCH, 'all') else f'{name}:{arch}')
        return names

    dependencies = set()
    for line in depends.splitlines():
        match = re.fullmatch(r' [ |](?:Pre-?)?Depends: <?([^\s<>]+)>?|    ([^\s]+)', line)
        if match:
            dependencies.add((match[1] or match[2]).removesuffix(f':{ARCH}'))
    return sorted((package_names(runner) - package_names(minimal)) & dependencies)


def closure_added(installed, closure):
    original = {path.name for path in pathlib.Path(installed).glob('*.deb')}
    return [(path.name, path.stat().st_size) for path in sorted(pathlib.Path(closure).glob('*.deb'))
            if path.name not in original]


def build(lists, archives, source, indexes, dest, config, config_sha, built):
    """The mirror tree from the real install and minimal-status downloads: apt's lists, both archives directories,
    the real install's source files, and the compressed indexes (INDEXES/dists/<suite>/...).

    Every index must be the file its pinned InRelease names, and every pool file is placed by its sha256 as a
    checked index lists it, never by its name. A file no index knows stops the fill. apt's uncompressed lists
    place the pool files; the mirror serves the compressed indexes only.
    """
    lists, dest = pathlib.Path(lists), pathlib.Path(dest)
    os.mkdir(dest)
    inrelease = lists_inrelease(lists, config)
    check_pins(inrelease, config, 'lists')
    learned = {'deb': {}, 'source': {}}
    by_name, conflicts = {}, []
    for directory in archives:
        for path in sorted(pathlib.Path(directory).glob('*.deb')):
            digest, _ = sha256_file(path)
            previous = by_name.setdefault(path.name, digest)
            if previous != digest:
                conflicts.append(f'{path.name} has two hashes across the archives: {previous} and {digest}')
            learned['deb'][digest] = path
    if conflicts:
        raise Refused('\n'.join(conflicts))
    for path in sorted(pathlib.Path(source).iterdir()):
        if path.is_file() and not path.is_symlink():
            learned['source'][sha256_file(path)[0]] = path
    if not learned['deb'] or not any(path.name.endswith('.dsc') for path in learned['source'].values()):
        raise Refused('the network install left no .deb files or no source descriptor to learn from')
    placed = {'deb': {}, 'source': {}}
    for suite in config['suites']:
        raw = inrelease[suite].read_bytes()
        if hashlib.sha256(raw).hexdigest() != config['inrelease_sha256'][suite]:
            raise Refused(f'InRelease of {suite} changed while it was read')
        (dest / 'dists' / suite).mkdir(parents=True)
        (dest / 'dists' / suite / 'InRelease').write_bytes(raw)
        hashes = inrelease_hashes(raw.decode('utf-8', errors='replace'))
        for kind, name in index_files(config):
            # The uncompressed copy apt checked and resolved from places the pool files.
            listed = find_list(lists, f"_dists_{suite}_{name.replace('/', '_')}")
            if hashes.get(name) != sha256_file(listed):
                raise Refused(f"{suite} {name} in apt's lists is not the file its pinned InRelease names")
            {'deb': scan_packages, 'source': scan_sources}[kind](listed, learned[kind], placed[kind])
            # The mirror serves the compressed form the snapshot publishes.
            fetched = pathlib.Path(indexes) / 'dists' / suite / (name + COMPRESSED)
            if not fetched.is_file() or fetched.is_symlink():
                raise Refused(f'the fill downloaded no {suite} {name}{COMPRESSED}')
            target = dest / 'dists' / suite / (name + COMPRESSED)
            target.parent.mkdir(parents=True)
            shutil.copyfile(fetched, target)
            if hashes.get(name + COMPRESSED) != sha256_file(target):
                raise Refused(f'{suite} {name}{COMPRESSED} is not the file its pinned InRelease names')
    for kind in ('deb', 'source'):
        for digest, original in learned[kind].items():
            if digest not in placed[kind]:
                raise Refused(f'{original.name} is in no checked index of the snapshot')
            for name in sorted(placed[kind][digest]):
                if not safe_path(name).startswith('pool/'):
                    raise Refused(f'{original.name} belongs outside pool/: {name}')
                (dest / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(original, dest / name)
    return write_manifest(dest, config, config_sha, built)


def used_paths(mirror, text):
    """The mirror files a proof's apt calls read, from their --print-uris lines. Anything else is refused."""
    prefix, used = str(mirror).rstrip('/') + '/', set()
    for line in text.splitlines():
        match = re.match(r"'([^']+)' ", line)
        if not match:
            continue
        uri = urllib.parse.unquote(match.group(1))
        path = '/' + uri[5:].lstrip('/')
        if not uri.startswith('file:') or not path.startswith(prefix):
            raise Refused(f'the mirror route would fetch {clean(uri)}, which is outside the mirror')
        used.add(safe_path(path[len(prefix):]))
    return sorted(used)


def pool_difference(mirror, used):
    """Compare the proof's URIs to the pool recorded by the manifest."""
    manifest = json.loads((pathlib.Path(mirror) / 'manifest.json').read_bytes())
    pool = {entry['path'] for entry in manifest['files'] if entry['path'].startswith('pool/')}
    return sorted(pool - set(used)), sorted(set(used) - pool)


def normal_policy(text):
    """`apt-cache policy` without each origin's address and the dpkg status path: the routes differ in those only."""
    text = re.sub(r'(?m)^(\s+-?\d+) \S+ (\S+ \S+ Packages)$', r'\1 <repository> \2', text)
    return re.sub(r'(?m)^(\s+-?\d+) /\S+$', r'\1 <dpkg status>', text)


# The fill's negative proof: copies damaged as an attacker would, manifest rewritten, must be refused by the
# pins or by apt, at the stage where that check lives. The laptop's unit tests cover the manifest and the readers.

def flip(path, offset=None):
    data = bytearray(pathlib.Path(path).read_bytes())
    offset = len(data) // 2 if offset is None else offset
    data[offset] ^= 0x01
    os.unlink(path)  # the copies share their files with the proven mirror by hard links
    pathlib.Path(path).write_bytes(bytes(data))


def damaged_copy(mirror, copy, case, config, config_sha, other_inrelease=None):
    """Make one damaged copy of the mirror. Returns what was changed."""
    mirror, copy = pathlib.Path(mirror), pathlib.Path(copy)
    shutil.copytree(mirror, copy, copy_function=os.link)
    manifest = json.loads((mirror / 'manifest.json').read_bytes())
    suite = config['suites'][0]
    first = next(iter(config['packages']))
    debs = [entry['path'] for entry in manifest['files']
            if entry['path'].startswith('pool/') and entry['path'].rsplit('/', 1)[1].startswith(first + '_')]
    if case == 'control':
        changed = 'nothing'
    elif case == 'packages-byte':
        # A byte of the largest compressed Packages index.
        changed = max((entry for entry in manifest['files'] if entry['path'].endswith('/Packages' + COMPRESSED)),
                      key=lambda entry: (entry['size'], entry['path']))['path']
        flip(copy / changed)
    elif case == 'deb-missing':
        changed = debs[0]
        os.unlink(copy / changed)
    elif case == 'deb-byte':
        changed = debs[0]
        flip(copy / changed)
    elif case == 'inrelease-byte':
        changed = f'dists/{suite}/InRelease'
        flip(copy / changed)
    elif case == 'inrelease-other':
        changed = f'dists/{suite}/InRelease'
        os.unlink(copy / changed)
        shutil.copyfile(other_inrelease, copy / changed)
    else:
        raise AssertionError(case)
    os.unlink(copy / 'manifest.json')
    write_manifest(copy, config, config_sha, manifest.get('built'))
    return changed


# case -> the stage of install-tools.sh's proof that must refuse it
NEGATIVE_CASES = {'packages-byte': 'update', 'deb-missing': 'download', 'deb-byte': 'download',
                  'inrelease-byte': 'pins', 'inrelease-other': 'pins'}


def prove_with_script(copy, state):
    """install-tools.sh's own proof, as consumers run it: exit status, the stage it stopped at, its last error."""
    result = subprocess.run(['bash', 'os/ci/install-tools.sh', 'prove', str(copy), str(state)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    stage_file = pathlib.Path(state) / 'stage'
    stage = stage_file.read_text().strip() if stage_file.exists() else 'start'
    errors = [line for line in result.stdout.splitlines() if re.match(r'(E:|Err:|.*(MISMATCH|not the pinned|refused))', line)]
    return result.returncode, stage, clean(errors[-1] if errors else (result.stdout.strip().splitlines() or [''])[-1]), result.stdout


def negative(mirror, work, config, config_sha, prove=prove_with_script, other_inrelease=None):
    """Run every damaged copy through the proof. Returns the rows and whether all were refused where expected."""
    work, rows, passed = pathlib.Path(work), [], True
    work.mkdir(parents=True)
    cases = ['control'] + [case for case in NEGATIVE_CASES if case != 'inrelease-other' or other_inrelease]
    for case in cases:
        changed = damaged_copy(mirror, work / case, case, config, config_sha, other_inrelease)
        status, stage, line, log = prove(work / case, work / f'{case}.state')
        (work / f'{case}.log').write_text(log)
        if case == 'control':
            # An untouched copy must pass, or a refusal below would prove nothing about the damage.
            good = status == 0 and stage == 'passed'
        else:
            good = status != 0 and stage == NEGATIVE_CASES[case]
        passed = passed and good
        rows.append(dict(case=case, changed=changed, exit_status=status, stopped_at=stage, line=line,
                         expected='passed' if case == 'control' else 'refused at ' + NEGATIVE_CASES[case],
                         verdict='as expected' if good else 'WRONG'))
        shutil.rmtree(work / case)
    if not other_inrelease:
        rows.append(dict(case='inrelease-other', verdict='not run: no other genuine InRelease could be fetched'))
    return rows, passed


def built_by_run():
    environment = os.environ
    return {key: environment.get(variable, 'unknown') for key, variable in (
        ('run_id', 'GITHUB_RUN_ID'), ('run_attempt', 'GITHUB_RUN_ATTEMPT'), ('workflow', 'GITHUB_WORKFLOW_REF'),
        ('sha', 'GITHUB_SHA'), ('image_os', 'ImageOS'), ('image_version', 'ImageVersion'))}


def main(argv):
    command, arguments = argv[1], argv[2:]
    if command == 'fetch':
        return command_fetch(*arguments)
    if command == 'open':
        return command_open(*arguments)
    config, config_sha = load_config()
    if command == 'name':
        print(artifact_name(config_sha))
    elif command == 'retention':
        print(RETENTION_DAYS)
    elif command == 'sources':
        route, *mirror = arguments
        if (route, len(mirror)) not in (('network', 0), ('mirror', 1)):
            raise SystemExit('usage: sources network | sources mirror DIR')
        sys.stdout.write(sources_list(config, *mirror))
    elif command == 'pins':
        where, directory = arguments
        find = {'mirror': mirror_inrelease, 'lists': lists_inrelease}[where]
        try:
            print('\n'.join(check_pins(find(directory, config), config, where)))
        except Refused as refusal:
            print('\n'.join(getattr(refusal, 'lines', [])))
            print(f'InRelease pin check refused: {refusal}', file=sys.stderr)
            return 1
    elif command == 'indexes':
        lists, = arguments
        for path, digest, _ in compressed_indexes(lists, config):
            print(path, digest)
    elif command == 'minimal-status':
        status, dest = map(pathlib.Path, arguments)
        reduced, kept, dropped = minimal_status(status.read_bytes())
        dest.write_bytes(reduced)
        print(f'minimal dpkg status: kept {kept} stanzas, dropped {dropped}')
    elif command == 'dropped-deps':
        runner, minimal = map(pathlib.Path, arguments)
        dropped = dropped_dependencies(runner.read_bytes(), minimal.read_bytes(), sys.stdin.read())
        print('dropped dpkg stanzas in the pinned dependency tree: ' + (', '.join(dropped) or 'none'))
    elif command == 'closure-added':
        installed, closure, report = arguments
        added = closure_added(installed, closure)
        pathlib.Path(report).write_text(''.join(f'{name}\t{size}\n' for name, size in added))
        total = sum(size for _, size in added)
        print(f'the minimal-status pass added {len(added)} archives ({total} bytes) beyond the real install')
    elif command == 'build':
        lists, installed, closure, source, indexes, dest = arguments
        manifest = build(lists, (installed, closure), source, indexes, dest, config, config_sha, built_by_run())
        print(f"mirror built: {len(manifest['files'])} files, {sum(entry['size'] for entry in manifest['files'])} bytes")
    elif command == 'used':
        mirror, uris = arguments
        print('\n'.join(used_paths(mirror, pathlib.Path(uris).read_text(errors='replace'))))
    elif command in ('complete', 'subset'):
        mirror, *proofs = arguments
        if not proofs or (command == 'subset' and len(proofs) != 1):
            raise SystemExit('usage: complete MIRROR USED... | subset MIRROR USED')
        used = {path for proof in proofs for path in pathlib.Path(proof).read_text().split()}
        unread, unknown = pool_difference(mirror, used)
        for path in unknown:
            print(f'read by the proof but not in the manifest: {path}')
        if command == 'subset':
            if unknown:
                return 1
            print(f'the proof read only manifest pool files ({len(unread)} unused)')
            return 0
        for path in unread:
            print(f'in the mirror but not read by the proof: {path}')
        if unread or unknown:
            return 1
        print('the proofs together read exactly the pool files of the manifest')
    elif command == 'same-policy':
        first, second = (normal_policy(pathlib.Path(path).read_text()) for path in arguments)
        if first != second:
            sys.stdout.writelines(difflib.unified_diff(first.splitlines(True), second.splitlines(True), *arguments))
            return 1
        print('both routes give the pinned packages the same candidates and priorities')
    elif command == 'negative':
        mirror, work, report, *other = arguments
        rows, passed = negative(mirror, work, config, config_sha, other_inrelease=other[0] if other else None)
        pathlib.Path(report).write_text(json.dumps(rows, indent=1) + '\n')
        for row in rows:
            print(json.dumps(row))
        return 0 if passed else 1
    elif command == 'due':
        opened = json.loads(pathlib.Path(arguments[0]).read_bytes())
        left = (opened.get('artifact') or {}).get('days_left')
        due = renewal_due(left)
        print(f"the newest mirror artifact has {left} days left of {RETENTION_DAYS}: "
              + ('upload it again' if due else 'no upload yet'))
        return 0 if due else 1
    elif command == 'pack':
        mirror, tar_path = arguments
        verify_manifest(mirror, config_sha)
        digest, size = pack(mirror, tar_path)
        print(f'packed {size} bytes, sha256 {digest}')
    else:
        raise SystemExit(f'unknown command {command}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv))
    except Refused as refusal:
        print(f'refused: {refusal}', file=sys.stderr)
        sys.exit(1)
