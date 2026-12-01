# 368 plan check 2 (Codex gpt-6.2-sol, high, read-only, fresh) on the narrowed brief (422b2a88)

READY-TO-BUILD

The narrowed fallback is a reversible change to where labwc fetches its pinned RPMs. Both routes require the full SHA-256 and exact NEVRA before handoff, and DNF checks signatures with every repo disabled. A newer, different, or unsigned replacement would fail those checks. The locked `fedora-release-common` entry is a sound release authority, and all 306 dependency pins carry `fc44`. The planned two-family code review is sufficient. [Fetch and verification](/var/home/ares/AresOS-368/os/labwc/stage.py:226) · [Signature check](/var/home/ares/AresOS-368/os/labwc/install-inputs.sh:6) · [Locked base](/var/home/ares/AresOS-368/os/labwc/labwc.lock.json:25)

Required brief changes, highest harm first:

1. **Lines 44–51 and 67–74.** Require curl exit 22 **and** HTTP 404 or 410 from the locked Koji URL. The current `-L` can report a redirect target’s status. Keep archive requests on the fixed host by disabling redirects for that fetch. Extend the existing fake curl to exercise status capture, including a transport failure with an HTTP status and a redirected 404. [Current curl invocation](/var/home/ares/AresOS-368/os/labwc/stage.py:82) · [Test stub](/var/home/ares/AresOS-368/os/tests/test_labwc_stage.py:65)
2. **Lines 24–38 and 75–79.** Record the actual Koji **GET** status for both missing pins. HEAD results and curl exit 22 alone do not establish the trigger. `check_build=deskflow` uses the same labwc stages as release. Require a route for every pin, at least one verified archive hit, and passing downstream labwc checks. Treat the two named hits as the current expectation. I used the lead’s network observations as supplied. [Hosted build](/var/home/ares/AresOS-368/os/ci/check-build.sh:55) · [Shared stages](/var/home/ares/AresOS-368/os/Containerfile:22)
3. **Lines 52–55.** Require exactly one `fedora-release-common` entry with a numeric version. Check the dependency’s dist tag in its RPM Release field before constructing the archive URL. Test missing and ambiguous authority entries as well as a mismatched tag. [Lock validation](/var/home/ares/AresOS-368/os/labwc/stage.py:109)
4. **Lines 3–4.** State the guarantee as identical pinned inputs, package versions, and labwc binary pins. The locally built RPM already allows byte variation outside the binary pins. [Reproducibility limits](/var/home/ares/AresOS-368/os/labwc/stage.py:44)
The lead applied its four changes in 91b6f35d.
