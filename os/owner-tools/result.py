#!/usr/bin/python3
"""Read the latest update result from the checkout as the ordinary user."""
import configparser
import json
import os
import pathlib
import re
import shlex
import stat
import sys
import types

TOOLS = pathlib.Path(__file__).resolve().parent
AFTER_UPDATE = TOOLS.parent / 'config/usr/libexec/aresos-after-update'
SYSROOT = pathlib.Path('/sysroot')
ENTRIES = pathlib.Path('/boot/loader/entries')
OUTCOME = 'outcome.json'
DIGEST = re.compile(r'sha256:[0-9a-f]{64}')
BOOT_LINK = re.compile(r'/ostree/boot\.[01]/default/[0-9a-f]{64}/[0-9]+')
STOCK_TAG = re.compile(r'(?:ostree-image-signed:docker://|ostree-unverified-registry:)?'
                       r'ghcr\.io/ublue-os/bazzite-nvidia-open:[A-Za-z0-9_.-]+')
CONFIRMED = 0
FINISH_ERROR, UNDER_WAY, DID_NOT_FINISH, STOPPED, NOT_CONFIRMED = range(10, 15)
ANSWERS = {CONFIRMED: 'confirmed', FINISH_ERROR: 'runs, but the finish reported an error',
           UNDER_WAY: 'under way, or waiting for the restart', DID_NOT_FINISH: 'did not finish',
           STOPPED: 'stopped before any change', NOT_CONFIRMED: 'not confirmed yet'}


def load_after_update():
    # Read source from this checkout, including on releases that lack the unit.
    # Loading it this way also leaves no Python bytecode behind.
    module = types.ModuleType('aresos_after_update')
    exec(compile(AFTER_UPDATE.read_bytes(), str(AFTER_UPDATE), 'exec'), module.__dict__)
    return module


def read_record(boot_check, name, schema, *, allow_missing=False, **fields):
    try:
        with boot_check.own_folder(boot_check.CHANGES) as folder:
            return boot_check.record(boot_check.own_file(folder, name), schema, **fields)
    except FileNotFoundError:
        if allow_missing:
            return None
        raise boot_check.Unusable(f'{name} is missing') from None
    except (boot_check.Unusable, OSError) as error:
        raise boot_check.Unusable(f'{name} cannot be used: {error}') from None


def read_health(boot_check, *, allow_missing=False):
    return read_record(boot_check, boot_check.HEALTH, boot_check.HEALTH_SCHEMA, allow_missing=allow_missing,
                       digest=DIGEST, boot=boot_check.BOOT, result=boot_check.STATUS)


def running_is_older(boot_check, running, announced):
    try:
        release_history = json.loads((TOOLS / 'history.json').read_text())['releases']
        digests = [row['reference'].split('@')[1] for row in release_history]
        if len(set(digests)) != len(digests) or not all(DIGEST.fullmatch(d) for d in digests):
            raise ValueError
        return digests.index(running) < digests.index(announced)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
        raise boot_check.Unusable('the checkout history cannot establish the order of the two releases') from None


def boot_deployments(boot_check):
    # Staging can leave a deployment and its origin on disk before a boot entry points to it.
    names = set()
    with boot_check.own_folder(ENTRIES) as folder:
        for entry in sorted(os.listdir(folder)):
            if not entry.endswith('.conf'):
                continue
            text = boot_check.own_file(folder, entry).decode('utf-8', 'replace')
            options = re.findall(r'^options[ \t]+(.+)$', text, re.MULTILINE)
            links = [word[7:] for row in options for word in shlex.split(row) if word.startswith('ostree=')]
            if not links:
                continue
            if len(options) != 1 or len(links) != 1 or not BOOT_LINK.fullmatch(links[0]):
                raise boot_check.Unusable('a boot entry has an invalid ostree target')
            link = SYSROOT / links[0].lstrip('/')
            info = link.lstat()
            if not stat.S_ISLNK(info.st_mode) or info.st_uid != boot_check.ROOT:
                raise boot_check.Unusable('a boot entry does not point to a root-owned ostree link')
            target = link.resolve(strict=True)
            if target.parent != pathlib.Path(boot_check.DEPLOYMENTS) or not boot_check.DEPLOYMENT.fullmatch(target.name):
                raise boot_check.Unusable('a boot entry points outside the deployment inventory')
            names.add(target.name)
    if not names:
        raise boot_check.Unusable('no ostree boot entries were found')
    return names


def target_installed(boot_check, announced):
    try:
        with boot_check.own_folder(boot_check.DEPLOYMENTS) as folder:
            for name in sorted(boot_deployments(boot_check)):
                with boot_check.own_folder(name, dir_fd=folder):
                    raw = boot_check.own_file(folder, name + '.origin')
                origin = configparser.ConfigParser(interpolation=None, default_section='')
                origin.optionxform = str
                origin.read_string(raw.decode('utf-8'))
                reference = origin['origin']['container-image-reference']
                # The retained stock deployment may have a tag in its .origin.
                if STOCK_TAG.fullmatch(reference):
                    continue
                image, _, digest = reference.rpartition('@')
                if not re.fullmatch(r'\S+', image) or not DIGEST.fullmatch(digest):
                    raise boot_check.Unusable('an installed deployment has no pinned image digest')
                if digest == announced:
                    return True
    except (configparser.Error, KeyError, UnicodeError):
        raise boot_check.Unusable('an installed deployment has no readable origin reference') from None
    except (boot_check.Unusable, OSError, ValueError, RuntimeError) as error:
        raise boot_check.Unusable(f'the installed releases could not be checked: {error}') from None
    return False


def judge(boot_check, announced, running):
    outcome = read_record(boot_check, OUTCOME, boot_check.CHANGE_SCHEMA, word=boot_check.STATUS,
                          status=boot_check.STATUS, digest=DIGEST, made_in=boot_check.BOOT,
                          boot=boot_check.BOOT)
    try:
        answer, reason = judge_outcome(boot_check, announced, running, outcome)
    except boot_check.Unusable as error:
        answer, reason = NOT_CONFIRMED, str(error)
    finish = outcome.get('finish')
    if isinstance(finish, dict):
        error = finish.get('text')
        if answer != FINISH_ERROR and (finish.get('boot_complete') == 'failed' or isinstance(error, str) and error):
            reason += '. outcome.json records a shutdown finish error'
        if finish.get('finalizer') == 'incomplete':
            reason += ". The old boot's finalizer log shows no clean end"
    return answer, reason


def judge_outcome(boot_check, announced, running, outcome):
    if outcome['word'] != 'update':
        return NOT_CONFIRMED, f'the latest change is {outcome["word"]}, with no current update outcome'
    if outcome['digest'] != announced:
        return NOT_CONFIRMED, 'outcome.json names a different release digest'

    status = outcome['status']
    if status == 'not-applied':
        return DID_NOT_FINISH, 'outcome.json records that the update was not applied'
    if status == 'stopped-not-applied':
        return STOPPED, 'outcome.json records that the update stopped and left the deployment unchanged'
    if status == 'open':
        if running == announced:
            health = read_health(boot_check, allow_missing=True)
            if health is None or health['change'] != outcome['change'] or health['digest'] != announced:
                return NOT_CONFIRMED, "the check after the start hasn't finished yet"
            reason = f'health.json reports {health["result"]}'
            if health['result'] == 'stop':
                reason += '. The STOP text is in its lines'
            return NOT_CONFIRMED, reason
        try:
            boot = pathlib.Path(boot_check.BOOT_ID).read_text(encoding='ascii').strip()
        except (OSError, UnicodeError):
            boot = ''
        if not boot_check.BOOT.fullmatch(boot):
            return NOT_CONFIRMED, 'the current boot ID could not be read'
        if outcome['made_in'] == boot:
            return UNDER_WAY, 'the update is still open in this boot'
        if running_is_older(boot_check, running, announced):
            if not target_installed(boot_check, announced):
                return DID_NOT_FINISH, 'the update is open from an earlier boot and the announced release is missing'
            return NOT_CONFIRMED, 'the announced release is installed but the earlier release is running'
        return NOT_CONFIRMED, 'the update from an earlier boot has no closing outcome'
    if status not in ('confirmed', 'confirmed-with-finish-error'):
        return NOT_CONFIRMED, f'outcome.json reports {status}, with no confirmation of the update'
    if running != announced:
        return NOT_CONFIRMED, 'the running deployment has a different digest from the announced release'

    health = read_health(boot_check)
    if health['change'] != outcome['change']:
        return NOT_CONFIRMED, 'health.json is for a different change'
    if health['digest'] != announced:
        return NOT_CONFIRMED, 'health.json names a different release digest'
    if health['result'] != 'pass':
        return NOT_CONFIRMED, f'health.json reports {health["result"]}; a pass is missing'
    if status == 'confirmed-with-finish-error':
        return FINISH_ERROR, 'the announced release passed the checks and the outcome records a shutdown finish error'
    return CONFIRMED, 'the update outcome and health pass agree for this change and the running release'


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    running = 'unknown'
    try:
        boot_check = load_after_update()
    except (OSError, SyntaxError):
        answer, reason = NOT_CONFIRMED, 'the checkout copy of aresos-after-update could not be loaded'
    else:
        if len(args) != 1 or not DIGEST.fullmatch(args[0]):
            answer, reason = NOT_CONFIRMED, 'give one announced digest in the form sha256:<64 lowercase hex characters>'
        else:
            try:
                running = boot_check.running_digest()
            except (boot_check.Unusable, OSError) as error:
                answer, reason = NOT_CONFIRMED, f'the running deployment could not be identified: {error}'
            else:
                try:
                    answer, reason = judge(boot_check, args[0], running)
                except boot_check.Unusable as error:
                    answer, reason = NOT_CONFIRMED, str(error)
    print(ANSWERS[answer])
    print(f'{reason}. The running release digest is {running}.')
    return answer


if __name__ == '__main__':
    sys.exit(main())
