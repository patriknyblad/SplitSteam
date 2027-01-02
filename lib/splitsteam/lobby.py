"""The join screen: how many screens, who is on which one, and when to start.

The window is container/join-screen.py, in the player image. It only draws what we
send it. The controllers are read here: any press on a free one joins, because the
broker watches those. Until the start, each has a folder of its own that we read, so
going to another screen is only a change in our own list.

It's also the menu during a session. Then lobby.running has the players who go on behind it,
and nothing happens to them before the end.
"""
import contextlib
import json
import os
import select
import subprocess
import time

from . import games, inputs, paths, shortcuts, tiling
from .client import BrokerGone
from .paths import PLAYERS, Problem

CONTAINER = "splitsteam-join"
CHOICES = "last-choices.json"  # in paths.STATE
OLD_LAYOUT = "last-layout"     # the same, before 0.2
OPEN_SECONDS = 60  # normally 2, but more if the installer could not prepare the image
# The press that joins, or a second tap on the same button, must not start the game.
CALM_SECONDS = 0.8
RELEASE_SECONDS = 0.3  # the game must not see the press that closed the menu
SONY = ("DualSense", "DualShock", "DUALSHOCK", "PLAYSTATION", "PS4", "PS5",
        "Sony")
ON_TOP = ("storage", "update", "settings")  # next to each other
MOVES = {"up", "down", "left", "right"}
FLASH_SECONDS = 0.6  # a press lights up the controller's number, so that you find yourself
MEMORY_PER_SCREEN = 2 << 30  # a guess: Steam alone, without a game


def sony(name):
    # A DualShock 4 only calls itself "Wireless Controller".
    return name == "Wireless Controller" or any(word in name for word in SONY)


class Choices:
    """What was chosen the last time."""

    def __init__(self, screens=2, players=PLAYERS, grids=None, wanted=None, same=(),
                 shape="Fill"):
        self.screens = screens if screens in tiling.GRIDS else 2
        # All players, in the order of the screens they are on.
        self.players = list(players) if sorted(players) == sorted(PLAYERS) else list(PLAYERS)
        self.grids = {count: grid for count, grid in (grids or {}).items()
                      if grid in tiling.GRIDS.get(count, ())}
        self.same = set(same)  # numbers of screens where the first one isn't larger
        self.shape = shape if shape in tiling.SHAPES else "Fill"  # one of tiling.SHAPES
        self.wanted = wanted  # from the settings: for any number that it suits

    @classmethod
    def load(cls, wanted=None):
        folder = paths.STATE
        try:
            saved = json.loads((folder / CHOICES).read_text())
            return cls(saved["screens"], saved["players"],
                       {int(count): tuple(grid) for count, grid in saved["grids"].items()}, wanted,
                       saved.get("same", ()), saved.get("shape"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        try:
            old = (folder / OLD_LAYOUT).read_text().strip()
        except OSError:
            old = ""
        return cls(grids={2: tiling.OLD_NAMES[old]} if old in tiling.OLD_NAMES else None,
                   wanted=wanted)

    def save(self):
        with contextlib.suppress(OSError):
            (paths.STATE / CHOICES).write_text(json.dumps({
                "screens": self.screens, "players": self.players, "grids": self.grids,
                "same": sorted(self.same), "shape": self.shape}) + "\n")

    @property
    def options(self):
        return tiling.GRIDS[self.screens]

    @property
    def grid(self):
        default = self.wanted if self.wanted in self.options else self.options[0]
        return self.grids.get(self.screens, default)

    @grid.setter
    def grid(self, grid):
        self.grids[self.screens] = grid

    def prefer(self, grid):
        """Use this grid, and as many screens as it's for."""
        if grid not in self.options:
            self.screens = max(count for count, grids in tiling.GRIDS.items() if grid in grids)
        self.grid = grid

    @property
    def spare(self):
        return tiling.spare(self.grid, self.screens)

    @property
    def larger(self):
        """If the first screen gets the tiles that are left over."""
        return self.screens not in self.same

    @larger.setter
    def larger(self, larger):
        (self.same.discard if larger else self.same.add)(self.screens)

    @property
    def tiles(self):
        return tiling.arrange(self.grid, self.screens, self.larger)

    @property
    def playing(self):
        """The players, in the order of the screens."""
        return self.players[:self.screens]


class Cursor:
    """What somebody is about to change. Each controller has one, and the keyboard."""

    def __init__(self):
        self.focus = None  # a row, or None until they press something: see Lobby.where
        self.slot = 0      # the screen in the preview


class Controller:
    def __init__(self, name, screen):
        self.name, self.screen = name, screen  # None: waiting
        self.cursor = Cursor()
        self.lost = False   # it's off
        self.flash_until = 0


class Page:
    """A question or a list in front of the menu. An action returns what press returns."""

    def __init__(self, lobby, title, text, rows=(), buttons=(), focus=0, back=None):
        self.lobby, self.title, self.text = lobby, title, text
        self.rows = list(rows)        # (text, detail, action)
        self.buttons = list(buttons)  # (text, action)
        self.focus = focus            # the buttons come after the rows
        self.back = back              # an action too: for a page that came from another one

    def dialog(self):
        rows = len(self.rows)
        return {"title": self.title, "text": self.text, "field": "", "keys": [], "at": None,
                "buttons": [text for text, _ in self.buttons], "focus": self.focus - rows,
                "rows": [{"text": text, "detail": detail, "size": "", "active": True,
                          "focused": number == self.focus}
                         for number, (text, detail, _) in enumerate(self.rows)],
                "above": 0, "below": 0}

    def press(self, word):
        rows, actions = len(self.rows), [entry[-1] for entry in (*self.rows, *self.buttons)]
        kind, _, number = word.partition(" ")
        place = None
        if word in ("back", "escape"):
            self.lobby.page = None
            if self.back:
                self.back()
        elif word in ("up", "down") and rows:
            self.focus = max(0, min(self.focus + (1 if word == "down" else -1), rows))
        elif word in ("left", "right") and self.focus >= rows:
            step = 1 if word == "right" else -1
            self.focus = max(rows, min(self.focus + step, len(actions) - 1))
        elif word in ("ok", "enter"):
            place = self.focus
        elif kind in ("row", "button") and number.isdigit():
            place = int(number) + (rows if kind == "button" else 0)
        if place is None or place >= len(actions):
            return None
        self.lobby.page = None
        return actions[place]()


class Lobby:
    """What is on the screen. Knows nothing about files or windows."""

    def __init__(self, choices=None, names=None, memory=None, programs=False):
        self.choices = choices or Choices()
        self.names = names or {}  # player -> the name in Steam
        self.pads = {}            # number -> Controller, in the order they joined
        self.keyboard = Cursor()
        self.typing = False       # if the keyboard was used after the controllers
        self.owner = None         # the controller that opened a page. Only that one uses it
        self.starting = False
        self.calm_until = 0
        self.memory = memory      # in bytes, before we start
        self.programs = programs  # if the PC has non-Steam games for the players
        self.new = new_players() if programs else set()
        self.running = None       # the players behind the menu, or None before the start
        self.page = None          # a Page in front of all this

    # --- During a session

    def open(self, running, memory):
        """Become the menu. running: who still plays."""
        self.running = set(running)
        for player in self.choices.playing:
            if player not in self.running:
                self.gone(player)
        self.memory, self.page, self.starting = memory, None, False
        self.new = new_players() if self.programs else set()
        self.keyboard, self.typing, self.owner = Cursor(), False, None
        for pad in self.pads.values():
            pad.cursor = Cursor()
        self.calm_until = time.monotonic() + CALM_SECONDS

    def gone(self, player):
        """This player quit, maybe while the menu was open."""
        self.running.discard(player)
        if player in self.choices.playing:
            self.take_away(self.choices.playing.index(player))

    def take_away(self, screen):
        """Remove one screen. Its controllers can go to another one."""
        if self.choices.screens == 1:
            return
        self.choices.players.insert(self.choices.screens - 1, self.choices.players.pop(screen))
        for pad in self.pads.values():
            if pad.screen == screen:
                pad.screen = None
            elif pad.screen is not None and pad.screen > screen:
                pad.screen -= 1
        self.choices.screens -= 1

    def put(self, screen, player):
        """Let this player have the screen. Two who play swap, and keep their controllers."""
        players = self.choices.players
        other = players.index(player)
        players[screen], players[other] = player, players[screen]
        if other < self.choices.screens:
            for pad in self.pads.values():
                if pad.screen in (screen, other):
                    pad.screen = other if pad.screen == screen else screen

    @property
    def closing(self):
        """Who has to stop, in the order of their numbers."""
        return sorted((self.running or set()) - set(self.choices.playing))

    def choose_player(self, screen):
        """A list of everybody who can have this screen."""
        now, playing = self.choices.players[screen], self.choices.playing
        running = self.running or set()
        new = next((player for player in PLAYERS
                    if player not in self.names and player not in playing), None)
        name, stops = self.player_name(now), now in running
        rows = []
        for player in PLAYERS:
            if player == now or player not in (*playing, *self.names, *running, new):
                continue
            if player in playing:
                detail = f"Now on screen {playing.index(player) + 1}. The two swap places"
            elif player in running:
                detail = "Still running, and continues here"
            elif player in self.names:
                detail = "Starts their own Steam here"
            else:
                detail = "Starts a new Steam here, and has to log in"
            rows.append((self.player_name(player), detail,
                         lambda player=player: self.put(screen, player)))
        if self.choices.screens > 1:
            rows.append(("Remove this screen",
                         f"Closes the Steam and games of {name}" if stops else "",
                         lambda: self.take_away(screen)))
        text = f"Now: {name}."
        if self.running is not None:
            text += " Nothing changes until you choose Resume."
        if stops:
            text += (f"\nOnly swapping keeps the games of {name} open. If you choose someone "
                     "else, they close.")
        self.page = Page(self, f"Who plays on screen {screen + 1}?", text, rows,
                         [("Cancel", lambda: None)])

    def pending(self):
        """What Resume will do, in words."""
        if self.running is None:
            return ""
        parts = [f"{self.player_name(player)} closes" for player in self.closing]
        for player in self.choices.playing:
            if player not in self.running:
                login = player not in self.names and player not in self.new
                parts.append(f"{self.player_name(player)} starts"
                             + (" and has to log in to Steam" if login else ""))
        return f"When you resume: {', '.join(parts)}." if parts else ""

    def confirm(self, action):
        """Ask before somebody's game closes. Returns the action if there is no need to."""
        if self.running is None:
            return action
        if action == "exit":
            title = "End for everyone?"
            text = "All players' games and Steam close, and SplitSteam exits."
            button = "End for everyone"
        elif action == "start" and self.closing:
            names = " and ".join(self.player_name(player) for player in self.closing)
            title = f"Close the games of {names}?"
            text = (f"{names} {'have' if len(self.closing) > 1 else 'has'} no screen any more, so "
                    "their Steam and games close. Everyone else keeps playing.\nTo keep them, "
                    "cancel and give them a screen again.")
            button = "Close and resume"
        else:
            return action
        self.page = Page(self, title, f"{text}\nAnything that isn't saved in a game is lost.",
                         buttons=[("Cancel", lambda: None), (button, lambda: action)])
        return None

    # --- Always

    @property
    def ready(self):
        if self.running is not None:  # it must always be possible to go on
            return True
        # Nobody has to join: the mouse and keyboard work on the screen that has the focus.
        return not any(pad.lost or pad.screen is None for pad in self.pads.values())

    @property
    def chooser(self):
        """Who uses the page in front, or None if everyone can."""
        return self.owner if self.owner in self.pads and not self.pads[self.owner].lost else None

    def on(self, screen):
        return [number for number, pad in self.pads.items() if pad.screen == screen]

    def fill(self):
        """Give waiting controllers the screens that have none."""
        empty = [screen for screen in range(self.choices.screens) if not self.on(screen)]
        waiting = [pad for pad in self.pads.values() if pad.screen is None
                   and not (pad.lost and self.running is not None)]
        for pad, screen in zip(waiting, empty):
            pad.screen = screen

    def joined(self, number, name, now):
        self.pads[number], self.typing = Controller(name, None), False
        self.fill()
        self.calm_until = now + CALM_SECONDS

    def left(self, number):
        self.pads.pop(number, None)

    def connection(self, number, connected):
        if number in self.pads:
            self.pads[number].lost = not connected

    def set_screens(self, count):
        if count not in tiling.GRIDS:
            return
        self.choices.screens = count
        for pad in self.pads.values():
            if pad.screen is not None and pad.screen >= count:
                pad.screen = None
        self.fill()

    def switch(self, number, step):
        """Go to the next or previous screen."""
        pad, count = self.pads[number], self.choices.screens
        if pad.screen is None:
            pad.screen = 0 if step > 0 else count - 1
        else:
            pad.screen = (pad.screen + step) % count

    def rows(self):
        """From top to bottom. "players" is the preview, and the last one is Start and Exit."""
        grid = ["grid"] if len(self.choices.options) > 1 else []
        size = ["size"] if self.choices.spare else []
        if self.running is not None:  # the picture's shape can't change any more
            return ["players", "screens", *grid, *size, "start"]
        return ["storage", "players", "screens", *grid, *size, "shape",
                "start" if self.ready else "exit"]

    def cursor(self, number):
        return self.keyboard if number is None else self.pads[number].cursor

    def where(self, number):
        """The row and the screen that this controller's cursor is on. None: the keyboard."""
        cursor, pad = self.cursor(number), self.pads.get(number)
        if cursor.focus is None:
            if pad and pad.screen is None:
                return "screens", 0  # so that they can make room
            if self.running is not None or not self.pads or all(
                    self.on(screen) for screen in range(self.choices.screens)):
                return "start", 0
            return "players", pad.screen if pad else 0
        focus = cursor.focus
        # Somebody else can have made it go away.
        if focus not in (*self.rows(), "start", "exit", *ON_TOP[1:]):
            focus = "screens"
        return focus, min(cursor.slot, self.choices.screens - 1)

    def beside(self, screen, direction):
        """The screen above or below this one in the preview, or None."""
        places = self.choices.tiles.places
        left, top, width, height = places[screen]
        found = [(abs(y - top), x, number) for number, (x, y, across, down) in enumerate(places)
                 if x < left + width and left < x + across
                 and (y >= top + height if direction == "down" else y + down <= top)]
        return min(found)[2] if found else None

    def move(self, direction, number=None):
        cursor, rows = self.cursor(number), self.rows()
        if cursor.focus in ON_TOP:
            if direction in ("left", "right"):
                place = ON_TOP.index(cursor.focus) + (1 if direction == "right" else -1)
                cursor.focus = ON_TOP[max(0, min(place, len(ON_TOP) - 1))]
                return
            cursor.focus = "storage"
        if direction in ("up", "down"):
            if cursor.focus == "players":
                screen = self.beside(cursor.slot, direction)
                if screen is not None:
                    cursor.slot = screen
                    return
            row = rows.index(cursor.focus) if cursor.focus in rows else len(rows) - 1
            row = max(0, min(row + (1 if direction == "down" else -1), len(rows) - 1))
            if cursor.focus in ("start", "exit") and direction == "down" or \
                    rows[row] == cursor.focus:
                return
            cursor.focus = rows[row]
            if cursor.focus == "players":  # begin at their own screen
                own = self.pads[number].screen if number is not None else None
                cursor.slot = own or 0
            return
        step = 1 if direction == "right" else -1
        if cursor.focus == "screens":
            self.set_screens(self.choices.screens + step)
        elif cursor.focus == "players":  # around and around
            cursor.slot = (cursor.slot + step) % self.choices.screens
        elif cursor.focus == "grid":
            options = self.choices.options
            place = options.index(self.choices.grid) + step
            self.choices.grid = options[max(0, min(place, len(options) - 1))]
        elif cursor.focus == "size":
            self.choices.larger = step < 0
        elif cursor.focus == "shape":
            shapes = list(tiling.SHAPES)
            place = shapes.index(self.choices.shape) + step
            self.choices.shape = shapes[max(0, min(place, len(shapes) - 1))]
        elif cursor.focus in ("start", "exit"):
            cursor.focus = "start" if direction == "left" and self.ready else "exit"

    def press(self, button, now, number=None):
        """Handle a button, or a key without a controller.

        Returns "start", "exit", "update", "storage", "settings" or "leave" if that has to happen now.
        """
        cursor, place = self.cursor(number), self.where(number)
        self.typing = number is None
        if number is not None:
            pad = self.pads[number]
            pad.flash_until = now + FLASH_SECONDS
            if button in ("previous", "next"):
                follows = place == ("players", pad.screen)
                self.switch(number, 1 if button == "next" else -1)
                if follows:
                    cursor.slot = pad.screen
                return None
            if button not in MOVES and now < self.calm_until:
                return None
            if button == "back":
                return "leave"
        cursor.focus, cursor.slot = place
        if button in MOVES:
            self.move(button, number)
        elif button == "back":  # only on a keyboard
            return "exit" if self.running is None else self.confirm("start")
        elif button == "ok":
            if cursor.focus == "players":
                self.choose_player(cursor.slot)
            elif cursor.focus in ("screens", "grid", "size", "shape"):
                if self.ready:
                    cursor.focus = "start"
            elif cursor.focus != "start" or self.ready:
                return self.confirm(cursor.focus)
        return None

    def click(self, word):
        """Handle a button in the window. Returns what press returns."""
        name, _, number = word.partition(" ")
        if name in ("exit", *ON_TOP) or name == "start" and self.ready:
            return self.confirm(name)
        if name in ("fewer", "more"):
            self.set_screens(self.choices.screens + (1 if name == "more" else -1))
        elif name in ("larger", "same"):
            self.choices.larger = name == "larger"
        elif name == "shape" and number in tiling.SHAPES:
            self.choices.shape = number
        elif name in ("grid", "player") and number.isdigit():
            number = int(number)
            if name == "grid" and number < len(self.choices.options):
                self.choices.grid = self.choices.options[number]
            elif name == "player" and number < self.choices.screens:
                self.choose_player(number)
        return None

    def player_name(self, player):
        """Their name in Steam, with a number if others have the same."""
        name = self.names.get(player)
        if not name:
            return f"New player {player[1:]}"  # P3 is a controller
        same = [other for other in PLAYERS if self.names.get(other) == name]
        place = same.index(player)
        return f"{name} ({place + 1})" if place else name

    def cursors(self):
        """Where everyone is. The keyboard only counts if somebody uses it."""
        numbers = [number for number, pad in self.pads.items() if not pad.lost]
        if self.typing or not numbers:
            numbers.append(None)
        found = [(number, *self.where(number)) for number in numbers]
        return [{"number": number, "at": f"tile-{slot}" if focus == "players" else focus}
                for number, focus, slot in found]

    def state(self, now=0):
        def describe(numbers):
            return [{"number": number, "name": self.pads[number].name,
                     "lost": self.pads[number].lost,
                     "flash": now < self.pads[number].flash_until} for number in numbers]

        choices, tiles = self.choices, self.choices.tiles
        starting = len(set(choices.playing) - (self.running or set()))
        pads = [sony(pad.name) for pad in self.pads.values() if not pad.lost]
        return {
            "units": tiles.units,
            "screens": [{"place": place, "player": self.player_name(player),
                         "pads": describe(self.on(index))}
                        for index, (place, player) in enumerate(zip(tiles.places,
                                                                    choices.playing))],
            "waiting": describe(self.on(None)),
            "grids": [list(grid) for grid in choices.options],
            "grid": choices.options.index(choices.grid),
            "spare": bool(choices.spare), "larger": choices.larger,
            "shape": choices.shape, "ratio": tiling.SHAPES[choices.shape],
            "cursors": self.cursors(), "ready": self.ready, "starting": self.starting,
            "tight": self.memory is not None and self.memory < starting * MEMORY_PER_SCREEN,
            "new": [index + 1 for index, player in enumerate(choices.playing)
                    if player in self.new and player not in (self.running or ())],
            "running": self.running is not None, "pending": self.pending(),
            "joined": bool(pads), "chooser": self.chooser,
            "confirm": " / ".join(sorted({"✕" if each else "A" for each in pads})) or "A",
            "back": " / ".join(sorted({"○" if each else "B" for each in pads})) or "B"}


class Stick:
    """Turns the left stick into single moves, one for each push."""

    AXES = {0: ("left", "right"), 1: ("up", "down")}  # ABS_X and ABS_Y
    PUSHED, RELEASED = 0.6, 0.3    # of the way to the edge

    def __init__(self, file):
        self.ranges, self.pushed = {}, set()
        for axis in self.AXES:
            found = file.stick_range(axis)
            if found:
                self.ranges[axis] = found

    def moves(self, data):
        found = []
        for _, _, kind, axis, value in inputs.EVENT.iter_unpack(data):
            if kind != inputs.EV_ABS or axis not in self.ranges:
                continue
            low, high = self.ranges[axis]
            tilt = (2 * value - low - high) / (high - low)  # -1 to 1
            if abs(tilt) < self.RELEASED:
                self.pushed.discard(axis)
            elif abs(tilt) > self.PUSHED and axis not in self.pushed:
                self.pushed.add(axis)
                found.append(self.AXES[axis][tilt > 0])
        return found


class Pads:
    """The controllers that have joined, open for reading.

    broker: for the menu. Then those of the players count too. They stay with their player, so
    that the games don't lose them, but only we get what is pressed until close().
    hear: gets all of that too, because force_quit.Watcher doesn't. Raw files can't be grabbed,
    but the broker keeps them from the games in the menu. There, the Watcher still gets it.
    """

    WORDS = {"A": "ok", "B": "back", "LB": "previous", "RB": "next",
             **{move: move for move in MOVES}}

    def __init__(self, broker=None, hear=None):
        self.broker, self.hear = broker, hear
        self.open = {}     # Device -> File
        self.sticks = {}   # Device -> Stick
        self.numbers = {}  # Device -> the number of the controller

    @staticmethod
    def _devices(place):
        return {device for path in inputs.files_of(f"{place}*")
                if (device := inputs.describe(path.parent.name, path))}

    def _numbers(self):
        """Which controllers the players have."""
        players = self.broker.ask("status")["players"]
        return {(player, file): each["pad"] for player, details in players.items()
                for each in details["devices"] for file in each["files"]}

    def scan(self):
        found = {device: int(device.player[1:]) for device in self._devices("c")}
        if self.broker:
            theirs = {device for device in self._devices("p") if device.kind == "physical"}
            if not all(self.numbers.get(device) for device in theirs):
                known = self._numbers()
                self.numbers = {device: known.get((device.player, device.path.name))
                                for device in theirs}
            found.update((device, self.numbers[device]) for device in theirs
                         if self.numbers[device])
        for device in self.open.keys() - found.keys():
            self.open.pop(device).close()
        self.numbers.update(found)
        for device in found.keys() - self.open.keys():
            self._open(device)

    def _open(self, device):
        playing = device.player in PLAYERS
        try:
            file = inputs.File(device.path, os.O_RDWR if playing else os.O_RDONLY)
        except OSError:  # gone, or still being handed over
            return
        if playing and not file.raw:
            try:
                inputs.grab(file.fd)
            except OSError:
                # Then it has to be unplugged for the game. It comes back in another folder.
                file.close()
                self.broker.ask("assign", pad=self.numbers[device], player=None)
                return
        self.open[device], self.sticks[device] = file, Stick(file)

    def read(self):
        """Return (controller's number, word) for every press since the last time."""
        found = []
        for device, file in list(self.open.items()):
            try:
                data = file.read()
            except OSError:  # unplugged
                self.open.pop(device).close()
                continue
            number = self.numbers[device]
            if self.hear and device.player in PLAYERS and not file.raw:
                self.hear(device, data)
            found += [(number, self.WORDS[press.button])
                      for press in inputs.presses(device, data) if press.button in self.WORDS]
            found += [(number, move) for move in self.sticks[device].moves(data)]
        return found

    def close(self):
        for file in self.open.values():
            file.close()
        self.open = {}


def podman_args(image, wayland):
    """No network, no home, no devices: it only draws."""
    return [*paths.podman_command(), "run", "--rm", "--replace", "--init", "--interactive", "--pull=never",
            "--log-driver", "none",  # a password can pass through its output
            "--name", CONTAINER, "--network", "none",
            "--userns", "keep-id:uid=1000,gid=1000",
            "--security-opt", "label=disable",
            "-v", f"{wayland}:/hostsock/wayland",
            "-e", "XDG_RUNTIME_DIR=/tmp/xdg", "-e", "WAYLAND_DISPLAY=/hostsock/wayland",
            "-e", "GDK_BACKEND=wayland", "-e", "GSK_RENDERER=cairo", "-e", "GTK_A11Y=none",
            image, "join-screen.py"]


class NoWindow(Problem):
    """The join screen can't be used."""


class Window:
    """The join screen's process."""

    def __init__(self, args, log):
        with open(log, "w") as errors:
            self.process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=errors, start_new_session=True)
        os.set_blocking(self.process.stdout.fileno(), False)
        self.buffer = b""
        self.shown = None

    def fileno(self):
        return self.process.stdout.fileno()

    def words(self):
        """Return what was clicked or typed. Raises Problem if the window is gone."""
        try:
            data = os.read(self.fileno(), 4096)
        except BlockingIOError:
            return []
        if not data:
            raise NoWindow("the join screen closed. See: splitsteam logs join")
        *lines, self.buffer = (self.buffer + data).split(b"\n")
        return [line.decode(errors="replace") for line in lines]

    def wait_until_ready(self):
        deadline = time.monotonic() + OPEN_SECONDS
        while select.select([self], [], [], max(0, deadline - time.monotonic()))[0]:
            if "ready" in self.words():
                return
        raise NoWindow("the join screen didn't open. See: splitsteam logs join")

    def show(self, state):
        if state == self.shown:
            return
        self.shown = state
        try:
            self.process.stdin.write(json.dumps(state).encode() + b"\n")
            self.process.stdin.flush()
        except OSError:
            pass  # words() reports that it's gone

    def close(self):
        """It quits when its input closes. Safe to call twice."""
        if self.process.stdout.closed:
            return
        with contextlib.suppress(OSError):
            self.process.stdin.close()
        try:
            self.process.wait(3)
        except subprocess.TimeoutExpired:
            subprocess.run([*paths.podman_command(), "rm", "--force", "--ignore", "--time", "0", CONTAINER],
                           check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()


class Nothing:
    """Instead of the updates and the storage pages, which have to wait during a session."""
    label, working, changed, restart = "", False, False, None

    def dialog(self):
        return None

    def files(self):
        return []

    def step(self):
        pass

    close = step


def run(broker, window, lobby, updater, cleaner, say, step=None, hear=None, settings=None):
    """Let everyone join and choose. Return "start", "exit" or "restart".

    step: called about twice a second, to look after the players during a session.
    hear: see Pads.
    """
    pads = Pads(broker if lobby.running is not None else None, hear)
    gone = False    # an update replaces the broker

    def page():
        return next((each for each in (lobby.page, updater, cleaner)
                     if each and each.dialog()), None)

    def show():
        window.show({**lobby.state(time.monotonic()), "update": updater.label,
                     "dialog": page().dialog() if page() else None})

    def events():
        nonlocal gone
        try:
            while not gone and (event := broker.event(timeout=0)):
                yield event
        except BrokerGone:
            if not updater.working:
                raise
            gone = True

    def act(word, number=None):
        """Do what a press asks for. Return how to continue, or None to stay here."""
        now = time.monotonic()
        if front := page():
            if number is None or (lobby.chooser in (None, number) and now >= lobby.calm_until):
                return front.press(word)
            return None
        action = (lobby.press(word, now, number) if number or word in MOVES | {"ok", "back"}
                  else lobby.click(word))
        if lobby.page or action in ON_TOP:
            lobby.owner = number
        if action == "leave":
            lobby.left(number)
            show()  # the next step takes a second
            say(f"   Controller {number} left")
            broker.ask("release", pad=number)
        elif action == "update":
            updater.check()
        elif action == "storage":
            cleaner.open()
        elif action == "settings":
            settings.open()
        else:
            return action
        return None

    try:
        broker.ask("listen", on=True)
        while True:
            pads.scan()
            show()
            inputs.wait(pads.open.values(), 0 if broker.events else inputs.SCAN_SECONDS,
                        [*([] if gone else [broker.sock]), window, *updater.files(), *cleaner.files()])
            for event in events():
                if event["event"] == "joined":
                    lobby.joined(event["pad"], event["name"], time.monotonic())
                    say(f"🎮 Controller {event['pad']}: {event['name']}")
                elif event.get("kind") == "physical":
                    lobby.connection(event["pad"], event["event"] == "connected")
            updater.step()
            cleaner.step()
            if step:
                step()
            if cleaner.changed:
                cleaner.changed, lobby.names = False, steam_names()
                lobby.new = new_players() if lobby.programs else set()
            if gone and not updater.working and updater.restart is None:
                updater.restart = updater.text  # it failed, and we need the new broker
            if updater.restart is not None:
                show()
                return "restart"
            for number, word in [*pads.read(), *((None, word) for word in window.words())]:
                action = act(word, number) if number is None or number in lobby.pads else None
                if action:
                    lobby.starting = action == "start" and lobby.running is None
                    show()
                    if action == "start":
                        hand_over(broker, lobby)
                    return action
    except NoWindow:
        if not gone and lobby.running is None:  # session.join() lets them join again
            for number in lobby.pads:
                broker.ask("release", pad=number)
        raise
    finally:
        pads.close()
        updater.close()
        cleaner.close()


def hand_over(broker, lobby):
    """Give the controllers to the containers, in the order they joined."""
    broker.ask("listen", on=False)
    if lobby.running is not None:
        time.sleep(RELEASE_SECONDS)
    for number, pad in list(lobby.pads.items()):
        if pad.screen is None:  # only after the menu
            broker.ask("release", pad=number)
            del lobby.pads[number]
        else:
            broker.ask("assign", pad=number, player=lobby.choices.players[pad.screen])


def steam_names():
    """The name of the account that each player last used."""
    found = {}
    for player in PLAYERS:
        users = games.read_vdf(paths.PLAYER_DATA / player / "home" / games.STEAM
                               / "config/loginusers.vdf", "users")
        users = [user for user in users.values() if isinstance(user, dict)]
        users.sort(key=lambda user: user.get("mostrecent") != "1")
        if users and isinstance(users[0].get("personaname"), str):
            found[player] = users[0]["personaname"]
    return found


def new_players():
    """Those who never logged in to Steam. They can't have the PC's non-Steam games yet."""
    return {player for player in PLAYERS if not shortcuts.accounts(paths.PLAYER_DATA / player)}


def memory_available():
    """In bytes, or None."""
    try:
        with open("/proc/meminfo") as file:
            return next(int(line.split()[1]) * 1024 for line in file
                        if line.startswith("MemAvailable:"))
    except (OSError, StopIteration, ValueError):
        return None
