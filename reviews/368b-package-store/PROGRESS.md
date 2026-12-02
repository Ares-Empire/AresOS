# 368b progress

## Done: step 1, the store and the job that fills it

Nothing has been dispatched and nothing is in the registry. Step 1 needs its review before its first run.

- `os/locked_rpms.py`: the check of the locked files. It stands alone, so the image build can call it:
  `python3 -I locked_rpms.py packages.lock.json <folder>`. Fedora 44's key file lies next to it in `os/keys/`.
- `os/ci/package_store.py`: reads which store `os/Containerfile` pins, and collects the files from the sources in the
  brief's order. It runs inside the pinned base, whose dnf5 and repo files it uses.
- `os/ci/package-store.sh`: the job's steps `pull`, `build`, `push` and `sign-out`.
- `.github/workflows/os-image.yml`: the choice `check_build=package-store` and its job.
- `os/tests/test_package_store.py`, and the tests that list the workflow's writers, API calls and inputs.

## Left, in order

1. A full review of step 1 (the brief's "Review").
2. The lead dispatches `check_build=package-store` on this branch and checks: the package is private, an anonymous pull is
   refused, the digest matches. Then the lead saves the exact copy outside GitHub.
3. Step 2, by a fresh builder.

## What only the hosted run can show

- The job token may create the package, and the new package is private.
- The Packages API answers 404 before the first push, and GHCR answers "manifest unknown" for a free tag after it.
- GHCR gives the same digest back.
- The runner has room for the 13 GB base after the four removals.
- The runner's rootful podman 4.9.3 and skopeo 1.13.3 do what podman 5.8.7 did rootless on the laptop.

If the API check after the first push refuses because the package is not private, the package and its tag exist already.
Nothing is deleted by the job: the lead decides.

## What the code doesn't show

- **The pinned base skips a repo it can't read.** Its `dnf.conf` has `skip_if_unavailable=1`. `dnf5 repoquery` on an
  unreachable repo then exits 0 with no rows, exactly like "not there". With
  `--setopt=<repo>.skip_if_unavailable=False` it exits 1. Step 2 needs the same for the probe in `check-resolve.sh`.
- `repoquery` and `rpm` write epoch 0 as `0:`, the lock leaves it out, file names have no epoch. `full_nevra()` in
  `os/locked_rpms.py` writes it out; step 2 can use it for the Deskflow receipt.
- In the store image the files are under `/rpms`.
- `package-store.sh pull` goes on when the Containerfile names no store, because that is a first fill. The image build's
  own pull must stop there.
- **Two RPM versions read the signature.** In the image build and the store job it is rpm 6 in the base, which prints the
  whole fingerprint. The hosted tests run with Ubuntu's rpm 4.18, which prints only its last 8 digits. What decides is the
  keyring with only Fedora 44's key and the exit code of rpmkeys. The printed line is a second look.
- **Three pins have no second source until the first fill:** the 32-bit `libblkid`, `libmount` and `libuuid`. Fedora's
  updates archive has no 32-bit packages (asked on 2026-12-02: 404 for all three, 200 for the 64-bit `libblkid`), so it
  isn't asked for them. If Fedora replaces one before a store holds it, the job stops and names it.
- A file in the old store that has a locked file's name but other bytes stops the job at the check. It isn't fetched again
  from Fedora: the store would be damaged, and somebody should look.
- The job has no artifact upload and no cleanup action. An action can read the job token without being given it, and this
  token can write packages. The log has the digest and each file's source.
- A run on the laptop with the real sources on 2026-12-02: 13 files from `fedora`, 17 from `updates`, the 2 replaced Java
  files from the archive, all byte-identical to the 32 checked files. With that image mounted as the old store and no
  network, all 32 came from the store.
