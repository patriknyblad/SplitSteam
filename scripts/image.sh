#!/bin/bash
# Publish the player image, reusing whatever is already in the registry.
# Usage: scripts/image.sh NAME, such as ghcr.io/x/y. Log in with podman first.
#
# Both images are tagged with git's hash of the folder they are built from. If
# that tag exists, nothing is built, so players download nothing they already have.
# Prints IMAGE and IMAGE_LAYERS, which scripts/package.sh needs.
set -euo pipefail

name=${1:?give the name of the image, such as ghcr.io/x/y}
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "${work:?}"' EXIT
say() { echo "$*" >&2; }

# The hashes are of the last commit, so what we build must be the same.
[[ -z $(git status --porcelain -- container) ]] || { say "container/ has uncommitted changes"; exit 1; }

# published TAG: succeeds if the registry has it. Any doubt stops us, because
# building again would make everyone download it again.
published() {
    skopeo inspect --retry-times 3 --raw "docker://$name:$1" > "$work/manifest" 2> "$work/error" && return
    grep -qiE 'manifest unknown|name unknown|not found' "$work/error" && return 1
    cat "$work/error" >&2
    exit 1
}

# publish TAG BUILD-ARGUMENTS...: sets DIGEST and LAYERS.
publish() {
    local tag=$1
    shift
    if published "$tag"; then
        say "Reusing $tag"
    else
        say "Building $tag"
        podman build -t "$name:$tag" "$@" >&2
        podman push "$name:$tag" >&2
        published "$tag" || { say "$tag is missing after the upload"; exit 1; }
    fi
    DIGEST=sha256:$(sha256sum < "$work/manifest" | cut -d' ' -f1)
    LAYERS=$(jq -er '[.layers[] | "\(.digest):\(.size)"] | join(",")' "$work/manifest")
}

publish "base-$(git rev-parse HEAD:container/base)" --pull=always container/base
base_layers=$LAYERS
publish "player-$(git rev-parse HEAD:container)" --build-arg "BASE=$name@$DIGEST" container
[[ $LAYERS == "$base_layers",* ]] || {
    say "The player image doesn't share its layers with the base image"
    exit 1
}
echo "IMAGE=$name@$DIGEST"
echo "IMAGE_LAYERS=$LAYERS"
