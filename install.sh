#!/bin/bash
# SplitSteam installer: installs, updates, repairs and uninstalls.
#
#   curl -fsSL https://github.com/patriknyblad/splitsteam/releases/latest/download/install.sh | bash
#
# Flags go after `bash -s --`. Run with --help to list them.
#
# Order matters here. Everything that can fail (downloading, checking, pulling
# the image, installing the broker) comes before the one atomic step that makes
# the new version current, so a failure leaves the old version working.
#
# Every removal uses ${VAR:?}, which stops the script if the variable is empty.
set -uo pipefail

if [[ ${HOME:-} != /?*/?* || ! -d $HOME ]]; then
    echo "HOME isn't set to a normal home folder." >&2
    exit 1
fi

REPO_URL=https://github.com/patriknyblad/splitsteam
IMAGE_NAME=ghcr.io/patriknyblad/splitsteam
# For the tests only: a local release server, and a fake system to install to.
BASE_URL=${SPLITSTEAM_BASE_URL:-$REPO_URL}
ROOT=${SPLITSTEAM_TEST_ROOT:-}

DATA=$HOME/.local/share/splitsteam
RELEASES=$DATA/releases
CONFIG_DIR=$HOME/.config/splitsteam
STATE=$HOME/.local/state/splitsteam
STORAGE_LINK=$DATA/storage  # to a folder on another drive, if there is one
STORAGE_MARKER=.splitsteam
LOG=$STATE/install.log
COMMAND=$HOME/.local/bin/splitsteam
COMMAND_TARGET=../share/splitsteam/current/bin/splitsteam

BROKER_HOME=/usr/local/lib/splitsteam  # as in splitsteam-broker.service.in
KEEP_LIST=""
UNITS=$ROOT/etc/systemd/system
SOCKET_UNIT=$UNITS/splitsteam-broker.socket
SERVICE_UNIT=$UNITS/splitsteam-broker.service
UINPUT=$ROOT/dev/uinput
UINPUT_RULE=$ROOT/etc/udev/rules.d/70-splitsteam.rules  # before systemd's 73-seat-late.rules
SANDBOX_LIMIT=$ROOT/proc/sys/kernel/apparmor_restrict_unprivileged_userns  # Ubuntu since 23.10
SANDBOX_RULE=$ROOT/etc/apparmor.d/splitsteam-podman
MENU_ENTRY=$HOME/.local/share/applications/splitsteam.desktop

OS="" BROKER_DIR="" BROKER=""
PACKAGES_ADD=() PACKAGES_REMOVE=() PACKAGES_LATER=0
# ENGINE: pc or own, as podman_kind() in paths.py. OWN: our own Podman of a release.
ENGINE=pc OWN="" PODMAN_WANTED="" PODMAN_ID="" PODMAN_VERSION="" PODMAN_SIZE=0
PODMAN=(podman) STORAGE="" OLD_STORAGE="" STORAGE_WANTED=""
YES=0 FORCE=0 ASKED=0 STEAM=1 VERSION_WANTED="" ACTION=install
TTY=0 FANCY=0 LOGGING=0 LENT=0 CHILD="" TMP="" STAGED="" PODMAN_STAGED="" DRIVES=""
LEFT=() CURRENT="" PREVIOUS="" NEW="" IMAGE="" IMAGE_SIZE=0 DOWNLOAD_SIZE=0 ARCHIVE_SIZE=0
BOLD="" DIM="" GREEN="" YELLOW="" RED="" RESET=""

# --- Output -----------------------------------------------------------------

setup_output() {
    if [[ -t 1 && ${TERM:-dumb} != dumb ]]; then
        FANCY=1
        if [[ -z ${NO_COLOR:-} ]]; then
            BOLD=$'\e[1m' DIM=$'\e[2m' RESET=$'\e[0m'
            GREEN=$'\e[32m' YELLOW=$'\e[33m' RED=$'\e[31m'
        fi
    fi
    # Prompts use the terminal, because stdin is this script.
    if (: <>/dev/tty) 2>/dev/null; then
        TTY=1
        exec 3<>/dev/tty
    fi
}

log() { (( ! LOGGING )) || printf '%s\n' "$*" >> "$LOG"; }
say() { printf '%s\n' "$*"; }
title() { say; say "$1 $BOLD$2$RESET"; log "== $2"; }
ok() { say "   $GREEN✓$RESET $1${2:+  $DIM$2$RESET}"; log "ok: $1 ${2:-}"; }
note() { say "   $1"; log "note: $1"; }
warn() { say "   $YELLOW⚠️  $1$RESET"; log "warning: $1"; }

# die WHAT_FAILED [WHAT_IT_MEANS] [WHAT_TO_TRY]
die() {
    {
        say
        say "❌ $BOLD$RED$1$RESET"
        [[ -z ${2:-} ]] || say "   $2"
        [[ -z ${3:-} ]] || say "   ${BOLD}Try:$RESET $3"
        (( ! LOGGING )) || say "   ${DIM}Log: $LOG$RESET"
    } >&2
    log "error: $*"
    exit 1
}

# ask QUESTION DEFAULT, where DEFAULT is Y or N. Needs a terminal.
ask() {
    local answer hint='[y/N]'
    [[ $2 == N ]] || hint='[Y/n]'
    printf '\n   %s%s%s %s ' "$BOLD" "$1" "$RESET" "$hint" >&3
    read -r answer <&3 || answer=n
    log "asked: $1 -> ${answer:-$2}"
    [[ ${answer:-$2} == [Yy]* ]]
}

# A normal prompt: --yes accepts it. Without a terminal, stop.
confirm() {
    (( ! YES )) || return 0
    (( TTY )) || die "I need an answer, but there is no terminal." \
        "Nothing was changed." "run it in a terminal, or add --yes"
    ask "$1" "$2"
}

# spin LABEL COMMAND...: run a slow external command, with its output in the log.
spin() {
    local label=$1 status=0 frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏' i=0
    shift
    log "run: $*"
    # Without our descriptors: Podman leaves a process behind that would
    # otherwise keep holding the lock.
    "$@" >> "$LOG" 2>&1 3>&- 9>&- &
    CHILD=$!
    if (( FANCY )); then
        printf '\e[?25l'
        while kill -0 "$CHILD" 2>/dev/null; do
            printf '\r   %s %s' "${frames:i++%10:1}" "$label"
            sleep 0.1
        done
        printf '\r\e[K\e[?25h'
    fi
    wait "$CHILD" || status=$?
    CHILD=""
    (( ! status )) || log "exit status: $status"
    return "$status"
}

cleanup() {
    local status=$?
    trap '' INT TERM HUP
    if [[ -n $CHILD ]]; then
        kill "$CHILD" 2>/dev/null
        wait "$CHILD" 2>/dev/null
    fi
    (( ! FANCY )) || printf '\e[?25h'
    close_drives
    [[ -z $TMP ]] || rm -rf "${TMP:?}"
    [[ -z $STAGED ]] || rm -rf "${STAGED:?}"
    [[ -z $PODMAN_STAGED ]] || rm -rf "${PODMAN_STAGED:?}"
    exit "$status"
}

interrupted() {
    say
    warn "Stopped. Your previous version, if any, still works."
    exit 130
}

size() { numfmt --to=si --suffix=B --format='%.1f' "$1"; }

# --- Checking the system ----------------------------------------------------

os_field() {
    sed -n "s/^$1=//p" "$ROOT/etc/os-release" 2>/dev/null | tr -d '"' | head -n 1
}

# SteamOS keeps /usr read-only. It lets us change /etc, but an update of SteamOS
# undoes that, except for systemd's units and what the keep list names.
choose_folders() {
    OS=$(os_field ID)
    if [[ $OS == steamos ]]; then
        BROKER_HOME=/etc/splitsteam
        KEEP_LIST=$ROOT/etc/atomic-update.conf.d/splitsteam.conf
    fi
    BROKER_DIR=$ROOT$BROKER_HOME
    BROKER=$BROKER_DIR/broker.py
}

gpu_name() {
    local vendor found=0 name=""
    for vendor in "$ROOT"/sys/class/drm/card*/device/vendor; do
        [[ ! -r $vendor || $(< "$vendor") != 0x1002 ]] || found=1
    done
    (( found )) || return 1
    if command -v lspci >/dev/null; then
        name=$(lspci -d 1002: 2>/dev/null | sed -n 's/.*\[\(Radeon[^]]*\)\].*/\1/p' | head -n 1)
    fi
    say "AMD ${name:-graphics}"
}

# free_bytes [FOLDER]
free_bytes() { df -B1 --output=avail "${1:-${STORAGE:-$HOME}}" | tail -n 1 | tr -d ' '; }

check_system() {
    local gpu name
    title 🔍 "Checking your system"
    name=$(os_field NAME)
    [[ $(uname -m) == x86_64 ]] || die "This isn't an x86_64 PC." "Steam needs one."
    ok "${name:-Linux} $(os_field VERSION_ID)"
    gpu=$(gpu_name) || die "No AMD graphics card found." \
        "SplitSteam only supports AMD graphics so far."
    ok "$gpu"
    choose_engine
    check_dependencies
    check_podman
    choose_storage
    ok "$(size "$(free_bytes)") free" "${STORAGE:-$HOME}"
}

# Which program adds packages here. PACKAGES_LATER: only after a reboot.
find_package_manager() {
    PACKAGES_ADD=() PACKAGES_REMOVE=() PACKAGES_LATER=0
    if command -v rpm-ostree >/dev/null; then
        PACKAGES_ADD=(rpm-ostree install) PACKAGES_REMOVE=(rpm-ostree uninstall) PACKAGES_LATER=1
    elif command -v dnf >/dev/null; then
        PACKAGES_ADD=(dnf install) PACKAGES_REMOVE=(dnf remove)
    elif command -v apt-get >/dev/null; then
        PACKAGES_ADD=(apt-get install) PACKAGES_REMOVE=(apt-get remove)
    elif command -v pacman >/dev/null; then
        PACKAGES_ADD=(pacman -S --needed) PACKAGES_REMOVE=(pacman -R)
    elif command -v zypper >/dev/null; then
        PACKAGES_ADD=(zypper install) PACKAGES_REMOVE=(zypper remove)
    fi
}

# Most systems use the same names as Bazzite.
package_name() {
    case ${PACKAGES_ADD[0]:-}:$1 in
        pacman:python3) echo python ;;
        apt-get:newuidmap) echo uidmap ;;
        pacman:newuidmap) echo shadow ;;
        zypper:newuidmap) [[ $OS == opensuse-leap ]] && echo shadow || echo shadow-pw-mgmt ;;
        ?*:newuidmap) echo shadow-utils ;;
        *) echo "$1" ;;
    esac
}

# One value from the settings, as read_pairs() in paths.py reads it.
setting() {
    sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$CONFIG_DIR/config" 2>/dev/null |
        tail -n 1 | sed 's/[[:space:]]*$//'
}

# The version of the PC's Podman, if we can use it.
pc_podman() {
    local version number
    version=$(podman --version 2>/dev/null 9>&- | awk '{print $NF}')
    number=${version%%.*}
    [[ $number =~ ^[0-9]+$ ]] && (( number >= 4 )) && [[ ! $version =~ ^4\.[0-2]\. ]] &&
        printf '%s' "$version"
}

# The PC's Podman, unless the settings say otherwise or there is none.
choose_engine() {
    ENGINE=pc
    if [[ ${PODMAN_WANTED:-$(setting podman)} == own ]] || ! pc_podman > /dev/null; then
        ENGINE=own
    fi
    use_storage "$STORAGE"
}

# read_podman RELEASE_FILE: the Podman that belongs to a release. Early ones have none.
read_podman() {
    PODMAN_ID=$(field "$1" podman_id)
    PODMAN_VERSION=$(field "$1" podman)
    PODMAN_SIZE=$(field "$1" podman_size)
    [[ $PODMAN_ID =~ ^[0-9a-f]{64}$ && $PODMAN_VERSION =~ ^[0-9.]+$ && $PODMAN_SIZE =~ ^[0-9]+$ ]] ||
        PODMAN_ID="" PODMAN_VERSION="" PODMAN_SIZE=0
}

podman_there() { [[ -n $PODMAN_ID && -x $DATA/podman/$PODMAN_ID/podman ]]; }

check_podman() {
    if [[ $ENGINE == pc ]]; then
        check_user_ids "   Then: podman system migrate"
        ok "Podman $(pc_podman)"
        return
    fi
    [[ -e $ROOT/sys/fs/cgroup/cgroup.controllers ]] || die "This system only has old cgroups." \
        "SplitSteam's Podman needs version 2. Nothing was changed." "a newer version of your system"
    ok "Podman comes with SplitSteam"
}

# Each player's container needs user IDs of its own. Some systems don't give a user any.
check_user_ids() {
    local ranges
    ranges=$(in_namespace awk 'END { print NR }' /proc/self/uid_map 2>> "$LOG" 9>&-)
    [[ $ranges =~ ^[0-9]+$ ]] || die "Podman can't start containers for you." \
        "Nothing was changed." "${PODMAN[0]} unshare true   It says what is wrong"
    (( ranges > 1 )) || die "Your user has no user IDs for containers." "Nothing was changed." \
        "sudo usermod --add-subuids 100000-165535 --add-subgids 100000-165535 $(id -un)${1:-}"
}

check_dependencies() {
    local entry command package why line missing=() packages=() more=()
    local PATH=$PATH:$ROOT/usr/sbin:$ROOT/sbin  # Debian hides nft from users
    find_package_manager
    [[ $ENGINE == pc ]] || more=("nft|nftables|Connects the players' containers")
    for entry in "${more[@]}" \
        "python3|python3|Runs SplitSteam itself" \
        "curl|curl|Downloads SplitSteam" \
        "tar|tar|Unpacks SplitSteam" \
        "sha256sum|coreutils|Checks that downloads are intact" \
        "flock|util-linux|Prevents updates during a session" \
        "newuidmap|newuidmap|Gives each container user IDs of its own"
    do
        IFS='|' read -r command package why <<< "$entry"
        package=$(package_name "$package")
        command -v "$command" >/dev/null ||
            { missing+=("$command|$package|$why"); packages+=("$package"); }
    done
    command -v systemctl >/dev/null || die "This system doesn't use systemd." \
        "SplitSteam needs it to start the controller service, so far. Nothing was changed."
    (( ${#missing[@]} )) || return 0

    # We can't add packages to SteamOS, and it has all of these since 3.5.
    [[ $OS != steamos ]] || die "SteamOS is missing ${packages[*]}." \
        "Nothing was changed." "update SteamOS in Steam's settings, then run this again"

    local install=(sudo "${PACKAGES_ADD[@]}" "${packages[@]}") reboot="No"
    (( ! PACKAGES_LATER )) || reboot="Yes, before SplitSteam will work"
    log "missing: ${packages[*]}"
    printf -v line '%72s' ""
    line=${line// /━}
    say
    say "   $BOLD$YELLOW$line$RESET"
    say "   $BOLD$YELLOW⚠️  SPLITSTEAM NEEDS SOMETHING THAT YOUR SYSTEM DOESN'T HAVE$RESET"
    for entry in "${missing[@]}"; do
        IFS='|' read -r command package why <<< "$entry"
        say
        say "       Package   $BOLD$package$RESET"
        say "       Why       $why"
    done
    say
    if (( ${#PACKAGES_ADD[@]} )); then
        say "       Found     ${PACKAGES_ADD[0]}, which adds packages here"
        say "       How       $BOLD${install[*]}$RESET"
        say "       Reboot    $BOLD$reboot$RESET"
    else
        say "       How       In your system's own way. I don't know how it adds packages,"
        say "                 and there the names can be different."
    fi
    say "   $BOLD$YELLOW$line$RESET"
    (( ${#PACKAGES_ADD[@]} )) || die "I can't install this for you." "Nothing was changed." \
        "installing it yourself, then run this installer again"

    # Never covered by --yes.
    (( TTY )) || die "Something is missing, and there is no terminal to ask you in." \
        "Nothing was changed." "${install[*]}"
    if ! ask "Install it now?" N; then
        note "Nothing was changed. To install it yourself:"
        note "  ${install[*]}"
        note "Then $( (( ! PACKAGES_LATER )) || echo "reboot, and ")run this installer again."
        exit 0
    fi
    note "$DIM${install[*]}$RESET"
    "${install[@]}" <&3 9>&- || die "The package could not be installed." \
        "Nothing else was changed." "${install[*]}"
    printf '%s\n' "${packages[@]}" >> "$STATE/packages"  # for uninstalling
    if (( PACKAGES_LATER )); then
        title ✅ "Installed. Now reboot, then run this installer again."
        exit 0
    fi
    hash -r
    for entry in "${missing[@]}"; do
        command -v "${entry%%|*}" >/dev/null ||
            die "${entry%%|*} is still missing." "Nothing else was changed." "again in a new terminal"
    done
}

# --- Another drive for the big files ----------------------------------------

# use_storage FOLDER: where the big files are, or nothing for the home folder.
# Podman notices a reboot only once for all storage folders, and whoever comes later
# keeps containers that look like they still run. So the user's own go first.
use_storage() {
    local runtime=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
    STORAGE=$1
    if [[ $ENGINE == own ]]; then
        PODMAN=("$OWN" --root "${STORAGE:-$DATA}/own-containers"
            --runroot "$runtime/splitsteam-podman/containers" --tmpdir "$runtime/splitsteam-podman/tmp")
        return
    fi
    PODMAN=(podman)
    [[ -n $STORAGE ]] || return 0
    podman ps --quiet > /dev/null 2>&1 9>&-
    PODMAN=(podman --root "$STORAGE/containers"
        --runroot "$runtime/splitsteam-containers")
}

# As root among the container's user IDs, which may delete what containers left. Not
# through our storage, because that must not be in use.
in_namespace() {
    if [[ $ENGINE == own ]]; then
        local runtime=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
        "$OWN" --root "${OWN%/*}/data/none" --runroot "$runtime/splitsteam-podman/none" \
            --tmpdir "$runtime/splitsteam-podman/tmp" unshare "$@"
    else
        podman unshare "$@"
    fi
}

# for_each_podman COMMAND...: for the PC's and for ours, if they have something of ours.
for_each_podman() {
    local used=$ENGINE
    for ENGINE in pc own; do
        if [[ $ENGINE == pc ]]; then
            podman --version >/dev/null 2>&1 9>&- && [[ -z $STORAGE || -d $STORAGE/containers ]] || continue
        else
            [[ -x $OWN && -d ${STORAGE:-$DATA}/own-containers ]] || continue
        fi
        use_storage "$STORAGE"
        "$@"
    done
    ENGINE=$used
    use_storage "$STORAGE"
}

read_storage() {
    [[ -L $STORAGE_LINK ]] || return 0
    OLD_STORAGE=$(readlink "$STORAGE_LINK")
    use_storage "$OLD_STORAGE"
}

# open_drives RELEASE: let containers reach the storage, until close_drives. See drives.py.
# During an update from the join screen, the session has done that already.
open_drives() {
    local script=$1/lib/splitsteam/drives.py
    [[ -n $STORAGE && -e $script ]] && (( ! LENT )) || return 0
    DRIVES=$script
    log "run: drives.py open $STORAGE"
    "${PODMAN[@]}" unshare python3 -I "$DRIVES" open "$STORAGE" >> "$LOG" 2>&1 3>&- 9>&- ||
        die "The players can't be given access to $STORAGE." \
            "Nothing was switched, so any previous version still works." \
            "another drive or your home folder, or read the log"
}

close_drives() {
    [[ -n $DRIVES ]] || return 0
    "${PODMAN[@]}" unshare python3 -I "$DRIVES" close >> "$LOG" 2>&1 3>&- 9>&-
    DRIVES=""
}

storage_present() { [[ -z $OLD_STORAGE || -e $OLD_STORAGE/$STORAGE_MARKER ]]; }

# Other drives that could hold the big files.
find_drives() {
    local drive
    findmnt -rno TARGET,FSTYPE 2>/dev/null |
        awk '$1 ~ "^/(run/media|var/mnt|mnt)/" && $2 ~ "^(ext4|btrfs|xfs)$" { print $1 }' |
        while IFS= read -r drive; do
            printf -v drive '%b' "$drive"  # it writes a space as \x20
            [[ ! -w $drive ]] || printf '%s\n' "$drive"
        done
}

# The first time, ask where the big files go. Later, --storage changes it.
ask_storage() {
    local drives=() drive number answer best=1 most
    [[ -z $CURRENT && -z $STORAGE_WANTED ]] && (( TTY && ! YES )) || return 0
    if [[ -d $DATA/players ]]; then
        note "The players' saves from before are used again: $DATA/players"
        return
    fi
    mapfile -t drives < <(find_drives | head -n 5)
    most=$(free_bytes)
    title 💾 "Where should the big files go?"
    note "The player image needs about $(size "$(space_needed)"), and the players' games come on top."
    note "${BOLD}1$RESET  Your home folder  $DIM$(size "$most") free$RESET"
    for number in "${!drives[@]}"; do
        drive=${drives[number]}
        note "${BOLD}$(( number + 2 ))$RESET  $drive  $DIM$(size "$(free_bytes "$drive")") free$RESET"
        # Only suggest another drive if the home folder is too small.
        if (( $(free_bytes) < $(space_needed) && $(free_bytes "$drive") > most )); then
            best=$(( number + 2 ))
            most=$(free_bytes "$drive")
        fi
    done
    number=$(( ${#drives[@]} + 2 ))
    note "${BOLD}$number$RESET  Somewhere else: type a folder"
    while true; do
        printf '\n   %sWhich one?%s [%s] ' "$BOLD" "$RESET" "$best" >&3
        read -r answer <&3 || die "I need an answer." "Nothing was changed."
        answer=${answer:-$best}
        log "asked: where the big files go -> $answer"
        if [[ $answer == "$number" ]]; then
            printf '   %sFolder:%s ' "$BOLD" "$RESET" >&3
            read -r answer <&3 || die "I need an answer." "Nothing was changed."
            log "asked: folder -> $answer"
        elif [[ $answer == 1 ]]; then
            return
        elif [[ $answer =~ ^[0-9]+$ ]] && (( 10#$answer >= 2 && 10#$answer < number )); then
            answer=${drives[10#$answer - 2]}
        fi
        # Anything else can be a folder too.
        STORAGE_WANTED=${answer/#\~/$HOME}
        # First in a subshell, so that a mistake leads back to the question.
        if (choose_storage); then
            choose_storage
            ok "Big files go in $STORAGE" "$(size "$(free_bytes)") free"
            return
        fi
    done
}

# Changes nothing but the new folder. record_storage makes it count.
choose_storage() {
    local folder old_players=${OLD_STORAGE:-$DATA}/players
    storage_present || die "The drive with the players' games isn't there." \
        "It should be at $OLD_STORAGE. Nothing was changed." "connect it, and run this again"
    [[ -n $STORAGE_WANTED ]] || return 0
    if [[ $STORAGE_WANTED == internal ]]; then
        use_storage ""
    else
        # Podman, and its options, can't handle these characters.
        [[ $STORAGE_WANTED == /?* && $STORAGE_WANTED != *[:,\"\\[:cntrl:]]* ]] ||
            die "The folder needs a full path, without : , \" or \\." \
                "Nothing was changed." "a path such as /run/media/deck/NAME"
        [[ -d $STORAGE_WANTED ]] || die "$STORAGE_WANTED doesn't exist." \
            "Nothing was changed." "check that the drive is connected"
        folder=$(realpath "$STORAGE_WANTED")
        [[ $folder == */splitsteam ]] || folder=${folder%/}/splitsteam
        use_storage "$folder"
    fi
    [[ $STORAGE != "$OLD_STORAGE" ]] || return 0
    # We never move saves ourselves.
    folder=${STORAGE:-$DATA}
    [[ ! -d $old_players ]] || die "The players already have saves and games." \
        "They are in $old_players, and I never move those by myself." \
        "mkdir -p '$folder' && podman unshare mv '$old_players' '$folder/'   Then run this again"
    [[ -n $STORAGE ]] || return 0
    test_storage
}

# Steam and Podman need links and permissions, which exFAT and NTFS don't have.
test_storage() {
    local test=$STORAGE/.test.$$ works=0
    mkdir -p "$STORAGE" 2>> "$LOG" || die "Can't write to $STORAGE_WANTED." "Nothing was changed."
    if : > "$test" && chmod 600 "$test" && [[ $(stat -c %a "$test") == 600 ]] &&
        chmod 755 "$test" && [[ -x $test ]] && ln -s x "$test.link"
    then
        works=1
    fi 2>> "$LOG"
    rm -f "$test" "$test.link"
    if (( ! works )); then
        rmdir "$STORAGE" 2>/dev/null
        die "This drive can't hold Linux programs." \
            "It must have a Linux file system, such as ext4. Nothing was changed." \
            "another drive. Steam can format an SD card, which erases it"
    fi
    : > "$STORAGE/$STORAGE_MARKER"
    printf '%s\n' "$STORAGE" >> "$STATE/drives"  # for uninstalling, if this install fails
}

# Part of switching versions: everything that can fail has already worked.
record_storage() {
    [[ $STORAGE != "$OLD_STORAGE" ]] || return 0
    if [[ -n $STORAGE ]]; then
        link "$STORAGE" "$STORAGE_LINK" || die "Can't record where the big files are."
    else
        rm -f "$STORAGE_LINK"
    fi
    ok "Big files are now in ${STORAGE:-$DATA}"
}

# After switching: the image that was used until now.
clean_old_storage() {
    local now=$STORAGE
    [[ $now != "$OLD_STORAGE" ]] || return 0
    use_storage "$OLD_STORAGE"
    # Nothing is there after a first install.
    if have_image "$IMAGE" || [[ -n $PREVIOUS ]]; then
        for_each_podman uninstall_images
    fi
    remove_storage
    use_storage "$now"
    OLD_STORAGE=$now
}

# Drives that were chosen for an install that failed. Players are never on those.
remove_tried_drives() {
    local drive
    [[ -e $STATE/drives ]] || return 0
    while IFS= read -r drive; do
        [[ $drive != "$STORAGE" && $drive == */splitsteam && -e $drive/$STORAGE_MARKER ]] || continue
        if [[ -d $drive/players ]]; then
            LEFT+=("Players on another drive: $drive")
            continue
        fi
        STORAGE=$drive remove_storage < /dev/null  # it must not read our list
        [[ ! -e $drive ]] || LEFT+=("Files that aren't ours: $drive")
    done < "$STATE/drives"
}

# Removes only what is ours, and leaves the players' data.
remove_storage() {
    [[ -n $STORAGE && -e $STORAGE/$STORAGE_MARKER ]] || return 0
    # From the normal storage, because ours must not be in use.
    in_namespace rm -rf "${STORAGE:?}/containers" "${STORAGE:?}/own-containers" >> "$LOG" 2>&1 9>&-
    rm -f "${STORAGE:?}/$STORAGE_MARKER"
    rmdir "$STORAGE" 2>/dev/null
}

# --- Releases ---------------------------------------------------------------

# One for testing, such as 0.14.0-test.1, is only for who asks for exactly that.
valid_version() { [[ $1 =~ ^[0-9]+\.[0-9]+\.[0-9]+(-test\.[0-9]+)?$ ]]; }
valid_image() { [[ $1 =~ ^[a-z0-9./:_-]+@sha256:[0-9a-f]{64}$ ]]; }
# Podman would make folders where a missing drive should be.
have_image() { storage_present && "${PODMAN[@]}" image exists "$1" 2>/dev/null 9>&-; }

# field FILE KEY: read one value from a release.txt. Never sourced as code.
field() { sed -n "s/^$2=//p" "$1" 2>/dev/null | head -n 1; }

# Sets DOWNLOAD_SIZE. Podman only downloads the layers that it doesn't have, and
# we know it has those of the installed release. Early releases don't list them.
measure_download() {
    local layer layers had=""
    DOWNLOAD_SIZE=$IMAGE_SIZE
    layers=$(field "$1" image_layers)
    [[ $layers, =~ ^(sha256:[0-9a-f]{64}:[0-9]{1,15},)+$ ]] || return 0
    [[ -n $CURRENT && $CURRENT != "$NEW" ]] || return 0
    if have_image "$(field "$RELEASES/$CURRENT/release.txt" image)"; then
        had=$(field "$RELEASES/$CURRENT/release.txt" image_layers)
    fi
    DOWNLOAD_SIZE=0
    for layer in ${layers//,/ }; do
        [[ ,$had, == *",$layer,"* ]] || (( DOWNLOAD_SIZE += 10#${layer##*:} ))
    done
}

linked_version() {
    local target
    target=$(readlink "$DATA/$1") || return 0
    target=${target#releases/}
    if valid_version "$target" && [[ -d $RELEASES/$target ]]; then
        printf '%s' "$target"
    fi
}

read_installed() {
    CURRENT=$(linked_version current)
    PREVIOUS=$(linked_version previous)
    [[ -z $CURRENT ]] || read_podman "$RELEASES/$CURRENT/release.txt"
    OWN=$DATA/podman/${PODMAN_ID:-none}/podman
    # Left by an install that failed. Then it's needed for uninstalling.
    [[ -x $OWN ]] || OWN=$(find "$DATA/podman" -mindepth 2 -maxdepth 2 -name podman -type f 2>/dev/null |
        head -n 1)
    OWN=${OWN:-$DATA/podman/none/podman}
    choose_engine
    read_storage
}

# link TARGET PATH: replace a symlink in one step.
link() {
    local new
    new=$(dirname "$2")/.splitsteam-link.$$
    ln -sfn "$1" "$new" && mv -Tf "$new" "$2"
}

# A fingerprint of a folder's names, permissions and contents.
fingerprint() {
    (
        cd "$1" || exit
        find . -name __pycache__ -prune -o -printf '%y %m %p\n' | LC_ALL=C sort
        find . -name __pycache__ -prune -o -type f -print0 | LC_ALL=C sort -z |
            xargs -0 sha256sum
    ) | sha256sum
}

# download URL FILE LABEL
download() {
    local protocol='=https'
    [[ $BASE_URL == "$REPO_URL" ]] || protocol='=https,http,file'
    spin "$3" curl -fsSL --proto "$protocol" --retry 3 --connect-timeout 20 \
        --output "$2" "$1"
}

make_tmp() {
    [[ -n $TMP ]] || TMP=$(mktemp -d) || die "Can't create a temporary folder."
}

# Fails if we can't reach it. Then NEW is empty.
find_release() {
    local url
    make_tmp
    if [[ -n $VERSION_WANTED ]]; then
        url=$BASE_URL/releases/download/v$VERSION_WANTED/release.txt
    else
        url=$BASE_URL/releases/latest/download/release.txt
    fi
    download "$url" "$TMP/release.txt" "Looking for releases" || return 1

    NEW=$(field "$TMP/release.txt" version)
    IMAGE=$(field "$TMP/release.txt" image)
    IMAGE_SIZE=$(field "$TMP/release.txt" image_size)
    ARCHIVE_SIZE=$(field "$TMP/release.txt" archive_size)
    if ! valid_version "$NEW" || [[ -n $VERSION_WANTED && $NEW != "$VERSION_WANTED" ]] ||
        ! valid_image "$IMAGE" ||
        ! [[ $IMAGE_SIZE =~ ^[0-9]+$ && $ARCHIVE_SIZE =~ ^[0-9]+$ ]]
    then
        die "The release information is damaged." "Nothing was changed." "again later"
    fi
    measure_download "$TMP/release.txt"
    read_podman "$TMP/release.txt"
}

show_notes() {
    local line
    while IFS= read -r line; do
        note "• $line"
    done < <(sed -n 's/^note=//p' "$TMP/release.txt")
}

# Something of ours, without a version that works.
leftovers() {
    [[ -d $DATA || -e $BROKER || -e $SOCKET_UNIT || -e $SERVICE_UNIT || -e $UINPUT_RULE || -e $SANDBOX_RULE ]]
}

# newer A B. 0.14.0-test.1 comes before 0.14.0: sort puts a ~ before the end of a line.
newer() {
    local both
    both=$(printf '%s\n' "$1" "$2" | tr - '~')
    [[ $1 != "$2" && $(sort -V <<< "$both" | tail -n 1) == "$(head -n 1 <<< "$both")" ]]
}

# Sets ACTION, and FORCE for a reinstall. Exits if there is nothing to do.
choose_what_to_do() {
    local answer="" item best=1 menu=()
    if [[ -z $CURRENT ]]; then
        title 📦 "Install SplitSteam${NEW:+ $NEW}"
    elif [[ -z $NEW ]]; then
        title 📦 "SplitSteam $CURRENT is installed"
    elif [[ $CURRENT == "$NEW" ]]; then
        title 📦 "SplitSteam $CURRENT is already installed"
        # Repair changes nothing if all is well.
        if (( ! TTY && ! YES )); then
            note "Nothing to do. Add --yes to check and repair it."
            exit 0
        fi
    else
        if newer "$NEW" "$CURRENT"; then
            title 📦 "Update available   $CURRENT → $NEW"
        else
            title 📦 "Go back to an older version   $CURRENT → $NEW"
        fi
        show_notes
    fi
    (( TTY && ! YES )) || return 0

    # Also on a clean PC: an install that failed can leave things that we don't see.
    [[ -n $CURRENT ]] || ! leftovers || note "Something from an earlier SplitSteam is still here."
    # Each is "action:what it says".
    if [[ -z $NEW ]]; then
        warn "Can't look for new versions. Check your connection."
    elif [[ -z $CURRENT ]] && leftovers; then
        menu+=("install:Install, and keep what is there")
    elif [[ -z $CURRENT ]]; then
        menu+=("install:Install")
    elif [[ $CURRENT == "$NEW" ]]; then
        menu+=("repair:Repair: fix whatever is missing or changed"
            "reinstall:Reinstall: do every step again")
    else
        menu+=("update:Change to $NEW  $DIM$(size "$((DOWNLOAD_SIZE + ARCHIVE_SIZE + $(podman_there && echo 0 || echo "$PODMAN_SIZE")))") to download$RESET")
    fi
    [[ -z $PREVIOUS || $PREVIOUS == "$CURRENT" || $PREVIOUS == "$NEW" ]] ||
        menu+=("rollback:Go back to $PREVIOUS, the version from before")
    if [[ -n $CURRENT ]] || leftovers; then
        menu+=("uninstall:Uninstall: remove everything, also the players and their games")
    else
        menu+=("uninstall:Uninstall: remove what an earlier try may have left")
    fi
    menu+=("exit:Exit")
    # Enter never deletes anything, and only changes something if there is news.
    [[ -n $NEW && $CURRENT != "$NEW" ]] || best=${#menu[@]}
    say
    for item in "${!menu[@]}"; do
        note "$BOLD$(( item + 1 ))$RESET  ${menu[item]#*:}"
    done
    until [[ $answer =~ ^[0-9]{1,2}$ ]] && (( 10#$answer >= 1 && 10#$answer <= ${#menu[@]} )); do
        printf '\n   %sWhat would you like to do?%s [%s] ' "$BOLD" "$RESET" "$best" >&3
        read -r answer <&3 || answer=${#menu[@]}
        answer=${answer:-$best}
    done
    answer=${menu[10#$answer - 1]%%:*}
    log "asked: what to do -> $answer"
    case $answer in
        update|repair) ASKED=1 ;;
        reinstall) ASKED=1 FORCE=1 ;;
        rollback|uninstall) ACTION=$answer ;;
        exit) note "Nothing was changed."; exit 0 ;;
    esac
}

# Room for the image if we don't have it: unpacked, and once more for the copy that
# prepare_image makes.
space_needed() {
    local need=1000000000
    if (( FORCE )) || ! have_image "$IMAGE"; then
        (( need += 3 * DOWNLOAD_SIZE + 3 * IMAGE_SIZE ))
    fi
    printf '%s' "$need"
}

show_plan() {
    local question="Install now?"
    say
    note "${BOLD}Download$RESET  SplitSteam, $(size "$ARCHIVE_SIZE")  ${DIM}to $DATA$RESET"
    if [[ -n $PODMAN_ID ]] && ! podman_there; then
        note "${BOLD}Download$RESET  Podman $PODMAN_VERSION, $(size "$PODMAN_SIZE")  ${DIM}only for SplitSteam$RESET"
    fi
    if (( FORCE )) || ! have_image "$IMAGE"; then
        note "${BOLD}Download$RESET  player image, $(size "$DOWNLOAD_SIZE")  ${DIM}Arch Linux, Gamescope and Steam$RESET"
        [[ -z $STORAGE ]] || note "          ${DIM}to $STORAGE$RESET"
        note "          It stays inside Podman and adds no packages to your system."
    fi
    if (( FORCE )) || ! broker_unchanged; then
        note "${BOLD}sudo$RESET      controller service  ${DIM}gives each player their own controller$RESET"
        note "          $DIM$BROKER$RESET"
        note "          $DIM$UNITS/splitsteam-broker.*$RESET"
        [[ -z $KEEP_LIST ]] || note "          $DIM$KEEP_LIST$RESET"
        check_password
    fi
    if ! uinput_ready; then
        note "${BOLD}sudo$RESET      a rule for /dev/uinput  ${DIM}lets the players' Steam make controllers$RESET"
        note "          $DIM$UINPUT_RULE$RESET"
    fi
    if ! sandboxes_ready; then
        note "${BOLD}sudo$RESET      a rule for AppArmor  ${DIM}lets SplitSteam's Podman make containers$RESET"
        note "          $DIM$SANDBOX_RULE$RESET"
    fi
    check_space

    (( ! ASKED )) && [[ $CURRENT != "$NEW" ]] || return 0
    [[ -z $CURRENT ]] || question="Update now?"
    if ! confirm "$question" Y; then
        note "Nothing was changed."
        exit 0
    fi
}

check_space() {
    local need free try drive
    need=$(space_needed)
    free=$(free_bytes)
    if (( free < need )); then
        try="free some space"
        drive=$(find_drives | head -n 1)
        [[ -z $drive || -n $STORAGE || -n $CURRENT ]] ||
            try="another drive. Add this at the end: -s -- --storage '$drive'"
        die "Not enough disk space." \
            "This needs about $(size "$need"), and $(size "$free") is free." "$try"
    fi
}

# Download, check and unpack the release beside the others.
stage_release() {
    local archive=splitsteam-$NEW.tar.gz expected actual
    local url=$BASE_URL/releases/download/v$NEW
    title 🚀 "Installing"
    if ! download "$url/SHA256SUMS" "$TMP/SHA256SUMS" "Downloading checksums" ||
        ! download "$url/$archive" "$TMP/$archive" "Downloading SplitSteam $NEW"
    then
        die "The download failed." "Nothing was changed." "again in a moment"
    fi

    expected=$(awk -v name="$archive" '$2 == name { print $1 }' "$TMP/SHA256SUMS")
    actual=$(sha256sum "$TMP/$archive" | awk '{ print $1 }')
    [[ -n $expected && $expected == "$actual" ]] ||
        die "The download doesn't match its checksum." \
            "It is damaged or was tampered with. Nothing was changed." "again in a moment"
    ok "Downloaded and verified"

    mkdir -p "$RELEASES" && STAGED=$(mktemp -d "$RELEASES/.staged.XXXXXX") ||
        die "Can't write to $RELEASES."
    chmod 755 "$STAGED"
    tar -xzpf "$TMP/$archive" -C "$STAGED" --strip-components=1 --no-same-owner \
        2>> "$LOG" || die "The release could not be unpacked." "Nothing was changed."
    [[ $(< "$STAGED/VERSION") == "$NEW" &&
        $(field "$STAGED/release.txt" image) == "$IMAGE" ]] ||
        die "The release contents don't match its version." "Nothing was changed."
}

# Our own Podman, which most releases share. Also if the PC has one, so that the user can
# choose. Nothing uses it before the release that it belongs to is current.
stage_podman() {
    local file=podman-$PODMAN_VERSION-x86_64.tar.gz target=$DATA/podman/$PODMAN_ID
    [[ -n $PODMAN_ID ]] || return 0
    OWN=$target/podman
    use_storage "$STORAGE"
    # Not its exit status: a PC can forbid what we don't use.
    (( ! FORCE )) && "$OWN" --version >> "$LOG" 2>&1 9>&- && return
    make_tmp
    download "$BASE_URL/releases/download/v$NEW/$file" "$TMP/$file" "Downloading Podman $PODMAN_VERSION" ||
        die "The download of Podman failed." "Nothing was switched." "again in a moment"
    [[ $(sha256sum "$TMP/$file" | awk '{ print $1 }') == "$PODMAN_ID" ]] ||
        die "The download of Podman doesn't match its checksum." \
            "It is damaged or was tampered with. Nothing was switched." "again in a moment"
    mkdir -p "$DATA/podman" && PODMAN_STAGED=$(mktemp -d "$DATA/podman/.staged.XXXXXX") ||
        die "Can't write to $DATA/podman."
    chmod 755 "$PODMAN_STAGED"
    tar -xzpf "$TMP/$file" -C "$PODMAN_STAGED" --strip-components=1 --no-same-owner 2>> "$LOG" ||
        die "Podman could not be unpacked." "Nothing was switched."
    rm -f "${TMP:?}/$file"
    rm -rf "${target:?}"
    mv -T "$PODMAN_STAGED" "$target" || die "Podman could not be put in place."
    PODMAN_STAGED=""
    ok "Podman $PODMAN_VERSION is there" "only for SplitSteam"
}

# Before the first container.
prepare_podman() {
    stage_podman
    [[ $ENGINE == own ]] || return 0
    install_sandbox_rule
    check_user_ids
}

# Move the unpacked release into place. Until it is current, nothing uses it.
settle_release() {
    local target=$RELEASES/$NEW
    if [[ -d $target && $(fingerprint "$target") == "$(fingerprint "$STAGED")" ]]; then
        rm -rf "${STAGED:?}"
    else
        # An installed release is only ever replaced if it was damaged.
        trap '' INT TERM HUP
        rm -rf "${target:?}"
        mv -T "$STAGED" "$target" || die "The release could not be put in place."
        trap interrupted INT TERM HUP
    fi
    STAGED=""
}

# image_failed WHAT_FAILED WHAT_TO_TRY
image_failed() {
    local what=$1 try=$2
    if grep -qi "no space left" <<< "$(tail -n 5 "$LOG")"; then
        what="Not enough disk space for the player image."
        try="free some space first. $(size "$(free_bytes)") is free now"
    fi
    die "$what" "Nothing was switched, so any previous version still works." "$try"
}

# get_image RELEASE: download and prepare its player image.
get_image() {
    open_drives "$1"
    pull_image
    close_drives
}

pull_image() {
    if (( ! FORCE )) && have_image "$IMAGE"; then
        prepare_image
        return
    fi
    local coffee="" pull=("${PODMAN[@]}" pull)
    if [[ -n $STORAGE ]]; then
        # Podman writes a download there first, and the other disk may be full.
        mkdir -p "$STORAGE/containers/tmp"
        pull=(env TMPDIR="$STORAGE/containers/tmp" "${pull[@]}")
    fi
    (( DOWNLOAD_SIZE < 100000000 )) || coffee=" Time for a coffee."
    (( FANCY )) || note "Downloading the player image, $(size "$DOWNLOAD_SIZE")"
    spin "Downloading the player image, $(size "$DOWNLOAD_SIZE").$coffee" \
        "${pull[@]}" --quiet "$IMAGE" ||
        image_failed "The player image could not be downloaded." "again in a moment"
    ok "Player image downloaded"
    prepare_image
}

# The first container with our user IDs makes Podman copy the whole image, with other
# owners. That can take minutes, so do it here and not when someone wants to play.
# The IDs are the same as in session.py and lobby.py.
prepare_image() {
    (( FANCY )) || note "Preparing the player image"
    spin "Preparing the player image. This can take a few minutes." \
        "${PODMAN[@]}" run --rm --pull=never --network none --userns keep-id:uid=1000,gid=1000 \
        --security-opt label=disable --entrypoint /bin/true "$IMAGE" ||
        image_failed "The player image doesn't start." "again, or read the log"
    # Steam puts each game in a sandbox. Ubuntu and others can forbid that. As in session.py.
    "${PODMAN[@]}" run --rm --pull=never --network none --userns keep-id:uid=1000,gid=1000 \
        --security-opt seccomp=unconfined --security-opt unmask=ALL --security-opt label=disable \
        --entrypoint /usr/bin/unshare "$IMAGE" --user --map-root-user --mount true >> "$LOG" 2>&1 9>&- ||
        warn "This system may not let Steam start games: it forbids sandboxes in containers."
    ok "Player image is ready"
}

activate() {
    if [[ -n $CURRENT && $CURRENT != "$NEW" ]]; then
        link "releases/$CURRENT" "$DATA/previous" || die "Can't record the previous version."
        PREVIOUS=$CURRENT
    fi
    record_storage
    link "releases/$NEW" "$DATA/current" || die "Can't switch to the new version."
    CURRENT=$NEW
    if [[ $(readlink "$COMMAND") != "$COMMAND_TARGET" ]]; then
        [[ ! -e $COMMAND || -L $COMMAND ]] ||
            die "$COMMAND exists and isn't ours." "" "move it away and run this again"
        mkdir -p "$(dirname "$COMMAND")"
        link "$COMMAND_TARGET" "$COMMAND" || die "Can't create $COMMAND."
    fi
    ok "SplitSteam $NEW is ready"
    clean_old_storage
}

# Keep the current and previous releases only.
remove_image() { "${PODMAN[@]}" rmi --ignore "$1" >> "$LOG" 2>&1 9>&-; }

remove_old_releases() {
    local folder version image id
    for folder in "$RELEASES"/*; do
        version=$(basename "$folder")
        valid_version "$version" || continue
        [[ $version != "$CURRENT" && $version != "$PREVIOUS" ]] || continue
        image=$(field "$folder/release.txt" image)
        rm -rf "${RELEASES:?}/${version:?}"
        if valid_image "$image" && ! grep -qsxF "image=$image" "$RELEASES"/*/release.txt; then
            for_each_podman remove_image "$image"
        fi
        log "removed release $version"
    done
    for folder in "$DATA"/podman/*/; do
        id=$(basename "$folder")
        [[ $id =~ ^[0-9a-f]{64}$ ]] && ! grep -qsxF "podman_id=$id" "$RELEASES"/*/release.txt || continue
        rm -rf "${DATA:?}/podman/${id:?}"
        log "removed Podman $id"
    done
}

# --- Broker -----------------------------------------------------------------

# A new Steam Deck has no password, and then sudo refuses everything.
check_password() {
    [[ $OS == steamos ]] || return 0
    ! sudo -n true 2>/dev/null 9>&- || return 0
    case $(passwd -S 2>/dev/null | awk '{ print $2 }') in
        NP|L|LK) die "You have no password yet, and this needs one." \
            "Nothing was changed." "set one by running: passwd   Then run this again" ;;
    esac
}

# render_broker RELEASE OUTPUT: fill in a release's unit templates.
render_broker() {
    local unit
    mkdir -p "$2" && cp "$1/broker/broker.py" "$2/" || return 1
    for unit in splitsteam-broker.socket splitsteam-broker.service; do
        sed "s/@UID@/$(id -u)/g; s|/usr/local/lib/splitsteam|$BROKER_HOME|g" \
            "$1/broker/$unit.in" > "$2/$unit" || return 1
    done
    # SteamOS itself keeps the units, and every keep list.
    [[ -z $KEEP_LIST ]] ||
        printf '# Installed by splitsteam.\n%s\n' "$BROKER_HOME/**" > "$2/keep.conf"
}

same_file() { [[ -r $1 && -r $2 && $(sha256sum < "$1") == "$(sha256sum < "$2")" ]]; }

# broker_matches RENDERED: is exactly this installed and enabled?
broker_matches() {
    same_file "$1/broker.py" "$BROKER" &&
        same_file "$1/splitsteam-broker.socket" "$SOCKET_UNIT" &&
        same_file "$1/splitsteam-broker.service" "$SERVICE_UNIT" &&
        { [[ -z $KEEP_LIST ]] || same_file "$1/keep.conf" "$KEEP_LIST"; } &&
        systemctl is-enabled --quiet splitsteam-broker.socket 2>/dev/null &&
        systemctl is-active --quiet splitsteam-broker.socket 2>/dev/null
}

# The join screen has no terminal, so it gives sudo a program that asks for the password.
as_root() {
    if (( ! TTY )) && [[ -n ${SUDO_ASKPASS:-} ]]; then
        sudo -A "$@"
    else
        sudo "$@"
    fi
}

# Before downloading: will the new release leave the broker alone?
broker_unchanged() {
    local id
    [[ -n $CURRENT ]] || return 1
    id=$(field "$TMP/release.txt" broker_id)
    [[ -n $id && $id == "$(field "$RELEASES/$CURRENT/release.txt" broker_id)" ]] &&
        render_broker "$RELEASES/$CURRENT" "$TMP/current-broker" 2>> "$LOG" &&
        broker_matches "$TMP/current-broker"
}

copy_broker() {
    # `install` makes new root-owned files; root never runs code from the home.
    as_root install -d -m 0755 "$BROKER_DIR" "$UNITS" &&
        as_root install -m 0755 "$1/broker.py" "$BROKER" &&
        as_root install -m 0644 "$1/splitsteam-broker.socket" "$SOCKET_UNIT" &&
        as_root install -m 0644 "$1/splitsteam-broker.service" "$SERVICE_UNIT" || return 1
    if [[ -n $KEEP_LIST ]]; then
        as_root install -D -m 0644 "$1/keep.conf" "$KEEP_LIST" || return 1
    fi
    if command -v restorecon >/dev/null; then
        # /usr/local is a symlink on Bazzite.
        as_root restorecon -R "$(realpath "$BROKER_DIR")" "$SOCKET_UNIT" "$SERVICE_UNIT" ||
            return 1
    fi
    as_root systemctl daemon-reload || return 1
    # Fails harmlessly on a first install. The next line and the check matter.
    as_root systemctl stop splitsteam-broker.socket splitsteam-broker.service
    as_root systemctl enable --now splitsteam-broker.socket && broker_matches "$1"
}

# Steam Input makes its controllers through /dev/uinput. Steam's package lets the user do
# that. Without Steam on the PC, we have to. SteamOS always has it.
uinput_ready() { [[ -w $UINPUT || $OS == steamos ]]; }

allow_uinput() {
    printf '%s\n' '# Installed by splitsteam. Lets whoever sits at the PC make virtual controllers.' \
        'KERNEL=="uinput", SUBSYSTEM=="misc", OPTIONS+="static_node=uinput", TAG+="uaccess"' \
        > "$TMP/uinput.rules" &&
        as_root install -D -m 0644 "$TMP/uinput.rules" "$UINPUT_RULE" || return 1
    ! command -v restorecon >/dev/null || as_root restorecon "$UINPUT_RULE"
    as_root modprobe uinput  # fails if it's part of the kernel, and then it's there
    as_root udevadm control --reload &&
        as_root udevadm trigger --settle --subsystem-match=misc --sysname-match=uinput
}

install_uinput_rule() {
    ! uinput_ready || return 0
    as_root -v 9>&- || die "No permission to add the rule for /dev/uinput." \
        "Nothing was switched, so any previous version still works." "again in a terminal"
    allow_uinput >> "$LOG" 2>&1 9>&- || die "The rule for /dev/uinput could not be installed." \
        "Nothing was switched, so any previous version still works."
    if uinput_ready; then
        ok "The players' Steam can make controllers"
    else
        warn "Restart the PC before you play. Steam can't make controllers before that."
    fi
}

# Ubuntu only lets programs that it knows make sandboxes. It knows the Podman of its own
# package, but not ours.
# AppArmor's * alone misses names of two characters. Ours are checksums, so this is exact too.
render_sandbox_rule() {
    printf '%s\n' "# Installed by splitsteam. Lets its own Podman make containers." \
        'abi <abi/4.0>,' 'include <tunables/global>' '' \
        "profile splitsteam-podman \"$(realpath -m "$DATA")/podman/[0-9a-f]*/bin/{podman,crun}\" flags=(unconfined) {" \
        '  userns,' '}' > "$1"
}

sandboxes_ready() {
    [[ $ENGINE == own && -r $SANDBOX_LIMIT && $(< "$SANDBOX_LIMIT") == 1 ]] || return 0
    make_tmp
    render_sandbox_rule "$TMP/sandbox" && same_file "$TMP/sandbox" "$SANDBOX_RULE"
}

install_sandbox_rule() {
    ! sandboxes_ready || return 0
    as_root -v 9>&- || die "No permission to add the rule for AppArmor." \
        "Nothing was switched, so any previous version still works." "again in a terminal"
    { as_root install -D -m 0644 "$TMP/sandbox" "$SANDBOX_RULE" &&
        as_root apparmor_parser --replace "$SANDBOX_RULE"; } >> "$LOG" 2>&1 9>&- ||
        die "The rule for AppArmor could not be installed." \
            "Nothing was switched, so any previous version still works."
    ok "SplitSteam's Podman may make containers"
}

# install_broker RELEASE
install_broker() {
    render_broker "$1" "$TMP/new-broker" || die "The controller service is incomplete."
    if (( ! FORCE )) && broker_matches "$TMP/new-broker"; then
        ok "Controller service is up to date"
        return
    fi
    title 🔐 "Installing the controller service"
    note "It gives each player only their own controller. This needs your password."
    as_root -v 9>&- || die "No permission to install the controller service." \
        "Nothing was switched, so any previous version still works." \
        "again in a terminal, with an account that can use sudo"
    if copy_broker "$TMP/new-broker" >> "$LOG" 2>&1 9>&-; then
        ok "Controller service installed"
        return
    fi
    if [[ -n $CURRENT && $RELEASES/$CURRENT != "$1" ]] &&
        render_broker "$RELEASES/$CURRENT" "$TMP/old-broker" 2>> "$LOG" &&
        copy_broker "$TMP/old-broker" >> "$LOG" 2>&1 9>&-
    then
        die "The controller service could not be installed." \
            "The old one was put back, and SplitSteam $CURRENT still works."
    fi
    die "The controller service could not be installed." \
        "SplitSteam won't work until this is fixed." "again, or read the log"
}

# --- Actions ----------------------------------------------------------------

take_lock() {
    mkdir -p "$STATE" || die "Can't write to $STATE."
    local lent=${SPLITSTEAM_LOCK_FD:-}
    if [[ $lent =~ ^[0-9]+$ && /proc/self/fd/$lent -ef $STATE/lock ]]; then
        # An update from the join screen: that session holds the lock, and waits.
        LENT=1
        if [[ $lent != 9 ]]; then
            exec 9>&"$lent" {lent}>&-
        fi
    else
        lent=""
        # Append, so that a running session's process ID survives.
        exec 9>> "$STATE/lock"
    fi
    command -v flock >/dev/null || return 0  # check_dependencies reports it
    flock -n 9 || die "SplitSteam is running, or another install is." \
        "Continuing would interrupt your game." "splitsteam stop"
    [[ -n $lent ]] || : > "$STATE/lock"
    # Left over if an install was killed.
    rm -rf "${RELEASES:?}"/.staged.* "${DATA:?}"/podman/.staged.*
}

install_or_update() {
    find_release
    choose_what_to_do
    case $ACTION in
        rollback) rollback; return ;;
        uninstall) uninstall; return ;;
    esac
    check_system
    [[ -n $NEW ]] || find_release ||
        die "Can't find ${VERSION_WANTED:-the latest} release online." \
            "Nothing was changed." "check your connection, and $REPO_URL/releases"
    [[ $ENGINE == pc || -n $PODMAN_ID ]] || die "SplitSteam $NEW needs Podman 4.3 or newer." \
        "This PC has none, and that version doesn't bring one. Nothing was changed."
    ask_storage
    show_plan
    stage_release
    prepare_podman
    get_image "$STAGED"
    settle_release
    install_broker "$RELEASES/$NEW"
    install_uinput_rule
    activate
    "$COMMAND" add-to-menu >> "$LOG" 2>&1 9>&- || warn "SplitSteam couldn't be added to your menu."
    remove_old_releases
    (( ! STEAM )) || offer_steam
    offer_settings

    title ✅ "Done!"
    note "1. Connect the controllers."
    note "2. Start SplitSteam from your Steam library or your menu, or run: ${BOLD}splitsteam play$RESET"
    note "3. Press any button on each controller to join, and choose Start."
    note "${DIM}Something wrong? Run: splitsteam doctor$RESET"
    if ! command -v splitsteam >/dev/null; then
        warn "Your PATH doesn't include ~/.local/bin. Open a new terminal, or use"
        note "  $COMMAND play"
    fi
}

# Exit status: 0 it's there, 3 it can be added, 4 Steam is closed, others: it can't.
steam_status() { "$COMMAND" add-to-steam --check > /dev/null 2>> "$LOG" 9>&-; }

# Newer versions can have new pictures.
add_pictures() {
    "$COMMAND" add-to-steam --pictures 9>&- 2>&1 | sed 's/^/   /' | tee -a "$LOG" || :
}

# Never fatal: SplitSteam also works without it. A no is remembered.
offer_steam() {
    local status=0 answer
    steam_status || status=$?
    (( status )) || add_pictures  # it's there already
    (( status == 3 || status == 4 )) || return 0
    [[ ! -e $STATE/not-in-steam ]] || return 0
    title 📚 "Your Steam library"
    if ! confirm "Add SplitSteam to your Steam library?" Y; then
        : > "$STATE/not-in-steam"
        note "To do it later, run: ${BOLD}splitsteam add-to-steam$RESET"
        return
    fi
    while (( status == 4 && TTY && ! YES )); do
        note "Steam is closed. Open it, and wait until you see your library."
        printf '\n   %sPress Enter when it is open, or type s to skip:%s ' "$BOLD" "$RESET" >&3
        read -r answer <&3 || answer=s
        [[ $answer != [Ss]* ]] || break
        status=0
        steam_status || status=$?
    done
    if (( status == 4 )); then
        note "To do it later, open Steam and run: ${BOLD}splitsteam add-to-steam$RESET"
        return
    fi
    "$COMMAND" add-to-steam 9>&- 2>&1 | sed 's/^/   /' | tee -a "$LOG" ||
        warn "SplitSteam isn't in your Steam library yet."
}

# Not with --yes, which the join screen uses too: nobody asked for a window.
offer_settings() {
    (( TTY && ! YES )) || return 0
    title 🔧 "Your settings"
    note "You don't need any. They are for games in other folders, or to make games faster."
    note "$DIM$CONFIG_DIR/config$RESET"
    if ask "Open the settings now?" N; then
        "$COMMAND" settings <&3 9>&- 2>> "$LOG" | sed 's/^/   /' || :
    else
        note "To do it later, run: ${BOLD}splitsteam settings$RESET"
    fi
}

rollback() {
    title 📦 "Rolling back"
    [[ -n $PREVIOUS && $PREVIOUS != "$CURRENT" ]] ||
        die "There is no previous version to go back to."
    note "$CURRENT → $PREVIOUS"
    if ! confirm "Go back to $PREVIOUS?" Y; then
        note "Nothing was changed."
        exit 0
    fi
    storage_present || die "The drive with the players' games isn't there." \
        "It should be at $OLD_STORAGE. Nothing was changed." "connect it, and run this again"
    [[ -z $STORAGE ]] || grep -q STORAGE_LINK "$RELEASES/$PREVIOUS/install.sh" ||
        die "SplitSteam $PREVIOUS can't use another drive." \
            "The big files are in $STORAGE. Nothing was changed."
    make_tmp
    NEW=$PREVIOUS
    IMAGE=$(field "$RELEASES/$NEW/release.txt" image)
    IMAGE_SIZE=$(field "$RELEASES/$NEW/release.txt" image_size)
    valid_image "$IMAGE" && [[ $IMAGE_SIZE =~ ^[0-9]+$ ]] ||
        die "SplitSteam $NEW is damaged." "Nothing was changed."
    read_podman "$RELEASES/$NEW/release.txt"
    [[ $ENGINE == pc || -n $PODMAN_ID ]] || die "SplitSteam $PREVIOUS can't use its own Podman." \
        "Nothing was changed." "the PC's Podman, if it has one: open Settings on the join screen"
    measure_download "$RELEASES/$NEW/release.txt"
    prepare_podman
    get_image "$RELEASES/$NEW"
    install_broker "$RELEASES/$NEW"
    activate
}

# The installed release, as if it were new.
read_current() {
    [[ -n $CURRENT ]] || die "SplitSteam isn't installed."
    storage_present || die "The drive with the players' games isn't there." \
        "It should be at $OLD_STORAGE. Nothing was changed." "connect it, and run this again"
    NEW=$CURRENT
    IMAGE=$(field "$RELEASES/$NEW/release.txt" image)
    IMAGE_SIZE=$(field "$RELEASES/$NEW/release.txt" image_size)
    valid_image "$IMAGE" && [[ $IMAGE_SIZE =~ ^[0-9]+$ ]] ||
        die "SplitSteam $NEW is damaged." "Nothing was changed."
    DOWNLOAD_SIZE=$IMAGE_SIZE
}

# For the settings on the join screen. The setting changes last, when all else has worked.
switch_podman() {
    title 🔧 "Changing Podman"
    read_current
    choose_engine
    [[ $ENGINE == pc || -n $PODMAN_ID ]] || die "SplitSteam $CURRENT doesn't bring a Podman." \
        "Nothing was changed."
    check_dependencies
    check_podman
    check_space
    if ! have_image "$IMAGE"; then
        note "The player image is needed once more: $(size "$IMAGE_SIZE") to download."
        confirm "Go on?" Y || { note "Nothing was changed."; exit 0; }
    fi
    prepare_podman
    get_image "$RELEASES/$CURRENT"
    "$COMMAND" settings "podman=$PODMAN_WANTED" --write >> "$LOG" 2>&1 9>&- ||
        die "The setting could not be changed." "SplitSteam works as before."
    title ✅ "Done! It counts from the next start."
}

# Of the Podman that isn't used.
remove_unused_image() {
    title 🗑️ "Removing the unused player image"
    read_current
    local used=$ENGINE
    for_each_podman remove_if_not "$used"
}

remove_if_not() { [[ $ENGINE == "$1" ]] || uninstall_images; }

# Removes everything that we ever added. Never covered by --yes, because saves are lost.
uninstall() {
    local answer="" absent="" folder package
    (( TTY )) || die "Uninstalling deletes the players' saves, and there is no terminal to ask you in." \
        "Nothing was changed." "run it in a terminal"
    title 🗑️ "Uninstall SplitSteam${CURRENT:+ $CURRENT}"
    if ! storage_present; then
        warn "The drive with the players and their games isn't there:"
        note "$OLD_STORAGE"
        note "To remove everything, connect it and run this again."
        if ! ask "Uninstall anyway, and leave what's on that drive?" N; then
            note "Nothing was changed."
            exit 0
        fi
        absent=$OLD_STORAGE
        use_storage ""
    fi
    note "This removes everything that SplitSteam added to this PC:"
    note "• ${BOLD}All players$RESET: their Steam logins, saves, settings and downloaded games"
    for folder in "$DATA/players" ${STORAGE:+"$STORAGE/players"}; do
        [[ ! -d $folder ]] || note "  $DIM$folder$RESET"
    done
    note "• The player image, the controller service, the program and its settings"
    note "• SplitSteam in your Steam library"
    note "The PC's own Steam, games and files stay as they are."
    warn "Saves that aren't in Steam Cloud are lost. This can't be undone."
    printf '\n   Type %suninstall%s to do it, or press Enter to stop: ' "$BOLD" "$RESET" >&3
    read -r answer <&3 || answer=""
    log "asked: type uninstall -> $answer"
    if [[ $answer != uninstall ]]; then
        note "Nothing was changed."
        exit 0
    fi
    say
    # If something fails, the rest is still there, so this can be run again.
    uninstall_broker
    remove_from_steam
    # Left over if a session was killed.
    open_drives "$DATA/current"
    close_drives
    for_each_podman uninstall_images
    uninstall_players
    remove_storage
    remove_tried_drives
    [[ -z $STORAGE || ! -e $STORAGE ]] || LEFT+=("Files that aren't ours: $STORAGE")
    [[ -z $absent ]] || LEFT+=("What's on the other drive: $absent")
    [[ $(readlink "$COMMAND") != "$COMMAND_TARGET" ]] || rm -f "${COMMAND:?}"
    rm -f "${MENU_ENTRY:?}"
    rm -rf "${CONFIG_DIR:?}" "${DATA:?}" ||
        die "The program could not be removed completely." "" "look in $DATA"
    ok "Program and settings removed"
    if [[ -s $STATE/packages ]]; then
        find_package_manager
        package=$(sort -u "$STATE/packages" | tr '\n' ' ')
        LEFT+=("Installed for SplitSteam, but maybe used by more: sudo ${PACKAGES_REMOVE[*]:-remove} ${package% }")
    fi
    title ✅ "SplitSteam is uninstalled."
    if (( ${#LEFT[@]} )); then
        note "Still there:"
        for folder in "${LEFT[@]}"; do
            note "• $folder"
        done
    fi
    LOGGING=0
    rm -rf "${STATE:?}"
}

in_steam() {
    grep -qsaF .local/bin/splitsteam "$HOME"/{.local/share/Steam,.steam/debian-installation,.var/app/com.valvesoftware.Steam/.local/share/Steam,snap/steam/common/.local/share/Steam}/userdata/*/config/shortcuts.vdf
}

# Steam only reads its list when it starts, and writes it whenever it likes.
remove_from_steam() {
    local status answer
    in_steam || [[ -e $DATA/steam-artwork.json ]] || return 0
    while true; do
        status=0
        "$COMMAND" remove-from-steam >> "$LOG" 2>&1 9>&- || status=$?
        (( status == 4 )) || break
        note "Steam is open. To take SplitSteam out of your library, close it completely:"
        note "in Steam's own menu, choose Exit."
        printf '\n   %sPress Enter when it is closed, or type s to skip:%s ' "$BOLD" "$RESET" >&3
        read -r answer <&3 || answer=s
        [[ $answer != [Ss]* ]] || break
    done
    if in_steam; then
        LEFT+=("SplitSteam in your Steam library. Remove it there: Manage, then Remove")
    else
        ok "Removed from your Steam library"
    fi
}

uninstall_broker() {
    [[ -e $BROKER || -e $SOCKET_UNIT || -e $SERVICE_UNIT || -e $UINPUT_RULE || -e $SANDBOX_RULE ]] || return 0
    note "Removing the controller service needs your password."
    as_root -v 9>&- || die "No permission to remove the controller service." \
        "Nothing was changed."
    {
        as_root systemctl disable --now splitsteam-broker.socket
        as_root systemctl stop splitsteam-broker.service
        as_root rm -f "${BROKER:?}" "${SOCKET_UNIT:?}" "${SERVICE_UNIT:?}"
        if [[ -e $UINPUT_RULE ]]; then
            as_root rm -f "${UINPUT_RULE:?}"
            as_root udevadm control --reload
        fi
        if [[ -e $SANDBOX_RULE ]]; then
            # It counts until the PC restarts. We still need our Podman for the rest.
            as_root rm -f "${SANDBOX_RULE:?}"
        fi
        [[ -z $KEEP_LIST ]] || as_root rm -f "$KEEP_LIST"
        as_root rmdir "$BROKER_DIR" "$ROOT/run/splitsteam"
        as_root systemctl daemon-reload
    } >> "$LOG" 2>&1 9>&-
    [[ ! -e $BROKER && ! -e $SOCKET_UNIT && ! -e $SERVICE_UNIT ]] ||
        die "The controller service could not be removed."
    ok "Controller service removed"
}

uninstall_images() {
    local image file images=()
    for file in "$RELEASES"/*/release.txt; do
        image=$(field "$file" image)
        ! valid_image "$image" || images+=("$image")
    done
    # Also from an install that failed before its release was in place.
    while read -r image; do
        [[ $image != "$IMAGE_NAME"@* ]] || ! valid_image "$image" || images+=("$image")
    done < <("${PODMAN[@]}" images --format '{{.Repository}}@{{.Digest}}' 2>> "$LOG" 9>&-)
    mapfile -t images < <(printf '%s\n' "${images[@]}" | sort -u | sed '/^$/d')
    "${PODMAN[@]}" rm --force --ignore splitsteam-join splitsteam-kwin splitsteam-p{1..8} >> "$LOG" 2>&1 9>&-
    "${PODMAN[@]}" network rm --force splitsteam >> "$LOG" 2>&1 9>&-
    if [[ $ENGINE == own ]]; then  # nothing else is in there
        in_namespace rm -rf "${STORAGE:-$DATA}/own-containers" >> "$LOG" 2>&1 9>&-
        [[ ! -d ${STORAGE:-$DATA}/own-containers ]] ||
            warn "The player image could not be removed: ${STORAGE:-$DATA}/own-containers"
        ok "Player image of SplitSteam's own Podman removed"
        return
    fi
    if (( ${#images[@]} )) && ! "${PODMAN[@]}" rmi --ignore "${images[@]}" >> "$LOG" 2>&1 9>&-; then
        warn "Podman could not remove the player image. See: podman images"
    else
        ok "Player image removed"
    fi
}

uninstall_players() {
    local players runtime=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
    # Containers can leave files owned by other user IDs, which only Podman's user
    # namespace may remove. It never goes into something that is still mounted.
    for players in "$DATA/players" ${STORAGE:+"$STORAGE/players"}; do
        [[ -d $players ]] || continue
        spin "Deleting the players and their games" \
            in_namespace rm -rf --one-file-system "${players:?}" ||
            rm -rf --one-file-system "${players:?}" 2>> "$LOG" ||  # if Podman is broken
            die "The players could not be deleted completely." \
                "The program itself is still there." "again, or look in $players"
        ok "Players deleted"
    done
    in_namespace rm -rf --one-file-system "$runtime/splitsteam" "$runtime/splitsteam-podman" \
        "$runtime/splitsteam-containers" >> "$LOG" 2>&1 9>&-
    rm -rf "${runtime:?}/splitsteam-podman"  # what that command itself has just used
}

usage() {
    cat <<'END'
SplitSteam installer

  curl -fsSL https://github.com/patriknyblad/splitsteam/releases/latest/download/install.sh \
    | bash -s -- [flags]

  --yes          accept normal prompts; never installs packages on your system
  --version X    install a specific version
  --storage DIR  keep the big files on another drive: the player image, and the
                 players' saves and games. "internal" goes back to your home folder
  --podman WHICH use SplitSteam's own Podman (own), or the one of your PC if it has one
                 (auto). Only changes that setting, and gets what it needs
  --no-steam     don't offer to add SplitSteam to Steam
  --rollback     go back to the previously installed version
  --uninstall    remove everything, also the players and their games; always asks
  --help         show this
END
}

parse_flags() {
    while (( $# )); do
        case $1 in
            --yes) YES=1 ;;
            --version)
                VERSION_WANTED=${2:-}
                VERSION_WANTED=${VERSION_WANTED#v}
                valid_version "$VERSION_WANTED" ||
                    die "--version needs a version number, such as 0.4.0."
                shift
                ;;
            --storage)
                STORAGE_WANTED=${2:-}
                [[ -n $STORAGE_WANTED ]] || die "--storage needs a folder on another drive."
                shift
                ;;
            --podman)
                PODMAN_WANTED=${2:-} ACTION=podman
                [[ $PODMAN_WANTED == own || $PODMAN_WANTED == auto ]] || die "--podman needs own or auto."
                shift
                ;;
            --remove-unused-image) ACTION=unused ;;  # for the join screen
            --no-steam) STEAM=0 ;;
            --rollback) ACTION=rollback ;;
            --uninstall) ACTION=uninstall ;;
            --help) usage; exit 0 ;;
            *) die "Unknown flag: $1" "" "--help" ;;
        esac
        shift
    done
}

main() {
    setup_output
    parse_flags "$@"
    choose_folders
    [[ $(id -u) != 0 ]] || die "Don't run this as root or with sudo." \
        "It asks for your password only when it needs it." "again as your normal user"
    umask 022
    trap cleanup EXIT
    trap interrupted INT TERM HUP
    say
    say "🎮 ${BOLD}SplitSteam$RESET"
    say "   Split screen anything."
    take_lock
    LOGGING=1
    log ""
    log "#### $(date '+%F %T') $ACTION $*"
    read_installed
    case $ACTION in
        install) install_or_update ;;
        rollback) rollback ;;
        uninstall) uninstall ;;
        podman) switch_podman ;;
        unused) remove_unused_image ;;
    esac
}

# Last, and in braces, so that a partial download never runs.
{ main "$@" < /dev/null; exit; }
