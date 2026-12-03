#!/usr/bin/bash
set -euo pipefail

# The deployed /usr is read-only. Keep the extra file and the copied tree in /run.
source_dir=/usr/share/aresos
copy_dir=$(mktemp -d /run/aresos-ci-world-switch.XXXXXX)/aresos
copy_options=(-a)
if selinuxenabled; then
    copy_options+=(--preserve=context)
fi
cp "${copy_options[@]}" "$source_dir" "$copy_dir"
switch="$copy_dir/desktop-world-switch"
install -o root -g root -m 0644 /dev/null "$switch"
if selinuxenabled; then
    chcon --reference="$source_dir" "$switch"
fi
mount -o bind,ro "$copy_dir" "$source_dir"
