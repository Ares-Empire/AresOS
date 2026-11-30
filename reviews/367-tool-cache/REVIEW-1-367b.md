# Re-check 3 (B367b): two follow-ups to PR190's review notes

Same reviewer as `REVIEW-1.md` (Claude Opus), 2026-11-30 at about 18:05 CET. Range
`origin/main..origin/pkg/367b-tool-cache-fixes`: one commit, 021023e9, on top of B367's merge 4f0532c2.

## Verdict: SAFE, no must-fix

**Hosted runs on 021023e9, not finished when I wrote this:**
- **Build 46468623839:** its fetch and install steps had completed with success, and its image build was running.
  The route line is posted only when the job ends, so I could not read which route served the install.
- **Checks 46468668967:** pending.

## 1. `prove()`: `--allow-downgrades` on the proof's `--reinstall` (`install-tools.sh:144`)

**What it does:** it only lets `-y` accept a downgrade that apt has already planned. It is not an authentication
option (`--allow-unauthenticated` and `--allow-insecure-repositories` are different flags), so the keyring, the pins
and the hash chain apply as before.

**The download set is unchanged.**
- Both proof installs plan against the same pre-install package state, because download-only installs nothing.
- The first call (`--allow-downgrades`, unchanged) already plans and lists the same downgrade, with its dependencies.
- So the second call adds only the reinstalls of the pinned packages. Without the flag it stopped where `-y` refused
  the downgrade.
- The union of files the proof reads is therefore the same as the real install's: the first call's set plus the
  11 pinned `.deb` files.
- So the fill's `complete` check (the proof reads exactly the mirror's pool) and what the mirror must hold are
  unaffected. On a runner image carrying a newer pinned package, the proof now succeeds where it used to fall back.

**The real install is unchanged.**
- The proof runs as its own process, with its own apt state, archives directory and marks file, and download-only
  runs no dpkg.
- The real calls are as before: `real_install -y --allow-downgrades` (`:241`), then `real_install -y --reinstall`
  without the flag (`:244`). The reinstall runs after the first install has already downgraded, so it needs none.
- If the mirror route is chosen, the real install from the mirror downgrades exactly as the network route would.

## 2. `fetch()`: a failed run lookup of a later candidate (`toolchain_mirror.py:419-428`)

- **Before any candidate is downloaded:** a failed lookup still raises. The outcome is `status=error`, and the route
  line reads "the artifact lookup failed: …", never "no artifact".
- **After at least one candidate:** the failed lookup is recorded as `incomplete` and in `dropped`, the loop stops,
  and the candidates already downloaded are kept.
  - The candidate whose lookup failed is never downloaded: `break` comes before `run_reason` and before the
    download. So no candidate can skip decision 5's run check.
  - Every kept candidate still passes the strict readers, the manifest, the pins, the proof and apt.
- **The route line stays honest:** if every kept candidate is refused, it says so, with the `incomplete` text
  (`open_mirror`, as for a failed later download).

## Tests and binding

- **Tests:** `test_toolchain_mirror` passes, 46 tests, and `test_ci_api_permissions` passes, 4.
- **The new tests pin the change:** run against main's `install-tools.sh` and `toolchain_mirror.py` in a scratch copy,
  - the newer-package route test fails;
  - the later-lookup test errors;
  - the first-lookup test passes, as it should, since that behaviour is unchanged.
- **The stand-in rule (`FAKE_NEWER_INSTALLED`):** it refuses a download-only `--reinstall` without
  `--allow-downgrades`, as apt does under `-y`.
- **No bound file changed:** the three touched files (`os/ci/install-tools.sh`, `os/ci/toolchain_mirror.py`,
  `os/tests/test_toolchain_mirror.py`) are not in the active bound tables at 021023e9 (`checkout_sources`, replayed on
  a scratch copy), so no rebind row is needed.

## Verified versus inferred

- **Verified:** the diff, the unchanged real-install lines, the tests on both codes, the binding, and the build run's
  step states.
- **Inferred from apt's behaviour:** that `--allow-downgrades` leaves the plan, and so the download set, unchanged. It
  is the `-y` guard, not a resolver input.
  - The first proof call already ran with it and listed the same downgrade, so the union is unchanged.
  - A hosted fill on a runner with a newer pinned package would show it directly. None has run yet.
