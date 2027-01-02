"""Shows live which player receives each button press: splitsteam doctor --input.

This reads the device files in /dev/splitsteam/pN, which are exactly what that
player's container gets as /dev/input. It needs no root, because the broker gives
those files to the user. It also reads gamepads that no player has.
"""
import collections
import fcntl
import os
import re
import select
import struct
import subprocess
import time
from pathlib import Path
from typing import NamedTuple

from . import paths
from .client import BrokerClient
from .paths import PLAYERS, Problem, container

PLAYER_INPUT = Path("/dev/splitsteam")  # the same as ROOT in the broker
HOST_INPUT = Path("/dev/input")
SYS_INPUT = Path("/sys/class/input")
SYS_RAW = Path("/sys/class/hidraw")
STEAM_CONTROLLER = re.compile(r"HID_ID=[0-9A-F]{4}:000028DE:0000130[2345]")  # as in the broker
EVENT = struct.Struct("llHHi")
EV_KEY, EV_ABS = 1, 3
KEY_A = 30
BTN_SOUTH = 0x130
HAT_X, HAT_Y = 0x10, 0x11
BUTTONS = {0x130: "A", 0x131: "B", 0x133: "X", 0x134: "Y", 0x136: "LB", 0x137: "RB",
           0x138: "LT", 0x139: "RT", 0x13a: "View", 0x13b: "Menu", 0x13c: "Guide",
           0x13d: "left stick", 0x13e: "right stick",
           0x220: "up", 0x221: "down", 0x222: "left", 0x223: "right"}
HATS = {(HAT_X, -1): "left", (HAT_X, 1): "right", (HAT_Y, -1): "up", (HAT_Y, 1): "down"}
SCAN_SECONDS = 0.5
# A Steam Controller's raw file has to be read at least this often. Linux keeps the last 64 of its
# reports, and there are 250 a second. Waiting for each of them would keep us busy.
RAW_SECONDS = 0.03
# How soon a virtual pad should follow a press. Slower ones count as unexplained,
# so if this is too short, the result is "no proof" and never a false pass.
CAUSE_SECONDS = 0.1


class Device(NamedTuple):
    player: str | None  # None: no player has it
    path: Path
    file: tuple         # changes when the pad reconnects
    name: str
    kind: str           # physical or virtual


class Press(NamedTuple):
    when: float
    device: Device
    button: str


def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def is_raw(path):
    """A Steam Controller's raw file, and not one that was added to a controller's normal file."""
    if "hidraw" not in path.name:
        return False
    name = path.name.rpartition("-")[2]
    return bool(STEAM_CONTROLLER.search(read(SYS_RAW / name / "device/uevent")))


def files_of(place):
    """The files that we read, in the folders of these players or controllers. place: a pattern."""
    return [*sorted(PLAYER_INPUT.glob(f"{place}/event*")),
            *filter(is_raw, sorted(PLAYER_INPUT.glob(f"{place}/*hidraw*")))]


class SteamController:
    """Turns the reports of a Steam Controller's raw file into what a normal file would say.

    The places are from Linux's hid-steam.c and SDL's controller_structs.h.
    """

    REPORTS = (0x42, 0x45, 0x47)
    BUTTONS = {0: 0x130, 1: 0x131, 2: 0x133, 3: 0x134, 4: 0x126, 5: 0x13e, 6: 0x13b, 7: 0x225,
               8: 0x227, 9: 0x137, 10: 0x221, 11: 0x223, 12: 0x222, 13: 0x220, 14: 0x13a,
               15: 0x13d, 16: 0x13c, 17: 0x224, 18: 0x226, 19: 0x136, 22: 0x122, 23: 0x139,
               26: 0x121, 27: 0x138}
    STICK = struct.Struct("<hh")  # the left one, right and up
    STEPS = 1024  # a stick is never quite still

    def __init__(self):
        self.held = None
        self.stick = (0, 0)

    def translate(self, report, now):
        if len(report) < 14 or report[0] not in self.REPORTS:
            return b""
        held = int.from_bytes(report[2:6], "little")
        x, y = self.STICK.unpack_from(report, 10)
        stick = (int(x / self.STEPS), int(-y / self.STEPS))
        when = int(now), int(now % 1 * 1e6)
        changed = 0 if self.held is None else held ^ self.held
        found = [EVENT.pack(*when, EV_KEY, code, held >> bit & 1)
                 for bit, code in self.BUTTONS.items() if changed >> bit & 1]
        found += [EVENT.pack(*when, EV_ABS, axis, value * self.STEPS)
                  for axis, value in enumerate(stick) if value != self.stick[axis]]
        self.held, self.stick = held, stick
        return b"".join(found)


class File:
    """A controller, open for reading. Raises OSError if it's gone."""

    def __init__(self, path, flags=os.O_RDONLY):
        self.raw = SteamController() if "hidraw" in path.name else None
        self.fd = os.open(path, (os.O_RDONLY if self.raw else flags) | os.O_NONBLOCK)

    def read(self):
        """All events since the last time. Empty if there are none."""
        if not self.raw:
            try:
                return os.read(self.fd, EVENT.size * 256)
            except BlockingIOError:
                return b""
        found = []
        while True:
            try:
                report = os.read(self.fd, 64)
            except BlockingIOError:
                report = b""
            if not report:
                return b"".join(found)
            found.append(self.raw.translate(report, time.time()))

    def stick_range(self, axis):
        return (-32768, 32767) if self.raw else axis_range(self.fd, axis)

    def close(self):
        os.close(self.fd)


def wait(files, timeout, others=()):
    """Wait until one of these may have something to read."""
    if any(each.raw for each in files):
        timeout = min(timeout, RAW_SECONDS)
    return select.select([*others, *(each.fd for each in files if not each.raw)], [], [], timeout)[0]


def is_gamepad(node):
    """Virtual keyboards can claim to have every button. Never listen to those."""
    words = read(SYS_INPUT / node / "device/capabilities/key").split()[::-1]

    def has(code):
        index, bit = divmod(code, 64)
        return index < len(words) and bool(int(words[index], 16) >> bit & 1)

    return has(BTN_SOUTH) and not has(KEY_A)


def describe(player, path):
    """Return the Device at a path, or None if it has just gone."""
    try:
        info = path.stat()
    except OSError:
        return None
    if "hidraw" in path.name:
        return Device(player, path, (info.st_rdev, info.st_ino), "Steam Controller", "physical")
    system = SYS_INPUT / path.name / "device"
    virtual = "/devices/virtual/input/" in str(system.resolve())
    return Device(player, path, (info.st_rdev, info.st_ino),
                  read(system / "name") or path.name, "virtual" if virtual else "physical")


# --- Taking a controller away from the games, without unplugging it

ABSINFO = struct.Struct("6i")  # value, minimum, maximum, ...
EVIOCGRAB = 0x40044590
X, Y, Z, RX, RY, RZ, GAS, BRAKE = 0, 1, 2, 3, 4, 5, 9, 10


def axis_range(fd, axis):
    """Return the lowest and highest value of a stick or trigger, or None if it has none."""
    buffer = bytearray(ABSINFO.size)
    try:
        fcntl.ioctl(fd, 2 << 30 | len(buffer) << 16 | ord("E") << 8 | 0x40 + axis, buffer)  # EVIOCGABS
    except OSError:
        return None
    _, low, high, *_ = ABSINFO.unpack(buffer)
    return (low, high) if high > low else None


def at_rest(ranges):
    """Where each axis is if nobody touches it. ranges: {axis: (lowest, highest)}"""
    found = {}
    for axis, (low, high) in ranges.items():
        # Some controllers use Z and RZ for the right stick, and others for the triggers.
        if axis in (X, Y, RX, RY) or axis in (Z, RZ) and RX not in ranges:
            found[axis] = (low + high + 1) // 2
        elif axis in (Z, RZ, GAS, BRAKE):
            found[axis] = low
        elif axis in (HAT_X, HAT_Y):
            found[axis] = 0
    return found


def grab(fd):
    """From now on, only we get what is pressed, until fd is closed. Raises OSError.

    For the games and Steam, the controller stays connected. Many games can't cope if it goes
    away. What is held now has to be let go for them first, or it would stay pressed: what we
    write here reaches everyone who reads this controller, as if it came from there.
    """
    held = bytearray(96)  # one bit for each button
    fcntl.ioctl(fd, 2 << 30 | len(held) << 16 | ord("E") << 8 | 0x18, held)  # EVIOCGKEY
    buttons = [code for code in range(len(held) * 8) if held[code // 8] >> code % 8 & 1]
    axes = (X, Y, Z, RX, RY, RZ, GAS, BRAKE, HAT_X, HAT_Y)
    ranges = {axis: found for axis in axes if (found := axis_range(fd, axis))}
    os.write(fd, b"".join([EVENT.pack(0, 0, EV_KEY, code, 0) for code in buttons]
                          + [EVENT.pack(0, 0, EV_ABS, *each) for each in at_rest(ranges).items()]
                          + [EVENT.pack(0, 0, 0, 0, 0)]))  # SYN_REPORT
    fcntl.ioctl(fd, EVIOCGRAB, 1)


def find_devices():
    """All devices the players have, and the gamepads that nobody has."""
    found = [describe(player, path) for player in PLAYERS
             for path in files_of(player)]
    given = {device.file[0] for device in found if device}
    for path in sorted(HOST_INPUT.glob("event*")):
        if is_gamepad(path.name):
            device = describe(None, path)
            if device and device.file[0] not in given:
                found.append(device)
    return [device for device in found if device]


def shared(devices):
    """Return the devices that more than one player has."""
    players = collections.defaultdict(set)
    for device in devices:
        if device.player:
            players[device.file[0]].add(device.player)
    return [device for device in devices if len(players[device.file[0]]) > 1]


def presses(device, data):
    """The button presses in raw input events."""
    found = []
    for seconds, micros, kind, code, value in EVENT.iter_unpack(data):
        button = None
        if kind == EV_KEY and value == 1:
            button = BUTTONS.get(code, f"button {code:#x}")
        elif kind == EV_ABS:
            button = HATS.get((code, value))
        if button:
            found.append(Press(seconds + micros / 1e6, device, button))
    return found


def seen_inside(player):
    """List the input devices from inside a running container, or None.

    Without links: raw-controllers.sh makes them, and the files are in the list anyway.
    """
    script = ('for f in /dev/input/* /dev/hidraw*; do '
              '[ -L "$f" ] || [ ! -e "$f" ] || stat -c "%n %t:%T" "$f"; done')
    try:
        done = subprocess.run([*paths.podman_command(), "exec", container(player), "sh", "-c", script],
                              check=False, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return None if done.returncode else sorted(done.stdout.splitlines())


def given_to(player):
    """The same list from outside: what the broker gave the player."""
    lines = []
    for path in (PLAYER_INPUT / player).glob("*"):
        try:
            number = path.stat().st_rdev
        except OSError:
            continue
        lines.append(f"/dev/input/{path.name} {os.major(number):x}:{os.minor(number):x}")
    return sorted(lines)


class Report:
    """Counts the presses, and notices the ones that reach the wrong player."""

    def __init__(self, say, players=PLAYERS):
        self.say, self.players = say, players
        self.counts = collections.Counter()  # (player, kind, name) -> presses
        self.latest = {}    # player -> when they last pressed a physical button
        self.problems = []  # without duplicates
        self.proven = set()  # players whose virtual pad followed their own press
        self.unexplained = 0  # virtual presses without a physical one

    def problem(self, text):
        if text not in self.problems:
            self.problems.append(text)
            self.say(f"  ❌ {text}")

    def add(self, batch):
        """Take the presses from all devices since the last time."""
        for when, device, button in sorted(batch, key=lambda press: press.when):
            who = device.player or "nobody"
            self.counts[who, device.kind, device.name] += 1
            self.say(f"  {who:<7} {button:<12} {device.name} ({device.kind})")
            if device.kind == "physical":
                self.latest[who] = when
            elif device.player:
                # A virtual pad only moves because of a physical one. If its
                # own player did nothing, somebody else's press got through.
                causes = [player for player, then in self.latest.items()
                          if 0 <= when - then <= CAUSE_SECONDS]
                if causes == [who]:
                    self.proven.add(who)
                elif not causes:
                    self.unexplained += 1
                elif who not in causes:
                    self.problem(f"a press by {' and '.join(sorted(causes))} "
                                 f"reached {who}, through {device.name}")

    def check(self, devices):
        for device in shared(devices):
            self.problem(f"more than one player has {device.name} ({device.path.name})")

    def doubts(self):
        """Why the presses so far don't prove that the pads are kept apart."""
        found = []
        pressed = {who for who, kind, _ in self.counts if kind == "physical"}
        for player in self.players:
            if player not in pressed:
                found.append(f"{player} pressed nothing")
            elif player not in self.proven:
                found.append(f"{player}'s virtual pad never followed a press by {player} alone. "
                             "Is Steam Input on, and a game running?")
        if self.unexplained:
            found.append(f"{self.unexplained} presses on virtual pads had no physical press "
                         "just before them")
        if any(who == "nobody" and kind == "virtual" for who, kind, _ in self.counts):
            found.append("a virtual pad that no player has reacted too. "
                         "Is Steam running on the PC itself?")
        return found

    def finish(self):
        """Print the result. Return the exit code: 0 only if it's proven."""
        self.say("\nPresses received")
        for (who, kind, name), count in sorted(self.counts.items()):
            self.say(f"  {who:<7} {count:>5}  {name} ({kind})")
        if not self.counts:
            self.say("  none")
        if self.problems:
            self.say("\n❌ The controllers are NOT kept apart:")
        elif self.doubts():
            self.say("\n⚠️  No press reached the wrong player, but this isn't proof yet:")
        else:
            self.say("\n✅ Every press reached only the player who made it")
            return 0
        for text in self.problems or self.doubts():
            self.say(f"  - {text}")
        return 1


class Monitor:
    """Keeps all devices open while pads come and go."""

    def __init__(self, report, say):
        self.report, self.say = report, say
        self.open = {}       # Device -> File
        self.refused = collections.Counter()

    def scan(self):
        devices = find_devices()
        self.report.check(devices)
        for device in self.open.keys() - set(devices):
            self.forget(device)
        for device in devices:
            if device in self.open:
                continue
            try:
                self.open[device] = File(device.path)
            except OSError as error:
                # Once is normal: the broker is still handing it over.
                self.refused[device] += 1
                if self.refused[device] == 2:
                    self.say(f"  ⚠️  Can't read {device.name}: {error.strerror}")
                continue
            self.say(f"  {device.player or 'nobody':<7} has {device.name} ({device.kind})")

    def forget(self, device):
        self.open.pop(device).close()
        self.say(f"  {device.player or 'nobody':<7} lost {device.name} ({device.kind})")

    def read(self, timeout):
        """Wait for input, and report all of it in the order it was made."""
        wait(self.open.values(), timeout)
        batch = []
        for device, file in list(self.open.items()):
            try:
                batch += presses(device, file.read())
            except OSError:  # unplugged
                self.forget(device)
        self.report.add(batch)

    def close(self):
        for file in self.open.values():
            file.close()
        self.open = {}


def check_containers(report, say):
    """Compare what is inside each container with what the broker gave it."""
    for player in report.players:
        for _ in range(3):  # a pad may come or go between the two looks
            inside, given = seen_inside(player), given_to(player)
            if inside is None or inside == given:
                break
            time.sleep(0.5)
        if inside is None:
            say(f"  ⚠️  Can't look inside {player}'s container")
        elif inside != given:
            report.problem(f"{player}'s container doesn't see exactly its own devices: "
                           f"{inside} instead of {given}")
        else:
            say(f"  ✓ {player}'s container sees only its own {len(given)} device files")


def playing():
    """The players that have a controller, or None without a session."""
    broker = BrokerClient()
    try:
        status = broker.ask("status")
    finally:
        broker.close()
    if not status["active"]:
        return None
    return [player for player, details in status["players"].items() if details["joined"]]


def watch(say):
    players = playing()
    if players is None:
        raise Problem("no session is running. Start splitsteam play first, "
                      "then run this in a second terminal")
    if not players:
        raise Problem("nobody is playing yet. Choose Start on the join screen first")
    report = Report(say, players)
    monitor = Monitor(report, say)
    say("🔎 Checking the containers")
    check_containers(report, say)
    say("\n🎮 Press buttons, one player at a time. The other controllers stay still.\n"
        "   Ctrl+C shows the result. So does ending the session.\n")
    try:
        next_scan = 0
        while PLAYER_INPUT.exists():
            if time.monotonic() >= next_scan:
                monitor.scan()
                next_scan = time.monotonic() + SCAN_SECONDS
            monitor.read(max(0, next_scan - time.monotonic()))
    except KeyboardInterrupt:
        pass
    finally:
        monitor.close()
    if PLAYER_INPUT.exists():
        say("\n🔎 Checking the containers again")
        check_containers(report, say)
    return report.finish()
