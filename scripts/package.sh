#!/bin/bash
# Build the files of a release. Usage: scripts/package.sh [SOURCE] [OUTPUT]
#
# VERSION       such as 0.14.0, or 0.14.0-test.1. The source doesn't know it
# NOTES         a file with what is new, as lines that start with "- "
# PODMAN_FILE   our own Podman, from scripts/podman.sh
# scripts/image.sh prints both of these:
# IMAGE         the player image, pinned by digest: ghcr.io/x/y@sha256:...
# IMAGE_LAYERS  its layers and their download sizes: sha256:...:123,sha256:...:45
set -euo pipefail

source=$(realpath "${1:-.}")
output=${2:-dist}
: "${IMAGE:?set it to the player image, as name@sha256:digest}"
: "${IMAGE_LAYERS:?set it to the layers of the image, as sha256:digest:size,...}"
: "${PODMAN_FILE:?set it to the file from scripts/podman.sh}"
podman=$(basename "$PODMAN_FILE" -x86_64.tar.gz)
podman=${podman#podman-}
[[ $podman =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "bad PODMAN_FILE: $PODMAN_FILE" >&2; exit 1; }
[[ $IMAGE =~ ^[a-z0-9./:_-]+@sha256:[0-9a-f]{64}$ ]] || { echo "bad IMAGE: $IMAGE" >&2; exit 1; }
[[ $IMAGE_LAYERS, =~ ^(sha256:[0-9a-f]{64}:[0-9]+,)+$ ]] ||
    { echo "bad IMAGE_LAYERS: $IMAGE_LAYERS" >&2; exit 1; }
image_size=$(tr , '\n' <<< "$IMAGE_LAYERS" | awk -F: '{ sum += $3 } END { printf "%.0f", sum }')

version=${VERSION:?set it to the version, such as 0.14.0}
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-test\.[0-9]+)?$ ]] || { echo "bad VERSION: $version" >&2; exit 1; }
notes=$(sed -n 's/^- //p' "${NOTES:?set it to a file with what is new}")
[[ -n $notes ]] || { echo "$NOTES has no lines that start with \"- \"" >&2; exit 1; }

work=$(mktemp -d)
trap 'rm -rf "${work:?}"' EXIT
name=splitsteam-$version
mkdir -p "$output" "$work/$name"

# What a user's machine needs. The image is pulled, so container/ is not here.
tar -C "$source" --exclude=__pycache__ -cf - \
    LICENSE README.md install.sh bin lib broker kwin \
    art/steam | tar -C "$work/$name" -xf -
echo "$version" > "$work/$name/VERSION"
chmod -R u=rwX,go=rX "$work/$name"

{
    echo "version=$version"
    echo "image=$IMAGE"
    echo "image_size=$image_size"
    echo "image_layers=$IMAGE_LAYERS"
    # A file of its own, so that an update only downloads it if it changed.
    echo "podman=$podman"
    echo "podman_id=$(sha256sum < "$PODMAN_FILE" | cut -d' ' -f1)"
    echo "podman_size=$(stat -c %s "$PODMAN_FILE")"
    # Changes only when the root service does, so most updates need no sudo.
    echo "broker_id=$(cd "$source/broker" && cat broker.py splitsteam-broker.socket.in \
        splitsteam-broker.service.in | sha256sum | cut -d' ' -f1)"
} > "$work/$name/release.txt"
chmod 644 "$work/$name/release.txt"

archive=$output/$name.tar.gz
tar -C "$work" --sort=name --owner=0 --group=0 --numeric-owner \
    --mtime="@${SOURCE_DATE_EPOCH:-0}" -cf - "$name" | gzip -n > "$archive"

{
    cat "$work/$name/release.txt"
    echo "archive_size=$(stat -c %s "$archive")"
    while IFS= read -r note; do echo "note=$note"; done <<< "$notes"
} > "$output/release.txt"
install -m 755 "$source/install.sh" "$output/install.sh"
install -m 644 "$PODMAN_FILE" "$output/podman-$podman-x86_64.tar.gz"
(cd "$output" && sha256sum "$name.tar.gz" "podman-$podman-x86_64.tar.gz" release.txt install.sh > SHA256SUMS)
echo "Built $archive"
