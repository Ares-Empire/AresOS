# AresOS image and private release

This package derives Bazzite's signed `bazzite-nvidia-open` KDE desktop image
and replaces its session with greetd → labwc → the AresOS desktop (package 23:
Prism and the Minecraft hub; before it, foot). The workflow publishes
private GHCR releases and signs their digests with GitHub OIDC. It contains no
Minecraft (Prism downloads it after the owner signs in), installer or hardware
setup. Do not use the CI VM disk as an
installer or as a system containing valuable data.

**Package 06c image handoff is qualified in CI.** The private signed release
`ghcr.io/carlsenares/aresos@sha256:362af9b7d2a5573363d2cc441505dd076603d1d96c1b5c01af55589db2b6c402`
passed [two fresh VM boots and publication](https://github.com/carlsenares/AresOS/actions/runs/39818554327).
The [final switch-only run](https://github.com/carlsenares/AresOS/actions/runs/39833127717)
reused that unchanged image and passed stock → AresOS → retained stock.
Labwc/foot, locked daily UID/GID 1001, full updater policy, inherited Homebrew
denial for `ares`, owner Homebrew access at all stages, real tty3 administrator
password login/sudo and all three partition snapshots passed. Full run 1
found a TTY-observer hangup race; six regressions and the second full run
verify the harness correction. Both authorized 06c full runs are used.
See the [06c report](../reviews/06-image-release/REPORT.md#06c-inherited-homebrew-qualification-2026-10-22)
and [tested recipe](../docs/INSTALL.md#6-switch-to-aresos). Physical installation
remains closed pending ISO, protected-Windows two-disk and hardware gates.

**06e qualifies the revised 06d sequence.** [Full switch-only run
39851266266](https://github.com/carlsenares/AresOS/actions/runs/39851266266)
passed with the unchanged signed image and harness: the actual Plasma Login
greeter, both transaction identity inspections before reboot, strengthened
policy assertions, real tty3 password login/sudo/logout with the getty prompt
confirmed, identical partitions across all four states, exact-stock rollback
and another stock default boot. The rendered rollback greeter and second stock
greeter screenshots were visually inspected. One of two authorized full runs
was used; no rebuild or extra checks-only run was needed. **GRUB recovery
promotion remains untested**, and physical installation stays gated. See the
[06e report](../reviews/06-image-release/REPORT.md#06e-vm-qualification-2026-10-22).

Package 03's final
[03i run](https://github.com/carlsenares/AresOS/actions/runs/39756953602) passed
both fresh VM boots, strict static/generated auditing with the Cockpit mask,
recovery/power checks and actual offline logind proof. Package 06 reruns those
checks on the RTX open-driver base before publishing, then tests the published
digest from an unmodified-upstream stock stand-in through switch and rollback.
The [install guide](../docs/INSTALL.md) remains closed to physical installation.
The activation graph, timer canaries and container preflight are deferred to
[a separate follow-up](../briefs/03-followup-activation-audit.md).
The hardware contingency requires **both** an explicitly unsupported kernel
Btrfs mount and an explicitly absent userspace reader (Podman or the image's
Btrfs/journalctl executable). Arbitrary errors and timeouts are blocking.
Filesystem checks, journal extraction and verification, absent journals or
expected boots, wrong boots, and missing power-key/shutdown records all fail CI.
Journals are verified before boot selection. Disk isolation, clean QMP/console
shutdown and both fresh VM passes remain blocking.
See the [package 06 report](../reviews/06-image-release/REPORT.md) for the current result
and [INSTALL section 7](../docs/INSTALL.md#7-check-the-first-aresos-session)
for the hardware procedure. Historical 03d runs did not read any journal.

`Containerfile` pins the base digest. `keys/bazzite.pub` is Universal Blue's public
verification key, copied from the upstream revision recorded in
`manifest/base.json`. CI runs the upstream
[documented verification method](https://github.com/ublue-os/bazzite#verification)
against that digest before building. This authenticates the base container;
the derivative has a separate workflow-identity signature. Neither signature
qualifies hardware Secure Boot.

`packages.lock.json` records the NEVRAs and SHA-256 hashes of the Fedora RPMs
added to the pinned base. `Containerfile` pins their copy in the private
release package by digest. That package is private, so the
unmodified image builds only with read access to it. Hosted full image builds run
`os/ci/pull-package-store.sh` first to pull that digest into rootful Podman
with the read-only job token. The pull removes its sign-in before the build.
The packages stage mounts the files read-only, checks the exact set, hashes,
NEVRAs and Fedora 44 signatures, and installs them with all DNF repositories
disabled. The complete installed RPM list and unchanged kernel/NVIDIA package
subset are generated under `/usr/share/aresos/manifest/` and exported by CI.

To renew Fedora pins:

1. Before each cut, compare the installed versions with Fedora's stable
   versions and security advisories. Record “renew” or “not now, because …”
   for each difference.
2. On a branch, put the NEVRAs to replace in `os/ci/renew.txt` as written in the
   lock. Dispatch `check_build=resolve` on that branch. Resolve uses live
   Fedora repositories and requests listed or vanished pins by name and
   architecture. Review and commit the proposed rows from
   `evidence/resolve/candidate-packages.lock.json` and empty the list again.
   The job publishes a candidate only after an offline DNF transaction preview
   with the pinned Chrome RPM. If the Deskflow pin has vanished, the job reports
   that it kept the old lock row and left Deskflow out of the preview.
3. Dispatch `check_build=package-store` on the same branch to fill the new
   store. The old digest stays available.
4. Change the lock and the store digest in `os/Containerfile` in the same pull
   request. Commit the resolve evidence and point `test_r29_image.py` at it.
   For Java, also compare the postinstall scriptlet in `candidate.txt` with the
   old one and update `os/ci/release28-alternatives.json` and
   `test_release28.py`.

To renew Deskflow for a release:

1. In a Fedora 44 environment, list the Deskflow builds in stable `updates`
   with `dnf5 --repo=updates repoquery --available --arch=x86_64 --qf '%{full_nevra}\n' deskflow`.
   Set `nevra` to the chosen full NEVRA, including its epoch (usually `0:`).
   In an empty directory, run `dnf5 --repo=updates download --destdir=. "$nevra"`
   and `sha256sum deskflow-*.rpm`. Use that NEVRA for `deskflow_nevra` and the
   digest for `deskflow_sha256` in `os/deskflow-rpm.sh`. Commit both on the
   renewal branch.
2. Dispatch `check_build=resolve-deskflow-stable` on that branch. In the
   successful run's log, find `DESKFLOW_RESOLVED repo=updates nevra=… sha256=…`.
   Copy the Deskflow row from `evidence/resolve/candidate-packages.lock.json`
   into `os/packages.lock.json` in place of the old row. Review any dependency
   changes needed for that Deskflow version.
3. Update all four fields in `os/deskflow-stable.json`. Copy `repo`,
   `nevra` (with the epoch) and `sha256` from the log line. Set `run` to the
   GitHub Actions run ID as a string, the number after `/actions/runs/` in
   the run's URL. Release builds require this receipt to match the lock row.
4. Update both checks in `os/ci/image-checks.sh`. Change the installed Deskflow
   NEVRA in the `rpm -q` assertion and the NEVRA and SHA-256 in the manifest
   lock assertion. Review the pin expectations in `os/tests/test_check_resolve.py`,
   `os/tests/test_package_store.py` and `os/tests/test_r29_image.py`, update
   them for the new pin as applicable, and run those modules.
5. Commit these edits and dispatch `check_build=package-store` on the same
   branch. Copy the verified digest from the `PACKAGE_STORE_PUSHED` line
   into the `locked-packages` stage in `os/Containerfile` in the same pull
   request.

When moving to a new Bazzite base, compare its RPM inventory with the lock.
Remove rows for exact RPMs already present in the new base before filling the
store. If a redundant row remains, the build fails with
`LOCKED_RPMS_REFUSED install did not add […]` naming that package, because
the inventory comparison requires every lock row to be added by this build.
If the new base has a newer version than the lock, the build refuses the
downgrade with `LOCKED_RPMS_REFUSED unexpected removal …`: renew that row, or
remove it if no image check reads it (`os/ci/image-checks.sh` looks Java up in
the lock).

If a store is lost, restore the deleted version in the GitHub package settings
within 30 days. Otherwise remove the store pin from a recovery branch's
Containerfile and dispatch `check_build=package-store` there. Review the new
digest as in a renewal and put its pin back before building. Renew any pin
that is gone from all sources. The copy is kept in GitHub's private release
package.

`google-chrome.lock.json` pins Google Chrome's exact RPM (NEVRA, URL, SHA-256)
and Google's signing key (`keys/google-linux-signing-key.pub`, SHA-256 and
fingerprint); Chrome is not in Fedora's repositories. The build adds no
repository, removes Google's daily cron job and the imported key, and keeps
Chrome under `/usr/lib/opt/google` (`/opt` is `/var/opt` on bootc), with
`/usr/bin/google-chrome` pointing there and `/opt/google` linked at boot. A new
Chrome arrives only with a new AresOS release; if Google withdraws the pinned
RPM, the build fails until the pin is renewed.

`-f check_build=build` builds the branch image into the runner's local storage
and checks the image itself (`ci/check-image.sh`, `ci/image-checks.sh`,
`ci/polkit-check.js`). The job has read-only permissions, and the build step
runs without registry credentials.

**The desktop (package 23).** `minecraft/desktop.lock.json` pins everything the
Minecraft desktop needs except Minecraft itself, which Prism downloads after the
owner signs in: Prism Launcher's official Linux bundle (installed under
`/usr/lib/prismlauncher` without its updater or portable mode; Prism is not in
Fedora), the Fabric Loader libraries, Fabric API and the AresOS mod jar. Java 25
(`java-25-openjdk-headless`) is in `packages.lock.json`. The image ships these
inputs in `/usr/share/aresos/minecraft`. labwc's autostart runs
`/usr/libexec/aresos-desktop session`, which creates the Prism instance
`AresDesktop` and `~/.local/share/aresos/worlds` once, never changes an existing
instance or world, and starts the hub; `aresos-desktop status|retry|forget-hub|
reset-instance` are the owner's commands. Its states, restart policy and files
are described at the top of `config/usr/libexec/aresos-desktop`.

**Release mod jar (package 368d).** On an integration branch, dispatch
`check_build=mod-store` on its own. The job builds the jar twice from source
in the digest-pinned JDK and publishes the equal bytes in the private AresOS
package. From the repo root, enter the successful fill run's ID and update
the `aresos.jar` row with its receipt.

```bash
mkdir -p .work
read -r -p 'Fill run ID? ' fill_run
lock=os/minecraft/desktop.lock.json
gh run view "$fill_run" --log > .work/mod-fill.log &&
  jq -eRn '[inputs | split("\t")[2] // "" | sub("^[^ ]+ "; "") | fromjson? |
            objects | select(has("sha256") and has("prebuilt"))] |
           if length == 1 then .[0] else error("expected one mod store pin") end' \
    .work/mod-fill.log > .work/mod-pin.json &&
  jq -e --slurpfile pin .work/mod-pin.json \
    '(.mods[] | select(.file == "aresos.jar")) |= (. + ($pin[0] // error("missing mod store pin")))' \
    "$lock" > .work/desktop.lock.json &&
  mv .work/desktop.lock.json "$lock"
```

Commit that lock change as one pin commit. The `prebuilt` record names the
OCI digest, producer revision, run, and build identity. The identity covers
the `mod/` Git tree, both build scripts, the JDK image digest, the instructions
in the `mod-throwaway` stage, and the root `.gitattributes`.
Run `python3 -I -B os/mod_store.py identity "$(git rev-parse HEAD)"` to inspect it.

**Gate for every release cut.** Before the dry run, require one green
`check_build=build` run on content with the same mod build identity. Green
alone isn't enough: with another recipe the run is green too and only warns
"Mod jar is not its pin". The log must show that it built the jar from source
(`MOD_JAR_BUILT`) and that the jar is the pinned one (`MOD_JAR_PINNED`). Check
both lines with the source build run's ID. The identity doesn't cover the
Containerfile's `source` stage, so repeat the run after an edit there.

```bash
mkdir -p .work
read -r -p 'Source build run ID? ' build_run
lock=os/minecraft/desktop.lock.json
gh run view "$build_run" --log > .work/mod-source-build.log &&
  jar_hash=$(jq -er '.mods[] | select(.file == "aresos.jar") | .sha256' "$lock") &&
  grep -F "MOD_JAR_BUILT $jar_hash from " .work/mod-source-build.log &&
  grep -F "MOD_JAR_PINNED $jar_hash" .work/mod-source-build.log
```

Then run `checks_only` on the final head. Repeat the fill, pin, and checks if
the identity changes.

The release and its dry run pull the pinned mod store with
`bash os/ci/pull-mod-store.sh` in their own authenticated step, alongside the
separate Fedora store pull. Give each pull step a packages-read job token
through `GH_TOKEN`. Run `bash os/ci/check-build.sh build` in a later step with
no registry token. The release build verifies the mod jar and identity,
requires `MOD_JAR_PREBUILT` and `MOD_JAR_PINNED` in its log, and refuses a
missing pin. Throwaway builds use Gradle with up to two retries in the same
Gradle home. `check_build=resolve` also builds twice and prints the jar hash.

**The Control tools (package 18c).** The image carries the tool service from
`control/` of the build commit (the source stage keeps it beside `mod/`):
`build.sh control` runs before `configure` and installs, root-owned and without
links, the code in `/usr/libexec/aresos-control`, the MCP SDK's pinned closure
from `control/requirements.lock` (pip with `--require-hashes`, wheels only) in
`/usr/lib/aresos-control/vendor`, the `aresos`, `aresos-mcp` and `aresos-toold`
commands, the unit `aresos-toold.service` (enabled through `multi-user.target`,
`Type=simple`, nothing else waits for it), the service user `aresos-tools`
(UID and GID 250, made by sysusers at boot) and its folders, Claude Code's
managed files in `/etc/claude-code/` (no `managed-mcp.json`), and
`/usr/share/aresos/control/` with `user-mcp.json` and the service's config.
The service's Chrome adapter starts from two files in
`/usr/libexec/aresos-control/chrome/`: `qualification.json` (the shipped
baseline) and `build-id.json`, the hash `control/chrome/build.py` computes over
`control/` before the build generates anything. Package 18c-b installs the
native host beside those files, the uncached Chrome polkit action, and a
policy-installed extension in `/usr/share/aresos/chrome/`. One packer call
makes its CRX, policy, update manifest and host manifest under a fresh signing
key which is discarded. The two Chrome entries in `/etc` are fixed links into
that folder. Each build therefore has a different extension ID and signature;
`control.json` records `chrome_build` and `chrome_extension`, and the checks
bind the signed payload and rendered files to this checkout. Chrome shows a
pinned AresOS Chrome button and marks the browser as managed. On the next
start after an update or rollback, Chrome installs the booted image's helper.
Profile continuity after replacement belongs to brief 28b's in-session
confirmation.
The image carries no excluded-sites list. At boot tmpfiles creates
`/var/lib/aresos-control/chrome-excluded-sites.json` as a refused format-0
placeholder; Chrome reads and actions stay refused until the owner writes
his format-1 list. A later boot preserves the content and restores its
root ownership, service group and 0640 mode. The qualification verifier's `gh`
comes from `gh.lock.json`: exact RPM bytes and NEVRA, no scripts or triggers,
and a header signature verified by the single committed GitHub CLI key.
Only the pinned binary is extracted; its licence is committed with its hash.
No gh RPM, repository, git dependency, completions or signing trust is installed.
The packages step restores the RPM key list after both Chrome and gh imports;
the image and checkout checks bind the binary and its `control.json` record to
the reviewed lock. Resolve reports the latest gh release as information only.
The config's owner UID and home come from `ares`'s `sysusers.d` line; the tools
may use `~/Downloads` and `~/Documents`, which tmpfiles makes at boot when they
are missing and leaves alone when they exist. `/usr/share/aresos/manifest/control.json`
records the commit, every installed file's mode and SHA-256, every wheel and
every vendored file; `ci/image-checks.sh` holds the image to that record and
`ci/check-image.sh` holds the record to the checkout (`build.sh control-tree`
recomputes it). Claude Code itself is not in the image.

In the booted release rehearsal, pass `ci/control/release_checks.py` to the
image's `python3 -I` as root. It checks the merged Chrome links, extension ID
and CRX signature, excluded-sites file metadata, pinned `gh`, and recorded
polkit action. `CONTROL_CHROME_SITES_SHA256` reports the digest of the list
without displaying any hosts, for comparison across the update and rollback.

The `ares` account is UID 1001 and, since the owner's 2026-11-09 decision
("Like Windows", package 21), a member of `wheel` behind its own password. The
image sets no password, so `sudo` fails until the owner sets one; sudo asks for
it every time and keeps no ticket (`/etc/sudoers.d/aresos-everyday`), and the
build refuses any passwordless sudo rule.
Its image-owned `sysusers.d` declaration also creates it during boot when the
installer's locally modified passwd/group files survive the rebase. The
installer administrator is preserved at UID 1000; neither account is renumbered.
greetd auto-login starts it on VT1. Super+Ctrl+Escape opens another terminal.
Ctrl+Alt+F3 uses labwc's built-in VT switch to an independent getty. A deployment
must provision password-protected administrator `ares-recovery`, UID 1000 and
member of `wheel`, in Bazzite's account creation before switching. The exact
account and private-pull procedure belongs in INSTALL §6; real installer UI
qualification remains a separate gate. The two original VM passes alone set a
random root password in their file-backed disks and test authentication through the unchanged
`login` PAM stack, with both wrong-password rejection and correct-password
acceptance/account validation. It separately asserts a running tty3 getty on
`/dev/tty3` and the recovery VT switch. The current
[verification report](../reviews/06-image-release/REPORT.md) records the exact CI
results and remaining qualification limits. This credential
and the VM disk are never uploaded or committed. The separate switch harness
authenticates the recovery administrator over the stock serial TTY. It also
requires QMP keyboard login on the real tty3 and password-authenticated sudo
after rebase; 06c's final switch-only run passed both assertions on real tty3.
06d adds logout/getty confirmation, deployment inspection before each reboot,
and a bounded rendered-stock-greeter check. The GRUB recovery promotion path
remains explicitly untested in INSTALL's open release gates; a normal rollback
and another stock default boot would not qualify one-time GRUB selection.
06e's full run passed this revised sequence, including the rendered rollback
greeter and another unattended stock boot; it does not qualify GRUB recovery
promotion.
Disposable passwords and hashes are masked before builder output is logged.

The base's desktop packages remain installed to preserve its graphics dependency
set. Display managers, desktop sessions, power agents, XDG autostarts, updater
entry points and automatic maintenance are disabled by `build.sh` and `policy/`.
`ares` cannot invoke the retained updater binaries (`uupd`, `ujust`, `topgrade`,
the Bazzite updater/portal, the stores) or authorize `rpm-ostree`, sysupdate,
`fwupd`, Bazzite, modem-firmware, logind next-boot/firmware-setup or TuneD
profile actions through polkit, even with its password. Upstream rules that let
`wheel` act without a password give `ares` the action's own default instead,
and `build.sh` makes every installed polkit default uncached, so no admin
authorization is ever reused (`00-aresos-maintenance.rules`;
`ci/polkit-check.js` evaluates the built image's real rules and requires every
passwordless action to be reviewed in `ci/polkit-review.json`). Flatpak and
Homebrew are his apps. This is a disposable prototype with manual image maintenance;
it does not attempt to restrict a recovery administrator deliberately repairing
the system or a user downloading their own programs.

Stock Homebrew lives in shared `/var/home/linuxbrew` and stays owned by the stock
UID 1000 administrator, so a rollback to stock keeps a working Homebrew. Since
package 21 the image-owned `aresos-inherited-homebrew.conf` tmpfiles rule gives
UID 1001 read and execute access to that directory on boot (replacing the deny
entry of earlier images); it preserves other ACL entries, ownership and
contents. `ares` runs brew-installed tools and read-only `brew` commands directly;
`/usr/bin/brew` runs everything else as the prefix owner after `sudo` asks for his
password. The daily PATH (`/etc/profile.d/aresos.sh`) puts `~/.local/bin` first,
then the system, then Homebrew's and Flatpak's command directories when present.
Existing setup/update/upgrade unit masks remain in force. The switch regression
executes the real inherited `brew --version` as its owner on stock, AresOS and
rolled-back stock, and checks the daily access, PATH and the password-gated
install route. No install/update is requested.

The UID 1001 entry remains in shared home state after rollback; it does not
restrict UID 1000. An administrator can remove it with
`sudo setfacl -x u:1001 /var/home/linuxbrew`. No recursive chmod/chown, Homebrew
deletion, credential change or user renumbering is part of this policy.

Power defaults are explicit in `config/etc/systemd/`: all lid cases, idle,
suspend/hibernate keys, reboot key and software long-press actions are ignored.
A short power press requests clean system poweroff. Sleep targets and their
services are masked and all four systemd sleep modes disallowed. UPower's
critical action is `Ignore`, with its required opt-in enabled. There is no game
or power coordinator yet; critical-battery handling must be implemented and
qualified before hardware/battery use.

The workflow uses standard Ubuntu hosted runners and manual dispatch only.
The current release has a 180-minute publish job and a separate read-only
authorization job. `ci/toolchain.json` selects an immutable Ubuntu archive snapshot;
`ci/install-tools.sh` isolates APT from the runner's mutable repositories,
selects exact snapshot package versions, and reinstalls Podman, Skopeo, QEMU
and OVMF/SeaBIOS/iPXE firmware from that signed archive. Evidence records exact
versions, archive package hashes, executable/OVMF hashes and APT policy. The
GitHub-managed runner image, kernel/KVM/NBD and preinstalled shared libraries
remain mutable host inputs: hosted runners do not support digest selection or
our own kernel boot. Their image version, kernel/modules and full dpkg inventory
are recorded, with these exceptions explicitly listed in the toolchain manifest.
All container/disk/VM operations run there. It uses rootful Podman
storage directly with the template's pinned bootc-image-builder. Only the tested
release is pushed to private GHCR, using temporary `GITHUB_TOKEN` credentials;
no image archive is uploaded. Publish evidence and passing walk receipts are
retained for 30 days. Other evidence is retained for three days, within the
job's size limit. No automatic scheduled builds run. The
original package-06 budget was six full dispatches or about 400 runner minutes.
Follow-up 06c permits at most two full runs, rebuilding/publishing only when
the image changes, with checks-only preflight before full runs. Earlier budgets
and results are historical in their reports. Inspect the report
before manually rerunning it. Exhausting the declared run/minute budget or
runner disk capacity is a stop condition; a failed step remains a failed run.
Evidence/report-only commits do not rebuild the large image. The report records
the exact source commit and green run that produced its committed evidence.
For regression work, manually dispatch
`gh workflow run os-image.yml --ref main -f checks_only=true`.
**OS regressions only (no VM)** runs regressions and syntax checks and queries
the hosted system manager's unit files and live unit states. It records
package metadata access and resolves signed base and official ISO metadata.
Its green result does not qualify the VM acceptance gate. Ordinary image runs
still require both fresh VM passes.

The package 06 published-image switch retry (`switch_from_run`) is historical.
Its report records the stock switch and rollback of the exact signed digest.
The current workflow offers `checks_only`, the live ISO probes, and read-only
release rehearsals from the branch in `ci/current-release.json`. Dispatch
`dry_run=true` there for the build and comparison. The publish dispatch
requires both publish caps and a reviewed cut with passing checks and full
model. Immediately before upload, the job checks that the live release branch
still points to the dispatch's SHA. A push to that branch, including one that
closes the caps, stops a publish that has yet to pass that check. It also spends
the package's only publish, because the stopped step counts as an attempt. So push
nothing to the release branch while a publish runs. To withdraw one, cancel the run
before its publish step starts. See the current release brief for the cut and
acceptance steps.

The graph audit (`ci/activation_audit.py`), activation-canary prototype and Fedora
container preflight are preserved for the follow-up and are not run by either
workflow mode. Their existing parser/graph regression tests remain enabled.
The graph implementation is not installed in the release or VM image. Any
restored release-container probe must remain diagnostic: a container is not the
boot acceptance environment. Full attempt 1 retained its exact real Fedora
systemctl transcript, parsed probes, version, service status and user journal.

CI requires every suspicious system/user unit to be masked or individually
reviewed, regardless of unit-file state. The scanner reads installed definitions
and drop-ins, template definitions for loaded instances, and real boot-generated
system/user fragments. It also checks unit-file and active/substate snapshots
from both live managers. An unavailable user manager fails the check. A masked
but active, activating, reloading, deactivating or running unreviewed updater
also fails. Allowlisted bookkeeping is individually reviewed, not updater
execution. CI-only canaries prove rejection of an unenabled static updater and
an updater generated at boot, then are removed before the normal-policy audit.
Both have false conditions preventing execution. Effective transient commands,
manager-reported fragment paths/aliases and dependency-graph traversal are the
explicit follow-up residual; current static evidence does not qualify them.
The disk boots with OVMF UEFI and QEMU (KVM when available).
Its checks cover the real user session, blocked updater/sleep units, absence of the
inherited desktop, a recovery key opening another terminal and authenticated
recovery password authentication and an independent tty3 getty. A separate
`localhost/aresos:vm` test layer adds a fixed-check service over a dedicated
virtio-serial port; the release image is checked for absence of that service,
its scripts and credentials, with both image account passwords still locked.
No test modifies the guest PAM policy. The ordinary serial console is a passive
log, never a command/authentication transport. Checks and checksum-protected raw
exports use bounded JSON frames on virtio, isolated from kernel messages and
terminal queries. Release and test-layer OCI manifests/digests are saved separately;
the live bootc status identifies the test image. Before recovery testing, CI exports the raw
`bootc status --json` and runtime updater inventory. A temporary uinput device
injects lid, suspend-key and hibernate-key events; logind must observe them while
the session stays alive and sleep units remain unentered. Direct logind sleep
requests must fail, then QEMU's ACPI power button must reach logind and cleanly
power the guest off. A continuous QMP reader must capture `SHUTDOWN` with
`guest=true, reason=guest-shutdown`, QEMU must exit 0, and the console must show
the poweroff target. A separate CI-only transient unit follows the journal from
a saved cursor, forwards to the passive console, and is configured without
ordinary shutdown dependencies; CI confirms its own readiness record before
pressing the button. Persistence is explicit in the release image. Only the CI
overlay raises logind's log level and the journal's storage level to debug.
After QEMU exits, CI attaches that pass's retained qcow2 overlay through a
read-only NBD device and mounts its Btrfs top level with `ro,nologreplay`.
If the runner kernel rejects the mount, the release image's `btrfs restore`
extracts only the persistent journal from the primary root tree, through the
same read-only device, without ignoring errors or using older trees. The
release image's `journalctl --directory` exports the previous guest boot by its exact boot ID,
including full boot text/JSON, logind JSON, journal verification and file hashes.
When the offline boot is readable, its records must show the pre-button marker, logind's structured short
power-key event, its `SHUTDOWN=power-off` request and successful service teardown,
in that order. Final poweroff.target and guest-initiated QMP shutdown remain
mandatory too; the live follower is retained as diagnostic evidence. Only the
two explicit host-reader limitations together report the logind path as a hardware gate;
it does not claim that logind handled the button. A readable journal's missing
event, wrong boot, invalid journal or unexpected/cleanup failure still fails.
The workflow repeats every guest check in two fresh QEMU
boots using disposable disk overlays and reset firmware variables, saving each
pass separately. Screenshots are QEMU framebuffer captures. The VM has only its
CI-created file disk and ephemeral firmware variables.

Review generated `os-image-evidence` and `os-switch-evidence` before promoting
a build. Download their manifests into `os/manifest/` and session/TTY PNGs into
`reviews/06-image-release/screenshots/` using `gh run download`. Never upload the
image, VM disk, credentials, builder configuration or container storage.
