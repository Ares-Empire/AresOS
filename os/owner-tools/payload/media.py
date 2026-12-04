"""Tools-stick access after login only. Never called during a boot or reboot.

Mounts are inspection/data access to the uniquely labelled removable USB;
there is no partitioning, formatting, firmware or deployment operation here.
Without a stick, export leaves a checked copy of the records under /run.
"""
import hashlib
import os
import pathlib
import shutil

LABEL = 'ARESTOOLS'
MOUNT = pathlib.Path('/run/ares-tools-media')
# Where export puts its copy when no stick is plugged in: on this laptop, gone with the
# next restart. Never under /var/lib/ares, where older tools require everything root-only.
LOCAL = pathlib.Path('/run/ares-records')


def block_tree(host, require, *options):
    tree = host.json('lsblk', '--json', '--tree', *options)
    message = 'Unexpected lsblk tree shape; STOP rather than infer disk ancestry'
    require(isinstance(tree, dict) and isinstance(tree.get('blockdevices'), list), message)
    seen = set()

    def visit(row, parent=None):
        require(isinstance(row, dict), message)
        path, kind = row.get('path'), row.get('type')
        require(isinstance(path, str) and path.startswith('/dev/') and path not in seen, message)
        seen.add(path)
        require(isinstance(kind, str) and kind, message)
        if parent is None:
            # Live media can expose a read-only loop or optical root as well
            # as disks. A partition is never an independent top-level device.
            require(kind in ('disk', 'loop', 'rom'), message)
        else:
            require(kind not in ('disk', 'loop', 'rom'), message)
            if kind == 'part':
                require(parent['type'] in ('disk', 'loop'), message)
        mounts, children = row.get('mountpoints'), row.get('children', [])
        require(isinstance(mounts, list) and all(m is None or isinstance(m, str) for m in mounts), message)
        require(isinstance(children, list), message)
        for child in children:
            visit(child, row)

    for disk in tree['blockdevices']:
        visit(disk)
    return tree


def find(host, require):
    tree = block_tree(host, require, '--paths', '--output', 'PATH,TYPE,TRAN,RM,LABEL,FSTYPE,UUID,MOUNTPOINTS')
    found = []
    for disk in tree['blockdevices']:
        def visit(row):
            if row.get('label') == LABEL:
                found.append((disk, row))
            for child in row.get('children', []):
                visit(child)
        visit(disk)
    require(len(found) <= 1, 'Several ARESTOOLS labels; unplug all USBs and get help')
    if not found:
        return None
    disk, volume = found[0]
    require(disk.get('tran') == 'usb' and disk.get('rm') in (True, 1)
        and volume.get('fstype') == 'exfat' and volume.get('uuid')
        and volume['type'] in ('part', 'disk'), 'ARESTOOLS is not an identifiable removable exFAT USB')
    return dict(disk=disk, volume=volume)


def private_records(store, require):
    """The private records and STOP diagnostics, each with the name its exported copy gets."""
    diagnostics = store.parent / 'diagnostics'
    require(not diagnostics.is_symlink() and (not diagnostics.exists() or diagnostics.is_dir()), 'Invalid private diagnostic directory')
    paths = [(p, p.name) for p in sorted(store.glob('*.json'))]
    if diagnostics.exists():
        paths += [(p, 'diagnostic-' + p.name) for p in sorted(diagnostics.glob('*.json'))]
    for path, name in paths:
        require(path.is_file() and not path.is_symlink(), 'Private record is not an ordinary file')
    return paths


def export_local(host, store, require, reader):
    """No stick: a checked copy in LOCAL, which proves nothing about a copy off the laptop.

    The folder and its files stay root's. Only the login uid that called is
    given read access, by one ACL entry, after every copy was read back; with
    no such uid the copy stays root-only. An earlier export's folder is
    replaced whole, so the copy is exactly today's records.
    """
    paths = private_records(store, require)
    if LOCAL.exists() or LOCAL.is_symlink():
        require(not LOCAL.is_symlink() and LOCAL.is_dir() and LOCAL.stat().st_uid == os.geteuid()
            and all(p.is_file() and not p.is_symlink() for p in LOCAL.iterdir()),
            'Local records folder is not an earlier export; preserve it and get help')
        for old in LOCAL.iterdir():
            old.unlink()
        LOCAL.rmdir()
    LOCAL.mkdir(mode=0o700)
    for path, name in paths:
        target = LOCAL / name
        shutil.copyfile(path, target)
        target.chmod(0o600)
        require(hashlib.sha256(target.read_bytes()).digest() == hashlib.sha256(path.read_bytes()).digest(), 'Local record copy differs')
    readers = 'only root can read it'
    if reader:
        try:
            # X: search permission for the folder only; the files have no execute bit to keep.
            host.mutate('setfacl', '--recursive', '--modify', 'user:' + str(reader) + ':rX', '--', str(LOCAL))
            readers = 'uid ' + str(reader) + ' can read it'
        except Exception as error:
            # The copy is complete and stays root's, which is safe: say so and why, never a STOP
            # whose "do not reboot" would be wrong here (review 2 of 22d, N4). The reason drops
            # the host's own "; do not reboot" for the same reason.
            reason = str(error).split(';')[0].strip() or type(error).__name__
            readers = 'only root can read it, since uid ' + str(reader) + ' could not be let in (' + reason + ')'
    return ['Tools stick absent: records copied to ' + str(LOCAL) + ' with SHA256 readback',
            'This copy is on this laptop, not off it; ' + readers + ', and a restart deletes it',
            'For a copy off the laptop plug in the tools stick and run export again']


def export(host, store, accepted, checked_bundle, require, reader=None):
    """accepted: the installed bundle's fingerprint first, then those this laptop installed before.

    reader: the login uid that may read a copy left on this laptop, or None.
    """
    device = find(host, require)
    if device is None:
        return export_local(host, store, require, reader)
    volume = device['volume']
    existing = [m for m in volume.get('mountpoints', []) if m]
    require(len(existing) <= 1, 'Tools stick has several mounts; close its users and get help')
    if existing:
        root = pathlib.Path(existing[0])
        require(checked_bundle(root / 'ares-tools') in accepted, 'Mounted tools bundle differs')
        host.mutate('umount', '--', str(root))
    require(not MOUNT.is_symlink() and not MOUNT.is_mount(), 'Tools mount point is already in use')
    MOUNT.mkdir(mode=0o700, exist_ok=True)
    require(not any(MOUNT.iterdir()), 'Tools mount directory is not empty')
    mounted = False
    def inspect_records():
        destination = MOUNT / 'ares-records'
        require(not destination.is_symlink() and (not destination.exists() or destination.is_dir()), 'USB records path is not a directory')
        paths = private_records(store, require)
        for path, name in paths:
            target = destination / name
            require(not target.is_symlink() and (not target.exists() or target.is_file()), 'USB record is not an ordinary file')
            if target.exists():
                require(target.read_bytes() == path.read_bytes() or path.name in
                    ('title.json', 'record-c.json', 'layout-pending.json', 'layout-completed.json', 'layout-abandoned.json', 'prepare-intent.json',
                     'outcome-pending.json', 'last-change.json'),
                    'USB has a different immutable record; preserve both and get help')
        return destination, paths
    try:
        # Inspect read-only first; no exFAT data is changed on a bad manifest.
        host.mutate('mount', '--read-only', '-o', 'nodev,nosuid,noexec', '--', volume['path'], str(MOUNT))
        mounted = True
        found = checked_bundle(MOUNT / 'ares-tools')
        require(found in accepted, 'Tools manifest differs; do not copy records')
        inspect_records()
        host.mutate('umount', '--', str(MOUNT))
        mounted = False
        host.mutate('mount', '-o', 'nodev,nosuid,noexec', '--', volume['path'], str(MOUNT))
        mounted = True
        require(checked_bundle(MOUNT / 'ares-tools') == found, 'Tools bundle changed between mounts')
        destination, paths = inspect_records()
        destination.mkdir(exist_ok=True)
        for path, name in paths:
            target = destination / name
            shutil.copyfile(path, target)
            require(hashlib.sha256(target.read_bytes()).digest() == hashlib.sha256(path.read_bytes()).digest(), 'USB record copy differs')
        host.mutate('sync', '-f', str(destination))
    finally:
        if mounted:
            host.mutate('umount', '--', str(MOUNT))
    after = find(host, require)
    require(after and after['volume']['uuid'] == volume['uuid'] and
        not any(after['volume'].get('mountpoints', [])), 'Stick is not fully unmounted; do not remove it')
    # A stick that stick-free updates left behind takes records but cannot install: say what it holds.
    stale = [] if found == accepted[0] else ['The stick holds tools this laptop installed before (SHA256 ' + found + '), not the installed ones']
    return ['Records copied with SHA256 readback', *stale, 'SAFE TO REMOVE ARESTOOLS; unplug before every shutdown/restart']
