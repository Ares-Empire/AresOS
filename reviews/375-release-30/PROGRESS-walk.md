# B375 walk

- **Done.** The four qualifying-walk fixes and six deliberate breaks are verified. The trial model matches all 151 base events. The refreshed host receipt binds 339 sources across 32 passing tests. The 10 checkout-source tests pass. The 44-test R29 suite reproduces the base's socket failures. `FIXES-WALK-4.md` records the results.
- **Decisions.** The mount writer supports a read-only mount and a read-only superblock. It restores the superblock mode before exit and checks both sets of mount options from outside the namespace.
- **Left in order.** Other-family review, lead commit and push, then hosted qualification.
- **PLAN-GAP.** Only signed R30 qualification exercises these four VM boundaries end to end.

## Guest writes and their lifetime

- **Parking unit and greetd requirement in `/etc`.** Armed after the cut cases on qualifying R29. The merged copy runs before greetd on R30's first start and is removed after checking the parked home. R29 skips its own copy on return because the parked directory already exists. The walk then removes the R29 unit and link.
- **Reader observer and graphical-target link in `/etc`.** The merged copy samples the activating R30 one-shot and is removed on that boot. The original copy skips on R29 because the image unit is absent, then is removed on return.
- **Reader program in `/var/lib`.** Shared across deployments. Removed on R30 after its sample. The condition makes the remaining R29 unit harmless after the program is gone.
- **Reader sample in `/run`.** Used on the first R30 boot and cleared by the next start, including any unfinished sample write.
- **Guest probes, uploaded bundle and caller scripts/results in `/run`.** Exist only on the boot where written. The Git objects and refs survive in the shared stand-in origin and checkout in the home, where commands and the reader need them.
- **Reboot gates, lock and inhibitor files in `/run`.** Used only on the source boot. The walk releases the individual lock and inhibitor processes before continuing. The next boot clears their files.
- **Guardian seed script, Java source, transient game unit and save-request marker in `/run`.** Qualifying R29's allowed restart only. The guardian closes the game. The files and transient unit expire at restart, while the journal carries the proof.
- **Synthetic world and apps configuration in the home.** Shared across both releases and checked for preservation. The guardian's fixture moves to a sibling of the checkout outside the live saves. It stays there for the comparison and makes the old parking unit skip. The save write probe removes its own file immediately.
- **The unpacked tools folder and private attempt logs in the home.** Shared across starts. The folder is rebuilt by the published line and each attempt has its own log. Neither launches anything at boot.
- **Published bootstrap copies in `/run`.** Made by the real tools line and cleared at each restart.
- **Installed tools, private records and public results in `/var/lib`.** Deliberately shared. The superseded-entry fixture restores the actual entry and removes its temporary link in the same R28 or R29 boot. The denials probe removes its temporary replacement on R30. The harness leaves outcome and health writes to their shipped programs.
- **Boot-complete marker in `/boot`.** Written through a private mount namespace just before the qualifying forward reboot. The first R30 start must log its contents as a failure. The second must show the marker gone and the unit skipped, with the original error still recorded.
- **Historical hostname, keyboard, registry login and update masks in `/etc`.** These are the shared route's intended guest setup and owner-tool changes. Each deployment retains or inherits its copy. The login uses the tools' root-only file in the disposable guest. The updater masks keep stock quiet and the tools manage the staging finalizers as part of the update and its clean stop.
