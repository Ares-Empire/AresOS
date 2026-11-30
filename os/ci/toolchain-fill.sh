#!/usr/bin/bash
# Package 367: prove, renew or fill the signed tool mirror. Only the fill job of os-image.yml
# (check_build=toolchain-cache) and the daily tool-mirror.yml run this. It builds no image and holds no
# token: the job's fetch step downloaded the candidates before, and the job's upload step saves the
# result after, and only when this script asked for it.
#
#   toolchain-fill.sh renew   prove the newest mirror on this runner image; ask for an upload when its
#                             artifact is due for renewal. No mirror that passes is an error.
#   toolchain-fill.sh fill    the same, and when no mirror passes: learn the file set from a real
#                             install from the snapshot server, build the mirror, prove it, and prove
#                             that damaged copies are refused. Only then ask for the upload.
set -euo pipefail

mode=${1-}
if [[ $mode != renew && $mode != fill ]]; then echo 'usage: toolchain-fill.sh renew|fill' >&2; exit 2; fi
tool=(python3 -B os/ci/toolchain_mirror.py)
work="$PWD/.work/toolchain-fill"
fetched="$PWD/.work/toolchain-fetch"
mirror="$PWD/.work/toolchain-mirror"
# Not under a hidden directory: the upload action leaves hidden files out by default.
upload="$PWD/toolchain-upload"
output=${GITHUB_OUTPUT:-/dev/null}
mkdir -p evidence "$work"
name=$("${tool[@]}" name)
{
    echo "name=$name"
    echo "retention_days=$("${tool[@]}" retention)"
} >> "$output"
# Every proof resolves against this runner image as the consumers' own cleanup step leaves it, also
# after this job's network install has changed the real package state.
cp /var/lib/dpkg/status "$work/status"
apt-config dump > evidence/apt-config.txt
cp "$fetched/outcome.json" evidence/toolchain-fetch-outcome.json 2>/dev/null || true

ask_for_upload() {
    mkdir "$upload"
    "${tool[@]}" pack "$mirror" "$upload/toolchain-mirror.tar" | tee -a evidence/toolchain-fill.txt
    cp "$mirror/manifest.json" evidence/toolchain-mirror-manifest.json
    echo 'upload=true' >> "$output"
    echo "::notice title=Tool mirror::$1; uploading $name"
}

# 1. A mirror that is there and proves itself on this runner image is only uploaded again when due.
if opened=$("${tool[@]}" open "$fetched" "$mirror"); then
    if ARESOS_TOOLCHAIN_STATUS="$work/status" bash os/ci/install-tools.sh prove "$mirror" "$work/existing" \
            > evidence/toolchain-existing-proof.txt 2>&1; then
        echo "the newest mirror passed its proof on this runner image: $opened" | tee -a evidence/toolchain-fill.txt
        cp "$work/existing/used.txt" evidence/toolchain-mirror-used.txt
        if "${tool[@]}" due "$fetched/opened.json" | tee -a evidence/toolchain-fill.txt; then
            ask_for_upload 'the newest mirror is due for renewal'
        else
            echo "::notice title=Tool mirror::$name is there and proven on this runner image; nothing to upload"
        fi
        exit 0
    fi
    failed="the newest mirror failed its proof on this runner image at $(cat "$work/existing/stage" 2>/dev/null || echo start)"
    echo "$failed" | tee -a evidence/toolchain-fill.txt
    echo "::warning title=Tool mirror::$failed"
    rm -rf "$mirror"
else
    echo "no mirror to prove: ${opened:-the mirror could not be opened}" | tee -a evidence/toolchain-fill.txt
fi
if [[ $mode == renew ]]; then
    echo "::error title=Tool mirror::No mirror named $name passed its proof here. Dispatch the OS image workflow with check_build=toolchain-cache on main."
    exit 1
fi

# 2. Learn: one real install from the snapshot server, with this job's patience (its step environment).
#    What apt fetched and checked is the file set: its lists, its archives directory, the edk2 source files.
ARESOS_TOOLCHAIN_ROUTE=network bash os/ci/install-tools.sh

# 3. The indexes a mirror serves: each compressed, as the snapshot publishes it, because apt reads a
#    file: mirror as it reads any other. apt's own downloader checks each against the pinned InRelease
#    whose pins the network install passed, with this step's patience.
bash os/ci/install-tools.sh indexes .work/apt/network/lists "$work/indexes" 2>&1 | tee evidence/toolchain-indexes.txt

#    Build the mirror. Every index must be the file its pinned InRelease names; every pool file is
#    placed by its sha256 as a checked index lists it.
"${tool[@]}" build .work/apt/network/lists .work/apt/network/cache/archives .work/edk2-source "$work/indexes" "$mirror" \
    | tee -a evidence/toolchain-fill.txt

# 4. Prove it the way every consumer will, against the package state from before the install. The proof
#    must read exactly the files the network install fetched, and resolve the pinned packages the same.
ARESOS_TOOLCHAIN_STATUS="$work/status" bash os/ci/install-tools.sh prove "$mirror" "$work/proof" 2>&1 \
    | tee evidence/toolchain-mirror-proof.txt
cp "$work/proof/used.txt" evidence/toolchain-mirror-used.txt
cp "$work/proof/inrelease.txt" evidence/toolchain-mirror-inrelease.txt
cp "$work/proof/pinned-policy.txt" evidence/toolchain-mirror-pinned-policy.txt
"${tool[@]}" complete "$mirror" "$work/proof/used.txt" | tee -a evidence/toolchain-fill.txt
"${tool[@]}" same-policy evidence/toolchain-pinned-policy.txt "$work/proof/pinned-policy.txt" \
    | tee -a evidence/toolchain-fill.txt

# 5. The negative proof: damaged copies, each with its manifest rewritten as an attacker would, must be
#    refused by the pins or by apt. One case needs another genuine Ubuntu InRelease; today's live one
#    serves, best effort. It is only ever data, in a directory of its own.
other=()
mkdir "$work/other"
if curl -sS --fail --max-time 60 --retry 3 -o "$work/other/InRelease" \
        http://archive.ubuntu.com/ubuntu/dists/noble-updates/InRelease; then
    other=("$work/other/InRelease")
    # Why the pins exist: the keyring alone accepts this file.
    if gpgv --keyring /usr/share/keyrings/ubuntu-archive-keyring.gpg "$work/other/InRelease" 2> "$work/other/gpgv.txt"; then
        echo "the keyring alone accepts today's live noble-updates InRelease (sha256 $(sha256sum "$work/other/InRelease" | cut -d' ' -f1)); only the pins refuse it"
    else
        echo "gpgv did not accept today's live noble-updates InRelease: $(tail -n 1 "$work/other/gpgv.txt")"
    fi | tee -a evidence/toolchain-fill.txt
fi
ARESOS_TOOLCHAIN_STATUS="$work/status" "${tool[@]}" negative "$mirror" "$work/negative" \
    evidence/toolchain-negative-proof.json "${other[@]}" | tee -a evidence/toolchain-fill.txt
mkdir evidence/toolchain-negative-logs
cp "$work"/negative/*.log evidence/toolchain-negative-logs/

# 6. Only a mirror that passed all of the above is uploaded.
ask_for_upload 'a new mirror was filled and proven, and its damaged copies were refused'
