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
        id=$(sha256sum "$1" | cut -d ' ' -f 1)  # the folder's name, as the installer does it
        mkdir -p "$DATA/podman" && mv "$top/podman" "$DATA/podman/$id" && ln -s "$DATA/podman/$id" "$top/podman"
        function=$(sed -n '/^render_sandbox_rule() {/,/^}/p' "$(dirname "$0")/../install.sh")
        eval "$function"
        render_sandbox_rule "$top/rule"
    )
    cat "$top/rule"
    sudo apparmor_parser --replace "$top/rule" || exit 1
    "$top/podman/podman" system migrate  # as on a PC without a Podman of its own
fi

# The PC's own Podman comes first, as on most PCs. Ours must not wait for its locks.
if command -v podman > /dev/null; then
    podman ps > /dev/null 2>&1 && echo "The PC's Podman ran first: $(podman --version)"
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
# A whole session at once, as session.py, tiling.py and own_kwin.py do it: Podman's own commands
# must not have to wait for the containers that run.
all() { "${podman[@]}" run --rm --pull=never --replace --userns keep-id:uid=1000,gid=1000 --security-opt label=disable "$@"; }
mkdir -p "$top/files/shared"
all --name kwin --network none --pid host -v "$top/files/shared:$top/files/shared" "$image" sleep 60 > /dev/null 2>&1 &
for player in p1 p2; do
    all --name "$player" --init --network test --security-opt seccomp=unconfined --security-opt unmask=ALL \
        "$image" sleep 60 > /dev/null 2>&1 &
done
for name in kwin p1 p2; do
    for _ in {1..40}; do [[ -z $("${podman[@]}" ps --quiet --filter "name=^$name\$") ]] || break; sleep 0.25; done
    check "$name runs, and says which process it is" "^[1-9][0-9]*$" "${podman[@]}" inspect --format '{{.State.Pid}}' "$name"
done
check "the process is the PC's number" "." cat "/proc/$("${podman[@]}" inspect --format '{{.State.Pid}}' p1)/comm"
check "a command in the one with the PC's processes" "^1000$" "${podman[@]}" exec kwin id -u
check "a command in a player's" "^1000$" "${podman[@]}" exec p1 id -u
check "a helper as the container's root" "." "${podman[@]}" exec --detach --user 0 p1 sh -c 'id -u > /tmp/who; sleep 50'
check "it's there" "^0$" "${podman[@]}" exec p1 cat /tmp/who
busy() {  # many at once, which is when they wait for each other
    local jobs=() job
    for _ in {1..6}; do "${podman[@]}" exec p1 true & jobs+=($!); "${podman[@]}" inspect p1 kwin > /dev/null & jobs+=($!); done
    for job in "${jobs[@]}"; do wait "$job" || return 1; done
    echo all
}
check "many commands at once" "^all$" bash -c "podman=($(printf '%q ' "${podman[@]}")); $(declare -f busy); busy"
check "stopping all" "^(kwin|p1|p2)$" "${podman[@]}" stop --time 1 p1 p2 kwin
wait
check "nothing is left" "^$" "${podman[@]}" ps --all --quiet
exit "$failed"
