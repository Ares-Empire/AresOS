#!/usr/bin/bash
# Shared by the two data stores in the private release package. The caller
# supplies store, work, auth, package_token and refuse; this file reads no token.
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

push_new_image() {
    local layout=$1 tag=$2 digest=$3 tag_error missing pushed
    sign_in
    if sudo skopeo inspect --raw --authfile "$auth" "docker://$store:$tag" > /dev/null 2> "$work/tag-error.txt"; then
        refuse "$store:$tag exists already and is never overwritten"
    fi
    # Match skopeo's single fatal message for this exact manifest, including its non-terminal log quoting.
    tag_error=$(<"$work/tag-error.txt")
    missing="Error parsing image name \\\"docker://$store:$tag\\\": reading manifest $tag in $store: manifest unknown"
    [[ $tag_error != *$'\n'* && $tag_error == time=*' level=fatal msg="'"$missing"'"' ]] ||
        refuse "cannot tell whether $store:$tag exists: $tag_error"
    sudo skopeo copy --preserve-digests --dest-authfile "$auth" "oci:$layout:store" "docker://$store:$tag"
    pushed=$(manifest_digest --authfile "$auth" "docker://$store:$tag")
    [[ $pushed == "$digest" ]] || refuse "the registry has $pushed under $store:$tag, the checked image is $digest"
    require_private
}
