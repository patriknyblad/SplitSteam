#!/bin/bash
# Run one of the PC's non-Steam games, which expects the PC's home folder. That is a
# layer: changes stay with this player. Usage: pc-program COMMAND [ARGUMENTS...]
set -euo pipefail

: "${SPLITSTEAM_PC_HOME:?the folders of the PC are not here}"
export HOME=$SPLITSTEAM_PC_HOME
unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME
# AppImages need FUSE to run in place, which containers don't have.
export APPIMAGE_EXTRACT_AND_RUN=1
PATH=$HOME/.local/bin:$PATH
export PATH
exec "$@"
