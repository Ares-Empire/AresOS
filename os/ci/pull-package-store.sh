#!/usr/bin/bash
# Pull the Containerfile's store into the same rootful storage as the image build.
# The hosted pull step gets GH_TOKEN. The build calls this with "check" and no token.
set -euo pipefail

export -n package_token
package_token=${GH_TOKEN-}
unset GH_TOKEN GITHUB_TOKEN

refuse() {
    echo "::error title=Package store::$*" >&2
    exit 1
}

pinned=$(python3 -I -B os/ci/package_store.py pinned os/Containerfile) ||
    refuse 'Fix the store digest in os/Containerfile. See os/README.md for renewal and recovery.'
[[ -n $pinned ]] || refuse 'Pin a package store digest in os/Containerfile. See os/README.md for renewal and recovery.'

check_local() {
    local pulled
    pulled=$(sudo podman image inspect --format '{{.Digest}}' "$pinned") ||
        refuse "Store $pinned is missing in rootful Podman. Run os/ci/pull-package-store.sh in the authenticated pull step."
    [[ $pulled == "${pinned#*@}" ]] ||
        refuse "Rootful Podman has digest $pulled, expected $pinned. Run os/ci/pull-package-store.sh to pull the reviewed digest."
}

case ${1-pull} in
    pull)
        [[ -n $package_token && -n ${GITHUB_ACTOR-} ]] ||
            refuse 'The pull step needs the GitHub actor and a packages: read job token.'
        (
            auth_dir=$(mktemp -d "${RUNNER_TEMP:?}/aresos-package-pull.XXXXXX")
            auth=$auth_dir/auth.json
            trap 'rm -f -- "$auth"; rmdir -- "$auth_dir"' EXIT
            printf '%s' "$package_token" |
                sudo podman login --authfile "$auth" --username "$GITHUB_ACTOR" --password-stdin ghcr.io ||
                refuse 'The job token cannot sign in to ghcr.io. Check the release package Actions access.'
            sudo podman pull --authfile "$auth" "$pinned" ||
                refuse "Could not pull $pinned. Check the release package Actions access and see os/README.md if the digest was lost."
            check_local
        )
        echo "PACKAGE_STORE_PULLED $pinned (temporary registry sign-in removed)"
        ;;
    check)
        check_local
        echo "PACKAGE_STORE_READY $pinned"
        ;;
    *)
        echo 'usage: pull-package-store.sh [pull|check]' >&2
        exit 2
        ;;
esac
