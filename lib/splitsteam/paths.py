"""Where everything lives, and the small files we read."""
import contextlib
import functools
import os
import re
import shutil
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

OLDEST_PODMAN = (4, 3)

# An empty size or refresh rate means: whatever fits the screen.
DEFAULTS = {"layout": "side-by-side", "width": "", "height": "", "refresh": "",
            "gamescope_args": "", "share_games": "yes", "folders": "", "podman": "auto",
            "gyro": "no"}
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
def pc_podman():
    """The version of the PC's Podman, or None if it has none that we can use."""
    if not shutil.which("podman"):
        return None
    try:
        done = subprocess.run(["podman", "--version"], check=False, timeout=20,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.search(r"(\d+)\.(\d+)\S*\s*$", done.stdout)
    if not found or (int(found[1]), int(found[2])) < OLDEST_PODMAN:
        return None
    return found[0].strip()


def own_podman():
    """Ours, which comes with this release: (version, program). None if it isn't there."""
    release = read_pairs(RELEASE / "release.txt")
    program = DATA / "podman" / release.get("podman_id", "-") / "podman"
    return (release["podman"], str(program)) if program.exists() else None


@functools.cache
def podman_kind():
    """Which Podman we use: "pc" or "own". install.sh decides the same way."""
    if read_pairs(CONFIG).get("podman") == "own" or not pc_podman():
        return "own"
    return "pc"


def podman_program():
    """What to start, as a full path. None if there is no Podman at all."""
    if podman_kind() == "own":
        own = own_podman()
        return own and own[1]
    return shutil.which("podman")


def image_folder(kind):
    """Where that Podman keeps our images. None if it's Podman's normal folder."""
    if kind == "own":
        return (STORAGE if STORAGE.is_symlink() else DATA).resolve() / "own-containers"
    return STORAGE.resolve() / "containers" if STORAGE.is_symlink() else None


def has_used(kind):
    """Whether we have ever used that Podman, and it's still there. So we never make it write something new."""
    folder = image_folder(kind)
    return bool((own_podman() if kind == "own" else pc_podman()) and (not folder or folder.is_dir()))


@functools.cache
def podman_command(kind=None):
    """Podman, with its images on the chosen drive. kind: see podman_kind."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    if (kind or podman_kind()) == "own":
        own = own_podman()
        if not own:
            raise Problem("SplitSteam's own Podman is missing. Run the installer again to repair it")
        # Nothing in common with the PC's Podman, or they could break each other's files.
        return (own[1], "--root", str(image_folder("own")),
                "--runroot", f"{runtime}/splitsteam-podman/containers",
                "--tmpdir", f"{runtime}/splitsteam-podman/tmp")
    if not STORAGE.is_symlink():
        return ("podman",)
    # Podman notices a reboot only once for all storage folders. Whoever comes later
    # keeps containers that look like they still run. So the user's own go first.
    subprocess.run(["podman", "ps", "--quiet"], check=False, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return ("podman", "--root", str(image_folder("pc")),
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
    if settings["podman"] not in ("auto", "own"):
        raise Problem(f"podman in {path} must be auto or own")
    if settings["gyro"] not in ("yes", "no"):
        raise Problem(f"gyro in {path} must be yes or no")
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

# The most frames per second for each player. Without it: what your screen does.
#refresh=60


# ---- The screen ----

# How the screen is split, until you choose something else on the join screen:
# side-by-side, top-bottom, or columns and rows, such as 2x2.
#layout=top-bottom


# ---- Being tested ----

# Gyro and touchpads of PS4 and PS5 controllers, and everything else that Steam can do with
# them. We don't know yet how well it works.
#gyro=yes


# ---- For experts ----

# More options for Gamescope, which shows each player's picture. A wrong one keeps the
# players from starting. This one makes a smaller picture look sharper:
#gamescope_args=-F fsr --sharpness 5

# SplitSteam runs each player with Podman. It uses your PC's, or brings its own if your PC
# has none. This always uses its own. Change it on the join screen, under Settings, because
# that also gets what it needs:
#podman=own
"""


def write_settings():
    """So that people can see what there is to change. Never touches a file that is there."""
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(FileExistsError), open(CONFIG, "x") as file:
        file.write(SETTINGS)


def change_setting(name, value):
    """Change one line of the settings, and leave the rest alone. The default: no line."""
    write_settings()
    path = CONFIG.resolve()  # it can be a link
    lines, place, found = path.read_text().splitlines(), None, False
    kept = []
    for line in lines:
        key, equals, _ = line.partition("=")
        if equals and key.strip() == name:
            if value == DEFAULTS[name] or found:
                continue
            line, found = f"{name}={value}", True
        kept.append(line)
        if line.startswith(f"#{name}="):  # below its explanation
            place = len(kept)
    if value != DEFAULTS[name] and not found:
        if place is None and kept and kept[-1].strip():
            kept.append("")
        kept.insert(len(kept) if place is None else place, f"{name}={value}")
    new = path.with_name(f"{path.name}.new")
    new.write_text("".join(f"{line}\n" for line in kept))
    new.chmod(path.stat().st_mode & 0o777)
    new.replace(path)


def version():
    """The release puts it there. The source has none."""
    try:
        return (RELEASE / "VERSION").read_text().strip()
    except FileNotFoundError:
        return "from the source"


def image():
    """The player image pinned by this release."""
    reference = read_pairs(RELEASE / "release.txt").get("image")
    if not reference:
        raise Problem("this copy has no release.txt, so it has no player image.\n"
                      "Install SplitSteam with the one-liner in README.md")
    return reference
