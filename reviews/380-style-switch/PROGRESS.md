# Home style switch

## 380a

### Plan before implementation

| Who writes the settings file | What happens under the exclusive flock on the settings directory |
|---|---|
| The supervisor, for either home pick and for replay of an open Picture stop | Try the lock without waiting in the event loop. Read the current file inside it, merge the pick, flush the temporary file, rename and sync the directory before releasing it. Include a missing `picture = black` in the same Picture write. An explicit pick may replace unreadable settings. Replay leaves unreadable settings alone. Contention raises its own error and keeps an owed pick open for the minute retry. With no open stop, tell the owner to pick again. |
| The command, for any ordinary setting | Wait at most five seconds for the same lock, then read the current file, including the missing-file case, merge and replace it under the lock. Release it before showing the indicator. At the deadline report that another change is still being saved, without reading stale values or writing. |
| The command, after the keeper gives up | Ask the supervisor first, holding no lock. Only a failed connection with positive evidence of absence leads to the recovery checks. Revalidate the login note at the write, exclude a listening supervisor and hold the nonblocking game lock through the same locked read, merge, rename and directory sync as an explicit supervisor pick. The keeper must invalidate the note before another supervisor starts. |

| Answer to `set home` | Exit |
|---|---|
| `saved` with the supervisor's line, including a durable Minecraft pick with a latched fault or a memory wait. A running or starting world still needs the requested style on disk. A successful keeper write also reports the pick. | 0 |
| `pending` with the reason a confirmed Picture stop still owes its pick, including a close overrun. | 0 |
| `unchanged` with the refusal or write error. Without an owed retry, tell the owner to repeat the pick. | 1 |
| Could not confirm the change after a connection succeeded but its reply was lost, late or unreadable, or after a failed connection without all three recovery proofs. No local write. | 1 |
| Switch absent or invalid arguments, with the existing unavailable or usage answer. | 2 |

Each recovery proof has a case where it is insufficient alone.

- A keeper can give up while its former supervisor's game still runs. A note can also outlive a login in a kept runtime directory. Match its labwc PID **and start ticks** to this login's live labwc, including its user and runtime directory. A reused PID fails that check.
- A supervisor can die while Java still holds the game lock. A starting supervisor can also lack a listener. A full socket queue, permission error or accepted connection followed by silence gives no proof of absence.
- A supervisor in Picture or still loading Prism can have a free game lock. Take the wrapper's actual lock without waiting, and keep it through the recovery write. A failed lock probe cannot authorize a pick.

### Plan after the brief correction

Keep the writer, exit-code and three-proof tables above. The supervisor takes the directory lock without waiting. Every writer syncs the settings directory before unlocking. Home writes also sync writable ancestors. This changes the older indicator test that required zero directory syncs. The indicator still runs after unlock. The command sends the world request before taking any lock. A refusal or missing socket at connect time alone allows the recovery checks to begin. A missed reply after connecting ends the command with exit 1.

Serialize the keeper's note removal before spawn with the recovery transaction on the runtime directory. Inside recovery, check the note against this login's live labwc, probe the socket without waiting for a reply, and hold the free game lock. Under the settings lock read the open confirmed styled stop from desktop.json. If it names a launch, first sync the newer pick and that ID beside it, then read and merge settings. Replay uses a matching pick even across a crash between those writes. Keep the pick until the close and accounting are durable. A later supervisor home write retires it. An old or malformed pick supplies no authority. The matching keeper choice is itself an explicit pick. Neither command starts a world locally.

The switched command's reply carries the pick outcome as well as the existing world operation status. A refused switch, including one refused while someone else's stop is in flight, is unchanged. The result text fits one line. Keep the published image's usage and recovery terminal as they were. The following conflict is the first builder's history, resolved by the revised brief.

### Stopped at a conflict with Gate 2 replay

1. On a switched image the owner picks Picture. The supervisor durably records the confirmed save and SIGTERM. Java exits and its lock becomes free. The supervisor dies before closing the styled stop in `desktop.json`. This cut is possible even after Picture has reached disk.
2. The remaining supervisor attempts fail before settling that record. After the fifth failure the keeper opens its terminal. The current labwc matches the note, the socket has no listener and the game lock is free.
3. The owner picks Minecraft in the terminal. Under 380a all three proofs hold. The command writes `home = minecraft` durably and answers `saved`. That settings transaction leaves the older confirmed Picture stop open in `desktop.json`.
4. On the next login the supervisor reads Minecraft, finds the open confirmed stop and proves the old game is gone. Gate 2 section 6 explicitly requires replaying Picture for this pair of files. In the code, `settle_left()` reaches `commit_style_end()`, which writes Picture before accounting for the launch and closing the record. The owner gets Picture again.

The same stored values can result from a crash before the first Picture write, without any later keeper pick. Gate 2 requires Picture in that history. Home styles section 6 and the two-way keeper escape require the owner's later Minecraft pick to survive in the other history. The directory flock orders the writes in both histories. None of the three proofs identifies which pick the next login owes. The brief needs a rule for how the keeper's pick supersedes the older style while preserving the confirmed save and launch accounting.

**Verified.** `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` printed `Ran 315 tests in 3.957s` and `OK`. Its existing `test_power_minecraft_open_confirmed_stop` starts the fake supervisor with that pair, verifies Picture and checks the old launch was accounted for. The keeper interaction above is traced from the proposed rules. The test exercises the replacement's replay only.

**Done and left.** Pre-code plan and conflict recorded. Settle the recovery ordering first, then implement 380a and demonstrate the requested failures and passes. The later build order is 380b, 380c, 380d, 380e and 380g. The brief records 380f as studied. No files over 500 MB in `.work/`.
