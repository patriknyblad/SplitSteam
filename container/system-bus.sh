#!/bin/bash
# Starts a private system bus for one player, with the two services that Steam
# misses in a container. Steam must start after this, so that it finds them.
set -euo pipefail

config=${1:-/usr/local/share/splitsteam/system-bus.conf}
here=$(dirname "$0")

# Returns when the bus is ready.
dbus-daemon --config-file="$config" --fork --nopidfile

"$here/power-menu.sh" &
"$here/network-status.py" &

for _ in {1..50}; do
    answer=$(dbus-send --system --print-reply --dest=org.freedesktop.DBus /org/freedesktop/DBus \
        org.freedesktop.DBus.NameHasOwner string:org.freedesktop.NetworkManager 2>/dev/null) || true
    [[ $answer != *"boolean true"* ]] || exit 0
    sleep 0.1
done
echo "splitsteam: Steam may say that there is no internet connection"
