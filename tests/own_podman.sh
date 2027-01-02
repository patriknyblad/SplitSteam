#!/bin/bash
# Does SplitSteam's own Podman do all that we use? Usage: tests/own_podman.sh FILE
# FILE comes from scripts/podman.sh. Run this as an ordinary user. Needs the internet, for
# one tiny image. Writes only to a temporary folder below the home folder.
set -uo pipefail

top=$(mktemp -d "$HOME/own-podman.XXXXXX")
runtime=${XDG_RUNTIME_DIR:-$top}/own-podman-test
podman=("$top/podman/podman" --root "$top/images" --runroot "$runtime/run" --tmpdir "$runtime/tmp")
image=docker.io/library/alpine:latest
failed=0
finish() {
    "${podman[@]}" rm --all --force --time 0 > /dev/null 2>&1
    "$top/podman/podman" unshare rm -rf "$top/images" "$top/files" "$runtime"
    [[ ! -e $top/rule ]] || sudo apparmor_parser --remove "$top/rule"
    rm -rf "${top:?}"
}
trap finish EXIT
tar -C "$top" -xzf "${1:?say which file}"

# Ubuntu needs the rule from the installer. In CI, sudo doesn't ask.
if [[ $(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2> /dev/null) == 1 ]]; then
    ! "$top/podman/podman" unshare true 2> /dev/null || echo "This works without a rule too"
    (
        DATA=$top/data
        mkdir -p "$DATA/podman" && mv "$top/podman" "$DATA/podman/id" && ln -s "$DATA/podman/id" "$top/podman"
        function=$(sed -n '/^render_sandbox_rule() {/,/^}/p' "$(dirname "$0")/../install.sh")
        eval "$function"
        render_sandbox_rule "$top/rule"
    )
    cat "$top/rule"
    sudo apparmor_parser --replace "$top/rule" || exit 1
fi

# check WHAT EXPECTED COMMAND...: does the last line of its output match?
check() {
    local what=$1 expected=$2 output
    shift 2
    output=$(timeout 60 "$@" 2>&1 < /dev/null)
    if [[ $(tail -n 1 <<< "$output") =~ $expected ]]; then
        echo "✓ $what"
    else
        echo "❌ $what: $output"
        failed=1
    fi
}

# As in session.py.
# shellcheck disable=SC2054  # the comma is Podman's
run=("${podman[@]}" run --rm --pull=never --init --userns keep-id:uid=1000,gid=1000
    --security-opt seccomp=unconfined --security-opt unmask=ALL --security-opt label=disable --shm-size 2g)
none=("${run[@]}" --network none)

check "starts" "^podman version" "$top/podman/podman" --version
check "has user IDs" "^[2-9]" "${podman[@]}" unshare awk 'END { print NR }' /proc/self/uid_map
check "downloads" "^[0-9a-f]{64}$" "${podman[@]}" pull --quiet "$image"
check "uses only its own programs" "^$(realpath "$top/podman")/bin/crun .*/bin/conmon overlay netavark $(realpath "$top/podman")/bin/netavark$" \
    "${podman[@]}" info --format '{{.Host.OCIRuntime.Path}} {{.Host.Conmon.Path}} {{.Store.GraphDriverName}} {{.Host.NetworkBackend}} {{.Host.NetworkBackendInfo.Path}}'
check "our user ID" "^1000$" "${none[@]}" "$image" id -u
check "a sandbox in the container" "^0$" "${none[@]}" "$image" unshare -Ur id -u
if (( failed )) && [[ -e $top/rule ]]; then
    echo "--- why, as AppArmor sees it"
    # shellcheck disable=SC2016  # the container's shell reads it
    label='cat /proc/self/attr/current; cat /proc/1/attr/current; readlink -f "$(command -v unshare)"'
    "${none[@]}" "$image" sh -c "$label"
    "$top/podman/podman" unshare cat /proc/self/attr/current
    # shellcheck disable=SC2009  # pgrep shows no labels
    ps -eo label:60,args | grep -E '[c]atatonit|[c]onmon'
    grep -H . /proc/sys/kernel/apparmor_restrict_unprivileged_* /sys/module/apparmor/parameters/enabled
    sudo grep -E 'splitsteam|podman|crun|unpriv|unshare|busybox' /sys/kernel/security/apparmor/profiles
    sudo dmesg | grep -i apparmor | grep -v STATUS | tail -n 15
    echo "--- ways to write the rule"
    readlink -f "$top"; findmnt -T "$top"; grep NoNewPrivs /proc/self/status
    try() {  # NAME ATTACHMENT FLAGS
        mkdir -p "$top/try/$1/bin" && cp /bin/busybox "$top/try/$1/bin/cat"
        printf 'abi <abi/4.0>,\ninclude <tunables/global>\nprofile try-%s %s flags=(%s) {\n  userns,\n}\n' "$@" > "$top/try/$1/rule"
        sudo apparmor_parser --replace "$top/try/$1/rule"
        echo "$1: $("$top/try/$1/bin/cat" /proc/self/attr/current 2>&1)"
        sudo apparmor_parser --remove "$top/try/$1/rule"
    }
    try plain "$top/try/plain/bin/cat" unconfined
    try quoted "\"$top/try/quoted/bin/cat\"" unconfined
    try braces "$top/try/braces/bin/{cat,dog}" unconfined
    try both "\"$top/try/both/bin/{cat,dog}\"" unconfined
    try star "$top/try/*/bin/cat" unconfined
    try deep "\"$top/**/bin/cat\"" unconfined
    try resolved "$(readlink -f "$top")/try/resolved/bin/cat" unconfined
    ls -l "$top/podman/bin"; "$top/podman/bin/podman" unshare cat /proc/self/attr/current
    "$top/podman/bin/podman" --version; strace -V > /dev/null 2>&1 && strace -f -e trace=execve "$top/podman/podman" --version 2>&1 | tail -n 5
    echo "--- the same with the system's Podman"
    podman --version
    podman run --rm --network none --userns keep-id:uid=1000,gid=1000 --security-opt seccomp=unconfined \
        --security-opt unmask=ALL "$image" sh -c "$label; unshare -Ur id -u"
    echo "--- the same with a new pause process"
    "$top/podman/podman" system migrate
    "${none[@]}" "$image" sh -c "$label; unshare -Ur id -u"
fi
check "the PC's processes" "^[0-9]+$" "${podman[@]}" run --rm --pull=never --pid host --network none "$image" \
    sh -c 'ls -d /proc/[0-9]* | wc -l'

mkdir -p "$top/files/pc" "$top/files/changes" "$top/files/work"
echo pc > "$top/files/pc/file"
check "a layer over the PC's files" "^player$" "${none[@]}" \
    -v "$top/files/pc:/pc:O,upperdir=$top/files/changes,workdir=$top/files/work" "$image" \
    sh -c 'echo player > /pc/file; cat /pc/file'
check "the PC's file is unchanged" "^pc$" cat "$top/files/pc/file"
check "the change is the player's" "^player$" cat "$top/files/changes/file"

check "a network" "^test$" "${podman[@]}" network create test
check "a player in it" "^[0-9a-f]{64}$" "${run[@]}" --detach --network test --name other "$image" \
    sh -c 'while true; do echo hello | nc -l -p 5000; done'
check "players find each other" "^hello$" "${run[@]}" --network test "$image" \
    nc -w 5 other 5000
check "stopping" "^other$" "${podman[@]}" stop --time 1 other
exit "$failed"
