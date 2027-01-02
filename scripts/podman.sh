#!/bin/bash
# Pack SplitSteam's own Podman, for PCs without one. Usage: scripts/podman.sh OUTPUT
#
# It comes from podman-static, which builds it without any dependencies. To update it,
# change both lines below. The digest is of the x86_64 image with that version:
#   skopeo inspect --raw docker://docker.io/mgoltzsche/podman:VERSION
# The same input always gives the same file, so nobody downloads it again for nothing.
# Prints PODMAN_FILE, which scripts/package.sh needs.
set -euo pipefail

VERSION=6.2.1
IMAGE=docker.io/mgoltzsche/podman@sha256:2d53f6208057eeac0d72bea752b8d1b4f1b13095ff923ff8f2bcd57d0f471598

mkdir -p "${1:?say where to write it}"
output=$(realpath "$1")
cd "$(dirname "$0")/.."
work=$(mktemp -d)
container=""
trap '[[ -z $container ]] || podman rm "$container" > /dev/null; rm -rf "${work:?}"' EXIT

podman pull --quiet "$IMAGE" >&2
container=$(podman create "$IMAGE")
mkdir "$work/image" "$work/podman"
podman export "$container" | tar -C "$work/image" -xf - usr/local
cp podman/* "$work/podman/"
mkdir "$work/podman/bin"
# What we use. passt chooses the faster one for the processor by itself.
for name in bin/podman bin/crun bin/passt bin/passt.avx2 bin/pasta bin/pasta.avx2 \
    lib/podman/conmon lib/podman/netavark lib/podman/aardvark-dns lib/podman/catatonit
do
    cp -P "$work/image/usr/local/$name" "$work/podman/bin/"
done
chmod -R u=rwX,go=rX "$work/podman"
found=$("$work/podman/bin/podman" --version)
[[ $found == "podman version $VERSION" ]] || { echo "this isn't $VERSION: $found" >&2; exit 1; }

file=$output/podman-$VERSION-x86_64.tar.gz
tar -C "$work" --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -cf - podman |
    gzip -9n > "$file"
echo "PODMAN_FILE=$file"
