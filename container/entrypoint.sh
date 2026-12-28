#!/bin/bash
# Runs inside each container. With arguments, runs those instead of Steam.
set -euo pipefail

mkdir -p -m 700 "$XDG_RUNTIME_DIR"
mkdir -p -m 1777 /tmp/.X11-unix

if (( $# )); then
    exec "$@"
fi

# Playable without it, so never stop here.
system-bus.sh || echo "splitsteam: Steam can't see the network, and \"Shut down\" won't work"

# Word splitting is intended: GAMESCOPE_ARGS holds several arguments.
# shellcheck disable=SC2086
exec dbus-run-session -- \
    gamescope --backend wayland \
        -W "$OUTPUT_WIDTH" -H "$OUTPUT_HEIGHT" -w "$WIDTH" -h "$HEIGHT" -r "$REFRESH" \
        -b -e ${GAMESCOPE_ARGS:-} \
        -- steam -gamepadui
