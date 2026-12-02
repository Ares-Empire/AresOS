`569f54fd6a44f3c64c2d981dde5295b6aef50459`

### 1. The three fixes

- **Name inherited by the wait — fixed.** The wrapper removes `ARESOS_PRISM_OFFLINE_NAME` before spawning `timeout`. It first unsets `offline_name` so an inherited export attribute cannot carry the copied value into a child. The probe environment assertions catch moving the first unset back after the wait. The inherited-variable test catches dropping the second unset.
- **Closed pipe with SIGPIPE ignored — fixed.** With the read end closed, Bash exited with `-13` under default SIGPIPE and `1` under ignored SIGPIPE. Removing `|| exit 1` let the stand-in run in the ignored case. The new test checks both the status and whether the command ran.
- **Arithmetic before `exec` — fixed.** The wrapper no longer reads or parses uptime. The tests catch restoring the old timed log line because they expect the exact new text. They do **not** catch restoring only the arithmetic with ordinary uptime. In Bash, putting just the old calculation back let `150.08` through, while `0.08` and an empty first read both prevented `exec`.

I ran the probes in Bash in POSIX mode. Dash was unavailable here, so I checked the shell constructs by inspection. The first review also recorded Dash reproducing the old arithmetic failure and dying on a closed pipe with default SIGPIPE. The requested test module found 17 tests, but the read-only sandbox blocked its temporary-directory fixtures.

### 2. Regressions from the fixes

I found none on the normal supervisor path. An empty or unset name takes the same fallback and appends no offline arguments. The TERM trap still kills the wait group and exits by SIGTERM, which Bash reported as `-15`. A successful `exec` still passes through the command’s exit status. All three messages still match `PRISM_START_LINE`. The line drops the elapsed-time suffix, which the brief still asks for. The journal supplies its own timestamps.

### 3. Findings left open

- **2 — FIX.** With Wi-Fi off and a saved name, retry from recovery, then issue `stop` during the wait. `request_stop` sees a free JVM lock, returns success with “Nothing to stop,” and leaves the launch eligible for admission. Ten seconds later the package starts the home without any further action. Before this package, leaving Prism’s offline question unanswered kept the home from starting. The report’s 92-second comparison measures how long the prompt stayed open before a click. It misses what happens when the owner deliberately gives no click. See `os/config/usr/libexec/aresos-desktop:3775` and `os/tests/test_aresos_prism_start.py:397`.
- **3, remainder — KNOWN LIMIT.** The write can succeed before the supervisor closes its pipe. A replacement after a crash can admit the old launch, so the report’s refusal argument only covers the period with no supervisor or with admission blocked. The JVM lock still limits the result to one managed game, and I found no concrete additional harm from that narrow handoff race.
- **4 — FIX.** I found no evidence that pinned Prism prints the name into the supervisor’s failure tail. There is a separate, concrete journal path. Start offline with a saved name and have Prism crash before Java starts. The laptop’s configured `systemd-coredump` handler records Prism’s arguments in `COREDUMP_CMDLINE`, including the new `--offline <name>` argument. Before this package that argument was absent from Prism’s command line. This path requires no Prism log message. I verified the handler and documented field without triggering a crash. See `os/config/usr/libexec/aresos-prism-start:23`.
- **5 — KNOWN LIMIT.** Two retries can reach Prism together. The JVM lock still prevents two managed world writers. Prism’s forwarding behavior remains unverified.
- **6 — KNOWN LIMIT.** A missed `full` can select offline mode when an update needs uncached files. Retry after connectivity reports `full`, or launch online from Prism if NetworkManager’s check stays blocked.
- **7 — KNOWN LIMIT.** After a long wait, a fast Prism exit with code `1` gives a generic message after the 10-second grace period and loses the failure detail. Recovery and retry remain available.

VERDICT: NOT SAFE
