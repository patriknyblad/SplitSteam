#!/bin/bash
# Turn the notes under "Unreleased" in CHANGELOG.md into a new version, and write it
# to VERSION. Prints the version. Usage: scripts/next-version.sh patch|minor|major
set -euo pipefail
cd "${2:-$(dirname "$0")/..}"  # another folder is for the tests only

fail() { echo "$1" >&2; exit 1; }

version=$(< VERSION)
[[ $version =~ ^([0-9]+)\.([0-9]+)\.([0-9]+)$ ]] || fail "bad VERSION: $version"
major=${BASH_REMATCH[1]} minor=${BASH_REMATCH[2]} patch=${BASH_REMATCH[3]}
case ${1:-} in
    patch) version=$major.$minor.$((patch + 1)) ;;
    minor) version=$major.$((minor + 1)).0 ;;
    major) version=$((major + 1)).0.0 ;;
    *) fail "usage: scripts/next-version.sh patch|minor|major" ;;
esac

(( $(grep -cx "## Unreleased" CHANGELOG.md) < 2 )) ||
    fail "CHANGELOG.md has \"## Unreleased\" more than once."
notes=$(awk '/^## / { inside = ($0 == "## Unreleased"); next } inside && /^- /' CHANGELOG.md)
[[ -n $notes ]] || fail "CHANGELOG.md has no notes under \"## Unreleased\", so there is nothing to release."
! grep -qxF "## $version" CHANGELOG.md || fail "CHANGELOG.md already has $version."

# An empty "Unreleased" stays, for the next pull request.
sed -i "s/^## Unreleased\$/## Unreleased\n\n## $version/" CHANGELOG.md
echo "$version" > VERSION
echo "$version"
