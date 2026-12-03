"""Read the focused Wayland window or public update files as the desktop user."""

import hashlib
import json
import pathlib
import runpy
import stat
import sys


PUBLIC = pathlib.Path('/var/lib/aresos-change')


def windows(*, focused=False):
    shell = runpy.run_path('/usr/libexec/aresos-shell')
    windows = shell['Windows']()
    client = shell['ForeignToplevels'].connect(windows, timeout=4)
    try:
        return sorted(window.app_id for window in windows.toplevels.values()
                      if window.ready and (window.activated or not focused))
    finally:
        client.sock.close()


def public(folder=PUBLIC):
    result = {}
    for name in ('outcome.json', 'health.json'):
        path = folder / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        assert stat.S_ISREG(info.st_mode), f'STOP: {name} is not a regular file'
        raw = path.read_bytes()
        result[name] = dict(uid=info.st_uid, mode=stat.S_IMODE(info.st_mode), inode=info.st_ino, mtime_ns=info.st_mtime_ns,
                            sha256=hashlib.sha256(raw).hexdigest(), record=json.loads(raw))
    return result


def main():
    probe, = sys.argv[1:]
    print(json.dumps({'focus': lambda: windows(focused=True), 'windows': windows, 'public': public}[probe]()))


if __name__ == '__main__':
    main()
