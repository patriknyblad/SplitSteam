#!/bin/bash
# Makes "Shut down" and "Restart" in Steam's menu close only this player.
#
# Steam asks the PC's power service, login1, to turn the PC off. The container
# has no such service, and must never reach the real one. So we listen for that
# request on the player's private bus, and quit Steam instead.
set -euo pipefail

patience=${SPLITSTEAM_QUIT_SECONDS:-30}

while IFS= read -r line; do
    [[ $line =~ member=(PowerOff|Reboot)(WithFlags)?$ ]] || continue
    echo "splitsteam: the player chose ${BASH_REMATCH[1]}, so Steam quits"
    steam -shutdown || true
    # Gamescope and the container end with Steam, and we end with them.
    sleep "$patience"
    echo "splitsteam: Steam didn't quit, so its window is closed"
    pkill -TERM -x 'gamescope(-wl)?' || true
    break
done < <(exec dbus-monitor --system "interface='org.freedesktop.login1.Manager'")
