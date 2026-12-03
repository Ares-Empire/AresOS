"""Releases 27–30: compare the full rebuild with the release before it; explain every difference.

Release 27 (package 27): release 13 is release 6's image plus two keyboard
files. Release 27 rebuilds the reviewed Containerfile on the same pinned base.
Every package, file and unit difference must trace to a reviewed source change
of packages 21 and 24 (or a renewed pin), to a reviewed build step, or to a
database the package transaction regenerates. Anything else stops the release
before publishing. Each rule verifies content where the build is
deterministic; the regenerated databases are listed by path so a reviewer sees
each one.

Release 28 (package 42) is compared with release 27 the same way, with its own
rules (Classifier28): each difference traces to a package merged since release
27 (named by its commit on main), a pinned input, or a reviewed build step.
"""
import collections
import fnmatch
import gzip
import hashlib
import io
import itertools
import json
import os
import pathlib
import posixpath
import re
import shlex
import shutil
import stat
import struct
import subprocess
import tarfile
import tempfile
import types
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import image_diff

PREVIOUS = 'os/manifest/releases/13.json'
# Release 13's source on main (PR #12's squash). Its os/config, os/policy,
# audit and package lock describe release 13's image exactly: release 6's
# source plus the two keyboard files the overlay copied.
PREVIOUS_SOURCE = '775be05b7f0d6971cbdc8a3bd1aea617fc008c4d'
NEW = 'localhost/aresos:ci'

UTIL_LINUX = ('package 21 JUDGMENT-CALL 4: util-linux 2.41.5 to 2.41.6, '
              'which util-linux-script requires')
PACKAGE_REASONS = {
    'brightnessctl': 'package 21: brightness keys (brightnessctl)',
    'qrencode': 'package 21: qrencode',
    'util-linux-script': 'package 21: script (util-linux-script)',
    'liberation-fonts-all': "package 21: Google Chrome's only Fedora dependency",
    'google-chrome-stable': 'package 21: Google Chrome from its pinned RPM',
    'xdg-desktop-portal-wlr': 'package 21 JUDGMENT-CALL 10: vanished Fedora pin 0.8.4 renewed to 0.8.5',
    **{name: UTIL_LINUX for name in ('util-linux', 'util-linux-core', 'libblkid', 'libmount',
                                     'libuuid', 'libfdisk', 'libsmartcols', 'liblastlog2')},
    # Package 23 adds Java 25 to the lock; dnf resolved its three new
    # dependencies with it (run 42803572026, weak dependencies off).
    'java-25-openjdk-headless': 'package 23: Java 25, which Prism runs Minecraft 26.2 with',
    'java-25-openjdk-crypto-adapter': "package 23: Java 25's NSS crypto adapter, a dependency of java-25-openjdk-headless",
    'javapackages-filesystem': "package 23: Java's shared directories, a dependency of java-25-openjdk-headless",
    'tzdata-java': "package 23: Java's time zone data, a dependency of java-25-openjdk-headless",
}

# build.sh changes of packages 21 and 24, as exact effects on files.
CHROME_DEFAULTS = (b'# AresOS: Chrome updates arrive with AresOS releases, not from a repository.\n'
                   b'repo_add_once="false"\nrepo_reenable_on_distupgrade="false"\n')
CHROME_LINKS = {'usr/bin/google-chrome-stable': '/usr/lib/opt/google/chrome/google-chrome',
                'usr/bin/google-chrome': 'google-chrome-stable'}
# Release 13's build chmodded these 0700 and edited this profile script; this
# build leaves them as the base ships them (package 21: Flatpak and Homebrew
# are his apps; aresos.sh sets the daily PATH).
BASE_RESTORED = {'usr/bin/flatpak': 'package 21: flatpak is executable again',
                 'etc/profile.d/brew-bash-completion.sh': 'package 21: brew-bash-completion.sh no longer edited'}
BREW_GUARD = 'if [ "$(id -u)" = 1001 ]; then return 0; fi'
SUBID = 'ares:524288:65536'
SUBIDS_LINK = ('etc/systemd/system/multi-user.target.wants/aresos-subids.service',
               '/usr/lib/systemd/system/aresos-subids.service')
CONFIG_MODES = {'etc/sudoers.d/aresos-everyday': 0o440}
# build.sh's chmod 0755 line; other os/config files keep their checkout mode.
CHMOD_0755 = frozenset({'usr/bin/aresos-session', 'usr/bin/aresos-terminal', 'usr/bin/brew', 'usr/libexec/aresos-audit',
                        'usr/libexec/aresos-keyboard', 'usr/libexec/aresos-shell', 'usr/libexec/aresos-subids'})
# Found by release 27's second run (42817411051); each rule names exact paths.
# usr/lib/sysimage/rpm links to usr/share/rpm, where the rpm database file is.
RPM_DATABASE = 'usr/share/rpm/rpmdb.sqlite'
# build.sh's polkit edit writes through this policy link to its alternative.
POLKIT_LINK_TARGETS = {'usr/share/polkit-1/actions/org.fedoraproject.FirewallD1.desktop.policy.choice':
                       'usr/share/polkit-1/actions/org.fedoraproject.FirewallD1.policy'}
# Chrome's install script links its NSS names to the system libraries.
CHROME_NSS_LINKS = {'usr/lib/opt/google/chrome/' + name: '/lib64/' + target for name, target in (
    ('libnspr4.so.0d', 'libnspr4.so'), ('libnss3.so.1d', 'libnss3.so'), ('libnssutil3.so.1d', 'libnssutil3.so'),
    ('libplc4.so.0d', 'libplc4.so'), ('libplds4.so.0d', 'libplds4.so'), ('libsmime3.so.1d', 'libsmime3.so'),
    ('libssl3.so.1d', 'libssl3.so'))}
# Parent directories of Chrome's RPM files that its RPM does not own.
CHROME_DIRECTORIES = ('usr/lib/opt/google', 'usr/share/gnome-control-center', 'usr/share/gnome-control-center/default-apps')
# Rewritten by the package transaction itself (rpm, dnf5, ldconfig, file
# triggers, the SELinux module install of greetd-selinux) in every build. Their
# content is not compared; each changed path is listed in the result.
GENERATED = (
    ('usr/lib/sysimage/rpm/*', 'rpm database (package list compared separately)'),
    ('usr/lib/sysimage/libdnf5', 'dnf5 transaction history'),
    ('usr/lib/sysimage/libdnf5/*', 'dnf5 transaction history'),
    ('var/lib/dnf/*', 'dnf5 repository state'),
    ('var/cache/libdnf5', 'dnf5 cache directory'),
    ('var/cache/libdnf5/*', 'dnf5 cache directory'),
    ('var/log/dnf5.log*', 'dnf5 log'),
    ('etc/ld.so.cache', 'ldconfig cache (libraries changed)'),
    ('var/cache/ldconfig/aux-cache', 'ldconfig cache (libraries changed)'),
    ('usr/share/applications/mimeinfo.cache', 'desktop database trigger (Chrome desktop entry)'),
    ('usr/share/icons/*/icon-theme.cache', 'icon cache trigger (Chrome icons)'),
    ('usr/lib/fontconfig/cache/*', 'fontconfig cache trigger'),
    ('var/cache/fontconfig/*', 'fontconfig cache trigger'),
    ('run/*', 'build-time runtime leftovers (bootc lint: nonempty-run-tmp)'),
    ('etc/selinux/targeted/*', 'SELinux policy store rebuilt by the transaction'),
    ('var/lib/selinux/*', 'SELinux policy store rebuilt by the transaction'),
)


def git(*args, **kwargs):
    # The privileged diff runs as root in the runner's checkout; trust only it.
    return subprocess.check_output(['git', '-c', 'safe.directory=' + os.getcwd(), *args], **kwargs)


def git_bytes(commit, path):
    return git('show', commit + ':' + path)


def git_changed(commit, prefix):
    out = git('diff', '--name-only', '--no-renames', commit, 'HEAD', '--', prefix, text=True)
    return {line[len(prefix):].lstrip('/') for line in out.splitlines() if line}


def entry(root, rel):
    """One path's inventory value, exactly as image_diff.inventory records it."""
    path = pathlib.Path(root) / rel
    try:
        meta = path.lstat()
    except FileNotFoundError:
        return None
    value = dict(mode=stat.S_IMODE(meta.st_mode), uid=meta.st_uid, gid=meta.st_gid, kind=stat.S_IFMT(meta.st_mode))
    value['xattrs'] = {key: os.getxattr(path, key, follow_symlinks=False).hex()
                       for key in sorted(os.listxattr(path, follow_symlinks=False))}
    if stat.S_ISLNK(meta.st_mode):
        value['target'] = os.readlink(path)
    elif stat.S_ISREG(meta.st_mode):
        value['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        value['bytes'] = meta.st_size
    elif not stat.S_ISDIR(meta.st_mode):
        value['device'] = meta.st_rdev
    return value


def without(value, *keys):
    return None if value is None else {k: v for k, v in value.items() if k not in keys}


def same_meta(a, b, mode=True):
    # Ownership, type and mode; storage xattrs of rewritten files are not compared.
    keys = ('kind', 'uid', 'gid', 'mode') if mode else ('kind', 'uid', 'gid')
    return a is not None and b is not None and all(a.get(k) == b.get(k) for k in keys)


def polkit_transform(name, text):
    """build.sh's polkit edits (package 21 review fixes 2 and 3), applied to base bytes."""
    cached = re.compile(r'(<allow_(?:any|inactive|active)>\s*)auth_(admin|self)_keep(\s*</allow_)')
    text, _ = cached.subn(r'\1auth_\2\3', text)
    if name == 'org.freedesktop.Flatpak.policy':
        update = re.search(r'<action id="org\.freedesktop\.Flatpak\.app-update">.*?</action>', text, re.S)
        imply = re.compile(r'(<annotate key="org\.freedesktop\.policykit\.imply">)([^<]*)(</annotate>)')
        kept = 'org.freedesktop.Flatpak.runtime-update'
        text = text.replace(update.group(0), imply.sub(lambda m: m.group(1) + kept + m.group(3), update.group(0)))
    return text


def account_rows(raw):
    return [line.split(':') for line in raw.decode().splitlines() if line]


def accounts_explained(name, old, new):
    """Only build-date and wheel-membership differences of package 21's sysusers line."""
    a, b = account_rows(old), account_rows(new)
    if [r[0] for r in a] != [r[0] for r in b] or any(len(x) != len(y) for x, y in zip(a, b)):
        return False
    base = name.rstrip('-')
    for x, y in zip(a, b):
        if x == y:
            continue
        if base in ('etc/shadow',) and x[:2] + x[3:] == y[:2] + y[3:]:
            continue  # sp_lstchg: the day the account was created, i.e. the build date
        members = 3 if base in ('etc/group', 'etc/gshadow') else None
        if members is not None and x[0] == 'wheel' and x[:members] == y[:members]:
            before = [m for m in x[members].split(',') if m]
            after = [m for m in y[members].split(',') if m]
            if 'ares' not in before and sorted(after) == sorted(before + ['ares']):
                continue
        return False
    return True


def subids_explained(old, new):
    a = old.decode().splitlines() if old is not None else []
    b = new.decode().splitlines()
    return not any(line.startswith('ares:') for line in a) and sorted(b) == sorted(a + [SUBID])


class Classifier:
    def __init__(self, roots, packages, owned, policy):
        self.old_root, self.new_root, self.base_root = roots
        self.packages, self.owned, self.policy = packages, owned, policy
        self.config = git_changed(PREVIOUS_SOURCE, 'os/config')
        self.policy_files = git_changed(PREVIOUS_SOURCE, 'os/policy')
        self.unmasked = policy['unmasked']

    def read(self, which, rel):
        root = {'old': self.old_root, 'new': self.new_root, 'base': self.base_root}[which]
        path = pathlib.Path(root) / rel
        return path.read_bytes() if path.is_file() and not path.is_symlink() else None

    def classify(self, rel, before, after):
        """Return (rule, reason) or None when nothing explains the difference."""
        for rule in (self.config_rule, self.policy_rule, self.manifest_rule, self.build_rule,
                     self.package_rule, self.generated_rule):
            found = rule(rel, before, after)
            if found:
                return found
        return None

    def config_rule(self, rel, before, after):
        if rel not in self.config:
            # A new directory that only holds new os/config files.
            if after and after['kind'] == stat.S_IFDIR and before is None and any(
                    c.startswith(rel + '/') for c in self.config) and pathlib.Path('os/config', rel).is_dir():
                return ('config', 'directory of new os/config files (packages 21/24)')
            return None
        source = pathlib.Path('os/config') / rel
        if not source.exists():
            return None  # removed from os/config: release 27 must not carry it
        if after is None or after['kind'] != stat.S_IFREG:
            return None
        if after['sha256'] != hashlib.sha256(source.read_bytes()).hexdigest():
            return None
        mode = CONFIG_MODES.get(rel, 0o755 if os.access(source, os.X_OK) or rel in self.policy['executables'] else 0o644)
        if after['mode'] != mode or after['uid'] != 0 or after['gid'] != 0:
            return None
        return ('config', 'os/config changed since release 13 (packages 21/24); bytes equal the source')

    def policy_rule(self, rel, before, after):
        if not rel.startswith('usr/share/aresos/policy/'):
            return None
        name = rel[len('usr/share/aresos/policy/'):]
        if name not in self.policy_files or after is None:
            return None
        if after['sha256'] != hashlib.sha256((pathlib.Path('os/policy') / name).read_bytes()).hexdigest():
            return None
        return ('policy', 'os/policy changed since release 13 (package 21: Flatpak helpers unmasked)')

    def manifest_rule(self, rel, before, after):
        folder = 'usr/share/aresos/manifest/'
        if not rel.startswith(folder) or after is None:
            return None
        name = rel[len(folder):]
        data = self.read('new', rel)
        if name == 'packages.lock.json' and json.loads(data) == json.loads(pathlib.Path('os/packages.lock.json').read_text()):
            return ('manifest', 'package lock (package 21)')
        if name == 'google-chrome.lock.json' and data == pathlib.Path('os/google-chrome.lock.json').read_bytes():
            return ('manifest', 'Chrome pin (package 21)')
        if name == 'packages.txt' and data.decode().splitlines() == sorted(self.packages['new']):
            return ('manifest', 'installed package list (packages changed)')
        if name == 'updaters.json':
            return ('manifest', 'updater audit output (Flatpak helper units unmasked, aresos-subids added)')
        return None

    def build_rule(self, rel, before, after):
        base = entry(self.base_root, rel)
        if rel in CHROME_NSS_LINKS:
            if before is None and after and after['kind'] == stat.S_IFLNK and after['target'] == CHROME_NSS_LINKS[rel] \
                    and (after['mode'], after['uid'], after['gid']) == (0o777, 0, 0):
                return ('package', "package 21: Chrome's install script links its NSS names to the system libraries")
            return None
        if rel in CHROME_DIRECTORIES:
            if before is None and after and after['kind'] == stat.S_IFDIR and (after['mode'], after['uid'], after['gid']) == (0o755, 0, 0):
                return ('package', "package 21: parent directory of Chrome's RPM files")
            return None
        if rel in POLKIT_LINK_TARGETS:
            link = entry(self.new_root, POLKIT_LINK_TARGETS[rel])
            old, new, original = self.read('old', rel), self.read('new', rel), self.read('base', rel)
            if link and link['kind'] == stat.S_IFLNK and link['target'] == pathlib.PurePosixPath(rel).name \
                    and None not in (old, new, original) and old == original and same_meta(after, base) \
                    and new.decode() == polkit_transform(pathlib.PurePosixPath(POLKIT_LINK_TARGETS[rel]).name, original.decode()):
                return ('build', 'package 21: polkit defaults made uncached, written through the policy link')
            return None
        if rel in CHROME_LINKS:
            if after and after['kind'] == stat.S_IFLNK and after['target'] == CHROME_LINKS[rel] and before is None:
                return ('build', 'package 21: direct Chrome command links into /usr/lib/opt')
            return None
        if rel == 'etc/default/google-chrome':
            if before is None and self.read('new', rel) == CHROME_DEFAULTS:
                return ('build', 'package 21: Chrome adds no repository')
            return None
        if rel == 'usr/lib/opt' and before is None and after and after['kind'] == stat.S_IFDIR:
            return ('build', 'package 21: Chrome kept in the image under /usr/lib/opt')
        if rel.startswith('usr/lib/opt/google'):
            if before is None and ('/opt/google' + rel[len('usr/lib/opt/google'):]) in self.owned['new']:
                return ('build', 'package 21: Chrome RPM files moved from /var/opt to /usr/lib/opt')
            return None
        if rel == 'var/opt' and after is None and before and before['kind'] == stat.S_IFDIR \
                and not self.policy['old_has_children'](rel):
            return ('build', 'package 21: /var/opt (empty) removed from the image')
        if rel == 'etc/cron.daily' and after is None and before and before['kind'] == stat.S_IFDIR \
                and not self.policy['old_has_children'](rel):
            return ('build', "package 21: Chrome's daily job removed, leaving no empty cron.daily")
        if rel == SUBIDS_LINK[0]:
            if before is None and after and after['kind'] == stat.S_IFLNK and after['target'] == SUBIDS_LINK[1]:
                return ('build', 'package 21: aresos-subids.service enabled')
            return None
        if rel.endswith('.policy') and rel.startswith('usr/share/polkit-1/actions/'):
            old, new, original = self.read('old', rel), self.read('new', rel), self.read('base', rel)
            if None not in (old, new, original) and old == original and same_meta(after, base) \
                    and new.decode() == polkit_transform(pathlib.PurePosixPath(rel).name, original.decode()):
                return ('build', 'package 21: polkit defaults made uncached (and the Flatpak app-update implication)')
            return None
        if rel in BASE_RESTORED:
            if after == base and before != base and before is not None:
                if rel == 'etc/profile.d/brew-bash-completion.sh':
                    old, original = self.read('old', rel).decode().splitlines(), self.read('base', rel).decode().splitlines()
                    if old != original[:1] + [BREW_GUARD] + original[1:]:
                        return None
                elif not same_meta(before, base, mode=False) or before.get('sha256') != base.get('sha256')                         or before['mode'] != 0o700:
                    return None
                return ('build', BASE_RESTORED[rel])
            return None
        name = pathlib.PurePosixPath(rel).name
        if name in self.unmasked and rel.startswith(('etc/systemd/system/', 'etc/systemd/user/')):
            if rel.count('/') == 3 and before and before['kind'] == stat.S_IFLNK and before['target'] == '/dev/null' \
                    and after == base and (after is None or after.get('target') != '/dev/null'):
                return ('build', 'package 21: Flatpak helper unit no longer masked')
            if after == base and after is not None:
                return ('build', 'package 21: Flatpak helper unit keeps its base enablement')
            return None
        if rel in ('etc/group', 'etc/gshadow', 'etc/shadow', 'etc/group-', 'etc/gshadow-', 'etc/shadow-'):
            old, new = self.read('old', rel), self.read('new', rel)
            if old is not None and new is not None and same_meta(before, after) \
                    and accounts_explained(rel, old, new):
                return ('build', 'package 21: ares in wheel (sysusers); shadow creation dates are build dates')
            return None
        if rel in ('etc/subuid', 'etc/subgid'):
            new = self.read('new', rel)
            if new is not None and subids_explained(self.read('old', rel), new):
                return ('build', 'package 21: aresos-subids adds one range for ares')
            return None
        if rel in ('etc/subuid-', 'etc/subgid-'):
            primary = rel[:-1]
            if before is None and self.read('new', rel) == (self.read('old', primary) or b''):
                return ('build', "package 21: usermod's backup of the previous subid file")
            return None
        return None

    def package_rule(self, rel, before, after):
        path = '/' + rel
        if (before is not None and path in self.owned['old']) or (after is not None and path in self.owned['new']):
            return ('package', 'owned by a changed package')
        if before is None and after is not None and 'google-chrome' in pathlib.PurePosixPath(rel).name \
                and rel.startswith('usr/share/'):
            return ('package', "Chrome's install script (xdg-icon-resource / xdg-desktop-menu)")
        return None

    def generated_rule(self, rel, before, after):
        if rel == RPM_DATABASE:
            if before and after and before['kind'] == after['kind'] == stat.S_IFREG and same_meta(before, after):
                return ('generated', 'rpm database (package list compared separately)')
            return None
        for pattern, reason in GENERATED:
            if fnmatch.fnmatchcase(rel, pattern):
                return ('generated', reason)
        return None


# --- Release 28 (package 42): the full rebuild compared with release 27. ---
PREVIOUS_28 = 'os/manifest/releases/27.json'
# Release 27's source on main (PR #35's squash). Its image trees equal the
# source_trees release 27 records, so its os/config, os/policy and locks
# describe release 27's image exactly (test_release28 checks the trees).
PREVIOUS_SOURCE_28 = '41b06513c1972ac4ccf395c169fdf261381243b0'
PACKAGE_REASONS_28 = {name: PACKAGE_REASONS[name] for name in (
    'java-25-openjdk-headless', 'java-25-openjdk-crypto-adapter', 'javapackages-filesystem', 'tzdata-java')}
# build.sh's chmod 0755 line since package 23 (the desktop, its Java wrapper and 23b's cover).
CHMOD_0755_28 = CHMOD_0755 | {'usr/libexec/aresos-desktop', 'usr/libexec/aresos-desktop-java', 'usr/libexec/aresos-cover'}
DESKTOP_COMMAND = ('usr/bin/aresos-desktop', '../libexec/aresos-desktop')
# Package 50, merged on main as ff51cac4 (#101): systemctl enable makes exactly this link.
CONSOLE_KEYMAP_UNIT = 'usr/lib/systemd/system/aresos-console-keymap.service'
CONSOLE_KEYMAP_LINK = ('etc/systemd/system/graphical.target.wants/aresos-console-keymap.service', '/' + CONSOLE_KEYMAP_UNIT)
CONSOLE_KEYMAP_ORIGIN = '50 (#101)'
CONSOLE_KEYMAP_AUDIT = dict(scope='system', name='aresos-console-keymap.service', state='enabled', suspicious=False,
                           commands=['ExecStart=/usr/lib/systemd/systemd-vconsole-setup /dev/tty3'],
                           sources=['/' + CONSOLE_KEYMAP_UNIT], active_state=None, load_state=None, sub_state=None)
PRISM = 'usr/lib/prismlauncher'
PRISM_COMMAND = ('usr/bin/prismlauncher', '/usr/lib/prismlauncher/bin/prismlauncher')
PRISM_FILES = 'usr/share/aresos/manifest/prism-files.sha256'
MINECRAFT = 'usr/share/aresos/minecraft'
SCHEMAS = 'usr/share/glib-2.0/schemas/gschemas.compiled'
SCHEMA_OVERRIDE = 'usr/share/glib-2.0/schemas/zz-aresos.gschema.override'
FONT_CACHES = 'usr/lib/fontconfig/cache/'
FONT_CACHE_MAGIC = 0xfc02fc04
# fontconfig's cache header (FcCache) starts with its magic, version, file size
# and the offset of the folder's name, which follows the header. The sizes and
# the offset are intptr_t, so each format has its own layout. Fedora's
# /usr/bin/fc-cache is a script that runs fc-cache-32 (fontconfig.i686, in the
# base for Steam) and fc-cache-64, so every folder has a cache in both formats
# (release 28's dry run, run 43832912792).
FONT_CACHE_LAYOUTS = {'le64': ('<IiqQ', 64), 'le32d4': ('<IiiI', 40)}
# java-25-openjdk-headless installs its man pages here, but its file list names
# only the pages, not these folders (the pinned RPM's header, and rpm -ql in the
# dry run); rpm creates a missing parent folder of a file it installs, root's 0755.
JAVA_MAN_FOLDERS = ('usr/lib/jvm/java-25-openjdk/man', 'usr/lib/jvm/java-25-openjdk/man/man1')
# The unit folders whose drop-ins os/tests/audit.py lists as a unit's sources.
AUDIT_UNIT_FOLDERS = ('usr/lib/systemd/', 'usr/local/lib/systemd/', 'etc/systemd/')
ALTERNATIVES = 'etc/alternatives/'
ALTERNATIVES_ADMIN = 'etc/alternatives-admindir/'
ALTERNATIVES_MANIFEST_28 = 'os/ci/release28-alternatives.json'
CROWN = 'usr/share/themes/Ares-Crown/labwc'
RC_XML = 'usr/share/aresos/labwc/rc.xml'
# What build.sh's package step (dnf5 download and install of the locked
# packages, since package 23 with Java 25 and its three dependencies) rewrites
# in every build, and nothing else: exactly what release 28's dry run needed
# (run 43847257976: six dnf5 history files, two countme markers, the dnf5 log
# and ldconfig's aux-cache; the rpm database has its own rule). Their content is
# not compared; each path is listed in the result. Release 27's other patterns
# (the SELinux policy store, the desktop and icon caches, /run, the dnf5 cache,
# etc/ld.so.cache, the rpm folder) explained nothing in release 28, so a change
# there stops and needs its own rule with its real cause; the font caches have
# theirs (package 23b).
GENERATED_28 = (
    *((f'usr/lib/sysimage/libdnf5/{name}', "dnf5 transaction history (the package step; package 23's Java 25)")
      for name in ('nevras.toml', 'packages.toml', 'system.toml', 'transaction_history.sqlite',
                   'transaction_history.sqlite-shm', 'transaction_history.sqlite-wal')),
    *((f'var/lib/dnf/repos/{repo}/countme', 'dnf5 repository state: countme markers of the repositories the package step read')
      for repo in ('fedora-cff72538bc9825a4', 'updates-3cc07c89a20302f2')),
    ('var/log/dnf5.log', "dnf5 log (the package step; package 23's Java 25)"),
    ('var/cache/ldconfig/aux-cache', "ldconfig's auxiliary cache, rewritten when the package step runs ldconfig (it keys on file times)"),
)


# Prism's file list (prism-files.sha256), which build.sh writes from the pinned
# tarball, sorted by path: its SHA-256 per Prism tarball pin, from release 28's
# dry run 3 (run 43847257976, 679 files). A renewed Prism pin needs its own row.
PRISM_FILE_LISTS = {'e21949a8101c1803dbc6f67a2cdad48ba80ede1c133f0d1f2a89da07af09e823':
                    '9df32315bf6a3116992df8df23387f1cf5d060bf1c655cfae9cf89ed00994a03'}
# The files release 28's image is built from. os/Containerfile copies os/ (less
# os/.containerignore's paths) to /tmp/aresos and uses build.sh, config/,
# policy/ and tests/audit.py from it; build.sh reads the two package locks,
# keys/ (Chrome's signing key) and minecraft/; its source stage fetches this
# commit's mod/ and control/; base.json pins the base the Containerfile names.
# test_release28 holds this list against build.sh's and the Containerfile's
# /tmp/aresos paths.
IMAGE_SOURCES = ('control', 'mod', 'os/.containerignore', 'os/Containerfile', 'os/build.sh', 'os/config', 'os/google-chrome.lock.json',
                 'os/keys', 'os/manifest/base.json', 'os/minecraft', 'os/packages.lock.json', 'os/policy', 'os/tests/audit.py')
# The rpm query of the added packages' files, as their rpm database records
# them. The path comes first and the mode last, so neither end of the output
# is an empty field. FILEDIGESTALGO 8 is SHA-256.
RPM_FILE_FORMAT = (r'[%{FILENAMES}\t%{FILEUSERNAME}\t%{FILEGROUPNAME}\t%{FILEFLAGS}\t%{FILESIZES}\t%{=FILEDIGESTALGO}'
                   r'\t%{FILEDIGESTS}\t%{FILELINKTOS}\t%{FILECAPS}\t%{FILEMODES}\n]')
RPM_FILE_FIELDS = ('path', 'user', 'group', 'flags', 'size', 'algorithm', 'digest', 'target', 'caps', 'mode')
RPM_SHA256 = '8'
RPMFILE_GHOST = 64

# Use the image's compiler, libraries and schema inputs. Only the output directory is writable;
# byte equality also covers GVDB hashes, bloom filters, buckets and all other lookup metadata.
SCHEMA_REBUILD = '''import pathlib, subprocess
subprocess.run(['/usr/bin/glib-compile-schemas', '--strict', '--targetdir=/tmp',
                '/usr/share/glib-2.0/schemas'], check=True)
assert pathlib.Path('/tmp/gschemas.compiled').read_bytes() == pathlib.Path(
    '/usr/share/glib-2.0/schemas/gschemas.compiled').read_bytes(), 'compiled schemas differ from deterministic rebuild'
print('SCHEMA_REBUILD_MATCHED')
'''


def rebuild_schemas(image):
    try:
        output = image_diff.command('podman', 'run', '--pull=never', '--network=none', '--read-only', '--rm',
                                    '--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=64m', '--entrypoint=/usr/bin/python3',
                                    image, '-c', SCHEMA_REBUILD)
        code = 0
    except subprocess.CalledProcessError as error:
        output, code = (error.output or '').strip(), error.returncode
    return dict(matches=code == 0 and output == 'SCHEMA_REBUILD_MATCHED', exit_code=code, output=output[:4000])


def prism_inventory(pin, work='.work/release-diff'):
    """Full expected inventory derived from the *hash-pinned archive*, never from the image under test.

    Replay build.sh's data-filtered extraction and three exclusions in temporary storage. Keep one
    verified archive for reuse; no extracted bundle survives. The archive pin binds every type, mode,
    target and path, including links missing from both images and links to missing targets.
    """
    work = pathlib.Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    archive = work / ('prism-' + pin['sha256'] + '.tar.gz')
    if not archive.exists():
        partial = archive.with_suffix('.partial')
        try:
            with urllib.request.urlopen(pin['url'], timeout=60) as source, partial.open('wb') as target:
                shutil.copyfileobj(source, target)
            assert file_sha256(partial) == pin['sha256'] and partial.stat().st_size == pin['size'], 'STOP: Prism archive differs from its pin'
            partial.rename(archive)
        finally:
            partial.unlink(missing_ok=True)
    if file_sha256(archive) != pin['sha256'] or archive.stat().st_size != pin['size']:
        archive.unlink()
        raise AssertionError('STOP: cached Prism archive differs from its pin')
    with tempfile.TemporaryDirectory(prefix='prism-', dir=work) as temporary:
        root = pathlib.Path(temporary) / 'bundle'
        root.mkdir(mode=0o755)
        with tarfile.open(archive) as bundle:
            bundle.extractall(root, filter='data')
        for name in ('portable.txt', 'bin/prismlauncher_updater', 'shared/bin/prismlauncher_updater'):
            (root / name).unlink()
        inventory = {PRISM: entry(root.parent, root.name)}
        inventory.update({PRISM + '/' + rel: value for rel, value in image_diff.inventory(root).items()})
        for value in inventory.values():
            # The archive has no xattrs; discard labels inherited from the runner's temporary folder.
            # The image must have none, as in the reviewed build, regardless of the runner's labels.
            value.update(uid=0, gid=0, xattrs={})
        # Resolve links only inside this disposable bundle, so no expected dangling link or escape is allowed.
        for rel, value in inventory.items():
            if value['kind'] == stat.S_IFLNK:
                path = root / pathlib.PurePosixPath(rel).relative_to(PRISM)
                target = path.resolve(strict=True)
                assert target.is_relative_to(root), 'STOP: Prism link escapes its bundle: ' + rel
        return inventory


def root_owned(value, mode):
    return value['uid'] == 0 and value['gid'] == 0 and value['mode'] == mode


CONTROL_RECORD = 'usr/share/aresos/manifest/control.json'
CONTROL_UNIT = 'usr/lib/systemd/system/aresos-toold.service'
CONTROL_ROOTS = ('usr/libexec/aresos-control', 'usr/lib/aresos-control', 'usr/share/aresos/control', 'etc/claude-code')
CONTROL_ACCOUNTS = tuple('etc/' + name + suffix for name in ('passwd', 'group', 'shadow', 'gshadow') for suffix in ('', '-'))
CONTROL_AUDIT = dict(scope='system', name='aresos-toold.service', state='enabled', suspicious=False,
    commands=['ExecStart=/usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3 -I -S /usr/libexec/aresos-control/launch.py service'],
    sources=['/' + CONTROL_UNIT], active_state=None, load_state=None, sub_state=None)


def control_account_row(name, raw):
    """The single account systemd-sysusers makes from Control's fixed declaration."""
    rows = [row for row in account_rows(raw) if row[0] == 'aresos-tools']
    if len(rows) != 1:
        return False
    row, kind = rows[0], name.removeprefix('etc/').rstrip('-')
    expected = {
        'passwd': ['aresos-tools', 'x', '250', '250', 'AresOS tool service', '/var/lib/aresos-tools', '/usr/sbin/nologin'],
        'group': ['aresos-tools', 'x', '250', ''],
        'gshadow': ['aresos-tools', '!', '', ''],
    }
    if kind == 'shadow':
        return len(row) == 9 and row[:2] == ['aresos-tools', '!*'] and row[2].isdigit() and row[3:] == [''] * 6
    return row == expected[kind]


def control_accounts(name, old, new):
    if old is None or new is None:
        return False
    a, b = account_rows(old), account_rows(new)
    previous = [row for row in a if row[0] == 'aresos-tools']
    current = [row for row in b if row[0] == 'aresos-tools']
    # Backup files may predate the sysusers transaction. Their existing rows still have to match.
    if not current:
        return not previous and accounts_explained(name, old, new)
    if not control_account_row(name, new) or previous and not control_account_row(name, old):
        return False
    kind = name.removeprefix('etc/').rstrip('-')
    if kind in ('passwd', 'group'):
        if any(row[0] != 'aresos-tools' and (row[2] == '250' or kind == 'passwd' and row[3] == '250') for row in b):
            return False
    strip = lambda rows: ('\n'.join(':'.join(row) for row in rows if row[0] != 'aresos-tools') + '\n').encode()
    return accounts_explained(name, strip(a), strip(b))


def control_install_map(source='.'):
    """Recompute the build's supported install map, without pip, downloads or privileges."""
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder) / 'root'
        subprocess.run(['bash', 'os/build.sh', 'control-tree', 'os', 'control', str(root)],
                       cwd=source, check=True, capture_output=True, text=True, timeout=120)
        return json.loads((root / CONTROL_RECORD).read_text())


def control_wheels(record, requirements=pathlib.Path('control/requirements.lock')):
    normal = lambda name: re.sub(r'[-_.]+', '-', name).lower()
    lock, current = {}, None
    for line in requirements.read_text().splitlines():
        if found := re.fullmatch(r'([A-Za-z0-9._-]+)==(\S+) \\', line):
            current = normal(found[1]), found[2]
            assert current not in lock, 'duplicate Control requirement'
            lock[current] = set()
        elif found := re.fullmatch(r'\s+--hash=sha256:([0-9a-f]{64})( \\)?', line):
            assert current is not None
            lock[current].add(found[1])
        else:
            assert not line.strip() or line.startswith('#'), 'unknown Control requirement line'
    wheels = record['wheels']
    assert lock and all(lock.values()) and isinstance(wheels, list) and len(wheels) == len(lock), 'Control wheel count'
    assert {(w['name'], w['version']) for w in wheels} == set(lock), 'Control wheels differ from lock'
    assert all(set(w) == {'name', 'version', 'file', 'sha256'} and w['sha256'] in lock[w['name'], w['version']]
               and '/' not in w['file'] and w['file'].endswith('.whl') for w in wheels), 'Control wheel pin differs'


def control_inventory(root, revision, *, expected=None, requirements=None, extension_files=None):
    """Part A's exact install map and locked vendor record. check-image.sh also derives vendor bytes from wheels.

    Hold the record to this checkout and require the whole of every Control folder to match, including absent
    entries: a missing path never enters the diff. Every changed path still needs its own rule.
    """
    record = json.loads((root / CONTROL_RECORD).read_text())
    expected = control_install_map() if expected is None else expected
    fields = {'source_revision', 'wheels', 'vendor'}
    if extension_files is not None:
        fields.add('chrome_extension')
    assert set(record) == set(expected) | fields, 'Control record fields'
    assert re.fullmatch('[0-9a-f]{40}', revision) and record['source_revision'] == revision, 'Control source revision'
    assert json.dumps({key: record[key] for key in expected}, sort_keys=True) == json.dumps(expected, sort_keys=True), \
        'Control install map differs from checkout'
    if requirements is None:
        control_wheels(record)
    else:
        control_wheels(record, requirements)
    vendor = record['vendor']
    assert isinstance(vendor, dict) and '/usr/lib/aresos-control/vendor' in vendor, 'Control vendor missing'
    rows = {**record['files'], **{p: dict(mode=m, sha256=None) for p, m in record['directories'].items()}}
    rows.update(extension_files or {})
    for path, row in vendor.items():
        assert path in ('/usr/lib/aresos-control', '/usr/lib/aresos-control/vendor') or path.startswith('/usr/lib/aresos-control/vendor/'), \
            'Control vendor neighbour: ' + path
        assert posixpath.normpath(path) == path and set(row) == {'mode', 'sha256'}, 'Control vendor row'
        assert row['mode'] in ('0644', '0755') and (row['sha256'] is not None or row['mode'] == '0755'), 'Control vendor mode'
        assert row['sha256'] is None or re.fullmatch('[0-9a-f]{64}', row['sha256']), 'Control vendor digest'
        rows[path] = row
    typed = {}
    for path, row in rows.items():
        rel, mode = path[1:], int(row['mode'], 8)
        now = entry(root, rel)
        kind = stat.S_IFDIR if row['sha256'] is None else stat.S_IFREG
        assert now and now['kind'] == kind and root_owned(now, mode) and not now['xattrs'], 'Control metadata: ' + path
        if kind == stat.S_IFREG:
            assert now['sha256'] == row['sha256'], 'Control bytes: ' + path
        for parent in pathlib.PurePosixPath(rel).parents:
            if str(parent) == '.':
                continue
            meta = entry(root, str(parent))
            assert meta and meta['kind'] == stat.S_IFDIR and root_owned(meta, 0o755) and not meta['xattrs'], 'Control parent: ' + str(parent)
        typed[rel] = now
    bundle_roots = ('usr/share/aresos/chrome',) if extension_files is not None else ()
    for top in (*CONTROL_ROOTS, *bundle_roots):
        actual = {top, *(p.relative_to(root).as_posix() for p in (root / top).rglob('*'))}
        assert actual == {p for p in typed if p == top or p.startswith(top + '/')}, 'Control extra or missing paths: ' + top
    for path, target in record['links'].items():
        now = entry(root, path[1:])
        assert now and now['kind'] == stat.S_IFLNK and now['target'] == target and root_owned(now, 0o777) and not now['xattrs'], \
            'Control enable link: ' + path
        typed[path[1:]] = now
    now = entry(root, CONTROL_RECORD)
    assert now and now['kind'] == stat.S_IFREG and root_owned(now, 0o644) and not now['xattrs'], 'Control manifest metadata'
    typed[CONTROL_RECORD] = now
    return typed


def rpm_files(output):
    """{image path: [record, ...]} from RPM_FILE_FORMAT's output; a line it cannot read stops."""
    files = {}
    for line in output.splitlines():
        fields = line.split('\t')
        assert len(fields) == len(RPM_FILE_FIELDS) and fields[0].startswith('/') \
            and all(fields[i].isdigit() for i in (3, 4, 9)), 'STOP: unreadable rpm file record: ' + repr(line[:300])
        record = dict(zip(RPM_FILE_FIELDS, fields))
        for key in ('flags', 'size', 'mode'):
            record[key] = int(record[key])
        files.setdefault(record.pop('path')[1:], []).append(record)
    return files


def rpm_file_matches(records, after, *, allowed_special_mode=0):
    """Verify non-ghost RPM records against the mounted image inventory."""
    if not records or after is None or after['uid'] or after['gid'] or after['xattrs'] \
            or after['kind'] not in (stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK):
        return False
    if after['kind'] != stat.S_IFLNK and after['mode'] & (0o7022 & ~allowed_special_mode):
        return False
    for record in records:
        if record['flags'] & RPMFILE_GHOST or (record['user'], record['group']) != ('root', 'root') \
                or record['caps'] not in ('', '(none)') or record['mode'] != after['kind'] | after['mode']:
            return False
        if after['kind'] == stat.S_IFREG and (record['algorithm'], record['digest'], record['size']) \
                != (RPM_SHA256, after['sha256'], after['bytes']):
            return False
        if after['kind'] == stat.S_IFLNK and record['target'] != after['target']:
            return False
    return True


def jar_pin_only(before, after):
    """True when two desktop locks differ in nothing but the AresOS jar's pinned SHA-256 (brief 42, A.2)."""
    def without_pin(raw):
        try:
            lock = json.loads(raw)
            jar, = [mod for mod in lock['mods'] if mod.get('file') == 'aresos.jar' and 'url' not in mod]
        except (TypeError, ValueError, KeyError, AttributeError):
            return None
        jar.pop('sha256', None)
        return lock
    old = without_pin(before)
    return old is not None and old == without_pin(after)


# The cut's fix to build.sh (2026-11-19, review 11): the Control install's Python rewrote the base's bytecode as root
# (dry run 5, 44514249982), and runuser could not open a session in the build container (dry run 6, 44524016073).
# Exactly these line replacements, each line once, and nothing else; the fix reaches main when this branch merges back.
CUT_BYTECODE_FIX = (
    ('        env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME=/tmp/ares-control /usr/bin/python3 -I -m pip install --quiet \\\n',
     '        # -B on every Python run here: the base\'s own bytecode (pip, the standard library) is timestamp-checked\n'
     '        # against sources whose mtime is 0, so an import as root would rewrite it (R28\'s fifth dry run, 353 files).\n'
     '        env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME=/tmp/ares-control /usr/bin/python3 -I -B -m pip install --quiet \\\n'),
    ('        env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3 -I -m compileall -q \\\n',
     '        # compileall writes the vendor tree\'s bytecode explicitly; -B only stops its own imports\' caches.\n'
     '        env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3 -I -B -m compileall -q \\\n'),
    ('    python3 - "$os_dir" "$control_dir" "$dest" $report <<\'PY\'\n',
     '    python3 -B - "$os_dir" "$control_dir" "$dest" $report <<\'PY\'\n'),
    ('    /usr/bin/aresos --help > /tmp/ares-control/help.txt\n',
     '    # As an ordinary user, as he runs it: its Python (-I -S, no -B) can then write no bytecode into /usr.\n'
     '    # setpriv, not runuser: no PAM session, which the build container refuses (dry run 6, 44524016073).\n'
     '    setpriv --reuid=nobody --regid=nobody --clear-groups -- /usr/bin/aresos --help > /tmp/ares-control/help.txt\n'),
    ('    env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3 -I - "$control_dir" <<\'PY\'\n',
     '    env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3 -I -B - "$control_dir" <<\'PY\'\n'),
)


def cut_bytecode_fix_only(before, after):
    """True when after is before with exactly CUT_BYTECODE_FIX applied: each old line once, nothing else changed."""
    if before is None or after is None:
        return False
    try:
        text = before.decode()
    except UnicodeDecodeError:
        return False
    for old, new in CUT_BYTECODE_FIX:
        if text.count(old) != 1:
            return False
        text = text.replace(old, new)
    return text.encode() == after


# What this branch changes in the image's sources on purpose. Everything else
# must be main's at the merge base: what rides is what main has (brief 42).
BRANCH_SOURCE_CHANGES = {
    'os/minecraft/desktop.lock.json': ("the AresOS jar's pin, renewed on this branch by check_build=resolve (brief 42, A.2)",
                                       jar_pin_only),
    'os/build.sh': ("the cut's fix: the Control install's Python leaves the base's bytecode alone (review 11)",
                    cut_bytecode_fix_only),
}


def main_merge_base():
    """The commit of main this branch builds on: its merge base with origin/main (the job's checkout fetches every branch)."""
    try:
        return git('merge-base', 'HEAD', 'origin/main', text=True, stderr=subprocess.PIPE).strip()
    except subprocess.CalledProcessError:
        raise AssertionError('STOP: no merge base with origin/main: the job must fetch main (checkout fetch-depth: 0)') from None


def blob(commit, path):
    try:
        return git('show', f'{commit}:{path}', stderr=subprocess.PIPE)
    except subprocess.CalledProcessError:
        return None


def source_changes(base, head='HEAD', *, sources=IMAGE_SOURCES, exceptions=BRANCH_SOURCE_CHANGES):
    """({path: reason}, [path]): the image sources that differ between main's `base` and `head`. A change
    allowed by the profile's exceptions is listed with its reason."""
    names = git('diff', '-z', '--name-only', '--no-renames', base, head, '--', *sources, text=True).split('\0')
    allowed, differing = {}, []
    for path in sorted(name for name in names if name):
        reason, allows = exceptions.get(path, (None, None))
        # Equal JSON bytes cannot explain changing a regular file into a link or making it executable.
        old_entry = git('ls-tree', base, '--', path, text=True).split()[:2]
        new_entry = git('ls-tree', head, '--', path, text=True).split()[:2]
        if allows and old_entry == new_entry == ['100644', 'blob'] and allows(blob(base, path), blob(head, path)):
            allowed[path] = reason
        else:
            differing.append(path)
    return allowed, differing


def file_sha256(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def minecraft_pins(lock, lock_path='os/minecraft/desktop.lock.json'):
    """{image path: (sha256, size or None, reason)} for each input build.sh installs from os/minecraft/desktop.lock.json."""
    pins = {}
    for library in lock['fabric_loader']['libraries']:
        _, artifact, version = library['name'].split(':')
        pins[f'{MINECRAFT}/libraries/{artifact}-{version}.jar'] = (
            library['sha256'], library.get('size'), f"package 23: Fabric Loader library {library['name']} from its pin")
    for mod in lock['mods']:
        if 'url' in mod:
            reason = f"package 23: {mod['name']} {mod['version']} from its pin"
        else:
            # A release build accepts only the jar equal to its pin (build.sh configure).
            reason = 'package 23: the AresOS mod jar, built from this commit and equal to its pin'
        pins[f"{MINECRAFT}/mods/{mod['file']}"] = (mod['sha256'], mod.get('size'), reason)
    for component in lock['components']:
        pins[f"{MINECRAFT}/patches/{component['file']}"] = (
            component['sha256'], component.get('size'), f"package 23: Prism's {component['uid']} {component['version']} metadata from its pin")
    pins[f'{MINECRAFT}/desktop.lock.json'] = (file_sha256(lock_path), None, "package 23: the desktop's lock, os/minecraft/desktop.lock.json")
    return pins


GVDB_NONE = 0xffffffff


def gvdb_entries(data):
    """Every value in a little-endian GVDB file (glib's gschemas.compiled), by its full name.

    A nested hash table ('H') adds its name and '/' to its items' names; a
    value ('v') is its serialised GVariant bytes; a list ('L') becomes the
    sorted names of its children, one per line. Malformed data raises ValueError.
    """
    if data[:8] != b'GVariant' or len(data) < 24:
        raise ValueError('not a little-endian GVDB file')
    _, _, start, end = struct.unpack_from('<IIII', data, 8)
    entries = {}

    def table(start, end, prefix):
        if not 0 <= start <= end <= len(data) or end - start < 8:
            raise ValueError('GVDB table outside the file')
        bloom, buckets = struct.unpack_from('<II', data, start)
        first = start + 8 + 4 * (bloom & ((1 << 27) - 1)) + 4 * buckets
        count, rest = divmod(end - first, 24)
        if count < 0 or rest:
            raise ValueError('GVDB table has a partial item')
        items = [struct.unpack_from('<IIIHccII', data, first + 24 * i) for i in range(count)]
        names = {}

        def name(index, depth=0):
            if index not in names:
                if index >= count or depth > count:
                    raise ValueError('GVDB item parent outside its table')
                _, parent, key, size, *_ = items[index]
                if key + size > len(data):
                    raise ValueError('GVDB key outside the file')
                own = data[key:key + size].decode()
                names[index] = (name(parent, depth + 1) if parent != GVDB_NONE else '') + own
            return names[index]

        for index, (_, _, _, _, kind, _, value_start, value_end) in enumerate(items):
            full = prefix + name(index)
            if not value_start <= value_end <= len(data):
                raise ValueError('GVDB value outside the file')
            if kind == b'v':
                entries[full] = data[value_start:value_end]
            elif kind == b'H':
                table(value_start, value_end, full + '/')
            elif kind == b'L':
                children = struct.unpack_from(f'<{(value_end - value_start) // 4}I', data, value_start)
                entries[full + '/'] = '\n'.join(sorted(name(child) for child in children)).encode()
            elif kind == b'\0' and value_start == value_end == 0:
                # A name without a value: glib-compile-schemas writes the root of a schema without keys this way.
                entries[full + '/'] = b''
            else:
                raise ValueError(f'unknown GVDB item type {kind!r}')
    table(start, end, '')
    return entries


GV_FIXED = {'b': (1, '?'), 'y': (1, 'B'), 'n': (2, 'h'), 'q': (2, 'H'), 'i': (4, 'i'), 'u': (4, 'I'),
            'h': (4, 'i'), 'x': (8, 'q'), 't': (8, 'Q'), 'd': (8, 'd')}


def gv_type(signature, at=0):
    """The one complete type at `at` in a GVariant type string, and the index after it."""
    code = signature[at]
    if code in GV_FIXED or code in 'sogv':
        return code, at + 1
    if code in 'am':
        _, end = gv_type(signature, at + 1)
        return signature[at:end], end
    if code in '({':
        close, end = ')' if code == '(' else '}', at + 1
        while signature[end] != close:
            _, end = gv_type(signature, end)
        return signature[at:end + 1], end + 1
    raise ValueError('unknown GVariant type ' + signature)


def gv_members(signature):
    members, at = [], 1
    while at < len(signature) - 1:
        member, at = gv_type(signature, at)
        members.append(member)
    return members


def gv_align(signature):
    if signature in GV_FIXED:
        return GV_FIXED[signature][0]
    if signature in 'sog':
        return 1
    if signature == 'v':
        return 8
    if signature[0] in 'am':
        return gv_align(signature[1:])
    return max([gv_align(member) for member in gv_members(signature)], default=1)


def gv_fixed(signature):
    """The fixed size of a type, or None when its size varies."""
    if signature in GV_FIXED:
        return GV_FIXED[signature][0]
    if signature in 'sogv' or signature[0] in 'am':
        return None
    size = 0
    for member in gv_members(signature):
        member_size = gv_fixed(member)
        if member_size is None:
            return None
        size = -(-size // gv_align(member)) * gv_align(member) + member_size
    alignment = gv_align(signature)
    return max(1, -(-size // alignment) * alignment)


def gv_offset_size(size):
    return 0 if size == 0 else 1 if size <= 0xff else 2 if size <= 0xffff else 4 if size <= 0xffffffff else 8


def gvariant(signature, data):
    """Decode serialised GVariant bytes (normal form, little-endian) of one type.

    Strings are str, variants (type, value), maybes None or [value], arrays
    lists, tuples and dictionary entries tuples. Malformed data raises ValueError.
    """
    if signature in GV_FIXED:
        size, code = GV_FIXED[signature]
        if len(data) != size:
            raise ValueError(f'{signature} needs {size} bytes, got {len(data)}')
        return struct.unpack('<' + code, data)[0]
    if signature in 'sog':
        if not data or data[-1] != 0 or 0 in data[:-1]:
            raise ValueError('malformed GVariant string')
        return data[:-1].decode()
    if signature == 'v':
        split = data.rindex(b'\0')
        inner = data[split + 1:].decode()
        if not inner or gv_type(inner)[1] != len(inner):
            raise ValueError('malformed variant type ' + inner)
        return (inner, gvariant(inner, data[:split]))
    if signature[0] == 'm':
        member = signature[1:]
        if not data:
            return None
        return [gvariant(member, data if gv_fixed(member) is not None else data[:-1])]
    if signature[0] == 'a':
        member, size = signature[1:], gv_fixed(signature[1:])
        if size is not None:
            if len(data) % size:
                raise ValueError('array of fixed members has a partial member')
            return [gvariant(member, data[at:at + size]) for at in range(0, len(data), size)]
        if not data:
            return []
        width = gv_offset_size(len(data))
        table = int.from_bytes(data[-width:], 'little')
        count, rest = divmod(len(data) - table, width)
        if rest or table > len(data):
            raise ValueError('malformed array framing')
        values, start, alignment = [], 0, gv_align(member)
        for index in range(count):
            end = int.from_bytes(data[table + index * width:table + (index + 1) * width], 'little')
            start = -(-start // alignment) * alignment
            if not start <= end <= table:
                raise ValueError('malformed array member offset')
            values.append(gvariant(member, data[start:end]))
            start = end
        return values
    if signature[0] in '({':
        members = gv_members(signature)
        if gv_fixed(signature) is not None and len(data) != gv_fixed(signature):
            raise ValueError('fixed tuple of the wrong size')
        width, used, position, values = gv_offset_size(len(data)), 0, 0, []
        for index, member in enumerate(members):
            start = -(-position // gv_align(member)) * gv_align(member)
            size = gv_fixed(member)
            if size is not None:
                end = start + size
            elif index == len(members) - 1:
                end = len(data) - width * used
            else:
                used += 1
                end = int.from_bytes(data[len(data) - width * used:len(data) - width * (used - 1)], 'little')
            if not start <= end <= len(data):
                raise ValueError('malformed tuple member offset')
            values.append(gvariant(member, data[start:end]))
            position = end
        return tuple(values)
    raise ValueError('unknown GVariant type ' + signature)


def gv_text(signature, value):
    """GVariant text, as g_variant_print writes it without type annotations (doubles in Python's shortest form)."""
    if signature == 'b':
        return 'true' if value else 'false'
    if signature == 'y':
        return f'0x{value:02x}'
    if signature in GV_FIXED:
        return repr(value)
    if signature in 'sog':
        return "'" + value.replace('\\', '\\\\').replace("'", "\\'") + "'"
    if signature == 'v':
        return '<' + gv_text(*value) + '>'
    if signature[0] == 'm':
        return 'nothing' if value is None else 'just ' + gv_text(signature[1:], value[0])
    if signature.startswith('a{'):
        key, item = gv_members(signature[1:])
        return '{' + ', '.join(f'{gv_text(key, k)}: {gv_text(item, v)}' for k, v in value) + '}'
    if signature[0] == 'a':
        return '[' + ', '.join(gv_text(signature[1:], item) for item in value) + ']'
    members = gv_members(signature)
    return '(' + ', '.join(gv_text(m, v) for m, v in zip(members, value)) + (',' if len(members) == 1 else '') + ')'


def schema_key(raw):
    """A compiled key: (default as text, {extension code: value as text}), the per-desktop
    overrides ('d') as {desktop: value as text}."""
    signature, value = gvariant('v', raw)
    if signature[0] != '(':
        return gv_text(signature, value), {}
    members = gv_members(signature)
    extensions = {}
    for member, item in zip(members[1:], value[1:]):
        inner = gv_members(member)
        if len(inner) != 2 or inner[0] != 'y':
            raise ValueError('unknown schema key extension ' + member)
        code = chr(item[0])
        if code == 'd':
            extensions[code] = {desktop: gv_text(*override) for desktop, override in item[1]}
        else:
            extensions[code] = gv_text(inner[1], item[1])
    return gv_text(members[0], value[0]), extensions


def schema_overrides(text):
    """{(schema, key): [(desktop or '', value text)]} from a gschema override file."""
    settings, group = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('[') and line.endswith(']'):
            schema, _, desktop = line[1:-1].partition(':')
            group = (schema.strip(), desktop.strip())
            continue
        if group is None or '=' not in line:
            raise ValueError('malformed override line: ' + line)
        key, _, value = line.partition('=')
        settings.setdefault((group[0], key.strip()), []).append((group[1], value.strip()))
    return settings


def schema_changes(old, new, override):
    """Every compiled key that differs between two gschemas.compiled files, as rows.

    None unless each difference is a key the override file sets, its default
    and other extensions unchanged except what the override sets (a desktop's
    value, or the default itself for a group without a desktop), and every key
    of the override carries exactly the override's value in the new file.
    """
    settings = schema_overrides(override)
    before, after = gvdb_entries(old), gvdb_entries(new)
    for (schema, key), values in settings.items():
        if schema + '/' + key not in after:
            return None
        default, extensions = schema_key(after[schema + '/' + key])
        for desktop, value in values:
            if (extensions.get('d', {}).get(desktop) if desktop else default) != value:
                return None
    rows = []
    for name in sorted(before.keys() | after.keys()):
        if before.get(name) == after.get(name):
            continue
        schema, _, key = name.rpartition('/')
        if (schema, key) not in settings or name not in before or name not in after:
            return None
        (old_default, old_extensions), (new_default, new_extensions) = schema_key(before[name]), schema_key(after[name])
        values = settings[(schema, key)]
        desktops = dict(old_extensions.get('d', {}), **{desktop: value for desktop, value in values if desktop})
        defaults = [value for desktop, value in values if not desktop]
        if new_default != (defaults[-1] if defaults else old_default) or new_extensions.get('d', {}) != desktops:
            return None
        if {k: v for k, v in old_extensions.items() if k != 'd'} != {k: v for k, v in new_extensions.items() if k != 'd'}:
            return None
        rows.append(dict(schema=schema, key=key, before=gv_text(*gvariant('v', before[name])),
                         after=gv_text(*gvariant('v', after[name]))))
    return rows


def font_cache(data, layout='le64'):
    """(version, font folder) of a little-endian fontconfig cache file in one of FONT_CACHE_LAYOUTS; ValueError otherwise."""
    header, size_of_header = FONT_CACHE_LAYOUTS[layout]
    if len(data) < size_of_header:
        raise ValueError('too short for a fontconfig cache')
    magic, version, size, offset = struct.unpack_from(header, data, 0)
    if magic != FONT_CACHE_MAGIC or size != len(data) or not size_of_header <= offset < len(data):
        raise ValueError('not a fontconfig cache')
    end = data.find(b'\0', offset)
    if end < 0:
        raise ValueError('fontconfig cache folder name has no end')
    folder = data[offset:end].decode()
    if not folder.startswith('/'):
        raise ValueError('fontconfig cache folder is not absolute')
    return version, folder


def audit_changes(old, new, dropin, addition=None):
    """The units whose sources differ between two updater audits (os/tests/audit.py's JSON), as rows.

    None unless both list the same units in sorted order, every field but
    `sources` is equal (so no state, command or "suspicious" verdict changed),
    and each changed unit keeps its old sources in order and gains only paths
    for which dropin(scope, unit, path) is true. When supplied, `addition` is
    one required new unit row or a list of such rows; every other row must still match.
    """
    try:
        before, after = json.loads(old), json.loads(new)
    except (TypeError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(before, list) or not isinstance(after, list):
        return None
    for units in (before, after):
        if not all(isinstance(unit, dict) and isinstance(unit.get('scope'), str)
                   and isinstance(unit.get('name'), str) for unit in units):
            return None
        keys = [(unit['scope'], unit['name']) for unit in units]
        if keys != sorted(set(keys)):
            return None
    rows = []
    additions = [addition] if isinstance(addition, dict) else addition or []
    for addition in additions:
        key = (addition['scope'], addition['name'])
        added = [unit for unit in after if (unit['scope'], unit['name']) == key]
        # Compare JSON types too: suspicious: 0 is not the reviewed false verdict.
        if any((unit['scope'], unit['name']) == key for unit in before) or len(added) != 1 \
                or json.dumps(added[0], sort_keys=True) != json.dumps(addition, sort_keys=True):
            return None
        after = [unit for unit in after if (unit['scope'], unit['name']) != key]
        rows.append(dict(scope=addition['scope'], unit=addition['name'], added=addition['sources'], change='added unit'))
    if len(before) != len(after):
        return None
    for unit_before, unit_after in zip(before, after):
        if not isinstance(unit_before, dict) or not isinstance(unit_after, dict) \
                or unit_before.keys() != unit_after.keys() or not {'scope', 'name', 'sources'} <= unit_before.keys() \
                or not isinstance(unit_before['sources'], list) or not isinstance(unit_after['sources'], list):
            return None
        if any(unit_before[key] != unit_after[key] for key in unit_before if key != 'sources'):
            return None
        old_sources, new_sources = unit_before['sources'], unit_after['sources']
        if old_sources == new_sources:
            continue
        added, kept = [], 0
        for source in new_sources:
            if kept < len(old_sources) and source == old_sources[kept]:
                kept += 1
            else:
                added.append(source)
        if kept != len(old_sources) or not all(isinstance(path, str) and dropin(unit_after['scope'], unit_after['name'], path)
                                               for path in added):
            return None
        rows.append(dict(scope=unit_after['scope'], unit=unit_after['name'], added=added))
    return rows


def alternatives_admin(raw, *, require_no_family=False):
    """An alternatives record with each choice's own master/slave targets, or None when malformed.

    The file names the master link, then pairs of slave name and link up to an
    empty line, then each alternative: its target, its priority (after an
    optional @family@) and its slave targets (empty when missing). Java has no
    init-script suffix on its priority; unexpected suffixes fail closed.
    """
    try:
        lines = raw.decode().split('\n')
    except UnicodeDecodeError:
        return None
    def absolute(path):
        return path.startswith('/') and not path.startswith('//') and posixpath.normpath(path) == path and path != '/'

    if len(lines) < 4 or lines[-1] != '' or lines[0] not in ('auto', 'manual') or not absolute(lines[1]):
        return None
    lines.pop()  # the final newline, not an absent slave target
    links, slaves, at = {lines[1]: None}, [], 2
    while at < len(lines) and lines[at]:
        if at + 1 >= len(lines) or not re.fullmatch(r'[\w.+-]+', lines[at]) or lines[at] in slaves \
                or not absolute(lines[at + 1]) or lines[at + 1] in links:
            return None
        links[lines[at + 1]] = lines[at]
        slaves.append(lines[at])
        at += 2
    if at >= len(lines) or lines[at]:
        return None
    choices, at, masters = [], at + 1, set()
    while at < len(lines):
        end = at + 2 + len(slaves)
        if end > len(lines) or not absolute(lines[at]) or lines[at] in masters:
            return None
        priority = re.fullmatch(r'(?:@([^@/]+)@)?(-?[0-9]+)', lines[at + 1])
        if not priority or (require_no_family and priority.group(1) is not None):
            return None
        targets = dict(zip([None, *slaves], [lines[at], *lines[at + 2:end]]))
        if any(target and not absolute(target) for target in targets.values()):
            return None
        masters.add(lines[at])
        choices.append(dict(priority=int(priority.group(2)), targets=targets))
        at = end
    return dict(mode=lines[0], links=links, choices=choices) if choices else None


def reviewed_alternatives(packages):
    """Repo-reviewed scriptlet effects, bound to the source RPM pin, never to the image's records."""
    manifest = json.loads(pathlib.Path(ALTERNATIVES_MANIFEST_28).read_text())
    locked = json.loads(pathlib.Path('os/packages.lock.json').read_text())['packages']
    assert manifest['package'] in locked and manifest['package']['nevra'] in packages['new'], \
        'STOP: release 28 alternatives manifest does not match the locked and installed Java package; review its scriptlets'
    return manifest['groups']


def crown_digest(folder):
    """os/ci/image-checks.sh's Ares-Crown checksum: each file's SHA-256 and name, by name, hashed again."""
    files = sorted(pathlib.Path(folder).iterdir(), key=lambda path: path.name)
    return hashlib.sha256('\n'.join(f'{file_sha256(path)}  {path.name}' for path in files).encode()).hexdigest()


def crown_pin(checks='os/ci/image-checks.sh'):
    pins = re.findall(r"assert crown == '([0-9a-f]{64})'", pathlib.Path(checks).read_text())
    assert len(pins) == 1, 'STOP: image-checks.sh must pin the Ares-Crown theme exactly once'
    return pins[0]


def rc_xml_settings(raw):
    """Each setting of a labwc rc.xml as one canonical line: a keybind, mouse or window rule, or a whole other section."""
    lines = []
    for section in ET.fromstring(raw):
        if section.tag in ('keyboard', 'mouse', 'windowRules'):
            parts = list(section)
        else:
            parts = [section]
        for part in parts:
            part.tail = None
            lines.append(section.tag + ': ' + ET.canonicalize(ET.tostring(part, encoding='unicode'), strip_text=True))
    return lines


def rc_xml_changes(old, new):
    """The rc.xml settings release 28 adds and removes (comments and layout ignored)."""
    before, after = collections.Counter(rc_xml_settings(old)), collections.Counter(rc_xml_settings(new))
    return dict(added=sorted((after - before).elements()), removed=sorted((before - after).elements()))


class Classifier28:
    """Release 28's rules: each names the merged package, pin or reviewed build step behind a difference."""

    def __init__(self, roots, packages, owned, policy):
        self.old_root, self.new_root, self.base_root = (pathlib.Path(root) for root in roots)
        self.packages, self.owned, self.policy = packages, owned, policy
        # main's commit this branch builds on (main() checks the image sources equal it): a package's commits are main's.
        self.main_base = policy['main_base']
        self.config = git_changed(PREVIOUS_SOURCE_28, 'os/config')
        lock = json.loads(pathlib.Path('os/minecraft/desktop.lock.json').read_text())
        self.pins = minecraft_pins(lock)
        self.mod_pin = next(mod['sha256'] for mod in lock['mods'] if mod['file'] == 'aresos.jar' and 'url' not in mod)
        self.prism_pin = lock['prism']['sha256']
        self.origins, self.prism, self.groups = {}, None, None
        self.expected_alternatives = reviewed_alternatives(packages)
        self.schema_rebuild = None
        self.schema_rows, self.font_caches, self.updater_rows = None, [], None
        self.control, self.control_error = None, None

    def read(self, which, rel):
        root = {'old': self.old_root, 'new': self.new_root, 'base': self.base_root}[which]
        path = root / rel
        return path.read_bytes() if path.is_file() and not path.is_symlink() else None

    def classify(self, rel, before, after):
        """Return (rule, reason) or None when nothing explains the difference."""
        for rule in (self.control_rule, self.config_rule, self.manifest_rule, self.minecraft_rule, self.prism_rule,
                     self.alternatives_rule, self.build_rule, self.package_rule, self.generated_rule):
            found = rule(rel, before, after)
            if found:
                return found
        return None

    def origin(self, rel):
        """The packages whose commits on main since release 27 changed os/config/<rel>: '23 (#36)', from each commit's subject."""
        if rel not in self.origins:
            subjects = git('log', '--no-merges', '--reverse', '--format=%s', PREVIOUS_SOURCE_28 + '..' + self.main_base, '--',
                           'os/config/' + rel, text=True).splitlines()
            labels = []
            for subject in subjects:
                number = re.search(r'\(#([0-9]+)\)\s*$', subject)
                label = subject.split(':', 1)[0].strip() + (f' (#{number.group(1)})' if number else '')
                if label not in labels:
                    labels.append(label)
            self.origins[rel] = labels
        return self.origins[rel]

    def config_rule(self, rel, before, after):
        if rel not in self.config:
            # A new folder that holds new os/config files.
            if before is None and after and after['kind'] == stat.S_IFDIR and root_owned(after, 0o755) \
                    and not after['xattrs'] and any(c.startswith(rel + '/') for c in self.config) \
                    and pathlib.Path('os/config', rel).is_dir() and self.origin(rel):
                return ('config', 'new folder of os/config files from ' + ', '.join(self.origin(rel)))
            return None
        source = pathlib.Path('os/config') / rel
        if not source.is_file() or source.is_symlink() or after is None or after['kind'] != stat.S_IFREG:
            return None  # removed from os/config: release 28 must not carry it
        mode = CONFIG_MODES.get(rel, 0o755 if os.access(source, os.X_OK) or rel in self.policy['executables'] else 0o644)
        if after['sha256'] != file_sha256(source) or not root_owned(after, mode):
            return None
        if after['xattrs'] != (before['xattrs'] if before else {}) or not self.origin(rel):
            return None
        what = 'os/config file new' if before is None else 'os/config file changed'
        return ('config', f'{what} since release 27, bytes equal the source; from ' + ', '.join(self.origin(rel)))

    def control_entries(self):
        if self.control is None:
            try:
                self.control = control_inventory(self.new_root, os.environ['GITHUB_SHA'])
            except (AssertionError, ValueError, KeyError, TypeError, OSError) as error:
                self.control, self.control_error = {}, str(error)
        return self.control

    def control_rule(self, rel, before, after):
        expected = self.control_entries().get(rel)
        if before is None and after is not None and expected == after:
            return ('control', 'package 18c Part A (#58), with merged Control fixes: exact install map and locked vendor record')
        return None

    def prism_files(self):
        """The pinned regular-file list, only when the *whole typed bundle* equals its pinned archive."""
        if self.prism is None:
            listed, raw = {}, self.read('new', PRISM_FILES)
            for line in (raw or b'').decode().splitlines():
                found = re.fullmatch(r'([0-9a-f]{64})  /(usr/lib/prismlauncher/.+)', line)
                if not found or found.group(2) in listed:
                    listed = None
                    break
                listed[found.group(2)] = found.group(1)
            inventory = self.policy['inventory']
            typed = {rel: value for rel, value in inventory.items() if rel == PRISM or rel.startswith(PRISM + '/')}
            actual = {rel: value['sha256'] for rel, value in typed.items() if value['kind'] == stat.S_IFREG}
            pinned = raw and hashlib.sha256(raw).hexdigest() == PRISM_FILE_LISTS.get(self.prism_pin)
            self.prism = listed if pinned and listed and listed == actual and typed == self.policy['prism_inventory'] else False
        return self.prism or None

    def manifest_rule(self, rel, before, after):
        folder = 'usr/share/aresos/manifest/'
        if not rel.startswith(folder) or after is None or after['kind'] != stat.S_IFREG or not root_owned(after, 0o644):
            return None
        name, data = rel[len(folder):], self.read('new', rel)
        if name == 'packages.lock.json' and json.loads(data) == json.loads(pathlib.Path('os/packages.lock.json').read_text()):
            return ('manifest', 'package lock (package 23: Java 25 and its three dependencies)')
        if name == 'packages.txt' and data.decode().splitlines() == sorted(self.packages['new']):
            return ('manifest', 'installed package list (package 23: Java 25 and its three dependencies)')
        if name == 'prism-files.sha256' and before is None and self.prism_files():
            return ('manifest', "package 23: Prism's bundled files with their SHA-256, exactly the files in usr/lib/prismlauncher")
        if name == 'aresos-mod.json' and before is None and json.loads(data) == dict(
                sha256=self.mod_pin, source_revision=os.environ['GITHUB_SHA'], pinned_sha256=self.mod_pin):
            return ('manifest', "package 23: the mod jar's record: its pin, built from this commit")
        if name == 'updaters.json' and before is not None and before['kind'] == stat.S_IFREG:
            # build.sh's last step runs the updater audit over the image's units.
            rows = self.audit_rows()
            if rows:
                for row in rows:
                    row['from'] = list(dict.fromkeys(label for path in row['added']
                        for label in (['18c Part A (#58)'] if path == '/' + CONTROL_UNIT else self.origin(path[1:]))))
                self.updater_rows = rows
                return ('manifest', 'updater audit output: only the reviewed new unit and new os/config drop-ins: ' + '; '.join(
                    f"{row['unit']} from {', '.join(row['from'])}" for row in rows))
        return None

    def console_keymap_added(self):
        """Package 50's merged unit, new in the image with its exact source bytes and metadata."""
        before, after = entry(self.old_root, CONSOLE_KEYMAP_UNIT), entry(self.new_root, CONSOLE_KEYMAP_UNIT)
        return before is None and CONSOLE_KEYMAP_ORIGIN in self.origin(CONSOLE_KEYMAP_UNIT) \
            and self.config_rule(CONSOLE_KEYMAP_UNIT, before, after) is not None

    def audit_rows(self):
        additions = []
        if entry(self.new_root, CONTROL_UNIT) is not None:
            if not self.control_entries():
                return None
            additions.append(CONTROL_AUDIT)
        if entry(self.new_root, CONSOLE_KEYMAP_UNIT) is not None:
            if not self.console_keymap_added():
                return None
            additions.append(CONSOLE_KEYMAP_AUDIT)
        rel = 'usr/share/aresos/manifest/updaters.json'
        return audit_changes(self.read('old', rel), self.read('new', rel), self.audit_dropin, additions)

    def audit_dropin(self, scope, unit, path):
        """True for a drop-in of `unit` that a merged package added to os/config since release 27, in the image as its source."""
        names = [unit]
        if '@' in unit and '@.' not in unit:
            names.append(unit.split('@', 1)[0] + '@.' + unit.rsplit('.', 1)[1])  # the template, as the audit reads it
        rel = path[1:] if path.startswith('/') else ''
        folder, _, file = rel.rpartition('/')
        if posixpath.normpath(rel) != rel or not file.endswith('.conf') \
                or folder not in {f'{prefix}{scope}/{name}.d' for prefix in AUDIT_UNIT_FOLDERS for name in names}:
            return False
        source, now = pathlib.Path('os/config') / rel, entry(self.new_root, rel)
        return rel in self.config and entry(self.old_root, rel) is None and source.is_file() and not source.is_symlink() \
            and now is not None and now['kind'] == stat.S_IFREG and now['sha256'] == file_sha256(source) and bool(self.origin(rel))

    def minecraft_rule(self, rel, before, after):
        if rel != MINECRAFT and not rel.startswith(MINECRAFT + '/'):
            return None
        if before is not None or after is None or after['xattrs']:
            return None
        if after['kind'] == stat.S_IFDIR:
            if rel[len(MINECRAFT):].lstrip('/') in ('', 'libraries', 'mods', 'patches') and root_owned(after, 0o755):
                return ('build', "package 23: folder of the desktop's pinned Minecraft inputs")
            return None
        pin = self.pins.get(rel)
        if pin and after['kind'] == stat.S_IFREG and root_owned(after, 0o644) and after['sha256'] == pin[0] \
                and pin[1] in (None, after['bytes']):
            return ('build', pin[2])
        return None

    def prism_rule(self, rel, before, after):
        if rel == PRISM_COMMAND[0]:
            if before is None and after and after['kind'] == stat.S_IFLNK and after['target'] == PRISM_COMMAND[1] \
                    and root_owned(after, 0o777) and not after['xattrs'] and self.prism_files():
                return ('build', "package 23: the prismlauncher command, a link into Prism's bundle")
            return None
        if rel != PRISM and not rel.startswith(PRISM + '/'):
            return None
        if before is not None or after is None or after['uid'] or after['gid'] or after['xattrs']:
            return None
        files = self.prism_files()
        if files and after == self.policy['prism_inventory'].get(rel):
            return ('build', "package 23: path of Prism's pinned bundle, including its type, mode, target and bytes")
        return None

    def alternatives(self, *, existing=False):
        """{group: (public links, selected targets)} matching the independent reviewed mapping.

        Check both links of every chain, including paths absent from both image inventories.
        Auto mode must select a complete choice of the highest priority.
        """
        if self.groups is None:
            self.groups = self.alternatives_at(self.new_root, self.expected_alternatives, existing=existing)
        return self.groups

    def alternatives_at(self, root, expected_groups, *, existing, require_auto=False, require_no_family=False):
        def link_matches(rel, target):
            value = entry(root, rel)
            return exact_link(value, target) if target else value is None

        groups = {}
        folder = root / ALTERNATIVES_ADMIN
        for path in sorted(folder.iterdir()) if folder.is_dir() else ():
            rel = ALTERNATIVES_ADMIN + path.name
            expected = expected_groups.get(path.name)
            if not expected or (not existing and entry(self.old_root, rel) is not None) \
                    or not plain_file(entry(root, rel), 0o644):
                continue
            parsed = alternatives_admin(path.read_bytes(), require_no_family=require_no_family)
            if not parsed or (require_auto and parsed['mode'] != 'auto') or path.name in parsed['links'].values() or any(
                    not self.alternative_payload(target, existing, root) for choice in parsed['choices']
                    for target in choice['targets'].values() if target):
                continue
            links = {public: name or path.name for public, name in parsed['links'].items()}
            choices = [dict(priority=choice['priority'], targets={name or path.name: target
                       for name, target in choice['targets'].items()}) for choice in parsed['choices']]
            if links != expected['links'] or sorted(choices, key=lambda choice: choice['targets'][path.name]) \
                    != sorted(expected['choices'], key=lambda choice: choice['targets'][path.name]):
                continue
            priority = max(choice['priority'] for choice in parsed['choices'])
            for choice in choices:
                if parsed['mode'] == 'auto' and choice['priority'] != priority:
                    continue
                targets = choice['targets']
                if all(link_matches(ALTERNATIVES + name, target) for name, target in targets.items()) and all(
                        link_matches(public.lstrip('/'), '/' + ALTERNATIVES + name if targets[name] else '')
                        for public, name in links.items()):
                    groups[path.name] = (links, targets)
                    break
        return groups

    def alternative_payload(self, target, existing, root):
        if not existing:
            return target in self.owned['new']
        row = entry(root, target[1:])
        return row is not None and row['kind'] in (stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK)

    def alternatives_rule(self, rel, before, after):
        if rel.startswith(ALTERNATIVES_ADMIN):
            if before is None and after and after['kind'] == stat.S_IFREG and root_owned(after, 0o644) \
                    and not after['xattrs'] and rel[len(ALTERNATIVES_ADMIN):] in self.alternatives():
                return ('package', 'package 23: alternatives record and complete link chains match the reviewed RPM mapping')
            return None
        targets = {name: target for _, group_targets in self.alternatives().values() for name, target in group_targets.items()}
        if rel.startswith(ALTERNATIVES):
            if before is None and after and after['kind'] == stat.S_IFLNK and root_owned(after, 0o777) \
                    and not after['xattrs'] and after['target'] == targets.get(rel[len(ALTERNATIVES):]):
                return ('package', 'package 23: alternatives link to a file of an added package')
            return None
        links = {link: name or group for group, (group_links, _) in self.alternatives().items()
                 for link, name in group_links.items()}
        if '/' + rel in links:
            name = links['/' + rel]
            if before is None and after and after['kind'] == stat.S_IFLNK and root_owned(after, 0o777) \
                    and not after['xattrs'] and after['target'] == '/' + ALTERNATIVES + name and targets.get(name):
                return ('package', f'package 23: the {name} command or file, through its alternatives link')
        return None

    def build_rule(self, rel, before, after):
        if rel == CONSOLE_KEYMAP_LINK[0]:
            if before is None and after and after['kind'] == stat.S_IFLNK and after['target'] == CONSOLE_KEYMAP_LINK[1] \
                    and root_owned(after, 0o777) and not after['xattrs'] and self.console_keymap_added():
                return ('build', 'package 50: systemctl enable console keymap link; from ' + ', '.join(self.origin(CONSOLE_KEYMAP_UNIT)))
            return None
        if rel == DESKTOP_COMMAND[0]:
            if before is None and after and after['kind'] == stat.S_IFLNK and after['target'] == DESKTOP_COMMAND[1] \
                    and root_owned(after, 0o777):
                return ('build', "package 23: the owner's aresos-desktop command (build.sh link)")
            return None
        if rel == SCHEMAS:
            return self.schema_rule(before, after)
        if rel.startswith(FONT_CACHES):
            return self.font_cache_rule(rel, before, after)
        if rel in CONTROL_ACCOUNTS:
            old, new = self.read('old', rel), self.read('new', rel)
            if before and after and same_meta(before, after) and before['xattrs'] == after['xattrs'] \
                    and control_accounts(rel, old, new):
                return ('build', 'package 18c Part A (#58): systemd-sysusers adds only aresos-tools UID/GID 250; creation dates may change')
            return None
        return None

    def schema_rule(self, before, after):
        if not (before and after and before['kind'] == after['kind'] == stat.S_IFREG and same_meta(before, after)
                and before['xattrs'] == after['xattrs']):
            return None
        override = pathlib.Path('os/config') / SCHEMA_OVERRIDE
        if self.read('new', SCHEMA_OVERRIDE) != override.read_bytes():
            return None
        if not self.rebuilt_schemas()['matches']:
            return None
        try:
            rows = schema_changes(self.read('old', SCHEMAS), self.read('new', SCHEMAS), override.read_text())
        except (ValueError, struct.error, UnicodeDecodeError):
            return None
        if not rows:
            return None
        self.schema_rows = rows
        return ('build', 'package 31: glib-compile-schemas compiled zz-aresos.gschema.override; only its keys changed: '
                + ', '.join(f"{row['schema']} {row['key']}" for row in rows))

    def rebuilt_schemas(self):
        if self.schema_rebuild is None:
            self.schema_rebuild = rebuild_schemas(self.policy['new_image'])
        return self.schema_rebuild

    def image_folder(self, rel, *, root=None):
        """True when rel and every parent are directories in the selected image."""
        root = self.new_root if root is None else root
        parts = rel.split('/')
        return all((place := entry(root, '/'.join(parts[:depth]))) is not None and place['kind'] == stat.S_IFDIR
                   for depth in range(1, len(parts) + 1))

    def font_folder(self, folder):
        """The kind of a cache's font folder: 'folder' when it is a folder in the image under /usr, 'link' when it is a
        link release 27 has too, unchanged, to such a folder (fc-cache caches it under the link's own name, as it does
        the base's /usr/share/fonts/noto-cjk), else None."""
        rel = folder[1:]
        if not folder.startswith('/usr/') or posixpath.normpath(folder) != folder or not self.image_folder(posixpath.dirname(rel)):
            return None
        place = entry(self.new_root, rel)
        if place is not None and place['kind'] == stat.S_IFDIR:
            return 'folder'
        if place is not None and place['kind'] == stat.S_IFLNK and place == entry(self.old_root, rel):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(folder), place['target']))
            if target.startswith('/usr/') and self.image_folder(target[1:]):
                return 'link'
        return None

    def font_cache_rule(self, rel, before, after):
        name = rel[len(FONT_CACHES):]
        found = re.fullmatch(r'([0-9a-f]{32})-(le64|le32d4)\.cache-([0-9]+)', name)
        if not found or after is None or after['kind'] != stat.S_IFREG or not root_owned(after, 0o644) or after['xattrs']:
            return None
        if before is not None and (before['kind'] != stat.S_IFREG or not root_owned(before, 0o644)):
            return None
        digest, layout, version = found.group(1), found.group(2), int(found.group(3))
        # Fedora's fc-cache runs fc-cache-32 and fc-cache-64: a folder cached in one format is cached in the other.
        other = entry(self.new_root, f"{FONT_CACHES}{digest}-{'le32d4' if layout == 'le64' else 'le64'}.cache-{version}")
        if other is None or other['kind'] != stat.S_IFREG:
            return None
        try:
            cache_version, folder = font_cache(self.read('new', rel), layout)
        except (ValueError, UnicodeDecodeError):
            return None
        if cache_version != version or hashlib.md5(folder.encode(), usedforsecurity=False).hexdigest() != digest:
            return None
        kind = self.font_folder(folder)
        if kind is None:
            return None
        self.font_caches.append(dict(path=rel, folder=folder, format=layout, folder_kind=kind,
                                     change='added' if before is None else 'rebuilt'))
        notes = (["32-bit, from fc-cache-32: Fedora's fc-cache runs both"] if layout == 'le32d4' else []) \
            + (['a new font folder'] if before is None else []) + (['a linked font folder release 27 has too'] if kind == 'link' else [])
        return ('build', 'package 23b: fc-cache --system-only --really-force rebuilt the system font cache'
                + (f" ({'; '.join(notes)})" if notes else ''))

    def package_file(self, rel, after):
        """True when the image's path is exactly what each record of it in the added packages' rpm database says:
        no %ghost, root's, its kind and mode, its link target, its size and SHA-256, no file capability; and no
        extended attribute, nothing setuid, setgid, sticky or group- or world-writable."""
        records = [record for record in self.policy['records'].get(rel, []) if not record['flags'] & RPMFILE_GHOST]
        return rpm_file_matches(records, after)

    def package_rule(self, rel, before, after):
        if after is not None and self.package_file(rel, after):
            return ('package', 'file of a package added by package 23 (Java 25 and its dependencies): owner, mode, '
                    'link target and bytes as its rpm database records them')
        if before is not None and after is None and '/' + rel in self.owned['old']:
            return ('package', 'file of a removed package')
        if rel in JAVA_MAN_FOLDERS:
            inventory = self.policy['inventory']
            if before is None and after and after['kind'] == stat.S_IFDIR and root_owned(after, 0o755) and not after['xattrs'] \
                    and any(path.startswith('/' + rel + '/') and inventory.get(path[1:], {}).get('kind') == stat.S_IFREG
                            for path in self.owned['new']):
                return ('package', "package 23: folder of java-25-openjdk-headless's man pages; its file list names only "
                        'the pages, so rpm creates the folder for them')
        return None

    def generated_rule(self, rel, before, after):
        if rel == RPM_DATABASE:
            if before and after and all(value['kind'] == stat.S_IFREG and root_owned(value, 0o644) and not value['xattrs']
                                        for value in (before, after)):
                return ('generated', 'rpm database (package list compared separately)')
            return None
        for path, reason in GENERATED_28:
            # These ten observed paths were rewritten, never added or removed. No executable, link,
            # directory or metadata change is explained by regeneration of their contents.
            mode = 0o600 if path == 'var/cache/ldconfig/aux-cache' else 0o644
            if rel == path and before and after and all(
                    value['kind'] == stat.S_IFREG and root_owned(value, mode) and not value['xattrs']
                    for value in (before, after)):
                return ('generated', reason)
        return None

    def extra(self):
        """Release 28's own evidence, and the problems it finds."""
        problems = []
        crown = crown_digest(self.new_root / CROWN) if (self.new_root / CROWN).is_dir() else None
        pin = crown_pin()
        if crown != pin:
            problems.append(f'the Ares-Crown theme in the image ({crown}) is not the one image-checks.sh pins ({pin})')
        # The converse of config_rule (review 1, N5): the diff lists what differs from release 27, so an os/config
        # change the build did not copy would never show. Each one must have arrived, and each removal too.
        missing, kept = [], []
        for rel in sorted(self.config):
            source, now = pathlib.Path('os/config') / rel, entry(self.new_root, rel)
            if source.is_file() and not source.is_symlink():
                if now is None or now['kind'] != stat.S_IFREG or now['sha256'] != file_sha256(source):
                    missing.append(rel)
            elif source.exists() or source.is_symlink():
                missing.append(rel)  # os/config holds regular files only
            elif now is not None:
                kept.append(rel)
        if missing:
            problems.append('os/config files changed since release 27 that the image lacks or holds with other bytes: '
                            + ', '.join(missing))
        if kept:
            problems.append('os/config files removed since release 27 that the image still has: ' + ', '.join(kept))
        # A path absent in both images never enters the diff. Check the independently queried RPM
        # records too, including unchanged paths shared with packages already in release 27.
        invalid = [rel for rel, records in sorted(self.policy['records'].items())
                   if any(not record['flags'] & RPMFILE_GHOST for record in records)
                   and not self.package_file(rel, self.policy['inventory'].get(rel))]
        if invalid:
            problems.append('expected RPM paths missing or different from their records: ' + ', '.join(invalid))
        if not self.prism_files():
            problems.append('Prism bundle differs from the complete typed inventory of its pinned archive')
        if not self.rebuilt_schemas()['matches']:
            problems.append('compiled schemas differ from deterministic rebuild with the image compiler and schema directory')
        invalid_groups = sorted(self.expected_alternatives.keys() - self.alternatives().keys())
        if invalid_groups:
            problems.append('alternatives groups missing or different from the reviewed mapping: ' + ', '.join(invalid_groups))
        # An unchanged audit never enters the diff: package 50's present unit still requires its new row.
        if entry(self.new_root, CONSOLE_KEYMAP_UNIT) is not None and self.audit_rows() is None:
            problems.append('package 50 updater audit row missing or different: aresos-console-keymap.service')
        if entry(self.new_root, CONTROL_UNIT) is not None and self.audit_rows() is None:
            problems.append('Control updater audit row missing or different: aresos-toold.service')
        if not self.control_entries():
            problems.append('Control install differs from this checkout or control.json: ' + str(self.control_error))
        old_rc, new_rc = self.read('old', RC_XML), self.read('new', RC_XML)
        return dict(control=dict(source_revision=os.environ.get('GITHUB_SHA'), error=self.control_error), schemas=self.schema_rows, schema_rebuild=self.rebuilt_schemas(),
                    font_caches=sorted(self.font_caches, key=lambda row: row['path']),
                    updaters=self.updater_rows,
                    alternatives={name: dict(sorted(targets.items())) for name, (_, targets) in sorted(self.alternatives().items())},
                    theme=dict(image=crown, image_checks=pin, equal=crown == pin),
                    rc_xml=rc_xml_changes(old_rc, new_rc) if old_rc and new_rc else None), problems


PREVIOUS_29 = 'os/manifest/releases/28.json'
PREVIOUS_SOURCE_29 = '7d5fbbf2c7f7c5b4d41dd707a9407e6401a4d062'
IMAGE_SOURCES_29 = IMAGE_SOURCES + ('os/labwc', 'os/gh.lock.json')
# The build.sh fix was shipped in R28 and is on main. Only the jar pin can change on this branch.
BRANCH_SOURCE_CHANGES_29 = {
    'os/minecraft/desktop.lock.json': (
        "the R29 cut renews only the AresOS jar SHA-256 from the reproduced Mod build (brief 331, item 6)",
        jar_pin_only),
}
CHMOD_0755_29 = CHMOD_0755_28  # The same configure chmod line. New scripts use their Git mode.
GTK_LAYER_29 = 'gtk4-layer-shell-1.3.0-1.fc44.x86_64'
LABWC_FEDORA_29 = 'labwc-0.9.6-1.fc44.x86_64'
LABWC_LOCK_29 = 'os/labwc/labwc.lock.json'
LABWC_STAGE_29 = 'os/labwc/stage.py'
LABWC_ELF_29 = 'os/labwc/loaded_image.py'
LABWC_INPUT_MODES_29 = {LABWC_LOCK_29: '100644', LABWC_STAGE_29: '100644', LABWC_ELF_29: '100755'}
LABWC_BINS_29 = ('/usr/bin/labnag', '/usr/bin/labwc')
LABWC_ID_DIR = 'usr/lib/.build-id'
LABWC_VARYING_SECTIONS_29 = ('.note.gnu.build-id', '.gnu_debuglink', '.gnu_debugdata')
LABWC_FEDORA_IDS_29 = {
    '/usr/bin/labnag': 'ecbdf3ff0423bb879b79912f84b3e5f06f8786fd',
    '/usr/bin/labwc': '6e61cec6435d39a5126a1ec7b1bd109152327f8b',
}
# The 60 fixed paths from 311's comparison with Fedora. Fedora's two build-ID
# links and their two parent directories complete the stock RPM's 64-path list.
LABWC_FIXED_PATHS_29 = frozenset("""
usr/bin/lab-sensible-terminal
usr/bin/labnag
usr/bin/labwc
usr/lib/.build-id
usr/share/doc/labwc
usr/share/doc/labwc/NEWS.md
usr/share/doc/labwc/README
usr/share/doc/labwc/autostart
usr/share/doc/labwc/environment
usr/share/doc/labwc/menu.xml
usr/share/doc/labwc/rc.xml
usr/share/doc/labwc/rc.xml.all
usr/share/doc/labwc/shutdown
usr/share/doc/labwc/themerc
usr/share/licenses/labwc
usr/share/licenses/labwc/LICENSE
usr/share/locale/ar/LC_MESSAGES/labwc.mo
usr/share/locale/ca/LC_MESSAGES/labwc.mo
usr/share/locale/cs/LC_MESSAGES/labwc.mo
usr/share/locale/da/LC_MESSAGES/labwc.mo
usr/share/locale/de/LC_MESSAGES/labwc.mo
usr/share/locale/el/LC_MESSAGES/labwc.mo
usr/share/locale/es/LC_MESSAGES/labwc.mo
usr/share/locale/et/LC_MESSAGES/labwc.mo
usr/share/locale/eu/LC_MESSAGES/labwc.mo
usr/share/locale/fa/LC_MESSAGES/labwc.mo
usr/share/locale/fi/LC_MESSAGES/labwc.mo
usr/share/locale/fr/LC_MESSAGES/labwc.mo
usr/share/locale/gl/LC_MESSAGES/labwc.mo
usr/share/locale/he/LC_MESSAGES/labwc.mo
usr/share/locale/hr/LC_MESSAGES/labwc.mo
usr/share/locale/hu/LC_MESSAGES/labwc.mo
usr/share/locale/id/LC_MESSAGES/labwc.mo
usr/share/locale/it/LC_MESSAGES/labwc.mo
usr/share/locale/ja/LC_MESSAGES/labwc.mo
usr/share/locale/ka/LC_MESSAGES/labwc.mo
usr/share/locale/kk/LC_MESSAGES/labwc.mo
usr/share/locale/ko/LC_MESSAGES/labwc.mo
usr/share/locale/lt/LC_MESSAGES/labwc.mo
usr/share/locale/ms/LC_MESSAGES/labwc.mo
usr/share/locale/nl/LC_MESSAGES/labwc.mo
usr/share/locale/pa/LC_MESSAGES/labwc.mo
usr/share/locale/pl/LC_MESSAGES/labwc.mo
usr/share/locale/pt/LC_MESSAGES/labwc.mo
usr/share/locale/pt_BR/LC_MESSAGES/labwc.mo
usr/share/locale/ru/LC_MESSAGES/labwc.mo
usr/share/locale/sk/LC_MESSAGES/labwc.mo
usr/share/locale/sv/LC_MESSAGES/labwc.mo
usr/share/locale/tr/LC_MESSAGES/labwc.mo
usr/share/locale/uk/LC_MESSAGES/labwc.mo
usr/share/locale/vi/LC_MESSAGES/labwc.mo
usr/share/locale/zh_CN/LC_MESSAGES/labwc.mo
usr/share/locale/zh_TW/LC_MESSAGES/labwc.mo
usr/share/man/man1/labnag.1.gz
usr/share/man/man1/labwc.1.gz
usr/share/man/man5/labwc-actions.5.gz
usr/share/man/man5/labwc-config.5.gz
usr/share/man/man5/labwc-menu.5.gz
usr/share/man/man5/labwc-theme.5.gz
usr/share/xdg-desktop-portal/labwc-portals.conf
""".split())
PACKAGE_REASONS_29 = {
    'gtk4-layer-shell': 'B323 (#135): GTK 4 layer shells and the Gtk4LayerShell typelib for the indicator and laptop home',
    'labwc': '311 (#119) and B323 (#135): pinned pointer-lock backport replaces Fedora labwc in the packages layer',
}
MANIFEST = 'usr/share/aresos/manifest/'
GH_LOCK_29 = 'os/gh.lock.json'
GH_KEY_29 = 'os/keys/github-cli-rpm.pub'
GH_INPUTS_29 = (GH_LOCK_29, GH_KEY_29)
GH_RECORD_29 = MANIFEST + 'gh.lock.json'
GH_BINARY_29 = 'usr/bin/gh'
GH_LICENCE_29 = 'usr/share/licenses/gh/LICENSE'
CHROME_BUNDLE_29 = 'usr/share/aresos/chrome'
CHROME_CODE_29 = 'usr/libexec/aresos-control/chrome'
CHROME_SITES_29 = 'var/lib/aresos-control/chrome-excluded-sites.json'
CHROME_READ_29 = '28 (#72, 11d22cd4)'
CHROME_ACT_29 = '28a (#116, db7ad4bf)'
CHROME_LATE_29 = f'{CHROME_READ_29} and {CHROME_ACT_29}'
CHROME_BUILD_29 = 'f00a8cf72e2b88ba7a19a7e0224343e8fe2bc9923fff7e353d04c71fabc24ba0'
ASK_RULES_29 = 'control/settings/ask-rules.json'
CHROME_SOURCE_CHANGES_29 = {
    'aresos_control/chrome/adapter.py': (CHROME_LATE_29, 'serve the compact read and consolidated action tools'),
    'aresos_control/chrome/address.py': (CHROME_READ_29, 'render the page address in the read outline'),
    'aresos_control/chrome/bridge.py': (CHROME_LATE_29, 'pass read deadlines and action results across the browser bridge'),
    'aresos_control/chrome/credentials.py': (CHROME_READ_29, 'keep credentials out of the page view'),
    'aresos_control/chrome/deadline.py': (CHROME_LATE_29, 'carry the shared time budget through reads and actions'),
    'aresos_control/chrome/definitions.py': (CHROME_LATE_29, 'define the compact read and renamed and consolidated Chrome tools'),
    'aresos_control/chrome/descriptions.py': (CHROME_ACT_29, 'describe the new tool fields to the caller'),
    'aresos_control/chrome/doing.py': (CHROME_ACT_29, 'run ordered do steps and report the resulting changes'),
    'aresos_control/chrome/going.py': (CHROME_ACT_29, 'handle go navigation and report its outcome'),
    'aresos_control/chrome/loss.py': (CHROME_ACT_29, 'report lost references as untrusted page data'),
    'aresos_control/chrome/nodes.py': (CHROME_LATE_29, 'normalize page nodes for reading and acting'),
    'aresos_control/chrome/projection.py': (CHROME_ACT_29, 'project operation results into the compact tool replies'),
    'aresos_control/chrome/references.py': (CHROME_LATE_29, 'assign short page references and resolve them for actions'),
    'aresos_control/chrome/tablist.py': (CHROME_ACT_29, 'render the tab list and its seen token for take'),
    'aresos_control/chrome/view.py': (CHROME_LATE_29, 'render compact outlines and changes to the page view'),
    'aresos_control/common.py': (CHROME_ACT_29, 'carry structured untrusted content beside a refusal'),
    'aresos_control/daemon.py': (CHROME_ACT_29, 'preserve that untrusted content in the daemon error envelope'),
    'aresos_control/definitions.py': (CHROME_ACT_29, 'declare Chrome loss errors and update MCP discovery instructions'),
    'aresos_control/engine.py': (CHROME_LATE_29, 'start the read deadline at admission and forward untrusted refusal data'),
    'generated/chrome-tools.json': (CHROME_ACT_29, 'regenerate the Chrome catalogue for the changed tool schemas'),
    'generated/chrome-instructions.txt': (CHROME_ACT_29, 'regenerate MCP instructions for the leaner Chrome tool surface'),
    'generated/cli-help.txt': (CHROME_ACT_29, 'regenerate CLI help for the renamed and consolidated Chrome tools'),
}
CONTROL_CHANGES_29 = {
    **{'usr/libexec/aresos-control/' + path: f'{package}: control/{path} to {reason}'
       for path, (package, reason) in CHROME_SOURCE_CHANGES_29.items()},
    'usr/libexec/aresos-control/aresos_control/chrome/exclusions.py':
        '18c-b (#76): read the first-boot exclusion list from /var/lib and refuse Chrome calls until setup',
    CHROME_CODE_29 + '/build-id.json':
        f'18c-b (#76), {CHROME_LATE_29}: control/chrome/build.py hashes the updated installed inputs for CONTROL_CHROME_BUILD',
    CHROME_CODE_29 + '/host': '18c-b (#76): native messaging executable wrapper named in native-host.json',
    CHROME_CODE_29 + '/native_host.py': '18c-b (#76): native messaging relay to the local Control service',
    CHROME_BUNDLE_29: '18c-b (#76): parent directory of the per-build Chrome extension and manifests',
    CHROME_BUNDLE_29 + '/extension.crx':
        f'18c-b (#76), {CHROME_LATE_29}: pack.py signs reader.js and background.js with the rest of the exact extension payload',
    CHROME_BUNDLE_29 + '/native-host.json':
        '18c-b (#76): pack.py renders the native-host.json template with this CRX public key’s extension ID as the allowed origin',
    CHROME_BUNDLE_29 + '/policy.json':
        '18c-b (#76): pack.py renders the policy.json template to force-install and pin this CRX public key’s extension ID',
    CHROME_BUNDLE_29 + '/update.xml':
        '18c-b (#76): pack.py renders the update.xml template with this CRX public key’s extension ID and manifest version',
    'etc/opt/chrome/policies/managed/aresos.json': '18c-b (#76): managed policy link to the build policy under /usr/share',
    'etc/opt/chrome/native-messaging-hosts/org.aresos.chrome.json':
        '18c-b (#76): native host link to the build manifest under /usr/share',
    'usr/share/polkit-1/actions/org.aresos.control.chrome-loosen.policy':
        '18c-b (#76): require administrator authentication for Chrome rule loosening',
    'usr/lib/tmpfiles.d/aresos-control-chrome.conf':
        '18c-b (#76): create the closed format-0 exclusion list at first boot and retain existing contents',
    CONTROL_RECORD: f'18c-b (#76), {CHROME_LATE_29}: os/build.sh records the exact install map, source revision, '
                    'managed links, chrome_build and chrome_extension (including the per-build extension ID), and gh lock',
}
CHROME_LINK_PARENTS_29 = {
    'etc/opt', 'etc/opt/chrome', 'etc/opt/chrome/policies', 'etc/opt/chrome/policies/managed',
    'etc/opt/chrome/native-messaging-hosts',
}
LABWC_RECORD = MANIFEST + 'labwc.lock.json'
UPDATERS = MANIFEST + 'updaters.json'
MOD_RECORD = MANIFEST + 'aresos-mod.json'
MOD_JAR = MINECRAFT + '/mods/aresos.jar'
DESKTOP_LOCK = MINECRAFT + '/desktop.lock.json'
GUARDIAN_UNIT = 'usr/lib/systemd/system/aresos-guardian.service'
SESSION_DROPIN_DIRECTORY = 'usr/lib/systemd/system/session-.scope.d'
GUARDIAN_DROPIN = SESSION_DROPIN_DIRECTORY + '/50-aresos-guardian.conf'
CONTROL_SYSUSERS = 'usr/lib/sysusers.d/aresos-tools.conf'
CONTROL_DECLARATION = re.compile(
    r'u[ \t]+aresos-tools[ \t]+250[ \t]+"AresOS tool service"[ \t]+/var/lib/aresos-tools[ \t]+/usr/sbin/nologin')
GUARDIAN_LINK = ('etc/systemd/system/graphical.target.wants/aresos-guardian.service', '/' + GUARDIAN_UNIT)
GUARDIAN_AUDIT = dict(scope='system', name='aresos-guardian.service', state='enabled', suspicious=False,
                      commands=['ExecStart=/usr/bin/true', 'ExecStop=/usr/libexec/aresos-desktop stop --reason shutdown'],
                      sources=['/' + GUARDIAN_UNIT], active_state=None, load_state=None, sub_state=None)
GENERATED_29 = {
    **{path: 'dnf5 transaction history (locked RPM install and same-layer labwc swap)'
       for path, _ in GENERATED_28 if path.startswith('usr/lib/sysimage/libdnf5/')},
    **{path: reason for path, reason in GENERATED_28 if path.endswith('/countme')},
    'var/log/dnf5.log': 'dnf5 log for the locked RPM install and same-layer labwc swap',
    'etc/ld.so.cache': 'ldconfig adds the gtk4-layer-shell library to its linker cache',
    'var/cache/ldconfig/aux-cache': 'ldconfig refreshes its auxiliary cache of library metadata after the RPM transaction',
    RPM_DATABASE: 'rpm database for the gtk4-layer-shell install and labwc replacement, with the full package list compared separately',
}
LOOK_FILES_29 = {'usr/share/aresos/look/look.json'} | {
    f'usr/share/aresos/look/sprites/{name}.png' for name in (
        'microphone-off-unavailable', 'microphone-off', 'microphone-unavailable', 'microphone', 'plate', 'slot',
        'speaker-muted-unavailable', 'speaker-muted', 'speaker-unavailable', 'speaker', 'step-limit',
        'step-lit', 'step-muted', 'step-part', 'step-unlit', 'sun-unavailable', 'sun')}
LOOK_29 = 'usr/share/aresos/look'
FRAME_CELLS_29 = {f'{button}{hover}-{state}.png'
                  for button in ('menu', 'iconify', 'max', 'max_toggled', 'close', 'shade', 'shade_toggled', 'desk', 'desk_toggled')
                  for hover in ('', '_hover') for state in ('active', 'inactive')}
FRAME_THEME_29 = 'usr/share/themes/AresOS/labwc'
FRAME_SPRITES_29 = LOOK_29 + '/sprites/frame'
# B329 at b720da42 pins these complete file sets in os/ci/image-checks.sh.
FRAME_THEME_PIN_29 = '1edd49859255bde9a1c8f4ba779d92010ad38bde0f591507a3b29bbee17d916e'
LOOK_PIN_29 = 'f4c4a0f201d30e5cafddd278eb8f69d0f40d61e1efa12ede8a7bb7f5735baabd'
PRISM_ENTRY_29 = 'usr/share/applications/org.prismlauncher.PrismLauncher.desktop'
MIME_DEFAULTS_29 = 'usr/share/applications/aresos-mimeapps.list'
# These files describe the reviewed B329 (b720da42) and B330 (a7fb7cfe) changes.
# A later cut that changes the same paths needs to review the additional delta.
CONFIG_PINS_29 = {
    RC_XML: '71eb1f8b99e487b1cd966b0ccb0815a133a66c861895e065c4657c367c085029',
    MIME_DEFAULTS_29: '87a333df18b94fd7e8219b4c0f3dbd32002dbe578dd31ec0fbe5bca44620becc',
    PRISM_ENTRY_29: '1bd08f214ddac6223b32525a7473cdf0099976483d203a207001aa56f32fead6',
}
FONT_REASONS_29 = {
    'Jersey10-Regular.ttf': 'B320 (#131): Jersey 10 indicator font',
    'OFL-Jersey10.txt': 'B320 (#131): licence for the Jersey 10 font',
    'JetBrainsMono-Variable.ttf': 'B323 (#135): JetBrains Mono font for the laptop home',
    'OFL-JetBrainsMono.txt': 'B323 (#135): licence for the JetBrains Mono font',
}
CONFIG_REASONS_29 = {
    GH_LICENCE_29: '18c-b (#76): GitHub CLI licence from os/config, with its SHA-256 in os/gh.lock.json',
    PRISM_ENTRY_29: 'B330 (#140): hidden upstream desktop ID passes browser callback URLs to Prism through %U',
    MIME_DEFAULTS_29: 'B330 (#140): set the AresOS session default for x-scheme-handler/prismlauncher',
    GUARDIAN_UNIT: '25 (#125): graphical-target guardian asks the supervisor to save the world on planned stops, within its deadline',
    GUARDIAN_DROPIN: '25 (#125): all login scopes stop after the guardian, giving it time to finish the save',
    'usr/libexec/aresos-desktop': '25 (#125): supervise planned-stop saves, close deadlines, and restart of the Minecraft home',
    'usr/libexec/aresos-desktop-java': '25 (#125): forward only the supervisor-supplied lifecycle channel to the mod',
    'usr/libexec/aresos-cover': '25 (#125): black cover on every output while the guardian saves the world',
    'usr/libexec/aresos-shell': (
        '25, 56, 53c, 53d and #134: planned-stop and view IPC, focus and search, stale cursor invalidation and bounded view launch checks. '
        'B333 (#150, 4038b149): aresos-shell/1.3 adds apps_state and activate_app while retaining open_app, and counts systemd scopes for launch admission. '
        'B343 (#177, 70364fa9): the scope listing for launch admission uses a one-second timeout'),
    'usr/libexec/aresos-laptop-home': '53c and 53f (#114 and #120): native GTK 4 and Cairo laptop-home executable, awaiting 23c launch wiring',
    'usr/share/aresos/desktop-view.bashrc': '25 (#125): offer the supervisor restart command in the desktop message window',
    RC_XML: ('B320 (#131): six media and brightness bindings use aresos-level. 25 (#125): borderless always-on-top black save cover. '
             'B329 (#143): AresOS theme, focused-output switcher, Shift+Alt+Tab reverse, title-bar scroll no-ops '
             'and default mouse bindings with three Root press no-ops'),
    'usr/libexec/aresos-level': 'B320 (#131): volume up also unmutes and brightness down stops at 1% of the backlight maximum',
    'usr/libexec/aresos-indicator': 'B320 (#131): displays brightness, volume and microphone state using a non-focusing layer shell',
    'usr/libexec/aresos-settings': 'B320 (#131): reads the indicator settings and look pack',
    **dict.fromkeys(LOOK_FILES_29, 'B320 (#131): indicator look pack (layout, colours and sprites)'),
    LOOK_29 + '/look.json': 'B320 (#131) and B329 (#143): Look A indicator layout and colours with the frame layout and cell map',
    FRAME_THEME_29 + '/themerc': 'B329 (#143): labwc Look A frame, title and switcher colours and metrics',
    **{f'{FRAME_THEME_29}/{cell}': f'B329 (#143): Look A labwc window button {cell} at 48 × 40'
       for cell in FRAME_CELLS_29},
    **{f'{FRAME_SPRITES_29}/{cell}': f'B329 (#143): Look A source window button {cell} at 24 × 20'
       for cell in FRAME_CELLS_29},
    **{'usr/share/fonts/aresos/' + name: reason for name, reason in FONT_REASONS_29.items()},
}
# R29 dry run 46518609072: `dnf5 clean all` after the package step's local RPM install leaves the command-line
# repository's cache folder and its packages folder, both empty. R28's image has neither. The release diff allows
# exactly these two root:root 0755 folders, and only while both are empty. os/build.sh is main's at the merge base
# apart from its reviewed cut fix (BRANCH_SOURCE_CHANGES), so the folders are explained here rather than removed there.
DNF_COMMANDLINE_29 = re.compile(r'var/cache/libdnf5/@commandline-[0-9a-f]{16}(?:/packages)?')
DNF_COMMANDLINE_REASON_29 = ("dnf5's empty cache folder for the command-line repository of the package step's local RPM "
                             'install, left by dnf5 clean all')
CONFIG_DIRECTORIES_29 = {
    'usr/share/aresos/look': 'B320 (#131): parent directory of the indicator look pack',
    'usr/share/aresos/look/sprites': 'B320 (#131): directory of indicator sprites',
    'usr/share/themes/AresOS': 'B329 (#143): AresOS theme directory selected by labwc rc.xml',
    FRAME_THEME_29: 'B329 (#143): AresOS labwc theme directory with themerc and window buttons',
    FRAME_SPRITES_29: 'B329 (#143): Look A native frame cells referenced by look.json',
    'usr/share/licenses/gh': '18c-b (#76): parent directory of the checked-in GitHub CLI licence',
}
JAR_REASON_29 = (
    '56 (#117) and 53d (#121): free-pointer and hotbar behaviour, faster flight and world search IPC. '
    '327 (#142, 4dd5288b): home onboarding, Live protection, menu, New home and Terminal artwork. '
    '328a (#148, 92cf365a): keep the pointer in the active world and stop click-through. '
    '328 (#166, 17211fb1): click-to-look and edge-turn prototypes. '
    'B333 (#150, 4038b149): hotbar open and active marks, left-click activation and right-click opening. '
    'B343 (#177, 70364fa9): Up and Down tilt the view in edge look')
NEW_EXECUTABLES_29 = {'usr/libexec/' + name for name in ('aresos-level', 'aresos-indicator', 'aresos-settings', 'aresos-laptop-home')}


def changed_build_context29():
    """Local differences that COPY . can take from the os/ context."""
    # Without --exclude-standard, ls-files includes ignored and ordinary untracked paths.
    untracked = git('ls-files', '-z', '--others', '--', 'os', text=True)
    edited = git('diff', '-z', '--name-only', '--no-renames', 'HEAD', '--', 'os', text=True)
    paths = {path.rstrip('/') for path in (untracked + edited).split('\0') if path}
    if not paths:
        return []
    exclusions = []
    excludes_bench_tests = False
    for line in git_bytes('HEAD', 'os/.containerignore').decode('utf-8-sig').splitlines():
        rule = line.strip()
        if not rule or rule.startswith('#'):
            continue
        if rule == 'tests/test_bench_*':
            excludes_bench_tests = True
            continue
        # Every other reviewed rule is a literal path. Unknown patterns fail closed.
        if any(char in rule for char in '*?[]!\\'):
            return sorted(paths)
        path = posixpath.normpath(rule.lstrip('/'))
        if path != '.':
            exclusions.append('os/' + path)
    return sorted(path for path in paths
                  if not (excludes_bench_tests and path.startswith('os/tests/test_bench_'))
                  and not any(path == rule or path.startswith(rule + '/') for rule in exclusions))


def verify_sources(previous, main_base, old_release, old_revision, old_sources, sources, exceptions):
    """Bind the previous release's recorded trees and the candidate's checkout."""
    allowed, differing = source_changes(main_base, sources=sources, exceptions=exceptions)
    main = dict(merge_base=main_base, branch_changes=allowed, differing=differing)
    problems = []
    if differing:
        problems.append(f"image sources differ from main at the merge base {main_base}: " + ', '.join(differing))
    try:
        old_trees = {row['path']: row['tree'] for row in previous['source_trees']}
        assert previous['source_commit'] == old_revision
        assert previous['control']['source_revision'] == old_revision
        assert len(old_trees) == len(previous['source_trees']) and old_trees.keys() == set(old_sources)
        assert all(git('rev-parse', f'{old_revision}:{path}', text=True, stderr=subprocess.PIPE).strip() == oid
                   for path, oid in old_trees.items())
    except (AssertionError, KeyError, subprocess.CalledProcessError):
        problems.append(f'release {old_release} source is missing or does not match its recorded image inputs')
    paths = set(git('ls-tree', '--name-only', 'HEAD', *sources, text=True).splitlines())
    missing = sorted(set(sources) - paths)
    if missing:
        problems.append('image sources missing from HEAD: ' + ', '.join(missing))
    labwc_inputs = {}
    for line in git('ls-tree', 'HEAD', '--', *LABWC_INPUT_MODES_29, text=True).splitlines():
        info, path = line.split('\t')
        mode, kind, oid = info.split()
        if kind == 'blob' and mode == LABWC_INPUT_MODES_29[path]:
            labwc_inputs[path] = dict(mode=mode, blob=oid)
    main['labwc_inputs'] = labwc_inputs
    bad_inputs = LABWC_INPUT_MODES_29.keys() - labwc_inputs.keys()
    if bad_inputs:
        problems.append('labwc inputs missing or of the wrong Git type or mode: ' + ', '.join(sorted(bad_inputs)))
    gh_inputs = {}
    for line in git('ls-tree', 'HEAD', '--', *GH_INPUTS_29, text=True).splitlines():
        info, path = line.split('\t')
        mode, kind, oid = info.split()
        if kind == 'blob' and mode == '100644':
            gh_inputs[path] = dict(mode=mode, blob=oid)
    main['gh_inputs'] = gh_inputs
    if gh_inputs.keys() != set(GH_INPUTS_29):
        problems.append('gh lock or signing key missing or of the wrong Git type or mode')
    dirty = git('diff', '--name-only', 'HEAD', '--', *sources, text=True).splitlines()
    dirty += git('ls-files', '--others', '--exclude-standard', '--', *sources, text=True).splitlines()
    if dirty:
        problems.append('image sources differ from HEAD in the checkout: ' + ', '.join(sorted(set(dirty))))
    # The mod and Control come from a Git archive. COPY . reads the local os/ directory.
    context = changed_build_context29() if 'os/.containerignore' not in missing else []
    if context:
        problems.append('local changes in the os/ build context. Restore or move these paths before rebuilding: '
                        + ', '.join(context))
    if os.environ.get('GITHUB_SHA') != git('rev-parse', 'HEAD', text=True).strip():
        problems.append('the run source revision is not this checkout')
    return main, problems


def verify_source29(previous, main_base):
    return verify_sources(previous, main_base, '28', PREVIOUS_SOURCE_29, IMAGE_SOURCES,
                          IMAGE_SOURCES_29, BRANCH_SOURCE_CHANGES_29)


def package_diff29(old, new, old_lock, new_lock, labwc):
    """Apply the local RPM swap to the effective lock without changing the Fedora download lock."""
    replacement = labwc['nevra']  # Already validated by the bound labwc stage.
    assert labwc['replaces'] == LABWC_FEDORA_29 and replacement not in new_lock, 'STOP: unexpected labwc lock'
    for lock in (old_lock, new_lock):
        assert lock.count(LABWC_FEDORA_29) == 1, 'STOP: expected one Fedora labwc in the download lock'
    effective = [nevra for nevra in new_lock if nevra != LABWC_FEDORA_29] + [replacement]
    assert new_lock.count(GTK_LAYER_29) == 1 and [nevra for nevra in new_lock if nevra != GTK_LAYER_29] == old_lock, \
        'STOP: unexpected R29 download lock delta'
    rows, added, removed = package_diff(old, new, old_lock, effective, PACKAGE_REASONS_29)
    assert removed == [LABWC_FEDORA_29], 'STOP: R29 must remove exactly Fedora labwc'
    assert {nevra for nevra, name in old.items() if name == 'labwc'} == {LABWC_FEDORA_29} and \
        {nevra for nevra, name in new.items() if name == 'labwc'} == {replacement}, 'STOP: unexpected labwc inventory'
    assert new.get(GTK_LAYER_29) == 'gtk4-layer-shell', 'STOP: unexpected GTK layer-shell RPM name'
    assert all('gh' not in names.values() for names in (old, new)), 'STOP: gh must stay outside the installed RPM set'
    return rows, added, removed


def config_tree(commit):
    lines = git('ls-tree', '-rz', commit, '--', 'os/config', text=True).split('\0')
    result = {}
    for line in filter(None, lines):
        info, path = line.split('\t', 1)
        result[path.removeprefix('os/config/')] = info.split()
    return result


def plain_file(value, mode):
    return value is not None and value['kind'] == stat.S_IFREG and root_owned(value, mode) and not value['xattrs']


def plain_directory(value):
    return value is not None and value['kind'] == stat.S_IFDIR and root_owned(value, 0o755) and not value['xattrs']


def sysusers_lines(raw):
    if raw is None:
        raise ValueError('missing or not a regular file')
    if b'\0' in raw:
        raise ValueError('NUL in sysusers file')
    for number, line in enumerate(raw.decode().split('\n'), 1):
        line = line.strip(' \t\r')
        if line and not line.startswith('#'):
            yield number, line


def sysusers_claims_control(line):
    # Check the literal identities in the image. Escapes, specifiers and path-based
    # IDs that we cannot resolve safely must stop the release.
    if '\\' in line:
        raise ValueError('unsupported sysusers syntax')
    fields = shlex.split(line)
    if not 2 <= len(fields) <= 6:
        raise ValueError('expected two to six sysusers fields')
    action, name, identity, description, home, shell = fields + ['-'] * (6 - len(fields))
    name_pattern = r'[A-Za-z_][A-Za-z0-9_-]{0,30}'
    if action not in ('u', 'u!', 'g', 'm') or not re.fullmatch(name_pattern, name):
        raise ValueError('invalid sysusers action or name')
    if action in ('g', 'm'):
        if any(value not in ('', '-') for value in (description, home, shell)):
            raise ValueError('unexpected fields on sysusers group or membership')
    elif ':' in description or any(value not in ('', '-') and not value.startswith('/') for value in (home, shell)):
        raise ValueError('invalid sysusers description, home or shell')
    if action == 'm':
        if not re.fullmatch(name_pattern, identity):
            raise ValueError('invalid sysusers membership group')
        return 'aresos-tools' in (name, identity)

    uid, separator, gid = identity.partition(':')
    if separator and (action == 'g' or not uid or gid in ('', '-')):
        raise ValueError('invalid sysusers UID:GID pair')
    numbers = []
    numeric_fields = (uid,) if re.fullmatch(name_pattern, gid) else (uid, gid)
    for value in numeric_fields:
        if value in ('', '-'):
            continue
        if not re.fullmatch(r'0|[1-9][0-9]{0,9}', value):
            raise ValueError('unsupported sysusers UID/GID')
        number = int(value)
        if number == 65535 or number >= 2**32 - 1:
            raise ValueError('invalid sysusers UID/GID')
        numbers.append(number)
    return 'aresos-tools' in (name, gid) or 250 in numbers


def exact_link(value, target):
    return value is not None and value['kind'] == stat.S_IFLNK and root_owned(value, 0o777) \
        and not value['xattrs'] and value['target'] == target


def source_module(revision, path):
    # The checked Git blob is the input even if a local bytecode cache exists.
    source = git_bytes(revision, path)
    module = types.ModuleType(pathlib.PurePosixPath(path).stem)
    module.__file__ = path
    exec(compile(source, path, 'exec'), module.__dict__)
    return module, source


def control_source29(revision, destination, chrome=False):
    """Replay the install map from the exact source trees used for that image."""
    paths = ['os/build.sh', 'os/config/usr/lib/sysusers.d/aresos.conf', 'control']
    if chrome:
        paths.append(GH_LOCK_29)
    archive = git('archive', revision, '--', *paths)
    with tarfile.open(fileobj=io.BytesIO(archive)) as sources:
        sources.extractall(destination, filter='data')


LABWC_NORMALIZE_29 = """import json, sys
stage = {'__name__': 'labwc_stage'}
exec(compile(sys.argv[1], 'os/labwc/stage.py', 'exec'), stage)
print(json.dumps({path: stage['normalized_sha256'](path) for path in sys.argv[2:]}))
"""


def labwc_payload29(image, root, inventory, nevra, elf, *, stock, check_states=False):
    """Read the installed RPM and bind its two build-ID links to the actual ELF notes."""
    binaries = {}
    for path in LABWC_BINS_29:
        rel = path[1:]
        assert plain_file(inventory.get(rel), 0o755), 'missing or different executable metadata: ' + path
        data = (root / rel).read_bytes()
        headers, _ = elf.program_headers(data)
        notes = [note for kind, offset, size, alignment in headers if kind == elf.PT_NOTE
                 for note in elf.build_id_descriptors(data, offset, size, alignment)]
        assert len(notes) == 1 and notes[0][1] == 20, 'expected one 20-byte GNU build ID: ' + path
        offset, size = notes[0]
        build_id = data[offset:offset + size].hex()
        if stock:
            assert build_id == LABWC_FEDORA_IDS_29[path], 'build ID differs from Fedora labwc: ' + path
        link = f'{LABWC_ID_DIR}/{build_id[:2]}/{build_id[2:]}'
        assert exact_link(inventory.get(link), '../../../../' + rel), 'missing or different build-ID link: /' + link
        binaries[path] = dict(build_id=build_id, link='/' + link, sha256=inventory[rel]['sha256'])

    links = {row['link'][1:] for row in binaries.values()}
    # Two distinct links can share the same two-digit prefix directory.
    folders = {posixpath.dirname(path) for path in links}
    expected = LABWC_FIXED_PATHS_29 | links | folders
    rpm = ('podman', 'run', '--pull=never', '--network=none', '--read-only', '--rm',
           '--entrypoint=/usr/bin/rpm', image)
    paths = image_diff.command(*rpm, '-ql', nevra).splitlines()
    records = rpm_files(image_diff.command(*rpm, '-q', '--qf', RPM_FILE_FORMAT, nevra))
    assert len(paths) == len(expected) and {'/' + rel for rel in expected} == set(paths) and expected == records.keys(), \
        'RPM file list differs from the reviewed labwc inventory'
    if check_states:
        check_rpm_states30(rpm, nevra, paths)
    for rel, rows in sorted(records.items()):
        assert len(rows) == 1 and rpm_file_matches(rows, inventory.get(rel)), \
            'missing or different non-ghost RPM file: /' + rel
    for rel in folders | {LABWC_ID_DIR}:
        value = inventory[rel]
        assert value['kind'] == stat.S_IFDIR and root_owned(value, 0o755), 'different build-ID directory: /' + rel
    return dict(paths=sorted(paths), binaries=binaries), records, links, folders


def compare_labwc29(images, roots, inventories, revision, labwc, stage_source, *, old_rebuild=None):
    """Validate both installed payloads before allowing any path changes for the swap."""
    evidence = dict(replaces=labwc['replaces'], nevra=labwc['nevra'], varying_sections=list(LABWC_VARYING_SECTIONS_29))
    allowed = {}
    elf, _ = source_module(revision, LABWC_ELF_29)
    side = 'old'
    try:
        records, links, folders = {}, {}, {}
        old_nevra = old_rebuild[0]['nevra'] if old_rebuild else labwc['replaces']
        if old_rebuild:
            evidence['replaces'] = old_nevra
        for side, nevra in (('old', old_nevra), ('new', labwc['nevra'])):
            verify = evidence[side + '_rpm_verify'] = rpm_verify(images[side], [nevra])
            assert not verify['exit_code'] and not verify['line_count'], 'rpm verification failed or produced unexpected output'
            evidence[side], records[side], links[side], folders[side] = labwc_payload29(
                images[side], roots[side], inventories[side], nevra, elf,
                stock=side == 'old' and not old_rebuild, check_states=old_rebuild is not None)

        side = 'comparison'
        old, new = inventories['old'], inventories['new']
        differing = sorted(rel for rel in LABWC_FIXED_PATHS_29.difference(path[1:] for path in LABWC_BINS_29)
                           if old[rel] != new[rel] or records['old'][rel] != records['new'][rel])
        assert not differing, 'changed bytes or metadata outside the two binaries: ' + ', '.join(differing)
        shared = links['old'] & links['new'] if old_rebuild else set()
        assert not ((links['old'] - shared) & new.keys() or (links['new'] - shared) & old.keys()) \
            and all(old[rel] == new[rel] for rel in shared), \
            'build-ID link occurs in both images'

        # Run the same normalizer as the build with the image's Fedora objcopy.
        # Only objcopy's temporary copy is writable.
        pins = {'new': (labwc, stage_source)}
        if old_rebuild:
            pins['old'] = old_rebuild
        for side, (pin, recipe) in pins.items():
            normalized = json.loads(image_diff.command(
                'podman', 'run', '--pull=never', '--network=none', '--read-only', '--tmpfs', '/tmp', '--rm',
                '--env=PATH=/usr/bin:/bin', '--entrypoint=/usr/bin/python3', images[side],
                '-I', '-c', LABWC_NORMALIZE_29, recipe.decode(), *LABWC_BINS_29))
            loaded = {path: elf.loaded_sha256(roots[side] / path[1:]) for path in LABWC_BINS_29}
            target = evidence[side] if old_rebuild else evidence
            target['normalized_sha256'], target['loaded_sha256'] = normalized, loaded
            for kind, values in (('normalized_sha256', normalized), ('loaded_sha256', loaded)):
                assert values == pin[kind], f'{kind} differs from the lock: {values!r}'

        allowed.update({path[1:]: 'Installed binary matches the normalized and loaded-image pins' for path in LABWC_BINS_29})
        for side, other in (('old', 'new'), ('new', 'old')):
            allowed.update(dict.fromkeys(links[side], 'Link name and target match the installed binary GNU build ID'))
            allowed.update(dict.fromkeys(folders[side] - inventories[other].keys(), 'Parent of an exact RPM build-ID link'))
    except (AssertionError, elf.LoadedImageRefused, OSError, ValueError, subprocess.CalledProcessError) as error:
        evidence['error'] = f'labwc {side}: {error}'
    return allowed, evidence


class Classifier29(Classifier28):
    """R28 is the baseline. Reuse its validators without reusing its reasons for changing the image."""

    previous_source = PREVIOUS_SOURCE_29
    config_pins = CONFIG_PINS_29
    new_executables = NEW_EXECUTABLES_29
    old_labwc = old_gh = False

    def __init__(self, roots, packages, owned, policy):
        self.old_root, self.new_root, self.base_root = map(pathlib.Path, roots)
        self.packages, self.owned, self.policy = packages, owned, policy
        self.revisions = dict(old=self.previous_source, new=os.environ['GITHUB_SHA'])
        self.config_trees = {side: config_tree(commit) for side, commit in self.revisions.items()}
        old, new = self.config_trees['old'], self.config_trees['new']
        self.config = {rel for rel in old.keys() | new.keys() if old.get(rel) != new.get(rel)}
        self.config_hashes = {
            side: {rel: hashlib.sha256(git_bytes(self.revisions[side], 'os/config/' + rel)).hexdigest()
                   for rel in self.config & tree.keys() if tree[rel][0] in ('100644', '100755')}
            for side, tree in self.config_trees.items()
        }
        self.locks = {side: git_bytes(revision, 'os/minecraft/desktop.lock.json')
                      for side, revision in self.revisions.items()}
        self.mod_pins = {side: next(mod['sha256'] for mod in json.loads(raw)['mods']
                                   if mod['file'] == 'aresos.jar' and 'url' not in mod)
                         for side, raw in self.locks.items()}
        self.prism_pin = json.loads(self.locks['new'])['prism']['sha256']
        self.prism = self.groups = self.schema_rebuild = self.control = self.control_error = None
        self.control_evidence = {}
        self.gh_lock_bytes = git_bytes(self.revisions['new'], GH_LOCK_29)
        self.gh_lock = json.loads(self.gh_lock_bytes)
        self.font_caches = []
        self.load_alternatives()

    def load_alternatives(self):
        alternatives = json.loads(git_bytes(PREVIOUS_SOURCE_29, ALTERNATIVES_MANIFEST_28))
        self.expected_alternatives = alternatives['groups']
        assert alternatives['package'] in json.loads(git_bytes(PREVIOUS_SOURCE_29, 'os/packages.lock.json'))['packages'] \
            and all(alternatives['package']['nevra'] in installed for installed in self.packages.values()), \
            'STOP: existing Java package differs from the R28 alternatives pin'

    def classify(self, rel, before, after):
        for rule in (self.config_rule, self.manifest_rule, self.build_rule, self.package_rule, self.generated_rule):
            found = rule(rel, before, after)
            if found:
                return found
        return None

    def matching_config(self, side, rel, value):
        git_entry = self.config_trees[side].get(rel)
        if git_entry is None:
            return value is None
        if side == 'new' and rel in self.new_executables and git_entry[0] != '100755':
            return False
        forced = CHMOD_0755_28 if side == 'old' else self.policy['executables']
        mode = CONFIG_MODES.get(rel, 0o755 if git_entry[0] == '100755' or rel in forced else 0o644)
        digest = self.config_hashes[side].get(rel)
        if side == 'new' and digest != self.config_pins.get(rel, digest):
            return False
        return plain_file(value, mode) and value['sha256'] == digest

    def config_rule(self, rel, before, after):
        if rel in self.config:
            reason = CONFIG_REASONS_29.get(rel)
            if reason and after is not None and self.matching_config('old', rel, before) \
                    and self.matching_config('new', rel, after):
                return 'config', reason
        elif before is None and rel in CONFIG_DIRECTORIES_29 and plain_directory(after):
            return 'config', CONFIG_DIRECTORIES_29[rel]
        return None

    def frame_evidence(self):
        inventory = self.policy['inventory']
        evidence = {}
        for label, directory, paths, dirs, pin in (
            ('look', LOOK_29, LOOK_FILES_29 | {f'{FRAME_SPRITES_29}/{cell}' for cell in FRAME_CELLS_29},
             {LOOK_29, LOOK_29 + '/sprites', FRAME_SPRITES_29}, LOOK_PIN_29),
            ('frame', FRAME_THEME_29, {f'{FRAME_THEME_29}/{name}' for name in FRAME_CELLS_29 | {'themerc'}},
             {FRAME_THEME_29}, FRAME_THEME_PIN_29),
        ):
            present = {path for path in inventory if path == directory or path.startswith(directory + '/')}
            exact = present == paths | dirs and all(plain_directory(inventory[path]) for path in dirs) \
                and all(plain_file(inventory[path], 0o644) for path in paths)
            rows = (f"{inventory[path]['sha256']}  {path.removeprefix(directory + '/')}" for path in sorted(paths))
            digest = hashlib.sha256('\n'.join(rows).encode()).hexdigest() if exact else None
            evidence[label] = dict(image=digest, image_checks=pin, equal=digest == pin)
        return evidence

    def alternatives(self):
        return super().alternatives(existing=True)

    def control_entries(self):
        if self.control is None:
            try:
                self.control = self.compare_control()
            except (AssertionError, ValueError, KeyError, TypeError, OSError, IndexError, ImportError,
                    ET.ParseError, tarfile.TarError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
                self.control, self.control_error = {}, str(error)
        return self.control

    def compare_control(self):
        from control import chrome_image
        from cryptography.exceptions import InvalidSignature

        old, new = (json.loads(self.read(side, CONTROL_RECORD)) for side in ('old', 'new'))
        assert git_bytes(self.revisions['new'], ASK_RULES_29) == git_bytes('11d22cd4^', ASK_RULES_29), \
            'Chrome 28/28a ask-rules.json differs from pre-28 bytes'
        assert new['chrome_build'] == CHROME_BUILD_29, 'Chrome build differs from the reviewed 28/28a inputs'
        assert old['requirements_lock'] == new['requirements_lock'], '18c-b leaves the Control wheel lock unchanged'
        assert old['wheels'] == new['wheels'] and old['vendor'] == new['vendor'], 'Control vendor differs from R28'
        inventory = self.policy['inventory']
        assert all(plain_directory(inventory.get(path)) for path in CHROME_LINK_PARENTS_29), 'Chrome link parent metadata'
        assert CHROME_SITES_29 not in inventory and 'var/lib/aresos-control' not in inventory, 'Chrome sites state in image'
        bundle = new['chrome_extension']
        with tempfile.TemporaryDirectory() as folder:
            source = pathlib.Path(folder)
            typed = {}
            for side, root, record in (('old', self.old_root, old), ('new', self.new_root, new)):
                revision = self.revisions[side]
                tree = source / side
                tree.mkdir()
                control_source29(revision, tree, chrome=side == 'new')
                expected = control_install_map(tree)
                extension_files = None
                if side == 'new':
                    chrome_image.compare(record, expected, tree / 'control')
                    assert all(plain_file(inventory.get(f'{CHROME_BUNDLE_29}/{name}'), 0o644)
                               for name in chrome_image.NAMES), 'Chrome bundle file metadata'
                    data = {name: self.read('new', f'{CHROME_BUNDLE_29}/{name}') for name in chrome_image.NAMES}
                    try:
                        chrome_image.bundle_content(data, bundle)
                    except InvalidSignature as error:
                        raise AssertionError('invalid Chrome CRX signature') from error
                    extension_files = bundle['files']
                typed[side] = control_inventory(root, revision, expected=expected,
                                                requirements=tree / 'control/requirements.lock',
                                                extension_files=extension_files)
        before, after = typed['old'], typed['new']
        changed = {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
        assert changed == CONTROL_CHANGES_29.keys() and changed <= after.keys(), \
            'Control delta differs from the 18c-b and 28/28a handoffs: ' + ', '.join(sorted(changed ^ CONTROL_CHANGES_29.keys()))
        self.control_evidence = dict(chrome_build=new['chrome_build'], chrome_extension=bundle, gh=new['gh'],
                                     install_changes=sorted(changed), ask_rules_unchanged=True,
                                     wheels_unchanged=True, vendor_unchanged=True)
        return {path: after[path] for path in changed}

    def gh_problems(self, new, side='new'):
        pin = self.gh_lock
        payload = pin['payload_paths']
        problems = []
        if len(payload) != 240 or len(set(payload)) != 240 or '/' + GH_BINARY_29 not in payload:
            problems.append('18c-b gh lock does not list the exact-size RPM payload and binary')
        unexpected = sorted(path for path in payload if path != '/' + GH_BINARY_29 and path[1:] in new)
        if unexpected:
            problems.append('18c-b gh RPM payload outside the one extracted binary: ' + ', '.join(unexpected))
        key = pin['signing_key']
        if key['file'] != GH_KEY_29.removeprefix('os/') or \
                hashlib.sha256(git_bytes(self.revisions[side], GH_KEY_29)).hexdigest() != key['sha256']:
            problems.append('18c-b gh signing key differs from its lock')
        licence = new.get(GH_LICENCE_29)
        if not plain_file(licence, 0o644) or licence['sha256'] != pin['license_sha256']:
            problems.append('18c-b gh licence differs from its lock')
        parents = {str(parent) for rel in (GH_BINARY_29, GH_LICENCE_29, GH_RECORD_29)
                   for parent in pathlib.PurePosixPath(rel).parents if str(parent) != '.'}
        if not all(plain_directory(new.get(path)) for path in parents):
            problems.append('18c-b gh install parent metadata differs')
        return problems

    def audit_rows(self):
        return self.audit_addition(GUARDIAN_AUDIT, (CONTROL_AUDIT, CONSOLE_KEYMAP_AUDIT), CONFIG_REASONS_29[GUARDIAN_UNIT])

    def audit_addition(self, addition, required, reason):
        def unique_fields(pairs):
            fields = dict(pairs)
            if len(fields) != len(pairs):
                raise ValueError('duplicate updater audit field')
            return fields

        old, new = (self.read(side, UPDATERS) for side in ('old', 'new'))
        # The image audit enumerates unit-specific drop-ins. The session-.scope prefix is a systemd
        # ordering rule, but its path does not appear in the offline audit's source rows.
        rows = audit_changes(old, new, lambda *_: False, addition)
        if rows:
            try:
                before, after = (json.loads(raw, object_pairs_hook=unique_fields) for raw in (old, new))
            except ValueError:
                return None
            expected = sorted([*before, addition], key=lambda row: (row['scope'], row['name']))
            prior_rows = {json.dumps(row, sort_keys=True) for row in before}
            if all(json.dumps(row, sort_keys=True) in prior_rows for row in required) \
                    and json.dumps(after, sort_keys=True) == json.dumps(expected, sort_keys=True):
                return [dict(rows[0], reason=reason)]
        return None

    def manifest_matches(self, side, rel, value):
        if rel == LABWC_RECORD and side == 'old' and not self.old_labwc:
            return value is None
        if rel in (GH_BINARY_29, GH_RECORD_29):
            if side == 'old' and not self.old_gh:
                return value is None
            mode, sha256 = (0o755, self.gh_lock['binary_sha256']) if rel == GH_BINARY_29 else (
                0o644, hashlib.sha256(self.gh_lock_bytes).hexdigest())
            return plain_file(value, mode) and value['sha256'] == sha256
        if not plain_file(value, 0o644):
            return False
        if rel == MOD_JAR:
            return value['sha256'] == self.mod_pins[side]
        try:
            raw = self.read(side, rel)
            revision = self.revisions[side]
            if rel == MANIFEST + 'packages.lock.json':
                expected = json.loads(git_bytes(revision, 'os/packages.lock.json'))
                return raw == (json.dumps(expected, indent=2) + '\n').encode()
            if rel == MANIFEST + 'packages.txt':
                return raw == ('\n'.join(sorted(self.packages[side])) + '\n').encode()
            if rel == LABWC_RECORD:
                return raw == git_bytes(revision, LABWC_LOCK_29)
            if rel == DESKTOP_LOCK:
                return raw == self.locks[side]
            if rel == MOD_RECORD:
                pin = self.mod_pins[side]
                expected = dict(sha256=pin, source_revision=revision, pinned_sha256=pin)
                return raw == (json.dumps(expected, indent=2) + '\n').encode()
        except (TypeError, ValueError):
            return False
        return False

    MANIFEST_REASONS = {
        MANIFEST + 'packages.lock.json': 'B323 (#135): the download lock adds gtk4-layer-shell and still pins Fedora labwc as the swap input',
        MANIFEST + 'packages.txt': 'B323 (#135) and 311 (#119): records gtk4-layer-shell and the final labwc NEVRA after the swap',
        LABWC_RECORD: '311 (#119) and B323 (#135): installed labwc stage lock, exactly the build input',
        MOD_RECORD: JAR_REASON_29 + '. The mod record binds the jar pin to the build revision',
        MOD_JAR: JAR_REASON_29,
        DESKTOP_LOCK: 'Package 23: desktop inputs stay pinned. The release cut renews the AresOS mod SHA-256',
        GH_BINARY_29: '18c-b (#76): only /usr/bin/gh extracted from the signature-checked RPM pinned in os/gh.lock.json',
        GH_RECORD_29: '18c-b (#76): exact copy of the gh RPM, signing key, payload, binary and licence pins in os/gh.lock.json',
    }

    def manifest_rule(self, rel, before, after):
        if rel in self.MANIFEST_REASONS and self.manifest_matches('old', rel, before) \
                and self.manifest_matches('new', rel, after):
            return 'build' if rel in (MOD_JAR, GH_BINARY_29) else 'manifest', self.MANIFEST_REASONS[rel]
        if rel in CONTROL_CHANGES_29 and rel in self.control_entries():
            return 'control', CONTROL_CHANGES_29[rel]
        if rel in CHROME_LINK_PARENTS_29 and before is None and plain_directory(after) and self.control_entries():
            return 'control', '18c-b (#76): root-owned parent of a managed Chrome policy or host link'
        if rel == UPDATERS and all(plain_file(value, 0o644) for value in (before, after)) and self.audit_rows():
            return 'manifest', '25 (#125): updater audit adds the enabled guardian with its exact start and save commands'
        return None

    def build_rule(self, rel, before, after):
        if rel == GUARDIAN_LINK[0] and before is None and exact_link(after, GUARDIAN_LINK[1]) \
                and self.matching_config('new', GUARDIAN_UNIT, self.policy['inventory'].get(GUARDIAN_UNIT)):
            return 'build', '25 (#125): systemctl enable links graphical.target to the planned-stop guardian'
        if rel.startswith(FONT_CACHES):
            return self.font_cache_rule(rel, before, after)
        if rel in ('etc/shadow', 'etc/shadow-') and self.shadow_change(rel, before, after):
            return 'build', 'Existing account creation dates refreshed by systemd-sysusers, including the existing Control account'
        return None

    def shadow_change(self, rel, before, after):
        # The only changing field is the numeric creation day. Keep locked passwords and all other fields.
        if not (before and after and before['mode'] in (0o000, 0o600, 0o640)
                and all(plain_file(value, before['mode']) for value in (before, after))):
            return False
        try:
            old, new = ([line.split(':') for line in self.read(side, rel).decode().splitlines(keepends=True)]
                        for side in ('old', 'new'))
        except (AttributeError, UnicodeDecodeError):
            return False
        return len(old) == len(new) and all(a == b or (
            len(a) == len(b) == 9 and a[2].isdigit() and b[2].isdigit() and a[:2] + a[3:] == b[:2] + b[3:])
            for a, b in zip(old, new))

    def font_pair(self, root, rel, folder=None):
        match = re.fullmatch(r'([0-9a-f]{32})-(le64|le32d4)\.cache-([0-9]+)', rel.removeprefix(FONT_CACHES))
        if not match:
            return None
        digest, _, version = match.groups()
        for layout in FONT_CACHE_LAYOUTS:
            path = f'{FONT_CACHES}{digest}-{layout}.cache-{version}'
            if not plain_file(entry(root, path), 0o644):
                return None
            try:
                actual_version, actual_folder = font_cache((root / path).read_bytes(), layout)
            except (ValueError, OSError):
                return None
            if str(actual_version) != version or (folder is not None and actual_folder != folder):
                return None
            folder = actual_folder
        if hashlib.md5(folder.encode(), usedforsecurity=False).hexdigest() != digest:
            return None
        return folder

    def font_cache_rule(self, rel, before, after):
        if not plain_file(before, 0o644) or not plain_file(after, 0o644):
            return None
        folder = self.font_pair(self.new_root, rel)
        kind = self.font_folder(folder) if folder else None
        if not kind or self.font_pair(self.old_root, rel, folder) != folder:
            return None
        old_folder = folder[1:]
        if kind == 'link':
            target = entry(self.old_root, old_folder)['target']
            old_folder = posixpath.normpath(posixpath.join(posixpath.dirname(folder), target))[1:]
        if not self.image_folder(old_folder, root=self.old_root):
            return None
        self.font_caches.append(dict(path=rel, folder=folder, folder_kind=kind, change='rebuilt',
                                     format=rel.rsplit('-', 2)[-2].split('.')[0]))
        return 'build', 'B320 and B323: fc-cache --system-only --really-force regenerated both cache formats after adding Jersey 10 and JetBrains Mono'

    def package_rule(self, rel, before, after):
        labwc = self.policy['labwc_paths'].get(rel)
        if labwc:
            return 'package', PACKAGE_REASONS_29['labwc'] + '. ' + labwc
        if before is None and self.package_file(rel, after):
            return 'package', PACKAGE_REASONS_29['gtk4-layer-shell'] + '. File matches the RPM record'
        return None

    def generated_rule(self, rel, before, after):
        mode = 0o600 if rel == 'var/cache/ldconfig/aux-cache' else 0o644
        if rel in GENERATED_29 and all(plain_file(value, mode) for value in (before, after)):
            return 'generated', GENERATED_29[rel]
        if before is None and DNF_COMMANDLINE_29.fullmatch(rel) and plain_directory(after):
            # Exactly one new pair of empty folders, nothing below them (dry run 3's Codex review): a second
            # command-line folder, a packages folder under an older one, or a file in either stays unexplained.
            inventory, old = self.policy['inventory'], self.policy['old_inventory']
            folder = rel.removesuffix('/packages')
            folders = [path for path in inventory if path.startswith('var/cache/libdnf5/@commandline')]
            if sorted(folders) == [folder, folder + '/packages'] \
                    and folder not in old and folder + '/packages' not in old \
                    and plain_directory(inventory[folder]) and plain_directory(inventory[folder + '/packages']):
                return 'generated', DNF_COMMANDLINE_REASON_29
        return None

    def control_identity_problems(self, side, inventory):
        # R28 and R29 ship the declaration. systemd-sysusers normally creates the
        # account at boot, so the image databases can legitimately omit its rows.
        try:
            declaration = list(sysusers_lines(self.read(side, CONTROL_SYSUSERS))) \
                if plain_file(inventory.get(CONTROL_SYSUSERS), 0o644) else []
        except (OSError, ValueError):
            declaration = []
        if len(declaration) != 1 or not CONTROL_DECLARATION.fullmatch(declaration[0][1]):
            yield (f'Control sysusers rule in {side}: {CONTROL_SYSUSERS} must be a plain root:root 0644 file '
                   'with exactly the reviewed aresos-tools UID/GID 250 declaration')

        # Every directory systemd-sysusers reads (sysusers.d(5)); /run and /usr/local are absent in R28 and R29.
        # usr/local is a link to ../var/usrlocal in R28 and R29, so its real folder is scanned too.
        directories = ('usr/lib/sysusers.d', 'usr/local/lib/sysusers.d', 'var/usrlocal/lib/sysusers.d', 'run/sysusers.d',
                       'etc/sysusers.d')
        for directory in directories:
            if directory in inventory and inventory[directory]['kind'] != stat.S_IFDIR:
                yield f'Control sysusers rule in {side}: {directory} is not a directory'
        prefixes = tuple(directory + '/' for directory in directories)
        # Only .conf files are declarations. An /etc file of the same name can
        # mask the vendor declaration even if it is empty.
        configs = sorted(path for path in inventory if path.startswith(prefixes) and path.endswith('.conf'))
        for rel in configs:
            if rel == CONTROL_SYSUSERS:
                continue
            if posixpath.basename(rel) == 'aresos-tools.conf':
                # A file of the same name in /etc, /run or /usr/local masks the vendor declaration, even when empty.
                yield f'Control sysusers rule in {side}: {rel} overrides {CONTROL_SYSUSERS}'
                continue
            try:
                raw = self.read(side, rel) if inventory[rel]['kind'] == stat.S_IFREG else None
                for number, line in sysusers_lines(raw):
                    try:
                        if sysusers_claims_control(line):
                            yield f'Control sysusers rule in {side}: {rel}:{number} also claims aresos-tools or UID/GID 250'
                    except ValueError as error:
                        # Strict on purpose (dry run 3's reviews): a range, a path-derived ID, a specifier or an escape
                        # this parser can't resolve could still land on 250. None of the 50 files R28 and R29 ship
                        # hits this; image-checks.sh's full systemd-sysusers run and getent checks are the second proof.
                        yield f'Control sysusers rule in {side}: {rel}:{number}: {error}'
            except (OSError, ValueError):
                yield f'Control sysusers rule in {side}: {rel} is not a readable regular UTF-8 file'

        for rel in CONTROL_ACCOUNTS:
            kind = rel.removeprefix('etc/').rstrip('-')
            id_end = {'passwd': 4, 'group': 3}.get(kind, 2)
            try:
                raw = self.read(side, rel) if inventory.get(rel, {}).get('kind') == stat.S_IFREG else None
                if raw is None or b'\0' in raw:
                    raise ValueError
                rows = account_rows(raw)
            except (OSError, ValueError):
                yield f'Control account rule in {side}: {rel} is missing, unreadable or malformed'
                continue
            for row in rows:
                if row[0] == 'aresos-tools':
                    continue
                ids = row[2:id_end]
                if ((id_end > 2 and len(row) < id_end) or not row[0] or row[0] != row[0].strip()
                        or any(not re.fullmatch(r'[0-9]{1,10}', value) or int(value) >= 2**32 for value in ids)):
                    yield f'Control account rule in {side}: {rel} contains a malformed account row'
                    break
                if any(int(value) == 250 for value in ids):
                    yield f'Control account rule in {side}: {rel} has another account claiming UID/GID 250'
                    break
            if any(row[0] == 'aresos-tools' for row in rows) and not control_account_row(rel, raw):
                yield f'Control account rule in {side}: {rel} has a different or duplicate aresos-tools row'

    def extra(self):
        old, new = self.policy['old_inventory'], self.policy['inventory']
        # Even an identical or missing path can violate an independently required install.
        labwc = self.policy['labwc_evidence']
        problems = [labwc['error']] if 'error' in labwc else []
        for rel in sorted(self.config | CONFIG_REASONS_29.keys()):
            if rel not in self.config or rel not in CONFIG_REASONS_29 or not all(
                    self.matching_config(side, rel, inv.get(rel)) for side, inv in (('old', old), ('new', new))):
                problems.append('missing, retained or different os/config input: ' + rel)
        for rel in CONFIG_DIRECTORIES_29:
            if rel in old or not plain_directory(new.get(rel)):
                problems.append('new config directory missing or different: ' + rel)
        for side, inventory in (('old', old), ('new', new)):
            # R28 already uses this parent for the recovery drop-in.
            if not plain_directory(inventory.get(SESSION_DROPIN_DIRECTORY)):
                problems.append(f'existing session drop-in directory in {side}: {SESSION_DROPIN_DIRECTORY} '
                                'must be a plain root:root 0755 directory')
        for rel in self.MANIFEST_REASONS:
            if not all(self.manifest_matches(side, rel, inv.get(rel)) for side, inv in (('old', old), ('new', new))):
                problems.append('pinned input or image record missing or different: ' + rel)
        if old.get(GUARDIAN_LINK[0]) is not None or not exact_link(new.get(GUARDIAN_LINK[0]), GUARDIAN_LINK[1]):
            problems.append('guardian enable link missing or different')
        for rel, target in (CONSOLE_KEYMAP_LINK, DESKTOP_COMMAND, PRISM_COMMAND):
            if not exact_link(new.get(rel), target):
                problems.append('existing image link missing or different: ' + rel)
        rows = self.audit_rows()
        if rows is None or not all(plain_file(inv.get(UPDATERS), 0o644) for inv in (old, new)):
            problems.append('guardian updater audit row missing or different, or existing rows changed')
        rpm = self.policy['records']
        payload = {rel for rel, records in rpm.items() if any(not record['flags'] & RPMFILE_GHOST for record in records)}
        invalid = sorted(rel for rel in payload if not self.package_file(rel, new.get(rel)))
        if invalid or not payload or set(rpm) != {path[1:] for path in self.owned['gtk']}:
            problems.append('GTK layer-shell RPM inventory missing or different: ' + ', '.join(invalid))
        try:
            prism_ok = plain_file(new.get(PRISM_FILES), 0o644) and self.prism_files()
        except (UnicodeDecodeError, OSError):
            prism_ok = False
        if not prism_ok:
            problems.append('Prism bundle differs from the complete typed inventory or independently pinned file list')
        if not plain_file(new.get(SCHEMAS), 0o644) or not self.rebuilt_schemas()['matches']:
            problems.append('compiled schemas differ from deterministic rebuild with the image compiler and schema directory')
        missing = sorted(self.expected_alternatives.keys() - self.alternatives().keys())
        if missing:
            problems.append('alternatives groups missing or different from the reviewed mapping: ' + ', '.join(missing))
        try:
            crown = crown_digest(self.new_root / CROWN) if self.image_folder(CROWN) else None
        except OSError:
            crown = None
        pin = crown_pin()
        if crown != pin:
            problems.append('the Ares-Crown theme differs from its image-checks.sh pin')
        frame = self.frame_evidence()
        if not all(row['equal'] for row in frame.values()):
            problems.append('B329 frame or look pack differs from its image-checks.sh inventory and pin')
        font_dir = '/usr/share/fonts/aresos'
        digest = hashlib.md5(font_dir.encode(), usedforsecurity=False).hexdigest()
        if any(not self.image_folder(font_dir[1:], root=root)
               or self.font_pair(root, f'{FONT_CACHES}{digest}-le64.cache-9', font_dir) != font_dir
               for root in (self.old_root, self.new_root)):
            problems.append('AresOS system font caches missing or different in either format')
        if not self.control_entries():
            problems.append('Control install differs from R28 or its validated install record: ' + str(self.control_error))
        problems.extend(self.gh_problems(new))
        for side, inventory in (('old', old), ('new', new)):
            problems.extend(self.control_identity_problems(side, inventory))
        old_rc, new_rc = self.read('old', RC_XML), self.read('new', RC_XML)
        rc = rc_xml_changes(old_rc, new_rc) if all(self.matching_config(side, RC_XML, inv.get(RC_XML))
            for side, inv in (('old', old), ('new', new))) else None
        return dict(control=dict(previous_revision=self.revisions['old'], source_revision=self.revisions['new'],
                                 error=self.control_error, **self.control_evidence),
                    schema_rebuild=self.rebuilt_schemas(),
                    font_caches=sorted(self.font_caches, key=lambda row: row['path']), updaters=rows,
                    alternatives={name: dict(sorted(targets.items())) for name, (_, targets) in sorted(self.alternatives().items())},
                    theme=dict(image=crown, image_checks=pin, equal=crown == pin, **frame), rc_xml=rc, labwc=labwc), problems


# Changes on main since release 29's cut. Release 30's profile takes them over, as Classifier29 has the guardian's:
# the files and their reasons, the enable link and the unit's exact updater audit row (its name matches the audit's
# pattern, so os/policy/updater-allowlist.json carries its review).
AFTER_UPDATE_UNIT = 'usr/lib/systemd/system/aresos-after-update.service'
AFTER_UPDATE_LINK = ('etc/systemd/system/graphical.target.wants/aresos-after-update.service', '/' + AFTER_UPDATE_UNIT)
AFTER_UPDATE_AUDIT = dict(scope='system', name='aresos-after-update.service', state='enabled', suspicious=True,
                          commands=['ExecStart=/usr/libexec/aresos-after-update'], sources=['/' + AFTER_UPDATE_UNIT],
                          active_state=None, load_state=None, sub_state=None)
AFTER_UPDATE_REASONS = {
    AFTER_UPDATE_UNIT: '370: after every start, behind graphical.target, a time-limited root one-shot that nothing waits for',
    'usr/libexec/aresos-after-update': "370: runs the installed owner tools' check after a change, asks the desktop and "
                                       'writes /var/lib/aresos-change/health.json',
    AFTER_UPDATE_LINK[0]: '370: systemctl enable links graphical.target to the check after an update',
    'usr/share/aresos/policy/updater-allowlist.json': '370: the reviewed row for the check after an update; it installs nothing',
    UPDATERS: '370: updater audit adds the enabled check after an update with its one command',
}


PREVIOUS_30 = 'os/manifest/releases/29.json'
PREVIOUS_SOURCE_30 = '6731aafe4ddda2ff8e6a832e7c089517b4d673c6'
PREVIOUS_RECORD_SHA256_30 = '10a31c283cc401ebf14b02d8fa58c5d32e343ec0677a3c5904cade4d71c271e7'
PACKAGES_LOCK = 'os/packages.lock.json'
CHROME_PACKAGE = 'google-chrome-stable'
CHROME_LOCK = 'os/google-chrome.lock.json'
CHROME_RECORD = MANIFEST + 'google-chrome.lock.json'
CHROME_NEVRA_29 = 'google-chrome-stable-157.0.8103.50-1.x86_64'
CHROME_NEVRA_30 = 'google-chrome-stable-158.0.8127.107-1.x86_64'
CHROME_SHA256_30 = '064db0770a166e392d4b4d545b7651aeaf213d14a51105b3d777671b5d84816d'
# Chrome 157's header uses long sizes; RPM also exposes ordinary sizes through this tag.
CHROME_RPM_FILE_FORMAT = RPM_FILE_FORMAT.replace('%{FILESIZES}', '%{LONGFILESIZES}')
# CHROME_RPM_FILE_FORMAT, sorted in C locale. R29 comes from the installed 157 RPM
# header; R30 comes from Google's signature-checked RPM (resolve 47100741340).
CHROME_HEADER_SHA256_30 = {
    CHROME_NEVRA_29: 'a961ca0ef4c8f6d2778a19123a0e53ec3ac43f6e40880e1e6e73df2fbe11e476',
    CHROME_NEVRA_30: 'c2a922cc286843a999c6039bd9b2314a4229b8bdd274a2035da4498bcd6edfb7',
}
CHROME_RPM_OPT = 'opt/google/'
CHROME_IMAGE_OPT = 'usr/lib/' + CHROME_RPM_OPT
CHROME_CRON = 'etc/cron.daily/google-chrome'
CHROME_STABLE_COMMAND = 'usr/bin/google-chrome-stable'
CHROME_SANDBOX = CHROME_IMAGE_OPT + 'chrome/chrome-sandbox'
PORTAL_PIN = 'os/manifest/input-portal.sha256'
PORTAL_RECORD = MANIFEST + 'input-portal.sha256'
PORTAL_BINARY = 'usr/libexec/aresos-input-portal'
PORTAL_FILES = {
    'usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.aresos-input.service': ('data/org.freedesktop.impl.portal.desktop.aresos-input.service', 0o644),
    'usr/share/xdg-desktop-portal/portals/aresos-input.portal': ('data/aresos-input.portal', 0o644),
    'usr/share/aresos/input-portal/allowed-apps': ('data/allowed-apps', 0o644),
    'usr/share/licenses/aresos-input-portal/LICENSE': ('LICENSE', 0o644),
}
PORTAL_DIRECTORIES = ('usr/share/aresos/input-portal', 'usr/share/licenses/aresos-input-portal')
IMAGE_SOURCES_30 = IMAGE_SOURCES_29 + (
    '.gitattributes', 'os/ci/build-mod.sh', 'os/locked_rpms.py', 'os/deskflow-stable.json', 'os/deskflow-rpm.sh',
    ALTERNATIVES_MANIFEST_28, PORTAL_PIN, 'os/mod-build.sh', 'os/mod_store.py',
    *('os/input-portal/' + path for path in ('build.sh', 'toolchain.env', 'Cargo.toml', 'Cargo.lock', 'LICENSE', 'data', 'src')),
)
JAVA_NAMES_30 = {'java-25-openjdk-headless', 'java-25-openjdk-crypto-adapter'}
JAVA_REVIEW_30 = 'be9f721eed83bd10be5a6cd122ac318e29f7fe38'  # 368c, resolve 47005533589.
DESKFLOW_ENTRY = 'usr/share/applications/org.deskflow.deskflow.desktop'
DESKFLOW_PACKAGES = {'deskflow', 'libportal'}
DESKFLOW_DIRECTORIES_30 = {'usr/share/deskflow', 'usr/share/deskflow/translations'}
HICOLOR_30 = 'usr/share/icons/hicolor/'
ICON_CACHE_30 = HICOLOR_30 + 'icon-theme.cache'
PACKAGE_REASONS_30 = {
    **dict.fromkeys(JAVA_NAMES_30, '368c: replace the old Java 25 RPM with its November security update'),
    'deskflow': '321: add the Fedora Deskflow RPM from the stable receipt',
    'libportal': '321: add the libportal runtime required by Deskflow',
    'labwc': '321 and 368: rebuild labwc with capture-layer fixes. 373b adds delayed double-click when its patch is in the lock',
    CHROME_PACKAGE: '375d: replace Chrome 157 with the pinned stable Chrome 158 RPM',
}
HOME_MODULES = 'usr/lib/aresos-home/aresos_home'
CONFIG_REASONS_30 = {
    **{f'{HOME_MODULES}/{name}.py': f'{reason}: {name} module of the native home' for name, reason in (
        ('__init__', '362'), ('finder', '362'), ('helper', '362, 365 and 366'), ('look', '362 and 366'),
        ('paint', '362'), ('pictures', '362'), ('process', '365'), ('search', '366'),
        ('surfaces', '362, 365 and 366'), ('town', '362'))},
    'usr/libexec/aresos-desktop': '361, 365, 366, 371 and 372a+b: session helper, native home, search, Prism start and planned stops. 372c removes the pin-file dependency if included',
    'usr/libexec/aresos-desktop-java': '361: give the mod the session helper channel',
    'usr/libexec/aresos-home': '365 and 366: entry point for the native home and outside search',
    'usr/libexec/aresos-laptop-home': '362 and 365: use the native home modules',
    'usr/libexec/aresos-prism-start': '371: start Prism without the offline prompt',
    'usr/libexec/aresos-shell': '361, 365, 366 and 321: coordinate the session, native home, search and Deskflow',
    'usr/bin/aresos-input-sharing': '321: entry point for the sharing switch',
    'usr/libexec/aresos-input-sharing-set': '321: apply the reviewed polkit authorization for the sharing switch',
    'usr/libexec/aresos-deskflow': '321 and 321b: guarded launcher and takeover of an existing Deskflow core',
    'usr/libexec/aresos-deskflow-login': '321: start Deskflow at login when enabled',
    DESKFLOW_ENTRY: '321: replace the net-shared Fedora entry with the guarded launcher',
    'usr/share/applications/org.aresos.InputSharing.desktop': '321: desktop entry for the sharing switch',
    'usr/share/aresos/apps/org-deskflow-deskflow.json': '321: add Deskflow to the AresOS catalogue',
    'usr/share/aresos/labwc/autostart': '321: start the Deskflow login launcher with labwc',
    'usr/share/polkit-1/actions/org.aresos.input-sharing.policy': '321: require authorization to enable input sharing',
    'usr/share/xdg-desktop-portal/aresos-portals.conf': '321: route capture and clipboard through the AresOS input portal',
    RC_XML: '366 and 321: outside search, release and recovery bindings. 373: outer snap range and double-click timing',
    AFTER_UPDATE_UNIT: AFTER_UPDATE_REASONS[AFTER_UPDATE_UNIT],
    'usr/libexec/aresos-after-update': AFTER_UPDATE_REASONS['usr/libexec/aresos-after-update'],
}
RC_ROW_REASONS_30 = {
    'keyboard: <keybind key="Super_L"': '366: open outside search on release of Super',
    'keyboard: <keybind allowWhenInhibited="yes" key="W-S-Escape"': '321: release Deskflow capture',
    'keyboard: <keybind allowWhenInhibited="yes" key="W-C-Escape"': '366 and 321: stop search and release capture before recovery',
    'keyboard: <keybind key="W-C-Escape"': '366 and 321: replace the old recovery binding',
    'snapping: <snapping>': '373: snap only within two pixels of the outer edge',
    'mouse: <doubleClickTime>': '373: use a 350 ms double-click interval',
}
RC_XML_PINS_30 = {
    False: '9e3dbd8bed744c73379acedc78475eb82d29b3914e44f13b54b853550420812f',
    True: '367cbc1f2312bc4bf94e0bcd07d888431b4971b8bafa0ec3b4288e5d86021cef',
}
AFTER_UPDATE_ALLOWLIST = 'usr/share/aresos/policy/updater-allowlist.json'
COUNTME_30 = {path for path, _ in GENERATED_28 if path.endswith('/countme')}
DNF_REPO_DIRECTORIES_30 = {'var/lib/dnf/repos'} | {posixpath.dirname(path) for path in COUNTME_30}
LINKER_CACHE_30 = 'etc/ld.so.cache'
GENERATED_30 = {path: '368b, 368c and 321: ' + reason for path, reason in GENERATED_29.items()
                if path not in COUNTME_30}
GENERATED_30[LINKER_CACHE_30] = '321 and 368c: ldconfig cache mappings match a fresh rebuild from the installed libraries'
GENERATED_30[RPM_DATABASE] = '321, 368c and 375d: RPM database for Deskflow, libportal, labwc, Java and Chrome, with full NEVRA lists compared'


def previous_release30():
    """The signed predecessor's pinned record, shared with the caller that verifies and pulls it."""
    raw = pathlib.Path(PREVIOUS_30).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == PREVIOUS_RECORD_SHA256_30, 'STOP: release 29 record hash differs'
    return json.loads(raw)


def mod_pin_only30(before, after):
    def unpin(raw):
        lock = json.loads(raw)
        jar, = [row for row in lock['mods'] if row.get('file') == 'aresos.jar']
        if 'url' in jar or not re.fullmatch('[0-9a-f]{64}', jar.pop('sha256')):
            raise ValueError('invalid AresOS jar pin')
        return lock, jar.pop('prebuilt', None)

    try:
        old, old_prebuilt = unpin(before)
        new, new_prebuilt = unpin(after)
        return json.dumps(old, sort_keys=True) == json.dumps(new, sort_keys=True) \
            and (old_prebuilt is None or new_prebuilt is not None)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def mod_pin30(revision, raw):
    jar, = [row for row in json.loads(raw)['mods'] if row.get('file') == 'aresos.jar']
    assert 'url' not in jar and re.fullmatch('[0-9a-f]{64}', jar['sha256']), 'invalid AresOS jar pin'
    recipe, _ = source_module(revision, 'os/mod_store.py')
    paths = ('os/mod-build.sh', 'os/Containerfile', 'os/minecraft/desktop.lock.json')
    with tempfile.TemporaryDirectory() as folder:
        tree = pathlib.Path(folder)
        for path in paths:
            target = tree / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(git_bytes(revision, path))
        recipe.OS = tree / 'os'
        identity = dict(mod_tree=git('rev-parse', f'{revision}:mod', text=True).strip(),
                        build_mod_sha256=hashlib.sha256(git_bytes(revision, 'os/ci/build-mod.sh')).hexdigest(),
                        attributes_sha256=hashlib.sha256(git_bytes(revision, '.gitattributes')).hexdigest())
        recipe.release_pin(jar, recipe.identity(revision, json.dumps(dict(revision=revision, identity=identity))))


def verify_source30(previous, main_base):
    main, problems = verify_sources(previous, main_base, '29', PREVIOUS_SOURCE_30, IMAGE_SOURCES_29, IMAGE_SOURCES_30, {
        'os/minecraft/desktop.lock.json': ('361 and 368d: renew only the AresOS jar SHA-256 and its prebuilt store pin', mod_pin_only30),
    })
    if not problems:
        main['source_trees'] = [dict(path=path, tree=git('rev-parse', f'HEAD:{path}', text=True).strip()) for path in IMAGE_SOURCES_30]
        revision = os.environ['GITHUB_SHA']
        try:
            raw = git_bytes(revision, 'os/minecraft/desktop.lock.json')
            assert mod_pin_only30(git_bytes(PREVIOUS_SOURCE_30, 'os/minecraft/desktop.lock.json'), raw), \
                'desktop lock changes more than the AresOS jar pin'
            mod_pin30(revision, raw)
        except (AssertionError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
            problems.append(f'361 and 368d mod pin: {error}')
    return main, problems


def labwc_pin30(revision):
    stage, recipe = source_module(revision, LABWC_STAGE_29)
    try:
        lock = stage.validate_lock(json.loads(git_bytes(revision, LABWC_LOCK_29)))
    except stage.Refusal as error:
        raise ValueError(f'labwc lock for {revision}: {error}') from error
    assert stage.VARYING_SECTIONS == LABWC_VARYING_SECTIONS_29 and stage.PINNED_BINARIES == LABWC_BINS_29, \
        'labwc stage differs from the reviewed sections or binaries'
    patches = [lock['patch']] if 'patch' in lock else lock['patches']
    for patch in patches:
        actual = hashlib.sha256(git_bytes(revision, 'os/labwc/' + patch['file'])).hexdigest()
        assert patch['sha256'] == actual, 'labwc patch differs from its lock: ' + patch['file']
    return lock['result'], recipe


def rpm_name(nevra):
    return nevra.rsplit('-', 2)[0]


def chrome_pins30(old, new):
    previous, candidate = map(json.loads, (old, new))
    expected = previous | dict(nevra=CHROME_NEVRA_30, sha256=CHROME_SHA256_30,
                               url=previous['url'].replace(previous['nevra'], CHROME_NEVRA_30))
    assert previous['nevra'] == CHROME_NEVRA_29 and candidate == expected, \
        'STOP: Chrome RPM pins differ from the reviewed release 29 and 375d pins'
    return dict(old=previous['nevra'], new=candidate['nevra'])


def package_diff30(old, new, old_entries, new_entries, chrome, labwc):
    assert [row for row in old_entries if rpm_name(row['nevra']) not in JAVA_NAMES_30] == [
        row for row in new_entries if rpm_name(row['nevra']) not in JAVA_NAMES_30 | DESKFLOW_PACKAGES
    ], 'STOP: unrelated R30 download lock change'
    assert sorted(rpm_name(row['nevra']) for row in new_entries if rpm_name(row['nevra']) in DESKFLOW_PACKAGES) \
        == sorted(DESKFLOW_PACKAGES), 'STOP: unexpected additions to the R30 download lock'
    java = [row for row in json.loads(git_bytes(JAVA_REVIEW_30, PACKAGES_LOCK))['packages']
            if rpm_name(row['nevra']) in JAVA_NAMES_30]
    assert [row for row in new_entries if rpm_name(row['nevra']) in JAVA_NAMES_30] == java, \
        'STOP: Java differs from the 368c pins'
    effective = {}
    for side, entries, installed in (('old', old_entries, old), ('new', new_entries, new)):
        pin = labwc[side]
        locked = [row['nevra'] for row in entries]
        assert locked.count(pin['replaces']) == 1 and pin['replaces'] == LABWC_FEDORA_29, 'STOP: unexpected Fedora labwc swap input'
        lock = {nevra: rpm_name(nevra) for nevra in locked if nevra != pin['replaces']}
        lock.update({pin['nevra']: 'labwc', chrome[side]: CHROME_PACKAGE})
        effective[side] = list(lock)
        for nevra, name in lock.items():
            assert installed.get(nevra) == name, f'STOP: {side} image is missing locked RPM {nevra}'
        for name in PACKAGE_REASONS_30.keys() | {'gh'}:
            actual = {nevra for nevra, rpm in installed.items() if rpm == name}
            assert actual == {nevra for nevra, rpm in lock.items() if rpm == name}, f'STOP: {side} has an unexpected {name} RPM'
    rows, added, removed = package_diff(old, new, effective['old'], effective['new'], PACKAGE_REASONS_30)
    assert set(removed) == set(effective['old']) - set(effective['new']), 'STOP: removed RPMs differ from the lock change'
    return rows, added, removed


def check_rpm_states30(rpm, nevra, paths, net_shared=()):
    states = image_diff.command(*rpm, '-q', '--qf', r'[%{FILESTATES:fstate}|%{FILENAMES}\n]', nevra).splitlines()
    rows = [line.partition('|') for line in states]
    assert len(rows) == len(paths) and {path for _, _, path in rows} == set(paths), \
        'RPM file states differ from the file list: ' + nevra
    assert {path for state, _, path in rows if state == 'net shared'} == set(net_shared), \
        'unexpected net-shared RPM entry: ' + nevra
    for state, _, path in rows:
        assert state == ('net shared' if path in net_shared else 'normal'), f'unexpected RPM file state {state}: {path}'


def chrome_payload30(image, nevra, records, inventory, payload):
    """Check what the packages layer leaves after Chrome's RPM transaction."""
    for rel, target in (CHROME_LINKS | CHROME_NSS_LINKS).items():
        assert exact_link(inventory.get(rel), target), 'missing or different Chrome link: /' + rel
    directory = CHROME_IMAGE_OPT.rstrip('/')
    assert plain_directory(inventory.get(directory)), 'missing or different Chrome directory: /' + directory
    defaults = inventory.get('etc/default/google-chrome')
    assert plain_file(defaults, 0o644) and defaults['sha256'] == hashlib.sha256(CHROME_DEFAULTS).hexdigest(), \
        'Chrome updater defaults differ from the build'
    expected = set(payload) | {'/' + rel for rel in CHROME_NSS_LINKS}
    extra = {rel for rel in inventory if rel.startswith(CHROME_IMAGE_OPT) and '/' + rel not in expected}
    assert not extra, 'extra paths in the Chrome tree: ' + ', '.join(sorted(extra))
    assert CHROME_CRON not in inventory, 'Chrome cron job returned: /' + CHROME_CRON
    repos = [rel for rel in inventory if rel.startswith('etc/yum.repos.d/') and
             ('google' in rel.lower() or 'chrome' in rel.lower())]
    assert not repos, 'Chrome repository file returned: ' + ', '.join(sorted(repos))
    assert not {'opt/google', 'var/opt/google', 'etc/apparmor.d/google-chrome-stable'} & inventory.keys(), \
        'unexpected Chrome files outside the image tree'
    # RPM keeps normal file states after mv/rm/ln. Its verification still uses the
    # original paths and is expected to see the missing files and the retargeted link.
    verification = rpm_verify(image, [nevra], options=('--nomtime',))
    expected = {('missing', '/' + rel) for rel in records if rel.startswith(CHROME_RPM_OPT) or rel == CHROME_CRON}
    expected.add(('....L....', '/' + CHROME_STABLE_COMMAND))
    actual = {tuple(line.split()) for line in verification['lines']}
    assert verification['exit_code'] == 1 and verification['line_count'] == len(expected) and actual == expected, \
        f'unexpected Chrome rpm verification for {nevra}: missing {sorted(expected - actual)[:5]}, ' \
        f'extra {sorted(actual - expected)[:5]}, exit {verification["exit_code"]}, lines {verification["line_count"]}'
    return verification


def package_payload30(image, nevras, inventory):
    """Every non-ghost payload row is checked, including paths equal in both images."""
    rpm = ('podman', 'run', '--pull=never', '--network=none', '--read-only', '--rm', '--entrypoint=/usr/bin/rpm', image)
    paths = collections.defaultdict(set)
    verification = rpm_verify(image, [nevra for nevra in nevras if rpm_name(nevra) != CHROME_PACKAGE])
    evidence = dict(verification=verification, payload={})
    assert not verification or (not verification['exit_code'] and not verification['line_count']), \
        'rpm verification failed or produced unexpected output'
    for nevra in nevras:
        name = rpm_name(nevra)
        chrome = name == CHROME_PACKAGE
        listed = image_diff.command(*rpm, '-ql', nevra).splitlines()
        output = image_diff.command(*rpm, '-q', '--qf', CHROME_RPM_FILE_FORMAT if chrome else RPM_FILE_FORMAT, nevra)
        records = rpm_files(output)
        assert records and len(listed) == len(records) and set(listed) == {'/' + rel for rel in records}, \
            'RPM file list and records differ: ' + nevra
        if chrome:
            digest = hashlib.sha256(('\n'.join(sorted(output.splitlines())) + '\n').encode()).hexdigest()
            assert digest == CHROME_HEADER_SHA256_30[nevra], 'Chrome RPM file records differ from the reviewed header: ' + nevra
        net_shared = ['/' + DESKFLOW_ENTRY] if name == 'deskflow' else []
        check_rpm_states30(rpm, nevra, listed, net_shared)
        payload = []
        for rel, rows in records.items():
            assert posixpath.normpath('/' + rel) == '/' + rel and len(rows) == 1, 'invalid RPM path: /' + rel
            if chrome:
                if rel == CHROME_CRON or rel in CHROME_LINKS:
                    continue
                if rel.startswith(CHROME_RPM_OPT):
                    rel = 'usr/lib/' + rel
            if rows[0]['flags'] & RPMFILE_GHOST or '/' + rel in net_shared:
                continue
            allowed = 0o4000 if chrome and rel == CHROME_SANDBOX else 0
            assert rpm_file_matches(rows, inventory.get(rel), allowed_special_mode=allowed), \
                'missing or different non-ghost RPM file: /' + rel
            paths[rel].add(name)
            payload.append('/' + rel)
        assert payload, 'no verified RPM payload: ' + nevra
        evidence['payload'][nevra] = dict(files=sorted(payload), net_shared=net_shared)
        if chrome:
            evidence['payload'][nevra]['verification'] = chrome_payload30(image, nevra, records, inventory, payload)
    return paths, evidence


def check_linker_cache30(image):
    def mappings(output):
        header, *rows = output.splitlines() or ['']
        count = re.fullmatch(r"[0-9]+ libs? found in cache `[^']+'", header)
        if rows and rows[-1].startswith('Cache generated by: '):
            rows.pop()
        parsed = [re.fullmatch(r'\s*(\S+) \(([^)]+)\) => (/\S+)', row) for row in rows]
        assert count and rows and int(header.split()[0]) == len(rows) and all(parsed), 'invalid linker cache listing'
        return [row.groups() for row in parsed]

    run = ('podman', 'run', '--pull=never', '--network=none', '--read-only', '--rm', '--env=LC_ALL=C')
    installed = image_diff.command(*run, '--entrypoint=/usr/bin/ldconfig', image, '-p', '-C', '/' + LINKER_CACHE_30)
    # Ignore the auxiliary cache and leave symlinks alone. Both cache outputs have scratch space.
    rebuilt = image_diff.command(*run, '--tmpfs', '/tmp', '--tmpfs', '/var/cache/ldconfig',
                                 '--entrypoint=/usr/bin/sh', image, '-ec',
                                 '/usr/bin/ldconfig -i -X -C /tmp/ld.so.cache && '
                                 '/usr/bin/ldconfig -p -C /tmp/ld.so.cache')
    installed_rows = mappings(installed)
    # The order of duplicate sonames can affect library selection.
    for actual, expected in itertools.zip_longest(installed_rows, mappings(rebuilt)):
        assert actual == expected, ('linker cache mappings differ from the candidate rebuild '
                                    f'(installed {actual!r}, rebuilt {expected!r})')
    return dict(mappings=len(installed_rows), matches_rebuild=True)


class Classifier30(Classifier29):
    """Compare R30 with the released R29, including the installs already present on both sides."""

    previous_source = PREVIOUS_SOURCE_30
    new_executables = {path for path in CONFIG_REASONS_30 if path.startswith(('usr/bin/', 'usr/libexec/'))}
    old_labwc = old_gh = True
    config_reasons = CONFIG_REASONS_30
    directories = {
        'usr/lib/aresos-home': '362: parent directory of the native home modules',
        HOME_MODULES: '362 and 366: Python package for the native home and search',
        **dict.fromkeys(PORTAL_DIRECTORIES, '321: input portal install directory'),
    }
    MANIFEST_REASONS = {
        MANIFEST + 'packages.lock.json': '321 and 368c: download lock adds Deskflow and libportal and renews Java',
        MANIFEST + 'packages.txt': '321, 368c and 375d: installed RPM inventory after the labwc, Java and Chrome replacements and Deskflow install',
        CHROME_RECORD: '375d: installed Chrome RPM lock from each image source',
        LABWC_RECORD: '321, 368 and 373b: installed labwc lock from the source of each rebuild',
        MOD_JAR: '361: session helper support in the AresOS jar. 368d: checked store jar when using the prebuilt stage',
        MOD_RECORD: '361 and 368d: bind the installed jar SHA-256 and pin to the image source revision',
        DESKTOP_LOCK: '361 and 368d: renew the AresOS jar pin and record the prebuilt store when present',
        AFTER_UPDATE_ALLOWLIST: AFTER_UPDATE_REASONS[AFTER_UPDATE_ALLOWLIST],
    }
    CONTROL_REASONS = {
        CONTROL_RECORD: '331 and 375: record the new image source revision and the rebuilt Chrome bundle',
        **{f'{CHROME_BUNDLE_29}/{name}': f'18c-b and 375: regenerate {name} for the build’s own verified extension key'
           for name in ('extension.crx', 'policy.json', 'native-host.json', 'update.xml')},
    }

    def __init__(self, roots, packages, owned, policy):
        super().__init__(roots, packages, owned, policy)
        lock = json.loads(git_bytes(self.revisions['new'], LABWC_LOCK_29))
        patches = lock['patches'] if 'patches' in lock else [lock['patch']]
        drag_after_click = any(patch['file'] == '0003-drag-after-click.patch' for patch in patches)
        self.config_pins = {RC_XML: RC_XML_PINS_30[drag_after_click]}
        portal_pin = git_bytes(self.revisions['new'], PORTAL_PIN)
        assert re.fullmatch(rb'[0-9a-f]{64}  /usr/libexec/aresos-input-portal\n', portal_pin), 'STOP: invalid portal pin'
        self.portal_outputs = {PORTAL_BINARY: (portal_pin[:64].decode(), 0o755),
                               PORTAL_RECORD: (hashlib.sha256(portal_pin).hexdigest(), 0o644)}
        self.portal_outputs.update({rel: (hashlib.sha256(git_bytes(self.revisions['new'], 'os/input-portal/' + path)).hexdigest(), mode)
                                    for rel, (path, mode) in PORTAL_FILES.items()})

    def load_alternatives(self):
        self.alternative_pins = {}
        for side, revision in self.revisions.items():
            raw = git_bytes(revision, ALTERNATIVES_MANIFEST_28)
            pin = json.loads(raw)
            assert pin['package'] in json.loads(git_bytes(revision, PACKAGES_LOCK))['packages'] \
                and pin['package']['nevra'] in self.packages[side], 'STOP: Java alternatives pin differs from installed Java'
            if side == 'new':
                assert raw == git_bytes(JAVA_REVIEW_30, ALTERNATIVES_MANIFEST_28), 'STOP: Java alternatives differ from the 368c review'
            self.alternative_pins[side] = pin['groups']
        self.alternative_groups = None

    def paired_alternatives(self):
        if self.alternative_groups is None:
            self.alternative_groups = {side: self.alternatives_at(root, self.alternative_pins[side],
                                                                 existing=True, require_auto=True, require_no_family=True)
                                       for side, root in (('old', self.old_root), ('new', self.new_root))}
        return self.alternative_groups

    def classify(self, rel, before, after):
        return None if before == after else super().classify(rel, before, after)

    def config_rule(self, rel, before, after):
        if rel in self.config_reasons and rel in self.config and all(
                self.matching_config(side, rel, value) for side, value in (('old', before), ('new', after))):
            return 'config', self.config_reasons[rel]
        if rel in self.directories and before is None and plain_directory(after):
            return 'config', self.directories[rel]
        return None

    def audit_rows(self):
        return self.audit_addition(AFTER_UPDATE_AUDIT, (GUARDIAN_AUDIT, CONTROL_AUDIT, CONSOLE_KEYMAP_AUDIT),
                                   AFTER_UPDATE_REASONS[UPDATERS])

    def manifest_matches(self, side, rel, value):
        if rel == CHROME_RECORD:
            return plain_file(value, 0o644) and self.read(side, rel) == git_bytes(self.revisions[side], CHROME_LOCK)
        if rel == AFTER_UPDATE_ALLOWLIST:
            return plain_file(value, 0o644) and self.read(side, rel) == git_bytes(
                self.revisions[side], 'os/policy/updater-allowlist.json')
        return super().manifest_matches(side, rel, value)

    def manifest_rule(self, rel, before, after):
        if rel in self.MANIFEST_REASONS and self.manifest_matches('old', rel, before) \
                and self.manifest_matches('new', rel, after):
            return 'build' if rel == MOD_JAR else 'manifest', self.MANIFEST_REASONS[rel]
        if rel in self.CONTROL_REASONS and rel in self.control_entries():
            return 'control', self.CONTROL_REASONS[rel]
        if rel == UPDATERS and all(plain_file(value, 0o644) for value in (before, after)) and self.audit_rows():
            return 'manifest', AFTER_UPDATE_REASONS[UPDATERS]
        return None

    def build_rule(self, rel, before, after):
        if rel == AFTER_UPDATE_LINK[0] and before is None and exact_link(after, AFTER_UPDATE_LINK[1]):
            return 'build', AFTER_UPDATE_REASONS[rel]
        if rel in self.portal_outputs:
            digest, mode = self.portal_outputs[rel]
            if before is None and plain_file(after, mode) and after['sha256'] == digest:
                return 'build', '321, 321b and 321c: input portal output matches the source file or executable pin'
        if rel.startswith(FONT_CACHES) and self.font_cache_rule(rel, before, after):
            return 'build', '23b and 375: rebuild the paired system font caches from the existing fonts'
        if rel in ('etc/shadow', 'etc/shadow-') and self.shadow_change(rel, before, after):
            return 'build', '18c and 375: refresh existing account creation dates during the image build'
        return None

    def package_rule(self, rel, before, after):
        labwc = self.policy['labwc_paths'].get(rel)
        if labwc:
            return 'package', PACKAGE_REASONS_30['labwc'] + '. ' + labwc
        if rel.startswith(ALTERNATIVES_ADMIN):
            name = rel.removeprefix(ALTERNATIVES_ADMIN)
            if all(name in groups for groups in self.paired_alternatives().values()):
                return 'package', '368c: Java alternatives record matches both reviewed priorities and all link chains'
        if rel in DESKFLOW_DIRECTORIES_30 and before is None and plain_directory(after):
            return 'package', '321: parent directory of the installed Deskflow payload'
        old, new = (self.policy['payloads'][side].get(rel, set()) for side in ('old', 'new'))
        # Package metadata was checked against the exact inventories before classification.
        if (old or before is None) and (new or after is None) and (old or new):
            reason = '. '.join(PACKAGE_REASONS_30[name] for name in sorted(old | new))
            if CHROME_PACKAGE in old | new and rel.startswith(CHROME_IMAGE_OPT):
                reason += '. RPM payload moved from /opt/google to /usr/lib/opt/google by the packages layer'
            return 'package', reason
        return None

    def generated_rule(self, rel, before, after):
        if rel in COUNTME_30 and plain_file(before, 0o644) and after is None:
            return 'generated', '368b: local RPM store leaves no Fedora mirror countme marker'
        if rel in DNF_REPO_DIRECTORIES_30 and plain_directory(before) and after is None:
            return 'generated', '368b: local RPM store leaves no Fedora mirror state directory'
        if rel == ICON_CACHE_30 and (before is None or plain_file(before, 0o644)) and plain_file(after, 0o644):
            if any(path.startswith(HICOLOR_30) and path != rel and 'deskflow' in packages
                   and self.policy['inventory'][path]['kind'] == stat.S_IFREG
                   for path, packages in self.policy['payloads']['new'].items()):
                return 'generated', '321: Fedora icon trigger rebuilds the hicolor cache for the Deskflow icons'
        mode = 0o600 if rel == 'var/cache/ldconfig/aux-cache' else 0o644
        if rel in GENERATED_30 and all(plain_file(value, mode) for value in (before, after)):
            return 'generated', GENERATED_30[rel]
        return None

    def compare_control(self):
        from control import chrome_image
        from cryptography.exceptions import InvalidSignature

        typed, records = {}, {}
        with tempfile.TemporaryDirectory() as folder:
            for side, root, inventory in (('old', self.old_root, self.policy['old_inventory']),
                                          ('new', self.new_root, self.policy['inventory'])):
                tree = pathlib.Path(folder) / side
                tree.mkdir()
                revision = self.revisions[side]
                control_source29(revision, tree, chrome=True)
                expected = control_install_map(tree)
                record = records[side] = json.loads(self.read(side, CONTROL_RECORD))
                assert all(plain_directory(inventory.get(path)) for path in CHROME_LINK_PARENTS_29), 'Chrome link parent metadata'
                assert 'var/lib/aresos-control' not in inventory and CHROME_SITES_29 not in inventory, 'Chrome sites state in image'
                chrome_image.compare(record, expected, tree / 'control')
                bundle = record['chrome_extension']
                try:
                    chrome_image.bundle_content({name: self.read(side, f'{CHROME_BUNDLE_29}/{name}')
                                                 for name in chrome_image.NAMES}, bundle)
                except InvalidSignature as error:
                    raise AssertionError(f'invalid Chrome CRX signature in {side}') from error
                typed[side] = control_inventory(root, revision, expected=expected, requirements=tree / 'control/requirements.lock',
                                                extension_files=bundle['files'])
        old, new = records['old'], records['new']
        assert old['chrome_build'] == self.policy['previous_control']['chrome_build'], 'Chrome build differs from the R29 record'
        assert all(old[field] == new[field] for field in ('chrome_build', 'requirements_lock', 'wheels', 'vendor', 'gh')), \
            'Control build, gh or vendor differs from R29'
        before, after = typed['old'], typed['new']
        changed = {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
        assert CONTROL_RECORD in changed and changed <= self.CONTROL_REASONS.keys(), \
            'unreviewed Control install delta: ' + ', '.join(sorted(changed - self.CONTROL_REASONS.keys()))
        self.control_evidence = dict(chrome_build=new['chrome_build'], chrome_extension=new['chrome_extension'], gh=new['gh'],
                                     install_changes=sorted(changed), previous_revision=self.revisions['old'],
                                     source_revision=self.revisions['new'])
        return {path: after[path] for path in changed}

    def extra(self):
        old, new = self.policy['old_inventory'], self.policy['inventory']
        labwc = self.policy['labwc_evidence']
        problems = [labwc['error']] if 'error' in labwc else []
        for rel in sorted(self.config ^ self.config_reasons.keys()):
            problems.append('unreviewed config change or reason for unchanged path: ' + rel)
        for rel in sorted(self.config & self.config_reasons.keys()):
            if not self.config_rule(rel, old.get(rel), new.get(rel)):
                problems.append('changed os/config path missing or different: ' + rel)
        for rel in self.directories:
            if not self.config_rule(rel, old.get(rel), new.get(rel)):
                problems.append('new directory missing or different: ' + rel)
        for rel in self.portal_outputs:
            if not self.build_rule(rel, old.get(rel), new.get(rel)):
                problems.append('input portal output missing or different: ' + rel)
        for rel in self.MANIFEST_REASONS.keys() | {GH_BINARY_29, GH_RECORD_29}:
            if not all(self.manifest_matches(side, rel, inv.get(rel)) for side, inv in (('old', old), ('new', new))):
                problems.append('pinned input or image record missing or different: ' + rel)
        if self.mod_pins['old'] == self.mod_pins['new']:
            problems.append('361 mod changes require a renewed AresOS jar pin')
        if not self.build_rule(AFTER_UPDATE_LINK[0], old.get(AFTER_UPDATE_LINK[0]), new.get(AFTER_UPDATE_LINK[0])):
            problems.append('after-update enable link missing or different')
        rows = self.audit_rows()
        if rows is None or not all(plain_file(inv.get(UPDATERS), 0o644) for inv in (old, new)):
            problems.append('after-update audit row missing or different, or existing rows changed')
        for rel in COUNTME_30:
            if not self.generated_rule(rel, old.get(rel), new.get(rel)):
                problems.append('expected countme removal missing or different: ' + rel)
        groups = self.paired_alternatives()
        for side, inventory in (('old', old), ('new', new)):
            missing = self.alternative_pins[side].keys() - groups[side].keys()
            if missing:
                problems.append(f'{side} Java alternatives missing or different: ' + ', '.join(sorted(missing)))
            problems.extend(self.gh_problems(inventory, side))
            problems.extend(self.control_identity_problems(side, inventory))
            for rel, target in (GUARDIAN_LINK, CONSOLE_KEYMAP_LINK, DESKTOP_COMMAND, PRISM_COMMAND):
                if not exact_link(inventory.get(rel), target):
                    problems.append(f'existing image link missing or different in {side}: {rel}')
        # A regular file from an old RPM cannot survive outside the new payload unless it belongs to the pinned base.
        old_payload, new_payload = (self.policy['payloads'][side] for side in ('old', 'new'))
        for rel in old_payload.keys() - new_payload.keys():
            value = new.get(rel)
            if value and value['kind'] != stat.S_IFDIR and value != entry(self.base_root, rel):
                problems.append('removed RPM payload retained: ' + rel)
        if not self.control_entries():
            problems.append('Control install differs from the R29/R30 sources or records: ' + str(self.control_error))
        rc = rc_xml_changes(self.read('old', RC_XML), self.read('new', RC_XML)) if self.config_rule(
            RC_XML, old.get(RC_XML), new.get(RC_XML)) else None
        rc_reasons = {row: reason for row in (*rc['added'], *rc['removed'])
                      for prefix, reason in RC_ROW_REASONS_30.items() if row.startswith(prefix)} if rc else {}
        if rc and set(rc_reasons) != set(rc['added'] + rc['removed']):
            problems.append('unreviewed labwc rc.xml row')
        return dict(control=self.control_evidence, updaters=rows, alternatives=groups, rc_xml=rc, labwc=labwc,
                    rc_xml_reasons=rc_reasons, font_caches=sorted(self.font_caches, key=lambda row: row['path'])), problems


RELEASES = {
    '27': dict(previous=PREVIOUS, previous_release='13', previous_source=PREVIOUS_SOURCE, reasons=PACKAGE_REASONS,
               classifier=Classifier, executables=CHMOD_0755, previous_chrome=False, main_sources=False, package_files=False,
               unmasked={'flatpak-system-helper.service', 'flatpak-portal.service', 'flatpak-session-helper.service'}),
    '28': dict(previous=PREVIOUS_28, previous_release='27', previous_source=PREVIOUS_SOURCE_28, reasons=PACKAGE_REASONS_28,
               classifier=Classifier28, executables=CHMOD_0755_28, previous_chrome=True, unmasked=set(),
               # Release 28 (review 1 of package 42): its sources are main's (S2); its added packages' files are
               # checked against their rpm database (S5).
               main_sources=True, package_files=True),
    '29': dict(previous=PREVIOUS_29, previous_release='28', previous_source=PREVIOUS_SOURCE_29, reasons=PACKAGE_REASONS_29,
               classifier=Classifier29, executables=CHMOD_0755_29, previous_chrome=True, unmasked=set(),
               main_sources=True, package_files=True),
    '30': dict(previous=PREVIOUS_30, previous_release='29', previous_source=PREVIOUS_SOURCE_30, reasons=PACKAGE_REASONS_30,
               classifier=Classifier30, executables=CHMOD_0755_29, previous_chrome=True, unmasked=set(),
               main_sources=True, package_files=True),
}


def arch(nevra):
    # gpg-pubkey entries have no architecture.
    tail = nevra.rsplit('-', 1)[-1]
    return tail.rsplit('.', 1)[1] if '.' in tail else ''


def package_diff(old, new, old_lock, new_lock, reasons=None):
    reasons = PACKAGE_REASONS if reasons is None else reasons
    added, removed = sorted(set(new) - set(old)), sorted(set(old) - set(new))
    expected = sorted(set(new_lock) - set(old_lock))
    assert added == expected, 'STOP: added packages differ from the lock change: ' + repr(sorted(set(added) ^ set(expected)))
    rows = []
    for nevra in added + removed:
        name = (new.get(nevra) or old.get(nevra))
        assert name in reasons, 'STOP: unexplained package change: ' + nevra
        rows.append(dict(nevra=nevra, change='added' if nevra in added else 'removed', reason=reasons[name]))
    added_keys = {(new[n], arch(n)) for n in added}
    for nevra in removed:
        assert (old[nevra], arch(nevra)) in added_keys, 'STOP: removed package without its locked replacement: ' + nevra
    return rows, added, removed


def rpm_verify(image, nevras, *, options=()):
    """rpm -V of the added packages. Release 28 requires a clean verification, as dry runs 3 and 4 recorded."""
    if not nevras:
        return None
    try:
        output, code = image_diff.command('podman', 'run', '--pull=never', '--network=none', '--read-only', '--rm',
                                          '--entrypoint=/usr/bin/rpm', image, '-V', *options, *nevras), 0
    except subprocess.CalledProcessError as error:
        output, code = (error.output or '').strip(), error.returncode
    lines = output.splitlines()
    return dict(packages=list(nevras), exit_code=code, line_count=len(lines), lines=lines[:500])


def main(tools, run=None, release='27', evidence='evidence/image-diff'):
    """Compare locally available images and write evidence. The caller verifies image signatures."""
    profile = RELEASES[release]
    before_release, source = profile['previous_release'], profile['previous_source']
    from build_tools import validate
    image_diff.TOOLS = validate(tools)
    command = image_diff.command
    evidence = pathlib.Path(evidence)
    evidence.mkdir(parents=True)
    main_base = main_merge_base() if profile['main_sources'] else None
    previous = previous_release30() if release == '30' else json.loads(pathlib.Path(profile['previous']).read_text())
    base_reference = json.loads(pathlib.Path('os/manifest/base.json').read_text())['reference']
    if release in ('29', '30'):
        verify_source = verify_source30 if release == '30' else verify_source29
        main_sources, problems = verify_source(previous, main_base)
        if problems:
            stopped = dict(status='stopped', release=release, previous=previous['reference'], previous_source=source,
                           main=main_sources, problems=problems)
            (evidence / 'result.json').write_text(json.dumps(stopped, indent=2) + '\n')
            raise AssertionError('STOP: ' + '; '.join(problems))
    assert previous['base'] == base_reference, f'STOP: release {before_release} was built on another base'
    images = dict(old=previous['reference'], new=NEW, base=base_reference)
    mounts, roots, packages, names = [], {}, {}, {}
    problems, unexplained = [], []
    result_written = False
    try:
        for name, image in images.items():
            container = command('podman', 'create', '--pull=never', '--network=none', '--entrypoint=/usr/bin/true', image)
            mounts.append(container)
            roots[name] = pathlib.Path(command('podman', 'mount', container))
            if name != 'base':
                rows = command('podman', 'run', '--pull=never', '--network=none', '--read-only', '--rm',
                               '--entrypoint=/usr/bin/rpm', image, '-qa', '--qf', '%{NEVRA}\t%{NAME}\n').splitlines()
                names[name] = dict(row.split('\t') for row in rows)
                if release in ('29', '30'):
                    assert len(names[name]) == len(rows), 'STOP: duplicate installed RPM NEVRA'
                packages[name] = sorted(names[name])
        old_entries = json.loads(git_bytes(source, 'os/packages.lock.json'))['packages']
        if release in ('29', '30'):
            revision = os.environ['GITHUB_SHA']
            new_entries = json.loads(git_bytes(revision, 'os/packages.lock.json'))['packages']
            chrome = git_bytes(revision, 'os/google-chrome.lock.json')
        else:
            new_entries = json.loads(pathlib.Path('os/packages.lock.json').read_text())['packages']
            chrome = pathlib.Path('os/google-chrome.lock.json').read_bytes()
        old_lock = [p['nevra'] for p in old_entries]
        new_lock = [p['nevra'] for p in new_entries] + [json.loads(chrome)['nevra']]
        image_lock = json.loads((roots['old'] / 'usr/share/aresos/manifest/packages.lock.json').read_text())
        assert [p['nevra'] for p in image_lock['packages']] == old_lock, f'STOP: release {before_release} lock differs from its source'
        if profile['previous_chrome']:
            # Release 27 already carries Chrome from its pin: only a renewed pin would add or remove it.
            old_lock.append(json.loads(git_bytes(source, 'os/google-chrome.lock.json'))['nevra'])
        if release == '29':
            stage, stage_source = source_module(revision, LABWC_STAGE_29)
            try:
                labwc = stage.validate_lock(json.loads(git_bytes(revision, LABWC_LOCK_29)))['result']
                assert stage.VARYING_SECTIONS == LABWC_VARYING_SECTIONS_29 and stage.PINNED_BINARIES == LABWC_BINS_29, \
                    'labwc stage differs from the reviewed sections or binaries'
                assert [row for row in new_entries if row['nevra'] != GTK_LAYER_29] == old_entries, \
                    'R29 download lock changes existing RPM pins'
                package_rows, added, removed = package_diff29(names['old'], names['new'], old_lock, new_lock, labwc)
            except (AssertionError, KeyError, TypeError, ValueError, stage.Refusal) as error:
                problem = str(error).removeprefix('STOP: ')
                stopped = dict(status='stopped', release=release, previous=images['old'], previous_source=source,
                               main=main_sources, problems=[problem])
                (evidence / 'result.json').write_text(json.dumps(stopped, indent=2) + '\n')
                raise AssertionError('STOP: ' + problem) from error
        elif release == '30':
            old_labwc = labwc_pin30(source)
            new_labwc = labwc_pin30(revision)
            chrome_pins = chrome_pins30(git_bytes(source, CHROME_LOCK), chrome)
            stable = json.loads(git_bytes(revision, 'os/deskflow-stable.json'))
            deskflow = dict(nevra=stable['nevra'].replace('-0:', '-', 1), sha256=stable['sha256'])
            assert stable['repo'] == 'updates' and rpm_name(deskflow['nevra']) == 'deskflow' \
                and deskflow in new_entries, 'STOP: Deskflow RPM differs from the stable receipt'
            package_rows, added, removed = package_diff30(names['old'], names['new'], old_entries, new_entries,
                                                          chrome_pins,
                                                          dict(old=old_labwc[0], new=new_labwc[0]))
        else:
            package_rows, added, removed = package_diff(names['old'], names['new'], old_lock, new_lock, profile['reasons'])
        (evidence / 'packages.json').write_text(json.dumps(dict(old=packages['old'], new=packages['new'], changes=package_rows), indent=2) + '\n')

        def owned(image, nevras):
            if not nevras:
                return set()
            output = command('podman', 'run', '--pull=never', '--network=none', '--read-only', '--rm',
                             '--entrypoint=/usr/bin/rpm', image, '-ql', *nevras)
            return {line for line in output.splitlines() if line.startswith('/')}
        ownership = {} if release in ('29', '30') else dict(old=owned(images['old'], removed), new=owned(images['new'], added))
        records = {}
        if release != '30' and profile['package_files'] and added:
            checked = added
            if release == '29':
                checked = [GTK_LAYER_29]
                ownership['gtk'] = owned(images['new'], checked)
            records = rpm_files(command('podman', 'run', '--pull=never', '--network=none', '--read-only', '--rm',
                                        '--entrypoint=/usr/bin/rpm', images['new'], '-q', '--qf', RPM_FILE_FORMAT, *checked))

        inventories = {}
        for name in ('old', 'new'):
            inventories[name] = image_diff.inventory(roots[name])
            if release == '30':
                inventories[name]['.'] = entry(roots[name], '.')
            with gzip.open(evidence / (name + '-files.json.gz'), 'wt', encoding='utf-8') as stream:
                json.dump(inventories[name], stream, sort_keys=True)
                stream.write('\n')
        old, new = inventories['old'], inventories['new']
        changed = sorted(p for p in old.keys() | new.keys() if old.get(p) != new.get(p))

        def masked(root):
            return {line.strip() for name in ('masked-system-units.txt', 'masked-user-units.txt')
                    for line in (root / 'usr/share/aresos/policy' / name).read_text().splitlines() if line.strip()}
        try:
            unmasked = masked(roots['old']) - masked(roots['new'])
        except (OSError, UnicodeError) as error:
            if release != '30':
                raise
            problems.append(f'cannot compare masked units: {error}')
            unmasked = set()
        if release not in ('29', '30'):
            assert unmasked <= profile['unmasked'], \
                'STOP: unreviewed unit unmasked: ' + repr(sorted(unmasked))
        children = lambda rel: any(p.startswith(rel + '/') for p in old)
        policy = dict(unmasked=unmasked, executables=profile['executables'], old_has_children=children, inventory=new,
                      main_base=main_base, records=records)
        if release in ('28', '29'):
            policy.update(new_image=images['new'], prism_inventory=prism_inventory(
                json.loads(pathlib.Path('os/minecraft/desktop.lock.json').read_text())['prism']))
        if release == '29':
            policy['old_inventory'] = old
            policy['labwc_paths'], policy['labwc_evidence'] = compare_labwc29(
                images, roots, inventories, revision, labwc, stage_source)
        if release == '30':
            policy['old_inventory'], policy['previous_control'] = old, previous['control']
            policy['labwc_paths'], policy['labwc_evidence'] = compare_labwc29(
                images, roots, inventories, revision, *new_labwc, old_rebuild=old_labwc)
            policy['payloads'], rpm_evidence = {}, {}
            for side, changed_rpms, rebuilt in (('old', removed, old_labwc), ('new', added, new_labwc)):
                nevras = [nevra for nevra in changed_rpms if nevra != rebuilt[0]['nevra']]
                policy['payloads'][side], rpm_evidence[side] = package_payload30(images[side], nevras, inventories[side])
        classifier = profile['classifier']((roots['old'], roots['new'], roots['base']), packages, ownership, policy)
        details = {}
        for rel in changed:
            found = classifier.classify(rel, old.get(rel), new.get(rel))
            if found is None:
                unexplained.append(rel)
                details[rel] = dict(rule='UNEXPLAINED', before=old.get(rel), after=new.get(rel))
            else:
                details[rel] = dict(rule=found[0], reason=found[1], before=old.get(rel), after=new.get(rel))
        with gzip.open(evidence / 'classified-files.json.gz', 'wt', encoding='utf-8') as stream:
            json.dump(details, stream, sort_keys=True)
            stream.write('\n')
        units = {rel: dict(rule=row['rule'], reason=row.get('reason')) for rel, row in details.items()
                 if re.search(r'(^|/)systemd/', rel)}
        if release in ('29', '30') and unmasked:
            problems.append('unreviewed unit unmasked: ' + repr(sorted(unmasked)))
        if any(row['rule'] == 'generated' for row in units.values()):
            problems.append('a unit changed only as a generated file')
        counts = {}
        for row in details.values():
            key = row['rule'] + ': ' + row.get('reason', 'no rule')
            counts[key] = counts.get(key, 0) + 1
        generated = sorted(rel for rel, row in details.items() if row['rule'] == 'generated')
        extra = {}
        if hasattr(classifier, 'extra'):
            extra, found = classifier.extra()
            extra = dict(release=release, **extra)
            problems.extend(found)
        if release in ('29', '30'):
            extra['main'] = main_sources
        elif profile['main_sources']:
            # Everything that rides is main's (brief 42): the image's sources on this commit equal main's at the
            # merge base, except what BRANCH_SOURCE_CHANGES allows this branch.
            allowed, differing = source_changes(main_base)
            extra['main'] = dict(merge_base=main_base, branch_changes=allowed, differing=differing)
            if differing:
                problems.append(f'image sources differ from main at the merge base {main_base}: ' + ', '.join(differing))
        if release == '30':
            extra['expected_previous_signer'] = previous['signature']
            try:
                extra['linker_cache'] = check_linker_cache30(images['new'])
            except (AssertionError, OSError, ValueError, subprocess.SubprocessError) as error:
                problems.append(f'linker cache: {error}')
            extra['rpm_verify'] = rpm_evidence['new']['verification']
            extra['rpm_payloads'] = rpm_evidence
        elif profile['package_files']:
            extra['rpm_verify'] = rpm_verify(images['new'], [GTK_LAYER_29] if release == '29' else added)
            if extra['rpm_verify'] and (extra['rpm_verify']['exit_code'] != 0 or extra['rpm_verify']['line_count']):
                problems.append('rpm verification of the added packages failed or produced unexpected output')

        configs = [json.loads(command('skopeo', 'inspect', '--config', 'containers-storage:' + images[n])) for n in ('old', 'new')]
        base_config = json.loads(command('skopeo', 'inspect', '--config', 'containers-storage:' + base_reference))
        base_ids = base_config['rootfs']['diff_ids']
        if configs[0]['rootfs']['diff_ids'][:len(base_ids)] != base_ids:
            problems.append(f'release {before_release} base ancestry differs')
        if configs[1]['rootfs']['diff_ids'][:len(base_ids)] != base_ids:
            problems.append(f'release {release} base ancestry differs')
        old_config, new_config = (dict(c['config']) for c in configs)
        old_labels, new_labels = old_config.pop('Labels'), new_config.pop('Labels')
        if release in ('29', '30') and (old_labels.get('org.opencontainers.image.revision') != source
                                or old_labels.get('org.opencontainers.image.source') != 'https://github.com/Ares-Empire/AresOS'):
            problems.append(f'release {before_release} source labels differ from its record')
        runtime = {k: dict(before=old_config.get(k), after=new_config.get(k)) for k in sorted(old_config.keys() | new_config.keys())
                   if old_config.get(k) != new_config.get(k)}
        if runtime:
            problems.append('unrelated OCI runtime configuration changed: ' + ', '.join(runtime))
        labels = {k: dict(before=old_labels.get(k), after=new_labels.get(k)) for k in sorted(old_labels.keys() | new_labels.keys())
                  if old_labels.get(k) != new_labels.get(k)}
        if not set(labels) <= {'org.opencontainers.image.revision', 'io.buildah.version'}:
            problems.append('unexplained label change: ' + ', '.join(sorted(labels)))
        if new_labels.get('org.opencontainers.image.source') != 'https://github.com/Ares-Empire/AresOS'                 or new_labels.get('org.opencontainers.image.revision') != os.environ['GITHUB_SHA']:
            problems.append(f'release {release} source labels differ from this run')
        passed = not unexplained and not problems
        result = dict(status='passed' if passed else 'stopped', previous=images['old'], pinned_base=base_reference,
            previous_source=source, method=f'full rebuild compared with release {before_release}; every difference classified',
            package_count=dict(old=len(packages['old']), new=len(packages['new'])), packages=package_rows,
            compared_files=[len(old), len(new)], changed_paths=len(changed), rules=dict(sorted(counts.items())),
            units=units, generated=generated, unexplained=unexplained[:500], unexplained_count=len(unexplained),
            problems=problems, runtime_config_changes=runtime, labels=labels,
            base_ancestry_verified=f'release {before_release} base ancestry differs' not in problems and f'release {release} base ancestry differs' not in problems,
            runtime_config_equal=not runtime,
            metadata_note='File mtimes/inodes are storage metadata, excluded as in release 13; full classified inventory in classified-files.json.gz.',
            **extra)
        (evidence / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
        result_written = True
        assert not problems, 'STOP: ' + '; '.join(problems)
        assert not unexplained, f'STOP: {len(unexplained)} unexplained image differences, first: {unexplained[:20]}'
        print(f'IMAGE_DIFF_PASSED: {len(changed)} changed paths, all explained: ' + json.dumps(counts, sort_keys=True))
    except (AssertionError, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError) as error:
        if release == '30' and not result_written:
            problem = str(error).removeprefix('STOP: ')
            problems.append(problem)
            stopped = dict(status='stopped', release=release, previous=images['old'], previous_source=source,
                           main=main_sources, problems=problems)
            if unexplained:
                stopped.update(unexplained=unexplained[:500], unexplained_count=len(unexplained))
            (evidence / 'result.json').write_text(json.dumps(stopped, indent=2) + '\n')
            raise AssertionError('STOP: ' + '; '.join(problems)) from error
        raise
    finally:
        for container in reversed(mounts):
            command('podman', 'unmount', container)
            command('podman', 'rm', container)
