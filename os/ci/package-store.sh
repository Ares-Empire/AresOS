#!/usr/bin/bash
# Package 368b: fill our private store of the locked Fedora RPMs, a data-only image in the registry. Only the package-store
# job of os-image.yml runs this (check_build=package-store).
#
#   package-store.sh pull       (job token)  check the release package and pull the store if os/Containerfile pins one
#   package-store.sh build      (no token)   collect the locked files, build the store image once and check that image
#   package-store.sh push       (job token)  push exactly that image under a tag that doesn't exist yet
#   package-store.sh sign-out                remove the registry sign-in; pull and push also do this when they end
#
# The image holds /rpms with one file for each row of os/packages.lock.json and nothing else. A build accepts only the
# digest that a reviewed os/Containerfile names; the tag is for people. Nothing in the registry is overwritten or deleted.
set -euo pipefail

# Keep the step credential out of the environment inherited by other commands.
export -n package_token
package_token=${GH_TOKEN-}
unset GH_TOKEN GITHUB_TOKEN

store=ghcr.io/ares-empire/aresos
image=localhost/aresos-packages:new
work=$PWD/.work/package-store
# The sign-in lies outside the checkout, in a folder of its own.
auth=${RUNNER_TEMP:?}/aresos-package-store/auth.json

refuse() {
    echo "::error title=Package store::$*" >&2
    exit 1
}

sign_out() {
    sudo rm -f -- "$auth"
    if [[ -d ${auth%/*} ]]; then rmdir -- "${auth%/*}"; fi
}

# sudo hands no environment on, so podman and skopeo know the token only through this file.
sign_in() {
    mkdir -m 0700 -- "${auth%/*}"
    trap sign_out EXIT
    printf '%s' "${package_token:?}" |
        sudo podman login --authfile "$auth" --username "${GITHUB_ACTOR:?}" --password-stdin ghcr.io ||
        refuse 'the job token cannot sign in to ghcr.io'
}

# The digest of an image is the SHA-256 of its raw manifest.
manifest_digest() {
    local sum
    sum=$(sudo skopeo inspect --raw "$@" | sha256sum) || return
    printf 'sha256:%s\n' "${sum%% *}"
}

require_private() {
    GH_TOKEN="${package_token:?}" gh api orgs/Ares-Empire/packages/container/aresos > "$work/package.json" 2> "$work/package-error.txt" ||
        refuse "cannot tell whether $store is private: $(<"$work/package-error.txt")"
    [[ $(jq -r .visibility "$work/package.json") == private ]] || refuse "$store is not private"
}

case ${1-} in
    pull)
        pinned=$(python3 -I -B os/ci/package_store.py pinned os/Containerfile)
        mkdir -p "$work"
        require_private
        if [[ -z $pinned ]]; then
            echo 'PACKAGE_STORE_NONE os/Containerfile names no store: every file comes from Fedora'
            exit 0
        fi
        sign_in
        sudo podman pull --authfile "$auth" "$pinned"
        pulled=$(sudo podman image inspect --format '{{.Digest}}' "$pinned")
        [[ $pulled == "${pinned#*@}" ]] || refuse "pulled $pulled, os/Containerfile pins $pinned"
        echo "PACKAGE_STORE_PULLED $pinned"
        ;;
    build)
        pinned=$(python3 -I -B os/ci/package_store.py pinned os/Containerfile)
        base=$(jq -er .reference os/manifest/base.json)
        mkdir -p "$work/rpms"
        sudo podman pull "$base"
        old_mount=()
        old_files=()
        if [[ -n $pinned ]]; then
            old_mount=(--mount "type=image,source=$pinned,destination=/old-store")
            old_files=(/old-store/rpms)
        fi
        sudo podman run --rm --network=host -v "$PWD/os:/tmp/aresos:ro" -v "$work/rpms:/rpms" "${old_mount[@]}" \
            --entrypoint /usr/bin/python3 "$base" -I -B /tmp/aresos/ci/package_store.py fetch /rpms "${old_files[@]}"
        printf 'FROM scratch\nCOPY . /rpms/\n' > "$work/Containerfile"
        sudo podman build --format=oci --network=none --tag "$image" --file "$work/Containerfile" "$work/rpms"
        # The same command on the same kind of mount as the image build's own check (step 2), without a network.
        sudo podman run --rm --network=none -v "$PWD/os:/tmp/aresos:ro" \
            --mount "type=image,source=$image,destination=/store" --entrypoint /usr/bin/python3 "$base" \
            -I -B /tmp/aresos/locked_rpms.py /tmp/aresos/packages.lock.json /store/rpms
        # This fixes the digest: the push copies these bytes.
        sudo skopeo copy "containers-storage:$image" "oci:$work/image:store"
        built=$(manifest_digest "oci:$work/image:store")
        echo "PACKAGE_STORE_BUILT $built"
        ;;
    push)
        [[ ${GITHUB_EVENT_NAME-} == workflow_dispatch && ${GITHUB_REPOSITORY-} == Ares-Empire/AresOS &&
           ${GITHUB_REF-} == refs/heads/* && ${GITHUB_JOB-} == package-store ]] ||
            refuse 'only the package-store job of a dispatch on a branch of Ares-Empire/AresOS pushes'
        require_private
        digest=$(manifest_digest "oci:$work/image:store")
        lock=$(sha256sum os/packages.lock.json)
        tag=lock-${lock:0:12}-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}
        sign_in
        if sudo skopeo inspect --raw --authfile "$auth" "docker://$store:$tag" > /dev/null 2> "$work/tag-error.txt"; then
            refuse "$store:$tag exists already and is never overwritten"
        fi
        # Match skopeo's single fatal message for this exact manifest, including its non-terminal log quoting.
        tag_error=$(<"$work/tag-error.txt")
        missing="Error parsing image name \\\"docker://$store:$tag\\\": reading manifest $tag in $store: manifest unknown"
        [[ $tag_error != *$'\n'* && $tag_error == time=*' level=fatal msg="'"$missing"'"' ]] ||
            refuse "cannot tell whether $store:$tag exists: $tag_error"
        sudo skopeo copy --preserve-digests --dest-authfile "$auth" "oci:$work/image:store" "docker://$store:$tag"
        pushed=$(manifest_digest --authfile "$auth" "docker://$store:$tag")
        [[ $pushed == "$digest" ]] || refuse "the registry has $pushed under $store:$tag, the checked image is $digest"
        require_private
        echo "PACKAGE_STORE_PUSHED $store@$digest"
        echo "PACKAGE_STORE_TAG $tag"
        ;;
    sign-out)
        sign_out
        ;;
    *)
        echo 'usage: package-store.sh pull|build|push|sign-out' >&2
        exit 2
        ;;
esac
