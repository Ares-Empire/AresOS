#!/usr/bin/bash
# Hosted release pull step. The build receives the checked jar as a build context.
set -euo pipefail

export -n package_token
package_token=${GH_TOKEN-}
unset GH_TOKEN GITHUB_TOKEN

work=$PWD/.work/mod-pull
auth=${RUNNER_TEMP:?}/aresos-mod-pull/auth.json
jar_context=$work/files

refuse() {
    echo "::error title=Mod store::$*" >&2
    exit 1
}

source os/ci/store-registry.sh

mkdir -p "$work"
# A failed repeat pull cannot leave yesterday's jar ready for the build.
rm -rf -- "$jar_context"
revision=$(git rev-parse HEAD)
pinned=$(python3 -I -B os/mod_store.py reference "$revision")
expected=$(jq -er '.mods[] | select(.file == "aresos.jar") | .sha256' os/minecraft/desktop.lock.json)
tmp=$(mktemp -d "$work/pull.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
(
    sign_in
    actual=$(manifest_digest --authfile "$auth" "docker://$pinned")
    [[ $actual == "${pinned#*@}" ]] || refuse "registry manifest is $actual, expected $pinned. Renew the mod store pin."
    sudo podman pull --authfile "$auth" "$pinned" ||
        refuse "Could not pull $pinned. Check the release package Actions access and the mod store pin."
    actual=$(sudo podman image inspect --format '{{.Digest}}' "$pinned")
    [[ $actual == "${pinned#*@}" ]] || refuse "Podman has digest $actual, expected $pinned. Renew the mod store pin."
)
metadata=$(sudo podman image inspect --format '{{ index .Config.Labels "io.aresos.mod" }}' "$pinned")
python3 -I -B os/mod_store.py verify-label "$metadata"
mounted=$(sudo podman image mount "$pinned")
trap 'sudo podman image unmount "$pinned" >/dev/null; rm -rf -- "$tmp"' EXIT
sudo python3 -I -B os/mod_store.py verify "$mounted" "$expected"
sudo install -m 0644 -o "$(id -u)" -g "$(id -g)" "$mounted/aresos.jar" "$tmp/aresos.jar"
mv -- "$tmp" "$jar_context"
echo "MOD_STORE_PULLED $pinned"
