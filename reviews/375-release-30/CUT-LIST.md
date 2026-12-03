# For the cut slice (step 4)

- `os/tests/test_release30.py`: `DRAG` names 373b's merged commit on main, not its branch. The five missing tests of FIXCHECK-COMPARISON-1.md, one table row each. A linker mismatch joins `problems` instead of ending the comparison.
- PR 212 (373b) and PR 214 (372c): check their final lists against the comparison's reasons.
- Known limits of the comparison, accepted in the fix check: the RPM records come from the candidate's own database (trigger: a build step that writes the RPM database other than by installing a verified RPM or importing and removing a key); `packages.toml` is checked by metadata only.
