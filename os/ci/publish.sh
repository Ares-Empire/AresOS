#!/usr/bin/bash
set -euo pipefail
umask 077

test "$GITHUB_EVENT_NAME" = workflow_dispatch
test "$GITHUB_REPOSITORY" = Ares-Empire/AresOS
case ${GITHUB_REF-} in
    refs/heads/*) ;;
    *) echo 'Refusing to publish without a branch ref' >&2; exit 1 ;;
esac
# Each release has its own reviewed branch; no other branch may publish.
case "$GITHUB_REF_NAME" in
    pkg/13-keyboard-layout) release=13 ;;
    pkg/27-first-update-release) release=27 ;;
    pkg/42-release-28) release=28 ;;
    pkg/331-release-29)
        test "${GITHUB_ACTIONS-}" = true
        test "$GITHUB_REF" = refs/heads/pkg/331-release-29
        test "${REHEARSAL_PACKAGE-}" = 331
        test "${REHEARSAL_MODE-}" = publish-29
        test "${GITHUB_JOB-}" = release-29
        release=29
        ;;
    *) echo "Refusing to publish from $GITHUB_REF_NAME" >&2; exit 1 ;;
esac
python3 os/ci/rehearsal_guard.py publish-ci 0
test "$(jq -r .status evidence/image-diff/result.json)" = passed
if [[ $release == 29 ]]; then
    # Brief 331, item 6: repeat the source tree, Control manifest and release record checks and the prospective
    # Chrome shipment on a temporary ledger copy right before the upload.
    python3 -B os/ci/release29_gates.py prospective evidence
fi
image=ghcr.io/ares-empire/aresos
tag="$release-$GITHUB_SHA"
export DOCKER_CONFIG="$RUNNER_TEMP/aresos-$release-publish"
mkdir -m 0700 "$DOCKER_CONFIG"
trap 'rm -f "$DOCKER_CONFIG/config.json"; rmdir "$DOCKER_CONFIG"' EXIT
printf '%s' "$GH_TOKEN" | sudo podman login --authfile "$DOCKER_CONFIG/config.json" --username "$GITHUB_ACTOR" --password-stdin ghcr.io
sudo chown "$(id -u):$(id -g)" "$DOCKER_CONFIG/config.json"

# A new GHCR package is private. Refuse an existing public package rather than
# silently uploading private content into it or changing the owner's visibility.
mkdir -p .work
if gh api orgs/Ares-Empire/packages/container/aresos > .work/package.json 2>.work/package-error.txt; then
    test "$(jq -r .visibility .work/package.json)" = private
    if skopeo inspect --authfile "$DOCKER_CONFIG/config.json" "docker://$image:$tag" >.work/existing-image.json 2>.work/existing-image-error.txt; then
        echo 'Refusing to overwrite an immutable release tag' >&2
        exit 1
    else
        # Authentication/network errors must not be confused with an absent tag.
        grep -Eqi 'manifest unknown|name unknown' .work/existing-image-error.txt
    fi
else
    grep -q '(HTTP 404)' .work/package-error.txt
    # GHCR may answer a pull of an entirely absent package with access denied.
    # The authenticated Packages API 404 is the absence evidence in this case.
fi
sudo skopeo copy --dest-authfile "$DOCKER_CONFIG/config.json" --digestfile evidence/published-digest.txt \
    containers-storage:localhost/aresos:ci "docker://$image:$tag"
digest=$(cat evidence/published-digest.txt)
reference="$image@$digest"
skopeo inspect --authfile "$DOCKER_CONFIG/config.json" --raw "docker://$reference" > evidence/published-manifest.json
test "sha256:$(sha256sum evidence/published-manifest.json | cut -d' ' -f1)" = "$digest"
gh api orgs/Ares-Empire/packages/container/aresos --jq '{name,visibility}' > evidence/package-visibility.json
test "$(jq -r .visibility evidence/package-visibility.json)" = private
jq -n --arg reference "$reference" '{status:"passed",reference:$reference,secret:"GITHUB_TOKEN",owner_token_used:false,visibility:"private",manifest_read:true}' > evidence/org-job-token-read.json

# GitHub OIDC -> ephemeral Fulcio certificate. No signing key/PAT is retained.
# Rekor publishes certificate/repository identity and the digest, not image layers.
cosign sign --yes "$reference"
identity="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/.github/workflows/os-image.yml@$GITHUB_REF"
cosign verify --certificate-identity "$identity" --certificate-oidc-issuer https://token.actions.githubusercontent.com "$reference" > evidence/release-signature.json
jq -n --arg reference "$reference" --arg tag "$tag" --arg commit "$GITHUB_SHA" \
    --arg base "$(jq -r .reference os/manifest/base.json)" --arg identity "$identity" \
    --arg run "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID" \
    --slurpfile diff evidence/image-diff/result.json --slurpfile read evidence/org-job-token-read.json \
    '{reference:$reference,tag:$tag,source_commit:$commit,base:$base,visibility:"private",signature:{method:"cosign keyless",identity:$identity,issuer:"https://token.actions.githubusercontent.com"},run:$run,image_diff:$diff[0],job_token_read:$read[0]}' > evidence/release.json
if [[ $release == 28 ]]; then
    python3 os/ci/release28_record.py evidence/release.json evidence/image/manifest/control.json
fi
if [[ $release == 29 ]]; then
    # Brief 331, item 7: the checked Control revision and Chrome build, source trees and daily_wheel, and the
    # shipment's ledger row bound to this commit and build (evidence/chrome-builds.json, for the pinning PR).
    python3 -B os/ci/release29_gates.py record evidence
fi
echo "Published private signed image: $reference"
