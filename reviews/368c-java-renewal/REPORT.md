# Package 368c: Java's November security update

Built by the lead (Claude Opus 5.5), because the change is two lock rows and their followers.

## Why

Fedora released `java-25-openjdk 25.0.5.1.2-1.1.fc44` as an urgent security update on 2026-12-02 (FEDORA-2026-31641a5394, "november CPU
update") and stopped serving the two RPMs in our lock. Minecraft runs on this Java. Decision: renew, for release 30.

## Done

- **Lock:** the two `java-25-openjdk` rows from hosted resolve 47005533589 (on `0232e055`, whose tree is main's `c1ba3134`). It proposed
  no other change. Its candidate lock and `candidate.txt` are in `runs/`.
- **Links Java registers** (`os/ci/release28-alternatives.json`): the new package's install script equals the old one but for the version
  and the priority, 25000508 to 25000522.
- **Tests** that name the current Java follow. Release 27's and 28's own records stay as they were.
- **The three nits of `reviews/368b-package-store/FIXCHECK-2.md`:** the candidate lock is sorted like the lock, a failed second Deskflow
  query has a test, and the README covers a base that is newer than the lock.
- **README:** only this organisation can build the image exactly as it is, because the store is private.

## Verified

- `test_check_resolve` 9, `test_r29_image` 10, `test_package_store` 54, `test_checkout_sources` 10, `test_release27` 41 and
  `test_release28` 94 tests: OK on the laptop.
- Two broken copies fail in `test_check_resolve`: the second query's failure ignored, and the sort removed.

## For release 30

The image comparison against R29 will show Java's four records in `etc/alternatives-admindir` changed, because of the new priority.
R29's rule only explains new records (`release_diff.py`, `alternatives_rule`).

## Open

The store fill with the new pins, the new digest in `os/Containerfile`, a hosted build and `checks_only` on the final head, and a review.
