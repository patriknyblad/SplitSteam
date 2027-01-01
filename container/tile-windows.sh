#!/bin/bash
# Loads a script in our own KWin: tile-windows.sh OLD_NAME [NAME FILE]
# In one go, because starting something in a container takes longer than all of this.
set -euo pipefail

kwin() {
    dbus-send --session --print-reply --reply-timeout=5000 --dest=org.kde.KWin /Scripting \
        "org.kde.kwin.Scripting.$1" "${@:2}" > /dev/null
}

if [[ -n $1 ]]; then
    kwin unloadScript "string:$1" || true
fi
if (( $# > 1 )); then
    kwin loadScript "string:$3" "string:$2"
    kwin start
fi
