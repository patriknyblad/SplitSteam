"""The join screen: who plays, how the screen is split, and when to start.

The window is container/join-screen.py, in the player image. It only draws what we
send it. The controllers are read here: any press on a free one joins, because the
broker watches those, and after that we read the player's own copy of the device.
"""
import contextlib
import fcntl
import json
import os
import select
import struct
import subprocess
import time

from . import inputs, paths
from .client import BrokerGone
from .paths import PLAYERS, Problem
from .tiling import LAYOUTS

CONTAINER = "splitsteam-join"
LAST_LAYOUT = "last-layout"  # in paths.STATE
OPEN_SECONDS = 60  # normally 2, but more if the installer could not prepare the image
# The press that joins, or a second tap on the same button, must not start the game.
CALM_SECONDS = 0.8
SONY = ("DualSense", "DualShock", "DUALSHOCK", "PLAYSTATION", "PS4", "PS5",
        "Sony")
MOVES = {"up", "down", "left", "right"}


def sony(name):
    # A DualShock 4 only calls itself "Wireless Controller".
    return name == "Wireless Controller" or any(word in name for word in SONY)


class Lobby:
    """What is on the screen. Knows nothing about files or windows."""

    def __init__(self, layout):
        self.layout = layout
        self.pads = {}      # player -> the controller's name
        self.lost = set()   # players whose controller is off
        self.focus = "layout"
        self.starting = False
        self.calm_until = 0

    @property
    def ready(self):
        return len(self.pads) == len(PLAYERS) and not self.lost

    def free(self):
        """The player who joins next, or None."""
        return next((player for player in PLAYERS if player not in self.pads), None)

    def joined(self, player, name, now):
        self.pads[player] = name
        self.lost.discard(player)
        self.calm_until = now + CALM_SECONDS
        if self.ready:
            self.focus = "start"

    def left(self, player):
        self.pads.pop(player, None)
        self.lost.discard(player)
        if self.focus == "start":
            self.focus = "layout"

    def connection(self, player, connected):
        if player in self.pads:
            (self.lost.discard if connected else self.lost.add)(player)

    def choose(self, layout):
        self.layout = layout

    def move(self, direction):
        """Three rows: updates, the layouts, and below them Start and Exit."""
        if self.focus == "update":
            if direction == "down":
                self.focus = "layout"
        elif self.focus == "layout":
            if direction in ("left", "right"):
                self.layout = LAYOUTS[direction == "right"]
            elif direction == "up":
                self.focus = "update"
            elif direction == "down":
                self.focus = "start" if self.ready else "exit"
        elif direction == "up":
            self.focus = "layout"
        elif direction == "right":
            self.focus = "exit"
        elif direction == "left" and self.ready:
            self.focus = "start"

    def press(self, button, now, player=None):
        """Handle a button, or a key without a player.

        Returns "start", "exit", "update" or "leave" if that has to happen now.
        """
        if button in MOVES:
            self.move(button)
        elif now < self.calm_until and player:
            pass
        elif button == "back":
            return "leave" if player else "exit"
        elif button == "ok":
            if self.focus == "layout":
                if self.ready:
                    self.focus = "start"
            elif self.focus in ("exit", "update") or self.ready:
                return self.focus
        return None

    def state(self):
        slots = {}
        for player in PLAYERS:
            name = self.pads.get(player, "")
            kind = ("lost" if player in self.lost else "joined" if name
                    else "waiting" if player == self.free() else "empty")
            slots[player] = {"state": kind, "name": name, "back": "○" if sony(name) else "B"}
        names = {"✕" if sony(name) else "A" for name in self.pads.values()}
        return {"slots": slots, "layout": self.layout, "focus": self.focus,
                "ready": self.ready, "starting": self.starting, "joined": bool(self.pads),
                "confirm": " / ".join(sorted(names)) or "A"}


class Stick:
    """Turns the left stick into single moves, one for each push."""

    AXES = {0: ("left", "right"), 1: ("up", "down")}  # ABS_X and ABS_Y
    ABSINFO = struct.Struct("6i")  # value, minimum, maximum, ...
    PUSHED, RELEASED = 0.6, 0.3    # of the way to the edge

    def __init__(self, fd):
        self.ranges, self.pushed = {}, set()
        for axis in self.AXES:
            buffer = bytearray(self.ABSINFO.size)
            request = 2 << 30 | len(buffer) << 16 | ord("E") << 8 | 0x40 + axis  # EVIOCGABS
            with contextlib.suppress(OSError):  # it has no stick
                fcntl.ioctl(fd, request, buffer)
                _, low, high, *_ = self.ABSINFO.unpack(buffer)
                if high > low:
                    self.ranges[axis] = low, high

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
    """The joined players' controllers, open for reading."""

    WORDS = {"A": "ok", "B": "back", **{move: move for move in MOVES}}

    def __init__(self):
        self.open = {}    # Device -> fd
        self.sticks = {}  # Device -> Stick

    def scan(self):
        found = {device for player in PLAYERS
                 for path in (inputs.PLAYER_INPUT / player).glob("event*")
                 if (device := inputs.describe(player, path))}
        for device in self.open.keys() - found:
            os.close(self.open.pop(device))
        for device in found - self.open.keys():
            with contextlib.suppress(OSError):  # gone, or still being handed over
                self.open[device] = os.open(device.path, os.O_RDONLY | os.O_NONBLOCK)
                self.sticks[device] = Stick(self.open[device])

    def read(self):
        """Return (player, word) for every press since the last time."""
        found = []
        for device, fd in list(self.open.items()):
            try:
                data = os.read(fd, inputs.EVENT.size * 256)
            except BlockingIOError:
                continue
            except OSError:  # unplugged
                os.close(self.open.pop(device))
                continue
            found += [(device.player, self.WORDS[press.button])
                      for press in inputs.presses(device, data) if press.button in self.WORDS]
            found += [(device.player, move) for move in self.sticks[device].moves(data)]
        return found

    def close(self):
        for fd in self.open.values():
            os.close(fd)
        self.open = {}


def podman_args(image, wayland, screen):
    """No network, no home, no devices: it only draws."""
    return [*paths.podman_command(), "run", "--rm", "--replace", "--init", "--interactive", "--pull=never",
            "--log-driver", "none",  # a password can pass through its output
            "--name", CONTAINER, "--network", "none",
            "--userns", "keep-id:uid=1000,gid=1000",
            "--security-opt", "label=disable",
            "-v", f"{wayland}:/hostsock/wayland",
            "-e", "XDG_RUNTIME_DIR=/tmp/xdg", "-e", "WAYLAND_DISPLAY=/hostsock/wayland",
            "-e", "GDK_BACKEND=wayland", "-e", "GSK_RENDERER=cairo", "-e", "GTK_A11Y=none",
            "-e", f"SCREEN={screen.name}", image, "join-screen.py"]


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


def run(broker, window, lobby, updater, say):
    """Let both players join and choose. Return "start", "exit" or "restart"."""
    pads = Pads()
    waiting = None  # the player whose press the broker waits for
    gone = False    # an update replaces the broker

    def show():
        window.show({**lobby.state(), "update": updater.label, "dialog": updater.dialog()})

    def leave(player):
        nonlocal waiting
        lobby.left(player)
        show()  # the next step takes a second
        say(f"   {player} left")
        # Asking again gives the controller back, and waits for a new press.
        broker.ask("assign", player=player)
        waiting = player

    def events():
        nonlocal gone
        try:
            while not gone and (event := broker.event(timeout=0)):
                yield event
        except BrokerGone:
            if not updater.working:
                raise
            gone = True

    def act(word, player=None):
        """Do what a press asks for. Return how to continue, or None to stay here."""
        now = time.monotonic()
        if updater.dialog():
            if not player or now >= lobby.calm_until:
                updater.press(word)
            return None
        if word in LAYOUTS:
            lobby.choose(word)
            return None
        direct = word in ("start", "exit", "update") and (word != "start" or lobby.ready)
        action = word if direct else lobby.press(word, now, player)
        if action == "leave":
            leave(player)
        elif action == "update":
            updater.check()
        else:
            return action
        return None

    try:
        while True:
            if not gone and lobby.free() and waiting != lobby.free():
                waiting = lobby.free()
                broker.ask("assign", player=waiting)
            pads.scan()
            show()
            select.select([*([] if gone else [broker.sock]), window, *pads.open.values(),
                           *updater.files()], [], [], 0 if broker.events else inputs.SCAN_SECONDS)
            for event in events():
                player = event["player"]
                if event["event"] == "joined":
                    waiting = None
                    lobby.joined(player, event["name"], time.monotonic())
                    say(f"🎮 {player}: {event['name']}")
                elif event.get("kind") == "physical":
                    lobby.connection(player, event["event"] == "connected")
            updater.step()
            if gone and not updater.working and updater.restart is None:
                updater.restart = updater.text  # it failed, and we need the new broker
            if updater.restart is not None:
                show()
                return "restart"
            for player, word in [*pads.read(), *((None, word) for word in window.words())]:
                action = act(word, player) if player is None or player in lobby.pads else None
                if action:
                    lobby.starting = action == "start"
                    show()
                    return action
    finally:
        pads.close()
        updater.close()


def last_layout():
    try:
        layout = (paths.STATE / LAST_LAYOUT).read_text().strip()
    except OSError:
        return None
    return layout if layout in LAYOUTS else None


def remember_layout(layout):
    with contextlib.suppress(OSError):
        (paths.STATE / LAST_LAYOUT).write_text(layout + "\n")
