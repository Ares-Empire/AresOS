#!/usr/bin/bash
# Fill the private mod store on a disposable runner. Only push receives GH_TOKEN.
set -euo pipefail

export -n package_token
package_token=${GH_TOKEN-}
unset GH_TOKEN GITHUB_TOKEN

store=ghcr.io/ares-empire/aresos
work=$PWD/.work/mod-store
auth=${RUNNER_TEMP:?}/aresos-mod-store/auth.json
image=localhost/aresos-mod:store
jar=evidence/mod/aresos-1.jar

refuse() {
    echo "::error title=Mod store::$*" >&2
    exit 1
}

source os/ci/store-registry.sh

case ${1-} in
    build)
        mkdir -p "$work/files"
        bash os/ci/build-mod.sh --twice
        revision=$(git rev-parse HEAD)
        python3 -I -B os/mod_store.py identity "$revision" > "$work/checkout.json"
        cp -- "$jar" "$work/files/aresos.jar"
        printf 'FROM scratch\nCOPY aresos.jar /aresos.jar\n' > "$work/Containerfile"
        hash=$(sha256sum "$jar")
        hash=${hash%% *}
        metadata=$(jq -c --arg sha256 "$hash" '. + {sha256: $sha256}' "$work/checkout.json")
        sudo podman build --format=oci --network=none --label "io.aresos.mod=$metadata" \
            --tag "$image" --file "$work/Containerfile" "$work/files"
        mounted=$(sudo podman image mount "$image")
        trap 'sudo podman image unmount "$image" >/dev/null' EXIT
        sudo python3 -I -B os/mod_store.py verify "$mounted" "$hash"
        sudo skopeo copy "containers-storage:$image" "oci:$work/image:store"
        built=$(manifest_digest "oci:$work/image:store")
        printf '%s %s\n' "$built" "$hash" > "$work/qualified"
        echo "MOD_STORE_BUILT $built"
        ;;
    push)
        [[ ${GITHUB_EVENT_NAME-}/${GITHUB_REPOSITORY-}/${GITHUB_JOB-} == workflow_dispatch/Ares-Empire/AresOS/mod-store &&
           ${GITHUB_REF-} == refs/heads/* ]] ||
            refuse 'only the mod-store job of a dispatch on a branch of AresOS pushes'
        case $GITHUB_REF in
            refs/heads/pkg/13-keyboard-layout|refs/heads/pkg/16-staged-release|refs/heads/pkg/27-first-update-release|\
            refs/heads/pkg/42-release-28|refs/heads/pkg/331-release-29)
                refuse 'the mod store cannot be filled on a historical release branch' ;;
        esac
        python3 -B os/ci/current_release.py check-fill-ref
        run=${GITHUB_RUN_ID:?} attempt=${GITHUB_RUN_ATTEMPT:?}
        [[ $run =~ ^[1-9][0-9]*$ && $attempt =~ ^[1-9][0-9]*$ ]]
        cmp -s "$jar" evidence/mod/aresos-2.jar || refuse 'the two qualified jars differ'
        revision=$(git rev-parse HEAD)
        checkout=$(python3 -I -B os/mod_store.py identity "$revision")
        [[ $checkout == "$(<"$work/checkout.json")" ]] || refuse 'the qualified checkout has changed'
        require_private
        digest=$(manifest_digest "oci:$work/image:store")
        hash=$(sha256sum "$jar")
        hash=${hash%% *}
        [[ "$digest $hash" == "$(<"$work/qualified")" ]] || refuse 'the verified OCI digest or jar hash has changed'
        tag=mod-${hash:0:12}-$run-$attempt
        push_new_image "$work/image" "$tag" "$digest"
        echo "MOD_STORE_PUSHED $store@$digest"
        echo "MOD_STORE_TAG $tag"
        jq -cn --arg hash "$hash" --arg image "$store@$digest" --arg run "$run" --argjson checkout "$checkout" \
            '{sha256: $hash, prebuilt: {image: $image, revision: $checkout.revision, run: $run, identity: $checkout.identity}}'
        ;;
    sign-out)
        sign_out
        ;;
    *)
        echo 'usage: mod-store.sh build|push|sign-out' >&2
        exit 2
        ;;
esac
