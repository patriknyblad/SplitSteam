"""Where everything lives, and the small files we read."""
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
            "gamescope_args": "", "share_games": "yes", "kwin": "own"}

# What "play --kwin" chose. In the environment, because SplitSteam can start itself again.
KWIN_CHOICE = "SPLITSTEAM_USE_KWIN"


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
    unknown = pairs.keys() - DEFAULTS.keys()
    if unknown:
        raise Problem(f"unknown setting in {path}: {', '.join(sorted(unknown))}")
    settings = {**DEFAULTS, **pairs}
    settings["kwin"] = os.environ.get(KWIN_CHOICE) or settings["kwin"]
    for key in ("width", "height", "refresh"):
        value = settings[key]
        if value and not (value.isascii() and value.isdigit() and int(value)):
            raise Problem(f"{key} in {path} must be a whole number")
    if settings["share_games"] not in ("yes", "no"):
        raise Problem(f"share_games in {path} must be yes or no")
    if settings["kwin"] not in ("pc", "own"):
        raise Problem(f"kwin in {path} must be pc or own")
    return settings


def version():
    return (RELEASE / "VERSION").read_text().strip()


def image():
    """The player image pinned by this release."""
    reference = read_pairs(RELEASE / "release.txt").get("image")
    if not reference:
        raise Problem("this copy has no release.txt, so it has no player image.\n"
                      "Install SplitSteam with the one-liner in README.md")
    return reference
