"""Fills the screen with both players' windows.

The screen comes from KDE's kscreen-doctor. Moving windows is up to KWin, which
runs kwin/tile.js for us.
"""
import json
import os
import re
import subprocess
from pathlib import Path
from typing import NamedTuple

from . import paths
from .paths import PLAYERS, Problem

LAYOUTS = ("side-by-side", "top-bottom")
SCREEN_VARIABLE = "SPLITSTEAM_SCREEN"  # set by nested.py, as 3840x2160@120
SIDEWAYS = (2, 8, 32, 128)  # KScreen's rotations by 90 and 270 degrees


class Screen(NamedTuple):
    name: str
    width: int   # in real pixels, whatever the scale is
    height: int
    refresh: int


FALLBACK = Screen("", 1920, 1080, 60)


def parse_screens(text):
    """Return the main screen from the output of kscreen-doctor --json."""
    screens = []
    for output in json.loads(text)["outputs"]:
        if not (output.get("connected") and output.get("enabled")):
            continue
        for mode in output["modes"]:
            if mode["id"] == output.get("currentModeId"):
                width, height = mode["size"]["width"], mode["size"]["height"]
                if output.get("rotation") in SIDEWAYS:
                    width, height = height, width
                screen = Screen(output["name"], width, height, round(mode["refreshRate"]))
                # 1 is the main screen, and 0 means that it has no priority.
                screens.append((output.get("priority") or 1000, screen))
    if not screens:
        raise ValueError("no active screen")
    return min(screens)[1]


def main_screen():
    # KScreen doesn't know the KWin that we start in Game Mode.
    given = re.fullmatch(r"(\d+)x(\d+)@(\d+)", os.environ.get(SCREEN_VARIABLE, ""), re.ASCII)
    if given:
        return Screen("Game Mode", *map(int, given.groups()))
    try:
        done = subprocess.run(["kscreen-doctor", "--json"], check=True, timeout=10,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return parse_screens(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        raise Problem(f"can't read the screen's resolution from kscreen-doctor "
                      f"({type(error).__name__})") from None


def half(screen, layout):
    """The size of one player's window, in real pixels."""
    if layout == "top-bottom":
        return screen.width, screen.height // 2
    return screen.width // 2, screen.height


def children():
    """Return {process ID: [(child's process ID, child's name), ...]}."""
    found = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                stat = Path("/proc", entry, "stat").read_text(errors="replace")
            except OSError:
                continue
            # The name is in brackets, and may contain any character.
            name = stat[stat.index("(") + 1:stat.rindex(")")]
            parent = int(stat[stat.rindex(")") + 1:].split()[1])
            found.setdefault(parent, []).append((int(entry), name))
    return found


def gamescopes(root, tree):
    """Return the Gamescope processes below a container's first process."""
    found, queue = [], [root]
    while queue:
        for pid, name in tree.get(queue.pop(), ()):
            queue.append(pid)
            if name.startswith("gamescope"):
                found.append(pid)
    return sorted(found)


class Tiler:
    """Tells KWin which window belongs to which player."""

    def __init__(self, screen, layout):
        self.screen, self.layout = screen, layout
        self.roots = {}    # player -> the container's first process
        self.placed = {}   # what the loaded script knows
        self.loaded = None
        self.count = 0
        self.folder = Path(os.environ["XDG_RUNTIME_DIR"], "splitsteam")

    def update(self, containers):
        """Call regularly, with {player: container name} of who is playing."""
        tree = children()
        players = {}
        for player, name in containers.items():
            if player not in self.roots:
                pid = self._container_pid(name)
                if not pid:
                    continue
                self.roots[player] = pid
            for pid in gamescopes(self.roots[player], tree):
                players[pid] = PLAYERS.index(player)
        # A player who quit needs no new script: the window is gone.
        if players.keys() - self.placed.keys():
            self._load(players)

    @staticmethod
    def _container_pid(name):
        done = subprocess.run([*paths.podman_command(), "inspect", "--format", "{{.State.Pid}}", name],
                              check=False, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True)
        pid = done.stdout.strip()
        return int(pid) if done.returncode == 0 and pid.isdigit() else 0

    @staticmethod
    def _kwin(method, *arguments):
        signature = ["s" * len(arguments)] if arguments else []
        try:
            subprocess.run(["busctl", "--user", "call", "org.kde.KWin", "/Scripting",
                            "org.kde.kwin.Scripting", method, *signature, *arguments],
                           check=True, timeout=10, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        except FileNotFoundError:
            raise Problem("can't place the windows: busctl is missing") from None
        except subprocess.CalledProcessError as error:
            raise Problem(f"KWin can't place the windows: {error.stderr.strip()}") from None
        except subprocess.TimeoutExpired:
            raise Problem("KWin can't place the windows: no answer") from None

    def _load(self, players):
        config = {"screen": self.screen.name, "layout": self.layout, "players": players}
        code = (paths.RELEASE / "kwin/tile.js").read_text()
        self.placed = players  # even if this fails: don't retry twice a second
        self.close()
        # A new name each time, because KWin forgets an unloaded script late.
        self.count += 1
        name = f"splitsteam-{os.getpid()}-{self.count}"
        self.folder.mkdir(mode=0o700, exist_ok=True)
        file = self.folder / f"{name}.js"
        file.write_text(f"const config = {json.dumps(config)};\n{code}")
        self.loaded = name, file
        self._kwin("loadScript", str(file), name)
        self._kwin("start")

    def close(self):
        if self.loaded:
            name, file = self.loaded
            self.loaded = None
            file.unlink(missing_ok=True)
            try:
                self._kwin("unloadScript", name)
            except Problem:
                pass  # KWin is gone, and the script with it
