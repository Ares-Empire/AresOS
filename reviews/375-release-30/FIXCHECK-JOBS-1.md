# Fix check of the release jobs: Claude Opus 5.5 (2026-12-03, commits 146fa099 and aa9442d5)

A fresh reviewer. **SAFE for aa9442d5.** All eight points are done and right; the merge of main changed nothing of this package.

- Order: the guard, the comparison's status, the shipment check without tokens, login, the tag, the live head, upload, signing, `release.json`; the record is a step of its own after the login is gone. If it fails, the run is red, the evidence is kept, and `verify_release.py` refuses the run.
- The live branch, asked at GitHub: an existing branch gives exactly its ref and SHA, a missing name or a prefix gives 404 and stops before the upload. `/attempts/1/jobs` of release 29's publish lists all 14 jobs, skipped ones included.
- 20 deliberate breaks, all caught. 78 modules pass with a release branch job's variables. `test_owner_diagnostics` and `test_owner_setup_resume` are red on this laptop with and without them (a stand-in and Python 3.14).
- **Minor, done on the release branch:** a push during a publish stops it inside the publish step, which spends the package's only attempt. `os/README.md` and the brief say: push nothing during a publish; to withdraw one, cancel it before that step.
- **Both proposed limits accepted,** the first with the added sentence in FIXES-JOBS-1.md.
- Not checked: a real upload or signature, and anything hosted beyond read requests.
