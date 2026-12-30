#!/bin/bash
# Gamescope runs this for Steam, and ends when it ends.
#
# Gamescope only gives Steam and the games the new size of its window if it has two X
# servers (see entrypoint.sh). It then asks Steam to put games on the second one, with a
# size that Steam chooses. We want everything on the first one.
set -euo pipefail

unset STEAM_MULTIPLE_XWAYLANDS
export STEAM_GAME_DISPLAY_0=$DISPLAY

if [[ -n ${PICTURE_SHAPE:-}${PICTURE_WIDTH:-}${PICTURE_HEIGHT:-} ]]; then
    picture-size.py &
fi

exec steam -gamepadui
