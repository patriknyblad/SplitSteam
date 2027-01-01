"""Where everything lives, and the small files we read."""
import contextlib
import functools
import os
import subprocess
from pathlib import Path

RELEASE = Path(__file__).resolve().parents[2]
HOME = Path(os.environ["HOME"])
DATA = HOME / ".local/share/splitsteam"
STORAGE = DATA / "storage"  # a link to another drive, if the installer was told to use one
PLAYER_DATA = (STORAGE if STORAGE.is_symlink() else DATA) / "players"
CONFIG = HOME / ".config/splitsteam/config"
STATE = HOME / ".local/state/splitsteam"
LOCK = STATE / "lock"  # held by a running session, and by the installer
STORAGE_MARKER = ".splitsteam"
BROKER_SOCKET = "/run/splitsteam/broker.sock"
# A player is a container with its own Steam and saves. The screen it's on can change, and
# so can the number of controllers. The broker has the same list.
PLAYERS = tuple(f"p{number}" for number in range(1, 9))

# An empty size or refresh rate means: whatever fits the screen.
DEFAULTS = {"layout": "side-by-side", "width": "", "height": "", "refresh": "",
            "gamescope_args": "", "share_games": "yes", "folders": ""}
# Where the PC's games and their files usually are. What a PC doesn't have is skipped.
FOLDERS = "~:/run/media:/media:/var/mnt:/mnt:/var/lib/flatpak"
# The player image has its own of these. The second ones also with everything in them.
NEVER_SHARED = ("/", "/home", "/var/home", "/var", "/var/lib", "/tmp")
NEVER_INSIDE = ("/bin", "/boot", "/dev", "/etc", "/home/player", "/lib", "/lib64", "/proc", "/run",
                "/sbin", "/sys", "/usr")


class Problem(Exception):
    """Something the user should read, without a traceback."""


def check_storage():
    """Never create a folder where a drive should be."""
    if STORAGE.is_symlink() and not (STORAGE / STORAGE_MARKER).exists():
        raise Problem(f"the drive with the players' games isn't there: {os.readlink(STORAGE)}\n"
                      "Connect it, and try again")


@functools.cache
def podman_command():
    """Podman, with its images on the chosen drive.

    Podman notices a reboot only once for all storage folders. Whoever comes later
    keeps containers that look like they still run. So the user's own go first.
    """
    if not STORAGE.is_symlink():
        return ("podman",)
    subprocess.run(["podman", "ps", "--quiet"], check=False, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return ("podman", "--root", f"{STORAGE.resolve()}/containers",
            "--runroot", f"{runtime}/splitsteam-containers")


def container(player):
    return f"splitsteam-{player}"


def read_pairs(path):
    """Read a key=value file; ignore blank lines and comments."""
    pairs = {}
    try:
        text = Path(path).read_text()
    except FileNotFoundError:
        return pairs
    for line in text.splitlines():
        key, equals, value = line.partition("=")
        if equals and not line.lstrip().startswith("#"):
            pairs[key.strip()] = value.strip()
    return pairs


def config(path=CONFIG):
    pairs = read_pairs(path)
    pairs.pop("kwin", None)  # until 0.9.2, this could be the one of the PC
    unknown = pairs.keys() - DEFAULTS.keys()
    if unknown:
        raise Problem(f"unknown setting in {path}: {', '.join(sorted(unknown))}")
    settings = {**DEFAULTS, **pairs}
    for key in ("width", "height", "refresh"):
        value = settings[key]
        if value and not (value.isascii() and value.isdigit() and int(value)):
            raise Problem(f"{key} in {path} must be a whole number")
    if settings["share_games"] not in ("yes", "no"):
        raise Problem(f"share_games in {path} must be yes or no")
    for folder in folders(settings):
        if not can_share(folder):
            raise Problem(f"folders in {path} has one that can't be shared: {folder}")
    return settings


def can_share(folder):
    """Whether the players' containers can have this folder without breaking."""
    if not folder.is_absolute() or ".." in folder.parts:
        return False
    for path in {folder, folder.resolve()} - {HOME, HOME.resolve()}:
        drives = Path("/run/media")
        if str(path) in NEVER_SHARED or path != drives and drives not in path.parents and any(
                Path(other) in (path, *path.parents) for other in NEVER_INSIDE):
            return False
    return True


def folders(settings=None):
    """The PC's folders that the players may see."""
    if settings is None:
        try:
            settings = config()
        except (Problem, OSError, ValueError):  # a session says so, but uninstalling must work
            settings = DEFAULTS
    chosen = settings["folders"] or FOLDERS
    return [HOME / name[2:] if name == "~" or name.startswith("~/") else Path(name)
            for name in map(str.strip, chosen.split(":")) if name]


SETTINGS = f"""# SplitSteam's settings. You don't need any of them.
#
# Each line is name=value. To turn one on, remove the # in front of it. Explanations have
# a # and a space. Changes count the next time you start SplitSteam.
#
# More about each one, with examples:
# https://github.com/patriknyblad/splitsteam/blob/main/docs/SETTINGS.md


# ---- Your games ----

# The PC's folders that the players can see, with a : between them. ~ is your home folder.
# Add yours if your games are somewhere else. The players see each folder at the same place,
# and what they change is only for them. Steam libraries are recognised. What isn't there is
# skipped. This is what is used if you change nothing:
#folders={FOLDERS}
#
# Everything in your home folder, and two more folders:
#folders=~:/data/roms:/data/SteamLibrary
#
# Only some emulators, and nothing else:
#folders=~/Emulation:~/Applications

# no: the players see nothing of this PC, and download their games themselves.
#share_games=no


# ---- Speed ----

# What each player's games run at. Lower is faster, and is made larger to fill their part of
# the screen. Without these, it's as large as that part. Use the same shape as the part has.
#width=960
#height=1080

# The most pictures per second for each player. Without it: what your screen does.
#refresh=60


# ---- The screen ----

# How the screen is split, until you choose something else on the join screen:
# side-by-side, top-bottom, or columns and rows, such as 2x2.
#layout=top-bottom


# ---- For experts ----

# More options for Gamescope, which shows each player's picture. A wrong one keeps the
# players from starting. This one makes a smaller picture look sharper:
#gamescope_args=-F fsr --sharpness 5
"""


def write_settings():
    """So that people can see what there is to change. Never touches a file that is there."""
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(FileExistsError), open(CONFIG, "x") as file:
        file.write(SETTINGS)


def version():
    return (RELEASE / "VERSION").read_text().strip()


def image():
    """The player image pinned by this release."""
    reference = read_pairs(RELEASE / "release.txt").get("image")
    if not reference:
        raise Problem("this copy has no release.txt, so it has no player image.\n"
                      "Install SplitSteam with the one-liner in README.md")
    return reference
