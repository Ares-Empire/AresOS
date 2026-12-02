# 373 fix check 1 (fresh Claude Opus 5.5 agent) on `ea040299`

Shortened by the lead.

- **Every point of `FIXES-1.md` is done.** The unit tests refuse both broken shapes from review 1 and two more of the
  reviewer's own; the test before the round passed all of them.
- **The two 5 px drops test what they claim.** The preview wait is longer than labwc's 500 ms, the expected boxes match the
  logs, and a shrunken seam fails only the seam check.
- **Evidence:** 25 PASS and 15 FAIL on the old settings, 40 PASS on the new ones; hashes recomputed. The harness itself was not
  rerun by the reviewer.
- **Nits, no change needed:** the report lacked the run id (added now). A comment in the test overstates what labwc does with a
  comment inside `range`; the test is only stricter there.
- **Known limit:** a reversed dotted element (`<doubleClickTime.mouse>`) would override the value without the test noticing.
  Nobody writes that by accident.

SAFE for commit ea040299
