# Review of the first cut: Codex gpt-6.2-astra (2026-12-03, commit a432a20f)

The lead's answer: the image part holds, and release 30 is cut again for another reason, today's Chrome (package 375d). A complete trial (47147541301) and the baseline (47147576907) run before the new cut's upload. The fresh resolve equals the lock: 0 packages only in one of the two, no other hash; the labwc build dependencies have newer versions at Fedora, the locked ones are still served and its binaries match their pins. The row's reason gets 373b with 375d. Both sentences go into the announcement.

**Keep both publish caps closed.** The image contents match the reviewed riders. The missing evidence is a successful hosted walk through the update procedure that release 30 depends on.

### Blocking

- **No passing update trial or historical baseline is in the supplied evidence.** The dry run’s `release-dispatch-authorization.json` records three failed `release-trial` runs, most recently `47098583188` at `53438f10`, and zero baseline dispatches. The later fixes have a passing synthetic walk whose 339 source hashes match the cut. The two build VM passes exercise the guardian and a stand-in update, but neither stages and returns through the real one-password route. Opening the caps now could spend the only upload before discovering that qualification cannot finish. The smallest fix is evidence: obtain a passing trial with the corrected walk and a passing baseline receipt matching the cut’s historical inputs, including the ISO and registry proofs. Keep exact-signed-image qualification after upload as planned. `briefs/375-release-30.md:74`, `briefs/375-release-30.md:82`, `os/ci/release_baseline.py:240`

### Material

- **The successful resolve run does not establish zero drift.** `47100741340` produced a candidate lock. The resolver can substitute an available version, and a labwc resolution failure is recorded in its log without failing the job. Compare that run’s `resolve/candidate-packages.lock.json` with `os/packages.lock.json` and inspect `resolve/labwc.txt` before deciding whether renewal is needed. The dry run independently verified the 32 RPMs actually used. `os/ci/resolve_lock.py:35`, `os/ci/check-resolve.sh:275`

### Minor

- The classified labwc lock row credits 321 and 368 but omits 373b’s third patch. The lock and installed binaries match `aresos3`. Add 373b to the receipt description. The portal package also carries a documented outstanding linked-crate notice inventory for publication. `os/ci/release_diff.py:3044`, `reviews/321-deskflow-image/KNOWN-LIMITS.md:144`

### Cut and image evidence

The post-review diffs leave the workflow, publish permissions, guards, signing, verifier and caps unchanged. Walk readiness now checks module presence, and `owner_vm.py` calls the actual driver. The credential test still rejects even an empty credential variable. The comparator now requires the prebuilt jar inputs and preserves multiple failures in its result. The walk waits for the automatic health check before querying deployments. The disk change has a real effect despite its commit title: the restored `Audit` class matches release 29 byte-for-byte, while its GPT and EFI readers now follow the active target overlay. The protected disk still gets its own offline comparison. `os/ci/current_release.py:98`, `os/ci/release_diff.py:2901`, `os/ci/release_walk.py:659`, `os/ci/two_disk_vm.py:31`

All **31 image input objects** match `a7aa50e4`, `87f811ac` and the dry-run receipt. The source-history exception is release 29’s own shipment bookkeeping in `control/chrome/builds.json`. No extra installed payload surfaced. Checks and full model `47110963901`, dry run `47119160607`, source build with both VM passes `47100753211`, and Deskflow `47100765645` succeeded. The source-build marker lines were not supplied directly. I verified the same pinned identity at both commits, for which a mismatched source-built jar fails the job. `os/mod_store.py:157`

I read all **189** rows in `image-diff/classified-files.json.gz`: 77 additions, 104 modifications, eight removals, **zero unexplained and zero problems**. Every directly copied configuration file matched its Git bytes. The unusual rows fit: numeric dates in both shadow files, four regenerated Chrome helper files, four Java alternatives, two removed countme markers and the new health unit and enable link. Base ancestry and runtime configuration matched. I found no missing expected image change. The prospective record’s comparison hash matched `image-diff/result.json`.

### Way back

I found no incompatible persistent write. Release 29 reads the schema-1 desktop state and drops the optional per-login `choice` on save. It ignores the new home cache and Deskflow state. The managed mod link follows the booted image. Version 8 tools and their records remain in `/var`; release 29 uses manual confirmation. A retained input-mismatch window can omit the `retry` hint, although `retry` still works. The exact return remains for qualification. `os/config/usr/libexec/aresos-desktop:1319`, `reviews/372-off-holds/REVIEW-C2.md:56`

### Owner’s first minutes

He gets one password, a restart and F12, then automatic checking. Prism usually skips the offline prompt. A closed world stays closed within the login, the native black home and left-Super search work outside Minecraft, quick title-bar drags move the window, and Deskflow is available for pairing.

Two additions to the announcement matter in normal use:

- **Escape closes search.** Alt+F4 acts on the window behind it and can ask the world to save and quit. `reviews/366-search-outside/REPORT.md:389`
- **During Deskflow capture, the microphone-mute key mutes neither computer.** Release capture first to mute the laptop. `reviews/321-deskflow-image/KNOWN-LIMITS.md:214`

NOT SAFE for a432a20f