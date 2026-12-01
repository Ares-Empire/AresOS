# 368 fix check 1 (Codex gpt-6.2-sol, high, read-only, fresh) on `1b3faafe` (code `c87d3db0`)

The lead (Claude) wrote fix round 1, so this check is from the other family.

1. **Fixed — `.curlrc`.** `-q` is `argv[1]` in both curl invocations in `stage.py`. The locked Koji and archive downloads use `download()`. The source and resolve checks use `fetch()`. The test inspects the recorded argument lists from a successful fetch that exercises Koji, the archive, and the source. It checks the exact position of `-q` and recognizes both grouped `-f` and `--fail`. `os/labwc/stage.py:43`, `os/labwc/stage.py:94`, `os/labwc/stage.py:100`, `os/labwc/stage.py:547`, `os/tests/test_labwc_stage.py:445`

2. **Fixed — fake curl and regression tests.** The fake derives exit 22 from a 4xx or 5xx only with `-f` or `--fail`. Without either flag, it exits 0 and writes the error body. Fixtures can explicitly override the exit code and leave a partial file. An unfollowed 3xx defaults to an empty file and preserves a supplied body. The no-`-f` test proves exit 0 with HTTP 404 causes a refusal without an archive request. The partial-file test checks that the archive starts with no target and that the final bytes match the pin. My in-memory check confirmed that disabling `unlink` makes the archive see the partial target. `os/tests/test_labwc_stage.py:75`, `os/tests/test_labwc_stage.py:435`, `os/tests/test_labwc_stage.py:459`, `os/labwc/stage.py:282`

   **New nit — redirect wording.** A 302 can carry a body, as the builder’s curl experiment showed. The fake already handles that case when the fixture supplies one. Qualify the comment and fix note to say the empty file is the fixture default. `os/tests/test_labwc_stage.py:85`, `reviews/368-fedora-archive/REPORT.md:57`, `reviews/368-fedora-archive/REPORT.md:122`

3. **Pass — no regression from `7ec1cb43` found.** The only production change is the shared `-q`. The source still follows redirects with `-L` and must match its locked SHA-256. Resolve still writes Koji URLs and checks their bytes through the same helper. Route lines still print after verification, and the refusal paths and messages are unchanged. Both dependency routes require the locked SHA-256 and exact NEVRA. Downstream installation requires package signatures and disables every repo. `os/labwc/stage.py:94`, `os/labwc/stage.py:270`, `os/labwc/stage.py:303`, `os/labwc/stage.py:314`, `os/labwc/stage.py:542`, `os/labwc/install-inputs.sh:6`

4. **Known limits — accepted individually.**

   - **Retries.** A transient failure can precede fallback only if the final transfer from the locked URL gives exit 22 and HTTP 404 or 410. A terminal transport error cannot trigger fallback. `os/labwc/stage.py:43`, `os/labwc/stage.py:100`, `os/labwc/stage.py:279`
   - **HTTP 200 with no file.** Accepted as a diagnostic exception. I confirmed that the absent file aborts the stage before route logging or handoff. The traceback loses the brief’s requested two-URL diagnostic. `os/labwc/stage.py:74`, `os/labwc/stage.py:287`, `os/Containerfile:26`, `briefs/368-fedora-archive.md:74`
   - **GA-only pins and archive redirects.** A missing archive RPM or a redirect stops the build and names both URLs. This preserves the fixed-host and pinned-byte requirements. `os/labwc/stage.py:34`, `os/labwc/stage.py:281`
   - **Dist tags.** The parser requires one matching dot-delimited `fcNN` tag. Unsupported forms refuse before the archive request. All 306 current pins produce distinct Fedora 44 archive addresses. `os/labwc/stage.py:247`, `os/labwc/stage.py:258`, `os/labwc/labwc.lock.json:25`
   - **Resolve.** `NOT_ON_KOJI` remains appropriate for the candidate’s Koji check. Resolve writes a separate candidate and leaves the build lock intact. `os/labwc/stage.py:528`, `os/labwc/stage.py:547`, `os/labwc/stage.py:567`

I ran targeted in-memory checks and `git diff --check`. The report records 147 passing unit tests. Hosted acceptance remains open in this checkout. The brief requires green `checks_only` and Deskflow results on the final code, with route and downstream verification evidence. `reviews/368-fedora-archive/REPORT.md:127`, `reviews/368-fedora-archive/REPORT.md:136`, `briefs/368-fedora-archive.md:96`, `briefs/368-fedora-archive.md:137`

SAFE