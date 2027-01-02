#!/bin/bash
# The broker puts the raw files of a player's controllers (hidraw) in /dev/input. Steam looks
# for them in /dev, so this keeps links there. It has to be the container's root for that.
# With arguments, it uses other folders, for the tests.
set -uo pipefail
from=${1:-/dev/input} to=${2:-/dev}
declare -A linked=()  # name -> which file it was

while true; do
    for link in "$to"/hidraw*; do
        if [[ -L $link && ! -e $link ]]; then
            rm -f "${to:?}/${link##*/}"
        fi
    done
    for file in "$from"/hidraw*; do
        name=${file##*/}
        # A controller that came back can have the same name. Only a new link tells Steam.
        which=$(stat -c %i:%Z "$file" 2> /dev/null) || continue
        if [[ ! -L $to/$name || ${linked[$name]:-} != "$which" ]]; then
            ln -sfn "$file" "$to/$name" && linked[$name]=$which
        fi
    done
    sleep 0.5
done
