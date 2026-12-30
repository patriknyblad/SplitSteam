#!/bin/bash
# Makes "Shut down" in Steam's menu close only this player, and "Restart" start them again.
#
# Steam asks the PC's power service, login1, to turn the PC off. The container
# has no such service, and must never reach the real one. So we listen for that
# request on the player's private bus, and quit Steam instead. For a restart we leave a
# note, and lib/splitsteam/session.py starts a new container when this one has ended.
# Another note says that it closes, for the text on the empty screen.
set -euo pipefail

patience=${SPLITSTEAM_QUIT_SECONDS:-30}

while IFS= read -r line; do
    [[ $line =~ member=(PowerOff|Reboot)(WithFlags)?$ ]] || continue
    echo "splitsteam: the player chose ${BASH_REMATCH[1]}, so Steam quits"
    if [[ ${BASH_REMATCH[1]} == Reboot ]]; then
        touch "$HOME/.splitsteam-restart" || true
    else
        touch "$HOME/.splitsteam-closing" || true
    fi
    steam -shutdown || true
    # Gamescope and the container end with Steam, and we end with them.
    sleep "$patience"
    echo "splitsteam: Steam didn't quit, so its window is closed"
    pkill -TERM -x 'gamescope(-wl)?' || true
    break
done < <(exec dbus-monitor --system "interface='org.freedesktop.login1.Manager'")
