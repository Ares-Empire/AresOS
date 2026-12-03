# Release 29, 6731aafe4ddda2ff8e6a832e7c089517b4d673c6, aresos-desktop. Frozen file readers and writers.
import dataclasses
import json
import os
import tempfile


def write_atomic(path, data, mode=0o644):
    """Write a whole file or nothing: a crash leaves the old file or the new one."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix='.' + os.path.basename(path) + '.', dir=folder)
    try:
        with os.fdopen(handle, 'wb') as output:
            output.write(data.encode('utf-8') if isinstance(data, str) else data)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def write_durable(path, data, mode=0o644):
    """write_atomic, and the folder's entry on the disk too, as the wrapper writes its exit record (package 25,
    2.3): what a stop recorded must still be there after the power went off."""
    write_atomic(path, data, mode)
    folder = os.open(os.path.dirname(path), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


@dataclasses.dataclass
class Persisted:
    latched: bool = False
    reason: str = None
    detail: str = ''
    consecutive: int = 0
    failures: list = dataclasses.field(default_factory=list)
    hub_seen: bool = False
    # The last launch whose end has been accounted for, so a supervisor restart never counts an end twice.
    accounted: str = None
    # What the session decided when that launch ended (review 2, finding 4), saved in the same write as `accounted`:
    # {instance, launch, state, reason, detail, retry_after}. Bound to the session's instance, so a new session (a
    # reboot) starts the hub as usual; only the latch outlives the session.
    disposition: dict = None
    # A launch whose end was latched as unexplained (no report, no record), saved with the accounting: a restarted
    # supervisor restores it and still applies a matching late report or exit record, exactly once (review 4,
    # finding 2), also after a reboot (review 5, finding 3). {launch, pid, ticks, accepted, mode, nonce}
    unresolved: dict = None
    # The stop record (package 25, 2.3), an optional key: written before a stop asks for its save and kept true at
    # each phase. {open, launch, instance, kind, started, phase, save, why, sigterm, close, status, ended}. While
    # `open` it names a launch that a stop is ending: that launch's end is `stopped`, whatever its status. Closed,
    # it stays as the last stop's outcome until the next stop.
    stop: dict = None
    # The first home, seen while it was made (package 25, 4.1), an optional key: {launch, device, inode, seen}. The
    # folder that appeared as the locked world during a setup launch that started without one. It ends when a
    # home is seen ready, when a start finds the home sound, or when `retry` has moved the folder aside.
    first_home: dict = None

    @classmethod
    def load(cls, path):
        try:
            with open(path, encoding='utf-8') as source:
                data = json.load(source)
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as error:
            # A lost latch could let a crash loop resume; an unreadable file stops into recovery instead.
            return cls(latched=True, reason='state', detail=f'{path}: {error}')
        if not isinstance(data, dict) or data.get('schema') != 1:
            return cls(latched=True, reason='state', detail=f'{path}: unknown format')
        failures = [float(t) for t in data.get('failures', []) if isinstance(t, (int, float))]
        return cls(latched=bool(data.get('latched')), reason=data.get('reason'), detail=str(data.get('detail', '')),
                   consecutive=int(data.get('consecutive', 0)), failures=failures,
                   hub_seen=bool(data.get('hub_seen')),
                   accounted=data.get('accounted') if isinstance(data.get('accounted'), str) else None,
                   disposition=data.get('disposition') if isinstance(data.get('disposition'), dict) else None,
                   unresolved=data.get('unresolved') if isinstance(data.get('unresolved'), dict) else None,
                   stop=data.get('stop') if isinstance(data.get('stop'), dict) else None,
                   first_home=data.get('first_home') if isinstance(data.get('first_home'), dict) else None)

    def save(self, path, durable=False):
        data = dict(schema=1, latched=self.latched, reason=self.reason, detail=self.detail,
                    consecutive=self.consecutive, failures=self.failures, hub_seen=self.hub_seen,
                    accounted=self.accounted, disposition=self.disposition, unresolved=self.unresolved)
        if self.stop is not None:
            data['stop'] = self.stop  # schema 1 with an optional key: an older supervisor never reads it
        if self.first_home is not None:
            data['first_home'] = self.first_home  # optional as well
        (write_durable if durable else write_atomic)(path, json.dumps(data, indent=2) + '\n', 0o600)
