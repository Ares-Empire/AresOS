#!/usr/bin/bash
# Keep the mod recipe separate so unrelated image work does not invalidate its pin.
# Fetch the exact revision in the source stage. The throwaway stage has only the
# pinned JDK and its tools. The release stage checks the previously built jar.
set -euo pipefail

exact_revision() {
    if [[ ! ${1-} =~ ^[0-9a-f]{40}$ ]]; then
        echo "The AresOS mod is built from an exact commit: pass --build-arg ARESOS_SOURCE_REVISION=<full commit> (got '${1-}')" >&2
        exit 1
    fi
}
if [[ $1 == source ]]; then
    revision=${2-} out=${3-}
    exact_revision "$revision"
    [[ $out == /* ]]
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    curl -fsSL --proto '=https' --tlsv1.2 --retry 3 -o "$work/source.tar.gz" \
        "https://codeload.github.com/Ares-Empire/AresOS/tar.gz/$revision"
    mkdir -p "$out"
    # Neither the portal harness nor its development scripts are builder inputs.
    root="AresOS-$revision"
    tar -xzf "$work/source.tar.gz" -C "$out" --strip-components=1 --no-wildcards \
        "$root/mod" "$root/control" \
        "$root/os/input-portal/"{build.sh,toolchain.env,Cargo.toml,Cargo.lock,LICENSE,data,src}
    test -x "$out/mod/gradlew"
    test -f "$out/control/launch.py"
    test -f "$out/os/input-portal/Cargo.lock"
    echo "MOD_SOURCE $revision $(sha256sum "$work/source.tar.gz" | cut -d' ' -f1)"
    exit 0
fi
if [[ $1 == mod ]]; then
    src=${2-} out=${3-} revision=${4-}
    exact_revision "$revision"
    [[ $src == /* && $out == /* ]]
    case ${5-release} in
        release)
            exec python3 -I -B "${0%/*}/mod_store.py" install "$src" "$out" "$revision" "${ARESOS_MOD_IDENTITY-}"
            ;;
        throwaway) ;;
        *) echo "Unknown ARESOS_BUILD_KIND: $5" >&2; exit 2 ;;
    esac
    cd "$src"
    version=$(sed -n 's/^version=//p' gradle.properties)
    [[ $version =~ ^[0-9A-Za-z.+-]+$ ]]
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    export GRADLE_USER_HOME="$work/gradle"
    for delay in 15 30 0; do
        if ./gradlew --no-daemon --console=plain jar; then
            break
        fi
        if [[ $delay == 0 ]]; then
            echo 'Gradle failed after three attempts' >&2
            exit 1
        fi
        echo "Gradle failed; retrying in $delay seconds in the same Gradle home" >&2
        sleep "$delay"
    done
    mkdir -p "$out"
    cp "build/libs/aresos-$version.jar" "$out/aresos.jar"
    echo "MOD_JAR_BUILT $(sha256sum "$out/aresos.jar" | cut -d' ' -f1) from $revision"
    exit 0
fi

echo 'usage: mod-build.sh source REVISION OUT | mod SRC OUT REVISION [release|throwaway]' >&2
exit 2
