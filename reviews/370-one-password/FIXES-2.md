# Fix round 2 for step 1

From the fix check of `06c659a0` (Codex gpt-6.2-sol high, [FIXCHECK-1.md](FIXCHECK-1.md), NOT SAFE). Its test of the seven fixes held: all 23 deliberate breaks were caught.

## Fix

1. **The boot record's parser** (`aresos-after-update:208`). Read `/run/ostree-booted` as what it is: one normal-form GVariant `a{sv}` with the framing offsets at its end. Walk its entries, take the value of the key `backing-root-device-inode` only if its type is `(tt)`, and refuse the file on any other shape, a second such key, offsets out of order or out of range, or padding that isn't zero. The matching inode must be a directory.
   - Harm as found is low, because only ostree's own early-boot program writes this file. It is fixed because the decision "which release runs" rests on it and a search for a byte pattern is the wrong way to read it. Keep it small; no new dependency.
2. **The probe judges the desktop's own answer** (`after_update_probe.py:210`). It hard-codes `SETUP` with `setup` and ignores `ok`. Judge the independent reply by the program's own rule (`judged()`), and require that the unit recorded the same result.
3. **SELinux refusals are counted for this run only** (`:223`): the unit's invocation and its children, by their process ids and time, not every refusal in the domain.
4. **The probe changes nothing outside a throwaway guest** (`:174`). Before its first change it requires the CI guest's own marker and its virtio channel, and refuses otherwise.
5. **The deadline is asked again after a pause** (`aresos-after-update:347`), so an oversleep can't start a check that no longer fits.
6. **The probe's clean-up proves the mount is gone** (`:212`): the original inode of `.origin` and no mount left, not only equal bytes.

Nothing else. The known limits of FIXES-1.md stand.
