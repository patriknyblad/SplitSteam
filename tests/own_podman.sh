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
file=$(realpath "$1")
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
    try star "$top/try/*/bin/cat" unconfined
    d=$(readlink -f "$top/podman")/bin; echo "$d"
    cp /bin/busybox "$d/../../../busybox"; mkdir -p "$d/../../x/bin"; cp /bin/busybox "$d/../../x/bin/crun"
    echo "busybox as crun: $(exec -a cat "$(readlink -f "$d/../../x/bin/crun")" /proc/self/attr/current)"
    labels() { ps -eo pid,ppid,label:40,args | grep -E '[s]leep 3|[p]odman|[c]run' | cut -c1-220; }
    echo "- our Podman"; "$top/podman/podman" unshare sleep 3 & sleep 1; labels; wait
    store=$(readlink -f "$top/data/podman"); src=$store/id/bin/podman
    envs=(env CONTAINERS_CONF="$top/podman/containers.conf" CONTAINERS_STORAGE_CONF="$top/podman/storage.conf" XDG_DATA_HOME="$top/podman/data")
    show() { echo "$1: $("${envs[@]}" "$store/$1/bin/podman" --root "$top/podman/data/n" --runroot "$runtime/n" --tmpdir "$runtime/tmp" unshare cat /proc/self/attr/current 2>&1)"; }
    sudo apparmor_parser --remove "$top/rule"
    unpack() { mkdir -p "$store/$1" && tar -C "$store/$1" --strip-components 1 -xzf "$file"; }
    cp -r "$store/id" "$top/settings"
    envs=(env CONTAINERS_CONF="$top/settings/containers.conf" CONTAINERS_STORAGE_CONF="$top/settings/storage.conf" XDG_DATA_HOME="$top/settings/data")
    show() { echo "$1: $("${envs[@]}" "$store/$1/bin/podman" --root "$top/settings/data/n" --runroot "$runtime/n" --tmpdir "$runtime/tmp" unshare cat /proc/self/attr/current 2>&1)"; }
    sudo apparmor_parser --replace "$top/rule"
    unpack tarred; show id; show tarred
    mv "$store/id" "$store/renamed"; show renamed
    mv "$store/tarred" "$store/id"; show id; mv "$store/renamed" "$store/back"; show back
    mv "$store/id" "$store/ie"; show ie; cp -r "$store/ie" "$store/id"; show id
    hash=$(sha256sum "$file" | cut -d' ' -f1); mkdir "$top/new"; tar -C "$top/new" -xzf "$file"; mv "$top/new" "$store/$hash"
    "$store/$hash/podman/podman" --version; mkdir "$store/h"; mv "$store/$hash/podman" "$store/h/x"
    mv "$store/h/x" "$store/$hash.2"; show "$hash.2"
    "$store/$hash.2/podman" unshare cat /proc/self/attr/current
    w=("$store/$hash.2/podman" --root "$top/images" --runroot "$runtime/run" --tmpdir "$runtime/tmp")
    "${w[@]}" run --rm --pull=never --init --network none --userns keep-id:uid=1000,gid=1000 --security-opt seccomp=unconfined --security-opt unmask=ALL --security-opt label=disable "$image" sh -c 'cat /proc/self/attr/current; unshare -Ur id -u'
    sudo dmesg | grep -i 'apparmor=' | tail -n 20 | cut -c1-330
    sudo sh -c 'grep -H . /sys/kernel/security/apparmor/policy/profiles/splitsteam-podman*/attach /sys/kernel/security/apparmor/policy/profiles/*podman*/mode'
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
