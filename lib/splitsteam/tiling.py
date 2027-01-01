"""Divides the screen among the players' windows.

The screen comes from KDE's kscreen-doctor. Moving windows is up to KWin, which
runs kwin/tile.js for us. It's the PC's, or the one of own_kwin.py.
"""
import contextlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import NamedTuple

from . import paths
from .paths import Problem

# (columns, rows) for each number of screens. The first is the default.
GRIDS = {1: ((1, 1),), 2: ((2, 1), (1, 2)), 3: ((3, 1), (1, 3), (2, 2)),
         4: ((2, 2), (4, 1), (1, 4)), 5: ((3, 2), (2, 3)), 6: ((3, 2), (2, 3)),
         7: ((4, 2), (2, 4), (3, 3)), 8: ((4, 2), (2, 4), (3, 3))}
# The shape of the picture in a tile. 21:9 screens are really 64:27, or close to it.
SHAPES = {"Fill": None, "4:3": (4, 3), "16:9": (16, 9), "21:9": (64, 27)}
OLD_NAMES = {"side-by-side": (2, 1), "top-bottom": (1, 2)}
SCREEN_VARIABLE = "SPLITSTEAM_SCREEN"  # set by nested.py, as 3840x2160@120
KWIN_VARIABLE = "SPLITSTEAM_KWIN"  # the container of our own KWin, while we use that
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


class Tiles(NamedTuple):
    """Where each screen is. kwin/tile.js and the join screen use the same numbers."""
    units: tuple  # how many parts the width and the height are divided in
    places: list  # (x, y, width, height) in those parts, for each screen

    def rectangle(self, index, width, height):
        """The same in pixels. Neighbours always touch, whatever the size is."""
        x, y, wide, high = self.places[index]
        left, top = width * x // self.units[0], height * y // self.units[1]
        return (left, top, width * (x + wide) // self.units[0] - left,
                height * (y + high) // self.units[1] - top)

    @property
    def full(self):
        return sum(w * h for _, _, w, h in self.places) == self.units[0] * self.units[1]


def spare(grid, count):
    """How many tiles are left over."""
    return grid[0] * grid[1] - count


def arrange(grid, count, larger=True):
    """Give every screen a tile.

    If some are left over, the first screen takes them too, if larger. Otherwise all have
    the same size, and the short last row is centred.
    """
    columns, rows = grid
    places = []
    if larger and spare(grid, count):
        # In the direction that keeps it closest to the shape of the whole screen.
        size = spare(grid, count) + 1
        wide, high = (size, 1) if rows <= columns else (1, size)
        places = [(0, 0, 2 * wide, high)]
        places += [(2 * column, row, 2, 1) for row in range(rows) for column in range(columns)
                   if column >= wide or row >= high]
        return Tiles((2 * columns, rows), places)
    for index in range(count):
        row, column = divmod(index, columns)
        missing = max(0, (row + 1) * columns - count)
        places.append((2 * column + missing, row, 2, 1))
    return Tiles((2 * columns, rows), places)


def fit(width, height, shape):
    """The largest picture of this shape, in whole pixels that divide by two."""
    if not shape:
        return width, height
    if width * shape[1] > height * shape[0]:
        width = height * shape[0] // shape[1]
    else:
        height = width * shape[1] // shape[0]
    return max(2, width // 2 * 2), max(2, height // 2 * 2)


def parse_grid(name):
    """Read side-by-side, top-bottom, or columns and rows such as 3x2."""
    if name in OLD_NAMES:
        return OLD_NAMES[name]
    match = re.fullmatch(r"([1-9])x([1-9])", name, re.ASCII)
    grid = match and (int(match[1]), int(match[2]))
    if not any(grid in grids for grids in GRIDS.values()):
        raise ValueError(f"there is no layout {name}")
    return grid


def grid_name(grid):
    return f"{grid[0]}x{grid[1]}"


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
    """Tells KWin which window belongs to which screen."""

    def __init__(self, screen, tiles, players):
        self.screen, self.tiles, self.players = screen, tiles, players
        self.roots = {}    # player -> the container's first process
        self.placed = {}   # what the loaded script knows
        self.backdrop = False
        self.menu = False  # the join screen is open, on top of the players
        self.leaving = []  # process IDs of players who have to go
        self.loaded = None
        self.count = 0
        self.folder = Path(os.environ["XDG_RUNTIME_DIR"], "splitsteam")
        self.own = os.environ.get(KWIN_VARIABLE)

    def update(self, containers):
        """Call regularly, with {player: container name} of who is playing."""
        tree = children()
        windows = {}
        for player, name in containers.items():
            if player not in self.roots:
                pid = self._container_pid(name)
                if not pid:
                    continue
                self.roots[player] = pid
            for pid in gamescopes(self.roots[player], tree):
                windows[pid] = self.players.index(player)
        # A player who quit needs no new script: the window is gone.
        if windows.keys() - self.placed.keys():
            self._load(windows)

    def forget(self, player):
        """They get a new container, so look for its window."""
        self.roots.pop(player, None)
        index = self.players.index(player)
        self.placed = {pid: tile for pid, tile in self.placed.items() if tile != index}

    def have_windows(self):
        """How many of the players have shown up."""
        return len(set(self.placed.values()))

    def reveal(self):
        """Put the join screen, which is black now, behind the players."""
        self.backdrop = True
        self._load(self.placed)

    def show_menu(self):
        """Put the join screen in front of the players, who go on behind it."""
        self.menu = True
        self._load(self.placed)

    def rearrange(self, tiles, players):
        """After the join screen: put it behind the players, who have other tiles now."""
        owners = {pid: self.players[index] for pid, index in self.placed.items()}
        self.leaving = [pid for pid, player in owners.items() if player not in players]
        self.roots = {player: pid for player, pid in self.roots.items() if player in players}
        self.tiles, self.players = tiles, list(players)
        self.menu, self.backdrop = False, True
        self._load({pid: self.players.index(player) for pid, player in owners.items()
                    if player in players})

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

    def _own_kwin(self, *arguments):
        """Ours has a message bus of its own."""
        try:
            subprocess.run([*paths.podman_command(), "exec", self.own, "tile-windows.sh",
                            *arguments], check=True, timeout=15, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        except subprocess.CalledProcessError as error:
            raise Problem(f"our KWin can't place the windows: {error.stderr.strip()}") from None
        except subprocess.TimeoutExpired:
            raise Problem("our KWin can't place the windows: no answer") from None

    def _load(self, windows):
        config = {"screen": self.screen.name, "units": self.tiles.units,
                  "tiles": self.tiles.places, "players": windows, "backdrop": self.backdrop,
                  "menu": self.menu, "leaving": self.leaving}
        code = (paths.RELEASE / "kwin/tile.js").read_text()
        self.placed = windows  # even if this fails: don't retry twice a second
        old, self.loaded = self.loaded, None
        if old:
            old[1].unlink(missing_ok=True)
            if not self.own:
                self._unload(old[0])
        # A new name each time, because KWin forgets an unloaded script late.
        self.count += 1
        name = f"splitsteam-{os.getpid()}-{self.count}"
        self.folder.mkdir(mode=0o700, exist_ok=True)
        file = self.folder / f"{name}.js"
        file.write_text(f"const config = {json.dumps(config)};\n{code}")
        self.loaded = name, file
        if self.own:
            self._own_kwin(old[0] if old else "", name, str(file))
        else:
            self._kwin("loadScript", str(file), name)
            self._kwin("start")

    def _unload(self, name):
        with contextlib.suppress(Problem):  # KWin is gone, and the script with it
            if self.own:
                self._own_kwin(name)
            else:
                self._kwin("unloadScript", name)

    def close(self):
        if self.loaded:
            name, file = self.loaded
            self.loaded = None
            file.unlink(missing_ok=True)
            self._unload(name)
