#!/usr/bin/bash
# Package 367: prove, renew or fill the signed tool mirror. Only the fill job of os-image.yml
# (check_build=toolchain-cache) and the daily tool-mirror.yml run this. It builds no image and holds no
# token: the job's fetch step downloaded the candidates before, and the job's upload step saves the
# result after, and only when this script asked for it.
#
#   toolchain-fill.sh renew   prove the newest mirror against the runner and minimal status; upload when its
#                             artifact is due for renewal. Fail when no mirror passes both proofs.
#   toolchain-fill.sh fill    the same, and when no mirror passes: learn from a real install and a minimal-status
#                             download from the snapshot server, build the mirror, prove it, and prove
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
# Save both package states before the network install changes the real one.
cp /var/lib/dpkg/status "$work/runner-status"
"${tool[@]}" minimal-status "$work/runner-status" "$work/minimal-status" | tee evidence/toolchain-fill.txt
apt-config dump > evidence/apt-config.txt
cp "$fetched/outcome.json" evidence/toolchain-fetch-outcome.json 2>/dev/null || true

ask_for_upload() {
    mkdir "$upload"
    "${tool[@]}" pack "$mirror" "$upload/toolchain-mirror.tar" | tee -a evidence/toolchain-fill.txt
    cp "$mirror/manifest.json" evidence/toolchain-mirror-manifest.json
    echo 'upload=true' >> "$output"
    echo "::notice title=Tool mirror::$1; uploading $name"
}

prove_pool() {
    local label=$1 proof=$2 log=$3
    local minimal=
    if [[ $label == minimal-status ]]; then minimal=1; fi
    if ! ARESOS_TOOLCHAIN_MINIMAL=$minimal ARESOS_TOOLCHAIN_STATUS="$work/$label" \
            bash os/ci/install-tools.sh prove "$mirror" "$proof" > "$log" 2>&1; then
        echo "the $label proof failed at $(cat "$proof/stage" 2>/dev/null || echo start); see $log" | tee -a evidence/toolchain-fill.txt
        return 1
    fi
    if ! "${tool[@]}" subset "$mirror" "$proof/used.txt" 2>&1 | tee -a evidence/toolchain-fill.txt; then
        echo "the $label proof failed at pool comparison" | tee -a evidence/toolchain-fill.txt
        return 1
    fi
}

# 1. A mirror that passes both proofs is only uploaded again when due.
if opened=$("${tool[@]}" open "$fetched" "$mirror"); then
    if prove_pool runner-status "$work/existing" evidence/toolchain-existing-proof.txt &&
            prove_pool minimal-status "$work/existing-minimal" evidence/toolchain-existing-minimal-proof.txt; then
        echo "the newest mirror passed both proofs: $opened" | tee -a evidence/toolchain-fill.txt
        cp "$work/existing/used.txt" evidence/toolchain-mirror-runner-used.txt
        cp "$work/existing-minimal/used.txt" evidence/toolchain-mirror-used.txt
        if "${tool[@]}" due "$fetched/opened.json" | tee -a evidence/toolchain-fill.txt; then
            ask_for_upload 'the newest mirror is due for renewal'
        else
            echo "::notice title=Tool mirror::$name is there and passed both proofs; nothing to upload"
        fi
        exit 0
    fi
    echo "::warning title=Tool mirror::The newest mirror failed its proof; see evidence/toolchain-fill.txt"
    rm -rf "$mirror"
else
    echo "no mirror to prove: ${opened:-the mirror could not be opened}" | tee -a evidence/toolchain-fill.txt
fi
if [[ $mode == renew ]]; then
    echo "::error title=Tool mirror::No mirror named $name passed its proof here. Dispatch the OS image workflow with check_build=toolchain-cache on main."
    exit 1
fi

# 2. Learn from a real install, then download with the minimal status into seeded archives.
#    Source the installer once so all network fetches share the fill's patience deadline.
(
    source os/ci/install-tools.sh
    ARESOS_TOOLCHAIN_ROUTE=network install_tools
    learn_closure "$PWD/.work/apt/network" "$work/minimal-status" "$work/closure" "$work/runner-status" \
        2>&1 | tee evidence/toolchain-closure-download.txt
    "${tool[@]}" closure-added .work/apt/network/cache/archives "$work/closure/cache/archives" \
        evidence/toolchain-closure-added.txt | tee -a evidence/toolchain-fill.txt
    # 3. Fetch each compressed index as the snapshot publishes it, checked against the pinned InRelease.
    indexes .work/apt/network/lists "$work/indexes" 2>&1 | tee evidence/toolchain-indexes.txt
)

#    Build the mirror. Every index must be the file its pinned InRelease names; every pool file is
#    placed by its sha256 as a checked index lists it.
"${tool[@]}" build .work/apt/network/lists .work/apt/network/cache/archives "$work/closure/cache/archives" \
    .work/edk2-source "$work/indexes" "$mirror" 2>&1 | tee -a evidence/toolchain-fill.txt

# 4. Both proofs together must account for the whole new pool. The runner's status must give the
#    same pinned policy as the real install.
prove_pool minimal-status "$work/proof" evidence/toolchain-mirror-proof.txt
prove_pool runner-status "$work/runner-proof" evidence/toolchain-mirror-runner-proof.txt
cp "$work/proof/used.txt" evidence/toolchain-mirror-used.txt
cp "$work/runner-proof/used.txt" evidence/toolchain-mirror-runner-used.txt
"${tool[@]}" complete "$mirror" "$work/proof/used.txt" "$work/runner-proof/used.txt" 2>&1 | tee -a evidence/toolchain-fill.txt
cp "$work/proof/inrelease.txt" evidence/toolchain-mirror-inrelease.txt
cp "$work/runner-proof/pinned-policy.txt" evidence/toolchain-mirror-pinned-policy.txt
"${tool[@]}" same-policy evidence/toolchain-pinned-policy.txt "$work/runner-proof/pinned-policy.txt" \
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
ARESOS_TOOLCHAIN_MINIMAL=1 ARESOS_TOOLCHAIN_STATUS="$work/minimal-status" "${tool[@]}" negative "$mirror" "$work/negative" \
    evidence/toolchain-negative-proof.json "${other[@]}" | tee -a evidence/toolchain-fill.txt
mkdir evidence/toolchain-negative-logs
cp "$work"/negative/*.log evidence/toolchain-negative-logs/

# 6. Only a mirror that passed all of the above is uploaded.
ask_for_upload 'a new mirror was filled and proven, and its damaged copies were refused'
