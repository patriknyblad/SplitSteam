#!/bin/bash
# The broker puts the raw files of a player's controllers (hidraw) in /dev/input. Steam looks
# for them in /dev, so this keeps links there. It has to be the container's root for that.
#
# Steam's library for controllers, SDL, gets the list of them from /sys/class/hidraw. That would be
# the PC's: one that isn't here would be in it too, and once SDL can't open one, it never tries
# again. So that folder is empty in our containers, and this puts in what is really here.
# With arguments, it uses other folders, for the tests.
set -uo pipefail
from=${1:-/dev/input} to=${2:-/dev} list=${3:-/sys/class/hidraw} devices=${4:-/sys/dev/char}
declare -A linked=()  # name -> which file it was

while true; do
    gone=
    for name in "${!linked[@]}"; do
        # One that came back can have the same name. Steam has to see that it was gone.
        which=$(stat -c %i:%Z "$from/$name" 2> /dev/null)
        if [[ $which != "${linked[$name]}" ]]; then
            # The list first: SDL reads it when something changes in /dev.
            rm -f "${list:?}/$name" "${to:?}/$name"
            unset "linked[$name]"
            gone=1
        fi
    done
    if [[ $gone ]]; then
        sleep 0.2
        # SDL left the normal file alone while it had the raw one. This makes it look again.
        touch -c "$from"/event* 2> /dev/null
    fi
    for file in "$from"/hidraw*; do
        name=${file##*/}
        which=$(stat -c %i:%Z "$file" 2> /dev/null) || continue
        if [[ ! ${linked[$name]:-} ]]; then
            number=$(stat -c '0x%t 0x%T' "$file" 2> /dev/null) || continue
            # Two numbers, so these quotes are left out on purpose.
            # shellcheck disable=SC2086
            device=$(readlink -e "$devices/$(printf '%d:%d' $number)") && ln -sfn "$device" "$list/$name"
            ln -sfn "$file" "$to/$name" && linked[$name]=$which
        fi
    done
    sleep 0.5
done
