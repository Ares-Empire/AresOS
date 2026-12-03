#!/usr/bin/bash
# Sets or renews the AresOS mod jar's pin in os/minecraft/desktop.lock.json
# (packages 23 and 368d). Builds the same source and mod stages as a throwaway
# check, twice and without cache, for this checkout's pushed commit. Requires
# equal bytes and prints the hash to pin.
# It also checks minecraft/builder-tools.txt against the pinned JDK image.
#   build-mod.sh --twice
set -euo pipefail
if [[ ${1-} != --twice ]]; then
    echo 'usage: build-mod.sh --twice' >&2
    exit 2
fi
lock=os/minecraft/desktop.lock.json
expected=$(jq -r '.mods[] | select(.file == "aresos.jar") | .sha256' "$lock")
version=$(jq -r '.mods[] | select(.file == "aresos.jar") | .version' "$lock")
test "$(sed -n 's/^version=//p' mod/gradle.properties)" = "$version"
revision=$(git rev-parse HEAD)
python3 -I -B os/mod_store.py identity "$revision" > /dev/null
python3 os/ci/builder-tools.py --check
mkdir -p evidence/mod
hashes=()
for run in 1 2; do
    sudo podman build --no-cache --target mod --format=oci --build-arg ARESOS_BUILD_KIND=throwaway \
        --build-arg "ARESOS_SOURCE_REVISION=$revision" \
        --tag "localhost/aresos-mod:$run" --file os/Containerfile os > "evidence/mod/build-$run.log" 2>&1 || {
        tail -50 "evidence/mod/build-$run.log" >&2
        exit 1
    }
    grep -E "^MOD_SOURCE $revision [0-9a-f]{64}\$" "evidence/mod/build-$run.log"
    container=$(sudo podman create "localhost/aresos-mod:$run")
    sudo podman cp "$container:/out/aresos.jar" "evidence/mod/aresos-$run.jar"
    sudo podman rm "$container" > /dev/null
    sudo chown "$(id -u):$(id -g)" "evidence/mod/aresos-$run.jar"
    hashes+=("$(sha256sum "evidence/mod/aresos-$run.jar" | cut -d' ' -f1)")
    echo "Mod jar build $run: ${hashes[-1]}"
done
unzip -Z -v evidence/mod/aresos-1.jar > evidence/mod/entries.txt
if ! cmp -s evidence/mod/aresos-{1,2}.jar; then
    echo 'The mod jar is not reproducible: two clean builds differ' >&2
    exit 1
fi
echo "MOD_JAR_REPRODUCIBLE ${hashes[0]} (pinned: $expected)"
