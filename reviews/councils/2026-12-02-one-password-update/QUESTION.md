# Council question: one password per update (B370)

**Reviewed:** `briefs/370-one-password-update.md` at `532efbcc`, a design. Nothing is built yet.

**The decision that depends on it:** whether R30's update route is built this way. It changes how the owner's only laptop installs tools and releases, adds a root-owned job to the image, and may add a one-time boot choice. A missed flaw here could stay hidden behind green tests and show only on the laptop.

**What the owner asked for (2026-12-02):** one password per update, with Claude running the commands and the check after the restart. He would like not to press F12 at that restart, if it is safe. He decided earlier: sudo asks every time, no passwordless bypass, Windows stays first in the boot order, the restart is a question to him, and an update may replace a newer installed version if he is told before the restart.

**The bar:** fix what can cause real harm (a lost way back, a broken or unconfirmed update that looks fine, a root action he did not approve, lost data, being locked out, his normal use broken). A low-harm edge case is a known limit: name it, don't grow the design for it. Saying that something should be dropped or made simpler is as welcome as a gap.

**Read:**
- the design; `AGENTS.md`; `STATE.md`, "Owner decisions in force";
- `os/owner-tools/owner.py`, `at`, `bootstrap.py`, `bundle.py` and `release/*.sh`, as far as your focus needs;
- `docs/INSTALL.md`, "Update AresOS to a new release"; `docs/EMERGENCY.md`, "Failed or bad update"; `docs/INSTALL-REFERENCE.md`, "Hung shutdown or restart";
- package 43 through `git show origin/pkg/43-aresos-command:<path>` (its design note is `reviews/43-aresos-command/DESIGN.md`);
- the image's session and units under `os/config/`, and `os/ci/polkit-review.json`.

**Rules:** read only. This is the owner's real laptop: never run sudo, an owner tool, ostree, bootc, rpm-ostree or efibootmgr, start no unit and open no window. Reading, git and small throwaway scripts in a temporary folder are fine. Check the design's claims against the code instead of trusting them.

**Answer form:** real gaps only, most severe first. For each: the gap in one line; a concrete scenario where it breaks; the harm; the smallest fix; the test or check that would catch it; blocking, should-fix or known limit. Then up to three claims of the design you checked and found right, with file and line. Then what you would drop. End with one line: `READY`, `READY AFTER FIXES` or `RETHINK`, and why in one sentence. At most 900 words.
