#!/usr/bin/bash
# The pinned host tools of every hosted job, from one dated Ubuntu snapshot (os/ci/toolchain.json).
#
#   install-tools.sh                      install them
#   install-tools.sh prove MIRROR STATE   prove a mirror without installing anything
#   install-tools.sh indexes LISTS DEST   the fill only: download the compressed indexes a mirror serves
#
# Two routes serve the same pinned bytes (package 367):
# - network: the snapshot server itself;
# - mirror: a copy of exactly the needed files, which the job's fetch step downloaded as a workflow
#   artifact and which apt reads as a local file: source.
# The copy is untrusted storage, like the network. On both routes apt checks every index against the
# Ubuntu keyring and every package against its index, and the three InRelease files must be the ones
# toolchain.json pins. No route sets trusted=yes or allows an unauthenticated file.
#
# The route is decided before the first package is installed and never changes afterwards. A mirror
# must first pass a download-only proof of every apt call below, in apt state of its own. If it does
# not, the install uses the network and evidence/toolchain-route.txt says why. Once a real install has
# begun, any failure fails the job, so the route line is always the whole truth (brief review 1, M1).
set -euo pipefail

tool=(python3 -B os/ci/toolchain_mirror.py)
config=os/ci/toolchain.json

# Only the fill job sets ARESOS_APT_PATIENCE (minutes): a failed fetch from the snapshot server is then
# tried again until that time is up, and every install downloads first, so no dpkg call is repeated.
# apt keeps the files it has and resumes partial ones. Each attempt already includes apt's own
# retries for every file, and the fill allows at most twenty attempts per call.
deadline=
if [[ -n ${ARESOS_APT_PATIENCE:-} ]]; then
    if [[ ! $ARESOS_APT_PATIENCE =~ ^[0-9]+$ ]]; then echo 'ARESOS_APT_PATIENCE must be a number' >&2; exit 2; fi
    deadline=$(( $(date +%s) + ARESOS_APT_PATIENCE * 60 ))
fi

patient() {
    if [[ -z $deadline ]]; then
        "$@" || return 1
        return 0
    fi
    local attempt=1 log result
    log=$(mktemp "$state/apt-attempt.XXXXXX") || return 1
    while true; do
        if LC_ALL=C "$@" 2>&1 | tee "$log"; then
            rm -- "$log"
            return 0
        else
            result=("${PIPESTATUS[@]}")
        fi
        if [[ ${result[1]} != 0 || $(date +%s) -ge $deadline || $attempt -ge 20 ]]; then break; fi
        # A failed fetch can have a summary line as well as URI errors. Any other apt error wins.
        if ! awk -v status="${result[0]}" '
            /^[EW]: Failed to fetch |^E: (Unable to fetch some archives|Some index files failed to download|Download Failed$)/ {
                fetch = 1; next
            }
            /^E:/ { other = 1; next }
            /[Cc]onnection timed out|[Cc]onnection timeout/ { fetch = 1 }
            END { exit !( !other && (fetch || status == 124) ) }
        ' "$log"; then break; fi
        attempt=$((attempt + 1))
        echo 'A fetch from the snapshot server failed; trying again in 30 seconds'
        sleep 30
        if [[ $(date +%s) -ge $deadline ]]; then break; fi
    done
    rm -- "$log"
    return 1
}

# prepare ROUTE STATE [MIRROR]: apt's options for a route, with apt state and an archives directory of
# its own. apt takes a .deb already in its archives directory by name and size, unhashed, so routes
# and proofs start with empty archives. Only the fill's closure learn step seeds its archives.
prepare() {
    local route=$1
    state=$2
    if [[ -e $state ]]; then echo "apt state $state exists already" >&2; exit 2; fi
    mkdir -p "$state/lists/partial" "$state/cache/archives/partial"
    if [[ $route == mirror ]]; then
        "${tool[@]}" sources mirror "$3" > "$state/sources.list"
    else
        "${tool[@]}" sources network > "$state/sources.list"
    fi
    printf 'Package: *\nPin: release o=Ubuntu\nPin-Priority: 1001\n' > "$state/preferences"
    # A job may ask for more patience with the snapshot server (package 27's release
    # job does); every other job keeps three retries and apt's own timeouts.
    retries=${ARESOS_APT_RETRIES:-3}
    if [[ ! $retries =~ ^[0-9]+$ ]]; then echo 'ARESOS_APT_RETRIES must be a number' >&2; exit 2; fi
    # Isolate apt from the runner's mutable Ubuntu and third-party repositories: the sources, the
    # preferences, the lists and the package cache are ours. Phased updates always count and the lists
    # stay uncompressed (the fill reads them to place the pool files), whatever a later runner image
    # configures.
    options=(-o Acquire::Retries="$retries" -o "Dir::Etc::sourcelist=$state/sources.list" -o Dir::Etc::sourceparts=-
             -o "Dir::State::lists=$state/lists" -o "Dir::Etc::preferences=$state/preferences"
             -o Dir::Etc::preferencesparts=- -o "Dir::Cache=$state/cache/"
             -o "Dir::Cache::archives=$state/cache/archives/" -o APT::Keep-Downloaded-Packages=true
             -o APT::Get::Always-Include-Phased-Updates=true -o Acquire::GzipIndexes=false)
    if [[ -n ${ARESOS_APT_TIMEOUT:-} ]]; then
        if [[ ! $ARESOS_APT_TIMEOUT =~ ^[0-9]+$ ]]; then echo 'ARESOS_APT_TIMEOUT must be a number' >&2; exit 2; fi
        options+=(-o Acquire::http::Timeout="$ARESOS_APT_TIMEOUT" -o Acquire::https::Timeout="$ARESOS_APT_TIMEOUT")
    fi
    if [[ $route == mirror ]]; then
        # Copy the source files out of the mirror instead of linking into it: the mirror is removed afterwards.
        options+=(-o Acquire::Source-Symlinks=false)
    fi
}

# after_update RECORD [LISTS]: check the indexes before anything is resolved from them.
after_update() {
    # apt's own copies of InRelease must be the pinned files: any genuine Ubuntu InRelease for these
    # suites, older or newer, passes the keyring.
    "${tool[@]}" pins lists "${2:-$state/lists}" | tee -a "$1"
    # Only Packages and Sources are index targets. apt ignores a misspelled source option silently.
    local targets
    targets=$(apt-get "${options[@]}" indextargets | sed -n 's/^Created-By: //p' | sort -u | tr '\n' ' ')
    if [[ $targets != 'Packages Sources ' ]]; then echo "unexpected index targets: $targets" >&2; exit 1; fi
    packages=()
    names=()
    local package version candidate
    while IFS=$'\t' read -r package version; do
        candidate=$(apt-cache "${options[@]}" policy "$package" | awk '/Candidate:/ {print $2}')
        if [[ $candidate != "$version" ]]; then
            echo "E: $package: the candidate is '$candidate', not the pinned $version" >&2
            exit 1
        fi
        packages+=("$package=$version")
        names+=("$package")
    done < <(jq -r '.packages | to_entries[] | [.key, .value] | @tsv' "$config")
    if [[ ${#packages[@]} -eq 0 ]]; then echo 'toolchain.json names no packages' >&2; exit 1; fi
}

download_package_state() {
    if [[ -n ${1:-} ]]; then
        options+=(-o "Dir::State::status=$1")
    fi
    # A proof changes nothing on the runner, apt's auto/manual marks included: `install` records that a
    # requested package already installed is now manual, also with --print-uris (run without sudo) and
    # --download-only. Hosted run 46449878020's proof failed at download on exactly that ("Failed to write
    # temporary StateFile /var/lib/apt/extended_states"). The proof writes a copy in its own state instead.
    if [[ -e /var/lib/apt/extended_states ]]; then
        cp /var/lib/apt/extended_states "$state/extended_states"
    else
        : > "$state/extended_states"
    fi
    options+=(-o "Dir::State::extended_states=$state/extended_states")
}

# Both download-only passes resolve against an unchanged dpkg status across all three calls.
# ARESOS_TOOLCHAIN_MINIMAL (the fill only: the closure pass and the minimal-status proofs) also allows a downgrade
# in the dpkg-dev call. Against the minimal status, dpkg-dev pulls in packages such as perl at the snapshot's
# version, whose exact base dependency (perl-base) the runner has newer, so apt plans a downgrade (hosted fill
# 46495645329). These passes only download and learn. A consumer's proof and its real install keep the guard, so
# a runner that would need that downgrade still fails honestly.
download_installs() {
    local base_downgrades=()
    if [[ ${ARESOS_TOOLCHAIN_MINIMAL:-} == 1 ]]; then base_downgrades=(--allow-downgrades); fi
    "$@" --allow-downgrades "${packages[@]}"
    # A runner may still have a newer version than the pin here. The real reinstall has already
    # downgraded it in the first install, so its call keeps the downgrade guard.
    "$@" --reinstall --allow-downgrades "${packages[@]}"
    "$@" --no-install-recommends "${base_downgrades[@]}" dpkg-dev python3-yaml
}

# prove MIRROR STATE: every apt call of the install, download-only, against MIRROR. Nothing is installed.
# apt hashes each file it would use where it lies. The fill job proves a new mirror with this, and the
# install proves a fetched one with it before it trusts the mirror with the first real install.
prove() {
    local tested=$1 edk2
    prepare mirror "$2" "$tested"
    stage() { echo "$1" > "$state/stage"; echo "PROOF STAGE $1"; }
    download_package_state "${ARESOS_TOOLCHAIN_STATUS:-}"
    stage pins
    "${tool[@]}" pins mirror "$tested" | tee "$state/inrelease.txt"
    stage update
    sudo apt-get "${options[@]}" update --error-on=any
    stage lists
    after_update "$state/inrelease.txt"
    apt-cache "${options[@]}" policy "${names[@]}" > "$state/pinned-policy.txt"
    stage download
    proof_install() {
        apt-get "${options[@]}" install --print-uris -y "$@" >> "$state/uris.txt"
        sudo apt-get "${options[@]}" install --download-only -y "$@"
    }
    download_installs proof_install
    # The install asks for the source of the ovmf it installed; firmware_contract.py requires that to be
    # the pinned ovmf version.
    edk2="edk2=$(jq -r .packages.ovmf "$config")"
    mkdir "$state/source"
    (
        cd "$state/source"
        apt-get "${options[@]}" source --print-uris "$edk2" >> "$state/uris.txt"
        apt-get "${options[@]}" source --download-only "$edk2"
    )
    stage used
    "${tool[@]}" used "$tested" "$state/uris.txt" > "$state/used.txt"
    stage passed
}

# Fill only. Learn against the reduced status using the network install's pinned lists and archives.
# The mirror build checks every archive again against the signed indexes.
learn_closure() {
    local installed=$1 status_file=$2 closure_state=$3 runner_status=$4 deb
    prepare network "$closure_state"
    local lists="$installed/lists" archives="$state/cache/archives"
    for deb in "$installed"/cache/archives/*.deb; do
        [[ -f $deb ]] || continue
        ln -- "$deb" "$archives/" 2>/dev/null || cp -- "$deb" "$archives/"
    done
    options+=(-o "Dir::State::lists=$lists")
    download_package_state "$status_file"
    after_update "$state/inrelease.txt" "$lists"
    # The saved runner status lets the dependency listing include providers that the reduction dropped.
    LC_ALL=C apt-cache "${options[@]}" -o "Dir::State::status=$runner_status" depends --important --recurse "${packages[@]}" \
        | "${tool[@]}" dropped-deps "$runner_status" "$status_file" | tee -a evidence/toolchain-fill.txt
    ARESOS_TOOLCHAIN_MINIMAL=1 download_installs patient sudo apt-get "${options[@]}" install --download-only -y
}

# indexes LISTS DEST: the fill only. A mirror serves each index compressed, byte for byte as the snapshot
# publishes it: apt asks a file: mirror for the .xz the pinned InRelease names and does not fall back to an
# uncompressed copy (the first fill, run 46426930440). LISTS are the network route's lists, whose pins
# passed. apt's own downloader keeps a file only when its sha256 is the one that InRelease names, with this
# job's retries, timeouts and patience; the mirror's build checks each file again.
indexes() {
    local lists=$1 dest=$2 listing helper repository path digest
    prepare network "$dest.apt"
    listing=$("${tool[@]}" indexes "$lists")
    if [[ -z $listing ]]; then echo 'the pinned InRelease files name no index to download' >&2; exit 1; fi
    repository=$(jq -r .repository "$config")
    if ! helper=$(PATH="$PATH:/usr/lib/apt" command -v apt-helper); then echo 'apt-helper not found' >&2; exit 1; fi
    mkdir "$dest"
    while read -r path digest; do
        mkdir -p "$(dirname "$dest/$path")"
        patient "$helper" "${options[@]}" download-file "$repository$path" "$dest/$path" "SHA256:$digest" < /dev/null
    done <<< "$listing"
    rm -rf "$dest.apt"
}

# One of the install's dpkg calls. With the fill job's patience its downloads come first.
real_install() {
    if [[ -n $deadline ]]; then patient sudo apt-get "${options[@]}" install --download-only "$@"; fi
    sudo apt-get "${options[@]}" install "$@"
}

install_tools() {
    # The fill's minimal-status learning only; a consumer's install never allows a base downgrade.
    unset ARESOS_TOOLCHAIN_MINIMAL
    local work="$PWD/.work/apt" fetched="$PWD/.work/toolchain-fetch" mirror="$PWD/.work/toolchain-mirror"
    local route=network reason='' opened='' line
    mkdir -p evidence "$work"
    # A job may start with an earlier job's evidence (the switch job restores the image job's). Its mirror
    # files and route line must never stand beside this install's own (review 1, N6).
    rm -f evidence/toolchain-mirror-* evidence/toolchain-route.txt
    if [[ ${ARESOS_TOOLCHAIN_ROUTE:-} == network ]]; then
        reason='this job installs from the snapshot server on purpose'
    elif [[ -n ${ARESOS_TOOLCHAIN_ROUTE:-} ]]; then
        echo 'ARESOS_TOOLCHAIN_ROUTE can only be "network"' >&2
        exit 2
    elif opened=$("${tool[@]}" open "$fetched" "$mirror"); then
        # A candidate passed the strict readers, its manifest and the pins. Now it must serve every apt call.
        if bash "${BASH_SOURCE[0]}" prove "$mirror" "$work/proof" > evidence/toolchain-mirror-proof.txt 2>&1; then
            route=mirror
            cp "$mirror/manifest.json" evidence/toolchain-mirror-manifest.json
            cp "$work/proof/used.txt" evidence/toolchain-mirror-used.txt
        else
            reason="the mirror's proof failed at $(cat "$work/proof/stage" 2>/dev/null || echo start): $(
                grep -E '^(E:|Err:|InRelease pin check refused|refused:)' evidence/toolchain-mirror-proof.txt \
                    | tail -n 1 | tr -cd '\40-\176' | cut -c1-300 || true)"
            # A mirror that passed its manifest and still fails is damaged or a decoy: show it on the run page.
            echo "::warning title=Tool mirror refused::$reason"
            rm -rf "$mirror"
        fi
        sudo rm -rf "$work/proof"
    else
        reason=${opened:-the mirror could not be opened (see the log above)}
    fi
    rm -rf "$fetched"/candidate-*.zip
    if [[ $route == mirror ]]; then
        line="route=mirror $opened"
    else
        line="route=network reason=$reason"
    fi
    # The route line is written before the first install and is never changed. Release and dry-run jobs
    # show with it whether the mirror served them.
    {
        printf 'snapshot=%s\n' "$(jq -r .repository "$config")"
        printf 'mirror_artifact_name=%s\n' "$("${tool[@]}" name)"
        printf '%s\n' "$line"
    } > evidence/toolchain-route.txt
    echo "::notice title=Tool route::$line"

    prepare "$route" "$work/$route" "$mirror"
    : > evidence/toolchain-inrelease.txt
    if [[ $route == mirror ]]; then
        "${tool[@]}" pins mirror "$mirror" | tee -a evidence/toolchain-inrelease.txt
    fi
    # An incomplete update fails (--error-on=any): apt alone only warns about an index it could not fetch.
    patient sudo apt-get "${options[@]}" update --error-on=any
    after_update evidence/toolchain-inrelease.txt
    apt-cache "${options[@]}" policy "${names[@]}" > evidence/toolchain-pinned-policy.txt
    printf '%s\n' "${packages[@]}" | tee evidence/toolchain-packages.txt
    real_install -y --allow-downgrades "${packages[@]}"
    # Reinstall even preinstalled packages so the tools/firmware bytes come from
    # the signed dated archive, rather than trusting the mutable runner image.
    real_install -y --reinstall "${packages[@]}"
    cp "$config" evidence/toolchain.json
    # On the mirror route these are file: lines; toolchain-route.txt names the snapshot they stand for.
    cp "$state/sources.list" evidence/toolchain-sources.list
    apt-cache "${options[@]}" policy > evidence/toolchain-policy.txt
    dpkg-query -W > evidence/host-packages.txt
    dpkg-query -W -f='${Package} ${Version}\n' "${names[@]}" > evidence/toolchain-installed.txt
    local package
    for package in "${packages[@]}"; do
        apt-cache "${options[@]}" show "$package"
    done > evidence/toolchain-package-metadata.txt
    sha256sum /usr/bin/podman /usr/bin/skopeo /usr/bin/qemu-system-x86_64 /usr/bin/qemu-img /usr/bin/qemu-nbd \
        /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/OVMF/OVMF_VARS_4M.fd > evidence/toolchain-sha256.txt
    {
        printf 'ImageOS=%s\nImageVersion=%s\n' "${ImageOS:-unknown}" "${ImageVersion:-unknown}"
        uname -a
        modinfo kvm || true
        modinfo nbd || true
    } > evidence/host-platform.txt

    # Use the patched source for the exact installed binary, authenticated by the
    # same dated Ubuntu indexes. This downloads/extracts source, never builds it.
    real_install -y --no-install-recommends dpkg-dev python3-yaml
    local source_directory="$PWD/.work/edk2-source" source_version
    mkdir -p "$source_directory"
    source_version=$(dpkg-query -W -f='${source:Version}' ovmf)
    (
        cd "$source_directory"
        if [[ -n $deadline ]]; then patient apt-get "${options[@]}" source --download-only "edk2=$source_version"; fi
        apt-get "${options[@]}" source "edk2=$source_version"
    )
    python3 os/ci/firmware_contract.py "$source_directory"
    # The image job measures its disk right after this script.
    rm -rf "$mirror"
}

main() {
    case ${1:-install}/$# in
        install/0|install/1) install_tools ;;
        prove/3) prove "$(realpath "$2")" "$(realpath -m "$3")" ;;
        indexes/3) indexes "$(realpath "$2")" "$(realpath -m "$3")" ;;
        *) echo 'usage: install-tools.sh [install] | install-tools.sh prove MIRROR STATE | install-tools.sh indexes LISTS DEST' >&2
           exit 2 ;;
    esac
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then main "$@"; fi
