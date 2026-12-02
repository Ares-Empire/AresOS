# 367 design note: the signed tool cache

Step 1 of brief 367, 2026-11-30, by the builder (Claude Fable 5.2). No code yet. Sections 1–11 follow the lead's
list. Nothing about apt could be run on the laptop; see "Unverified".

## Read this first: store the mirror as an artifact, not in the Actions cache

**Finding.** `actions/cache/restore` at the pinned commit (`0057852b`, v4.3.0) unpacks an entry with
`tar -xf … -P -C $GITHUB_WORKSPACE` (verified in its bundled code). `-P` keeps absolute paths and `..`, and `path:`
is not enforced on unpack. So a restore lets the entry's writer overwrite any file the runner user owns, such as
`os/ci/install-tools.sh`, before any of our checks run. Any job on `main` or on the consumer's branch can write an
entry under our predictable key while it is absent in that scope, and a branch's own scope is searched first.
`mod.yml`'s Gradle build already writes `main`'s scope, and the Chrome workflows run there daily. Today no
`os-image.yml` job restores a cache. With the brief as written, code in any such job could take over a release job,
which can push and sign. By the brief's own bar that is to fix, and I found no way to make a restore inside the
consuming job safe.

**Decision.** No consumer runs `actions/cache/restore`. The mirror is one tar that our own code receives as bytes
and unpacks strictly.

- **A (my choice): a workflow artifact,** named by the brief's key (5), kept 90 days, downloaded by exact name with
  `gh api` (`actions: read`, which all seven jobs have). Nothing unpacks it before our checks, it can't be
  overwritten, and any branch can read one made on any branch: the fill on this branch also serves `main` and an
  R29 port. Costs: one step with `GH_TOKEN` per job (`test_release28` and `test_ci_api_permissions` change to allow
  exactly this call) and a renewal before the 90 days end (8). Any signed-in GitHub user can download it, like
  today's evidence; it holds only Ubuntu's packages and the edk2 source. I don't read that as publishing, but
  whether the owner should be asked is the lead's call.
- **B:** keep the cache, restore it in a separate job without rights, pass the tar on as a same-run artifact. Keeps
  the weekly touch and the fill on `main`; adds `needs:` and `always()` to seven bound jobs.
- **C (not this package):** a release asset pinned by sha256: no expiry, no token, but it is publishing.

The rest is written for A. Under B only 5 and 8 differ.

## 1. Mirror layout

```
manifest.json
dists/<suite>/InRelease                            the three pinned files, byte for byte
dists/<suite>/<component>/binary-amd64/Packages    uncompressed, 12 files
dists/<suite>/main/source/Sources                  uncompressed, 3 files
pool/...                                           each .deb at its Packages "Filename"; edk2's 3 source files
```

- Indexes come uncompressed from apt's lists directory. InRelease names those forms too, so the builder checks each
  against the pinned InRelease, and apt checks them again. No second download.
- Pool files are placed by sha256, looked up in the checked indexes, never by name. An unknown file stops the fill.
- The manifest (format, `toolchain.json` sha256, run, ImageOS/ImageVersion; path, size, sha256 per file) travels
  with the mirror: it shows a copy is complete and undamaged, never that it is genuine.
- apt reads the mirror only as a `file:` source. Its .debs never go into `/var/cache/apt/archives`, where apt takes
  a file by name and size without hashing it.

## 2. How the fill learns the file set and proves the mirror

A job of its own in `os-image.yml` for `check_build=toolchain-cache` (300 min, read-only rights).

1. It runs the consumers' pinned `remove-unwanted-software` step, so the runner's packages match theirs, keeps a
   copy of the dpkg status and empties apt's archives.
2. It runs `install-tools.sh` on the network route as a real install. A deadline knob only this job sets repeats
   each apt call until it succeeds; apt keeps finished files, resumes partial ones and verifies all of them. No
   fetch code of our own.
3. The learned set: every `.deb` now in apt's archives, the three edk2 source files, the indexes in the lists.
4. Proof, through the consumers' own mirror route, download-only, with separate apt state and the kept pre-install
   status: `update`, both installs, the `dpkg-dev python3-yaml` call, `source`. It passes when every call succeeds,
   the files pulled equal the files the network install pulled (name and sha256), and each pinned package has the
   same candidate and priority in both routes.
5. Then the negative proof (9), and only then the upload. If a mirror with this name already passes 4, the job
   renews it when due (8) and stops.

## 3. Runner drift: both

- **The fallback** is always there (4).
- **The full closure, as a second stage of the same job.** After stage 1 is uploaded, the fill repeats the install
  calls download-only against an empty dpkg status, so apt resolves every dependency as if nothing were installed.
  The mirror is rebuilt, proven and uploaded under the same name; consumers take the newest.
- Why: the learned set fits today's runner image, and images change weekly. A later image that lacks a library would
  send a release job back to the failing server. Two stages because the closure is about five times as big (10):
  the small mirror exists first, and stands if time runs out.
- The weekly job (8) runs the proof on the then-current image, so drift shows there before a release meets it.

## 4. The fallback rule and the evidence

- The mirror route runs only when an artifact was found, the tar passed the strict reader (5), the manifest verified
  with the right format and `toolchain.json` hash, and the three pins match. Otherwise the network route runs.
- Each route is its own `set -e` process with its own apt state, so the fallback can't swallow a failed check.
- If the mirror route fails at any point, the script logs the step and apt's error and runs **the whole sequence on
  the network route**, not "the same step": a mixed run needs the network update anyway and reads worse. One
  fallback only; a network failure fails the job, as today.
- New evidence `toolchain-route.txt`. Its last line is also a log notice and the pre-release line:
  `route=mirror artifact=… days_left=61 tar_sha256=…`, or `route=network reason=no artifact with this name`, or
  `route=network reason=mirror failed at install: <apt's line>`.
- Also new: the manifest, the InRelease hashes as pinned and as found, the pinned packages' policy. Unchanged: every
  current evidence file, `firmware_contract.py`'s `source_origin` text (true on both routes), the step timeouts and
  the `ARESOS_APT_*` knobs.

## 5. Name, format version, save and fetch

- **Name:** `toolchain-mirror-v<format>-<sha256 of os/ci/toolchain.json>`. The format is a constant in a new
  `os/ci/toolchain_mirror.py`, starting at 1. The pins live in `toolchain.json`, so a changed pin is a new name.
- **Save:** only the fill and the weekly job upload this name, after their proofs, with
  `actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02` (already pinned here), `retention-days: 90`.
- **Fetch:** a step before each of the seven install steps, which never fails the job. `gh api` lists the exact
  name, drops expired artifacts and those from a fork's run, and downloads the newest zip. This step holds the token
  and never opens what it downloads.
- **Unpack:** in the install step, which holds no token. Python reads the one expected member from the zip. The tar
  reader takes regular files and directories only, relative paths under `manifest.json`, `dists/` and `pool/`, no
  links, size caps, our own file modes, into a new directory.
- No repo pin of the tar's sha256: the pins and apt decide which bytes can be installed, and it would mean a second
  commit to a bound file after every fill.
- Under B: `actions/cache/restore` and `/save` at `0057852bfaa89a56745cba8c7296529d2fc39830` (both exist at
  `mod.yml:40`'s commit), exact key as named above, in the separate job only.

## 6. Index targets, suites and components

- **Kept: `Packages` and `Sources`, nothing else, on both routes,** by apt's allow-list option in our own source
  lines: `target=Packages` on `deb`, `target=Sources` on `deb-src`. Translation-en, CNF, DEP-11 and whatever a later
  runner image enables are never fetched.
- Not by switching off the runner's `apt.conf.d` (the brief's preference): those files also carry settings that
  touch resolution and transport, and dropping them all is a wide change I can't try here.
- **Suites stay, and the four components stay for `deb`:** I can't show without apt that fewer resolve the same, and
  it would save 4 MB.
- **`deb-src` for `main` only** (a new `source_components` in `toolchain.json`): the one source fetched is
  `edk2=<version>`, an exact lookup that fails loudly if missing, and binary resolution never reads Sources.
- The network update goes from 51 requests and 59.0 MB to 18 requests and 28.7 MB. In the failed run 8 index files
  failed: six are targets dropped here (3 CNF, 3 Translation-en), two were `universe` Packages. Fewer targets lower
  the odds; only the mirror removes them.
- **Showing resolution unchanged:** apt builds its package lists from Packages files and the dpkg status only. The
  fill's evidence holds `apt-get indextargets` and the pinned packages' policy for both routes. The first network
  install after the change is compared with the last green one, run 46340818078: `toolchain-installed.txt`,
  `toolchain-sha256.txt` (sha256 `9661bc64…`), the edk2 `.dsc` (`98eb54dc…`) and the 89 newly installed packages.
  One expected difference: `toolchain-package-metadata.txt` loses Translation-en's long descriptions.

## 7. The InRelease pins

In `toolchain.json` as `inrelease_sha256`. Each file was fetched twice from the laptop with equal bytes, and the 15
index files I fetched match them:

```
noble           cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0
noble-updates   b88eac44c07e3606175cbca290f26508b7c5aa84aa8fecb4098f59a34c2ceab9
noble-security  13f077ea5f78804f0dfc864c880704d70e46f6cf7cad6b8f88964cb4ae2a0e7d
```

- Mirror route: on the mirror's files before apt reads anything, and on apt's own copies after `update`.
- Network route: on apt's copies right after `update`, before any policy or install.
- Fill: both, and the builder checks every index against the pinned InRelease.
- A correction: none of the three has a `Valid-Until` field, so nothing has expired and `check-valid-until=no` does
  nothing today (kept; harmless). The pins are still needed: any genuine Ubuntu InRelease for these suites, older or
  newer, passes the keyring.

## 8. The weekly job and the pre-release line

`.github/workflows/tool-mirror.yml`, weekly on `main` plus `workflow_dispatch`. With no mirror it fails and says
"dispatch `check_build=toolchain-cache`". Otherwise it runs the proof (2, step 4) on the current runner image and
uploads the same tar again once the newest copy has under 30 days left; renewal needs no snapshot server. Untested
until it is on `main`. Dispatching the fill does the same, so it still doubles as the touch. The pre-release line is
the `route=` line (4).

## 9. The negative proof

In the fill job, on copies of the proven mirror, through the consumers' mirror route with the fallback forbidden.
The manifest is rewritten for each damaged copy, as an attacker would, so the refusal must come from the pins or apt:

1. a flipped byte in one Packages file: apt refuses in `update`;
2. a removed .deb: the download-only install fails;
3. added: a .deb with one flipped byte and the same size: apt refuses, so pool files are hashed, not taken by size;
4. an InRelease with a flipped byte: the pin check refuses, and apt alone on that copy refuses the signature;
5. another genuine InRelease (today's `archive.ubuntu.com` noble-updates, best effort): the pin check refuses, while
   apt alone accepts its signature. That is why the pins exist;
6. cases 1–3 with the manifest left alone: the manifest check refuses;
7. added: tars with `../x`, an absolute path, a link or an oversize member: the strict reader refuses.

The step records each command, exit status and refusing line, and fails if any copy is accepted.

## 10. Size and time

| | files | over the network | in the mirror |
|---|---|---|---|
| indexes after 6 | 18 | 28.7 MB | 147 MB uncompressed |
| .debs, learned set | 91 | 66.4 MB (46.8 + 19.6, as run 46340818078 printed) | 66.4 MB |
| edk2 source | 3 | 21.9 MB | 21.9 MB |
| **stage 1** | 112 | **117 MB, 44 min at 44 kB/s** | 235 MB, about 125 MB as an artifact |
| closure, stage 2 (my rough resolver, not apt) | about 390 more | about 257 MB, 96 min more | about 490 MB |

Bytes are half of it: from the laptop today 10 of 31 requests got a 500 or 503, and an index file took 14 to 45 s
whatever its size. I expect stage 1 in 45 to 90 min and stage 2 in 1.5 to 4 h more. Both fit in 300 min only on a
fair day, which is why stage 1 is uploaded first. A consumer on the mirror route needs well under a minute.

## 11. What I'd change in the brief

1. No `actions/cache/restore` in any consumer; the mirror is an artifact (top of this note).
2. Index targets by allow-list in our source lines, not by switching off the runner's `apt.conf.d` (6).
3. `deb-src` for `main` only (6).
4. A failed mirror route restarts the whole sequence on the network route (4).
5. The fill is a job of its own with two stages (2, 3).
6. Three more negative cases: the same-size .deb, the rewritten manifest, the unsafe tar (9).
7. "The InRelease has long expired" is not so; the pins are still needed (7).
8. With A, "Fill `main`" after the merge falls away, and an R29 port needs no fill of its own.

Known limits, added: a fill that runs out of time starts over. A fill holds its branch's `os-image` queue while it
runs. Anyone who can run a job in this repo can upload a same-named decoy: the pins refuse it and the network route
runs, so it costs the mirror route, never integrity.

## Unverified

- **apt on a runner** (none on the laptop); the fill's proof shows each before anything is uploaded:
  `target=` and `by-hash=no` in one-line source entries (read in noble's man page only); that apt's lists copy of
  InRelease equals the served bytes; a `file:` mirror with only uncompressed indexes (if apt refuses it, the fill
  fetches the `.xz` forms by hash); that apt reads the mirror as root when `_apt` can't, as it already does for the
  lists; an empty dpkg status for the closure; reading the lists with `apt-helper cat-file`; that apt takes files
  in its archives directory by size (from memory of its source).
- **The three InRelease signatures:** the laptop has no Ubuntu keyring, so the hashes are of bytes served over
  HTTPS. The first hosted network run checks the signature, then the pin.
- **Who can write which cache key:** from GitHub's documentation and this repo's cache list, not tried. The `tar -P`
  unpack is verified.
- **Artifacts:** a job token reading another branch's artifact is documented, and `gh api` of an artifact zip worked
  from the laptop, but neither was tried from a runner. The 90 days: this repo has artifacts kept 89 full days.
- The closure's size and count, the artifact sizes, the runner's `apt.conf.d` contents (the fill's evidence will
  hold `apt-config dump`), and the weekly workflow until it is on `main`.
