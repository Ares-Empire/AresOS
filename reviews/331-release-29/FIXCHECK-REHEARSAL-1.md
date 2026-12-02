VERDICT: SAFE

The Terminal fix is correct for a real system. I found no other probe that a correct real image would likely fail. Two later probes have plausible fixture-only assumptions (findings 2 and 3). Either one would cost a whole rehearsal if it hit, and both have cheap fixes, so I'd fix them before the next dispatch.

**1. Terminal fix — correct (nit)** — `os/ci/release29_probes.py:276-297`
- **What it does now:** it records foot's own folder (`/`), then looks for exactly one child of foot (`pgrep -P`). That child must be `realpath(argv[2])` = `/usr/bin/bash` (read from `/proc/<child>/exe`), and the child's working folder must be `HOME`. It waits about 5 s for the child to appear and switch from foot to bash.
- **Matches the real system:**
  - foot runs the shell as its direct child (no `sh -c`).
  - `/usr/bin/bash` is a regular file, and composefs still shows that path.
  - Nothing switches folders: `runuser`, `env -i` and `setsid` don't, and neither does `/usr/share/aresos/bashrc` or `/etc/profile.d/aresos.sh`.
  - The probe runs as root, so it can read the links.
  - foot's utmp helper is short-lived and foot cleans it up long before the 3 s survival wait ends.
- **Earlier checks are all kept:** the app's argv and `working_directory`, no foot running beforehand, the same single foot surviving, tty1, and the "no monitors available" retry.
- **The tests now model reality:** foot at `/`, bash at home, plus a late child, bash at `/`, no child, two children and the wrong program.
- **Nit:** the two-children check at line 284 fails at once instead of waiting. A child seen mid-start would trip it, but 3 s after start that is very unlikely. The smallest fix is to keep waiting and only fail after the loop.

**2. Known limit — Chrome first use can fail on timing that only the fixture guarantees** — `os/ci/release29_chrome_probe.py:66-77, 110-113`
- **What the probe assumes:** while it waits for Chrome, every `aresos chrome tabs` call answers either `chrome_unavailable` or `chrome_settings_unavailable`, and anything else stops the walk.
- **What the real service does:**
  - The moment Chrome's native host connects, the service runs its qualification refresh before serving anything else (`control/aresos_control/daemon.py:264-269`, `chrome/adapter.py:307-317`).
  - Because the shipped qualification record is empty, that refresh is forced. It runs over the network (`chrome/qualification.py:180-205`): a download from raw.githubusercontent.com (10 s timeout), the attestations API call (10 s), then `gh attestation verify` (30 s).
  - The guest's network is up at this stage (`Guest.network_up` was set True at prepare).
  - The CLI gives up on a read request after 10 s (`control/aresos_control/protocol.py:12`) and reports `transport_error`.
  - So any stall over 10 s turns one `tabs` call into `transport_error`, and the probe stops with "Chrome did not reach the closed settings gate", about 3 hours into the walk.
- **A second effect:** if the fetched record names this build and Chrome version with a failed core group, the `tabs` call after the list is written gets `qualification_failed`. The probe then reports `opened=False` even though the image is behaving correctly.
- **Smallest fix:** treat `transport_error` and `service_busy` as "not yet" inside the 150 s wait. Retry the after-write `tabs` a few times on those same two codes. Save the service's `chrome:qualification_fetch` result in the probe's output.

**3. Known limit / question — the login dependency check has never run on a real image in this form** — `os/ci/release29_probes.py:152-154`, `os/ci/release28_walk.py:574-579, 632-666`
- **What changed:** package 42 ran this check on real images following only `After=` links, and without the strict check for missing required units. The R29 walk now also follows `Wants=` and turns the strict check on, both at R28 (`r29-starting-28`) and at R29.
- **Why it matters:** following `Wants=` pulls in everything `basic.target`, `sockets.target`, `timers.target` and `sysinit.target` want on Bazzite. If any unit in that wider set requires a masked unit (AresOS masks updater and plasma units) or a missing one, or reaches `multi-user.target`, the walk stops. All of these are correct-image conditions.
- I could not finish reading `os/policy/masked-system-units.txt` to rule this out.
- **Smallest fix:** record this graph once from a booted R28/R29 VM (the dry-run guardian boot or a check-build boot), or limit the strict check to units reached through `Requires`, `Requisite` and `BindsTo`.

**4. Known limit — typed PATH check depends on which window has focus** — `os/ci/owner_vm.py:1420-1449`, called from `release29_probes.py:355`
- **What it assumes:** the hub Terminal's foot still has keyboard focus when the probe returns from tty3. In SETUP, the R29 supervisor reopens its message window (another foot) whenever its text changes (`aresos-desktop` around line 1625). That new window takes focus, and the typed probe misses twice.
- This passed on R28 and the same applies to R29, so it is plausible but unlikely, and it fails loudly.
- **Smallest fix:** check the focused app (via labwc or the helper's `windows` report) before typing, or reopen the Terminal and type again.

**Checked against real code (no defect found):**
- **Owner tools text** (the R29 route's fixture makes up the tool output, so I checked it against `os/owner-tools/payload/owner.py`):
  - `title` always prints `pin yes; transaction idle` and `Previous title INVALID…` (line 1561-1563).
  - The boot-menu labels and the 12-character digest names match (lines 752-753, 1503, 1519).
  - The update's staged, rollback and "Older AresOS … is removed" lines match (lines 1841-1846).
  - `check` reads foot only after its deployment checks and records nothing about the update, and the confirmation is archived in `title`. So the deliberately stopped check at `release-29` does not consume the "confirmed after the restart" line (lines 1985-2023, 1549-1552).
- **The `shape()` deployment checks** match the tools' own `agree()` and `qualified_state()` checks, which already pass on real images (lines 568-583, 733-736).
- **Desktop status:** `aresos-desktop status` always prints JSON with `jvm_pid` and `ready` (`aresos-desktop:2626-2645, 4821-4823`), which is what the save gate needs.
- **The SETUP message window** is not reopened just because the probe kills its foot (`on_view` only cleans it up). So killing all foot processes and then expecting `at check` to stop still holds on R29.
- **Chrome readiness order:**
  - `mode()` checks that Chrome is connected before it reads the excluded-sites list (`adapter.py:292-295`, `tablist.py:95`).
  - `take {'tab': 1}` passes the input schema (`chrome/definitions.py:179`).
  - A connection left over from the headless Chrome is dropped when its host ends (`daemon.py:143-147, 233-235`).
  - Conservative mode turns every core group on (`qualification.py:69`).
- **Other image facts:**
  - R29's `rc.xml` has no namespace and its theme is `AresOS`.
  - The `x-scheme-handler/prismlauncher` default is in `aresos-mimeapps.list`.
  - Chrome 157 starts on Wayland without `DISPLAY`.
  - The supervisor is still started as `/usr/libexec/aresos-desktop session`.

**Questions**
1. Is Ares-Empire/AresOS public, and does its `chrome-qualification` branch hold `control/chrome/qualification.json` for R29's build hash and Chrome 157.0.8103.50? That decides whether finding 2's refresh goes over the network and whether it can change the core groups.
2. `owner_vm.py:1498` requires the R29 app registry to be exactly browser, notepad and terminal. I couldn't list the files in `os/config/usr/share/aresos/apps/`. Did R29 (B320 or later) add an app definition?
3. Does any unit reachable from `greetd.service` through `Wants=` require a unit in `masked-system-units.txt`, or a missing one? This is finding 3.
4. Can the R29 shutdown guardian be `inactive` rather than `activating` when the supervisor first asks, so the desktop goes to recovery (`guard`) and the desktop-health check stops the walk? That would be an image issue, not a probe defect, but it would end the rehearsal at `release-29`.