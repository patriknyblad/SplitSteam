#!/bin/bash
# Build the files of a release. Usage: scripts/package.sh [SOURCE] [OUTPUT]
#
# IMAGE       the player image, pinned by digest: ghcr.io/x/y@sha256:...
# IMAGE_SIZE  its download size in bytes
set -euo pipefail

source=$(realpath "${1:-.}")
output=${2:-dist}
: "${IMAGE:?set it to the player image, as name@sha256:digest}"
: "${IMAGE_SIZE:?set it to the download size of the image in bytes}"
[[ $IMAGE =~ ^[a-z0-9./:_-]+@sha256:[0-9a-f]{64}$ ]] || { echo "bad IMAGE: $IMAGE" >&2; exit 1; }
[[ $IMAGE_SIZE =~ ^[0-9]+$ ]] || { echo "bad IMAGE_SIZE: $IMAGE_SIZE" >&2; exit 1; }

version=$(< "$source/VERSION")
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "bad VERSION: $version" >&2; exit 1; }

# The bullet points under this version's heading in the changelog.
notes=$(awk -v heading="## $version" '
    /^## / { inside = ($0 == heading); next }
    inside && /^- / { print substr($0, 3) }' "$source/CHANGELOG.md")
[[ -n $notes ]] || { echo "CHANGELOG.md has no notes for $version" >&2; exit 1; }

work=$(mktemp -d)
trap 'rm -rf "${work:?}"' EXIT
name=splitsteam-$version
mkdir -p "$output" "$work/$name"

# What a user's machine needs. The image is pulled, so container/ is not here.
tar -C "$source" --exclude=__pycache__ -cf - \
    VERSION LICENSE README.md CHANGELOG.md install.sh bin lib broker kwin | tar -C "$work/$name" -xf -
chmod -R u=rwX,go=rX "$work/$name"

{
    echo "version=$version"
    echo "image=$IMAGE"
    echo "image_size=$IMAGE_SIZE"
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
(cd "$output" && sha256sum "$name.tar.gz" release.txt install.sh > SHA256SUMS)
echo "Built $archive"
