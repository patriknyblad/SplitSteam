"""Where everything lives, and the small files we read."""
import os
from pathlib import Path

RELEASE = Path(__file__).resolve().parents[2]
HOME = Path(os.environ["HOME"])
DATA = HOME / ".local/share/splitsteam"
PLAYER_DATA = DATA / "players"
CONFIG = HOME / ".config/splitsteam/config"
STATE = HOME / ".local/state/splitsteam"
LOCK = STATE / "lock"  # held by a running session, and by the installer
BROKER_SOCKET = "/run/splitsteam/broker.sock"
PLAYERS = ("p1", "p2")

# An empty size or refresh rate means: whatever fits the screen.
DEFAULTS = {"layout": "side-by-side", "width": "", "height": "", "refresh": "",
            "gamescope_args": "", "share_games": "yes"}


class Problem(Exception):
    """Something the user should read, without a traceback."""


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
    for key in ("width", "height", "refresh"):
        value = settings[key]
        if value and not (value.isascii() and value.isdigit() and int(value)):
            raise Problem(f"{key} in {path} must be a whole number")
    if settings["share_games"] not in ("yes", "no"):
        raise Problem(f"share_games in {path} must be yes or no")
    return settings


def version():
    return (RELEASE / "VERSION").read_text().strip()


def image():
    """The player image pinned by this release."""
    reference = read_pairs(RELEASE / "release.txt").get("image")
    if not reference:
        raise Problem("this copy has no release.txt, so it has no player image.\n"
                      "Install splitsteam with the one-liner in README.md")
    return reference
