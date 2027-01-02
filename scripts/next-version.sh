#!/bin/bash
# What the next release is called and what is new in it, from git alone: the last tag, and the
# titles of the pull requests since then. Usage: scripts/next-version.sh patch|minor|major BRANCH
#
# On main that's a normal version. On any other branch it's one for testing, such as
# 0.14.0-test.1, which nobody gets who doesn't ask for it.
# Prints the version, and then one line for each thing that is new, as "- Title".
# SINCE: the tag from where to look for what is new, if the last one was never released.
# Needs the whole history with its tags.
set -euo pipefail

fail() { echo "$1" >&2; exit 1; }

size=${1:-} branch=${2:?say which branch this is}
last=$(git tag --list 'v*' | grep -xE 'v[0-9]+\.[0-9]+\.[0-9]+' | sort -V | tail -n 1) ||
    fail "There is no version in git yet. Was the history fetched with its tags?"
git merge-base --is-ancestor "$last" HEAD || fail "$last isn't part of this branch. Bring it up to date first."
[[ -n $(git rev-list "$last..HEAD") ]] || fail "Nothing has changed since $last."

IFS=. read -r major minor patch <<< "${last#v}"
case $size in
    patch) version=$major.$minor.$((patch + 1)) ;;
    minor) version=$major.$((minor + 1)).0 ;;
    major) version=$((major + 1)).0.0 ;;
    *) fail "usage: scripts/next-version.sh patch|minor|major BRANCH" ;;
esac
if [[ $branch != main ]]; then
    number=$(git tag --list "v$version-test.*" | grep -oE '[0-9]+$' | sort -n | tail -n 1) || number=0
    version=$version-test.$((number + 1))
fi
echo "$version"

# A merged pull request is one commit, and its title is the commit's. The installer shows these, so
# nothing may be in there that a terminal understands as a command.
notes=$(git log --first-parent --format=%s "${SINCE:-$last}..HEAD" | tr -d '\000-\010\013-\037\177' |
    sed -E 's/ \(#[0-9]+\)$//; /^[[:space:]]*$/d; /^internal:/Id; s/^/- /')
echo "${notes:-"- Nothing that you notice while you play"}"
