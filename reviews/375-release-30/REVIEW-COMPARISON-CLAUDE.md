# Comparison review: Claude Opus 5.5 (2026-12-03, commit f05f106d)

A fresh reviewer from the other model family than the builder. Its report, shortened to what was found and how.

**Verdict: NOT SAFE for f05f106d.** It fails closed, no false acceptance was found, but it can't pass the correct image.

1. **Material: six correct paths are refused at the first dry run** (run against the real Deskflow and libportal packages of the locked versions). `var/lib/dnf/repos` and its two folders disappear with their `countme` files; the RPM doesn't list `usr/share/deskflow` and `usr/share/deskflow/translations`, the parents of its files; Fedora's trigger rebuilds `usr/share/icons/hicolor/icon-theme.cache` (inferred, not seen in an image). The fixture creates the folders itself, so it stays green.
2. **Material: most new rules can be deleted without a test failing.** 17 of 20 deliberate breaks survived: the source list (`os/locked_rpms.py` dropped), the `mod_pin30` call, `main()` ignoring source problems for release 30, the Java, Chrome and Deskflow pins, payload left by a removed RPM, an unowned old file replaced by an RPM file, metadata of generated files and of new folders, `countme` required to be gone, alternatives in auto mode, unmasked units, the gh payload, the `rc.xml` rows, the allowed Control delta, the CRX signature. The rules themselves work: 13 bad images were each refused for the right reason.
3. Minor: 373b's comment in `rc.xml` gives another hash; `previous_signature` is copied, not verified here, so Cosign must stay in front; `JAVA_REVIEW_30` is an abbreviated commit.

Checked and fine: the real release 29 side on the laptop (records, changed config files, links, audit rows, alternatives, labwc pins, both Java RPMs, 442 paths); the new Java, Deskflow and libportal payloads; 368d, 373b and 372c merged in a scratch clone pass the source check with no missing or surplus reason; a wrong mod tree or recipe hash is refused; releases 27 to 29 read function by function, no weaker check, suites 41, 94 and 46.
Not checked: the two signed images against each other; `rpm -V` inside the images.
