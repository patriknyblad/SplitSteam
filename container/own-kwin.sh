#!/bin/bash
# The window that has all players in it. Takes KWin's arguments. See lib/splitsteam/own_kwin.py.
# This container has no init and sees all processes of the PC, so everything that is
# started here must be stopped here.
set -euo pipefail

dbus-daemon --session --nofork --nopidfile --address="$DBUS_SESSION_BUS_ADDRESS" &
bus=$!
kwin=""
watch=""
# Podman may only reach this script, and Steam waits for everything that is left.
finish() {
    trap '' TERM INT HUP
    # shellcheck disable=SC2086  # those that haven't started yet are empty
    kill $kwin $bus $watch 2>/dev/null || true
    for _ in {1..30}; do
        [[ -n $(jobs -pr) ]] || return 0
        sleep 0.1
    done
    # shellcheck disable=SC2046
    kill -KILL $(jobs -pr) 2>/dev/null || true
}
trap finish EXIT
trap 'exit 143' TERM INT HUP

for _ in {1..100}; do
    [[ ! -S $XDG_RUNTIME_DIR/bus ]] || break
    sleep 0.05
done

kwin_wayland "$@" &
kwin=$!
echo "$kwin" > "$XDG_RUNTIME_DIR/pid"

# If SplitSteam crashes, an empty window must not stay in front of everything.
tail --pid="$SPLITSTEAM_PID" -f /dev/null &
watch=$!
wait -n "$kwin" "$watch"
