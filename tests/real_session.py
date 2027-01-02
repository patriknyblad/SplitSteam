"""A whole session of the SplitSteam that is installed here, with two virtual controllers.

For tests/real_pc.py, which says what this needs. Only Steam and Gamescope are stand-ins, from
tests/standin. The broker, KWin, the join screen and all containers are real, on a desktop without
a monitor. What counts is what the players' programs read and what the screen shows. Not in Game
Mode: KWin needs a graphics card there.
"""
import contextlib
import json
import os
import re
import select
import shutil
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path.home()
DATA = HOME / ".local/share/splitsteam"
IMAGE = "localhost/splitsteam-standin"  # the player image with our stand-ins
WIDTH, HEIGHT = 1280, 720
COLORS = {"p1": (200, 40, 40), "p2": (40, 40, 200)}  # of tests/standin/gamescope
SECONDS = 60  # for anything to happen
QUIET_SECONDS = 1.5  # for something not to happen
STEPS = 0.1

# Linux makes these out of button 1, 2, ... of a gamepad.
A, B, X, Y, LB, RB, SELECT, START, GUIDE = 0, 1, 3, 4, 6, 7, 10, 11, 12
CODES = {number: hex(0x130 + number) for number in range(15)}
CREATE, DESTROY, INPUT = 11, 1, 12  # UHID_CREATE2, UHID_DESTROY, UHID_INPUT2
# 16 buttons, four axes and a D-pad.
REPORTS = bytes.fromhex("05010905a101" "0509190129101500250175019510" "8102"
                        "05010930093109330934150026ff0075089504" "8102"
                        "0939150125083500463b016514750495018142" "750495018103" "c0")
# A Steam Controller, as far as we use it: a mouse, and reports with everything. Its number here is 3.
STEAM_REPORTS = bytes.fromhex("05010902a10185400901a1000509190129021500250175019502" "8102750695018101"
                              "050109300931158125" "7f750895028106c0c0"
                              "0600ff0901a101854209011500" "26ff00750895358102c0")
STEAM_BITS = {A: 0, B: 1, X: 2, Y: 3, LB: 19, RB: 9, SELECT: 14, GUIDE: 16}
NAMES = {1: "Test controller 1", 2: "Test controller 2", 3: "Steam Controller"}


class Broken(Exception):
    """Something didn't happen as it should."""


def ok(text):
    print(f"   ✓ {text}", flush=True)


def until(what, check, seconds=SECONDS):
    """Wait until check() says something true, and return that."""
    end = time.monotonic() + seconds
    while not (found := check()):
        if time.monotonic() > end:
            raise Broken(f"this didn't happen in {seconds} seconds: {what}")
        time.sleep(STEPS)
    return found


# --- Controllers, which need root

def as_root():
    """Reads lines such as "1 press 0", "2 down 12", "2 up 12", "1 plug" or "1 unplug"."""
    files = {}

    def send(pad, buttons):
        if pad == "3":
            bits = sum(1 << to for button, to in STEAM_BITS.items() if buttons >> button & 1)
            os.write(files[pad], struct.pack("<IHBBI48x", INPUT, 54, 0x42, 0, bits))
            return
        os.write(files[pad], struct.pack("<IHHBBBBB", INPUT, 7, buttons, 127, 127, 127, 127, 0))

    for line in sys.stdin:
        pad, what, *number = line.split()
        bit = 1 << int(number[0]) if number else 0
        if what == "plug":
            files[pad] = os.open("/dev/uhid", os.O_RDWR | os.O_CLOEXEC)
            if pad == "3":
                os.write(files[pad], struct.pack(
                    "<I128s64s64sHHIIII", CREATE, b"Valve Software Steam Controller", b"test/3", b"serial3",
                    len(STEAM_REPORTS), 3, 0x28de, 0x1302, 0, 0) + STEAM_REPORTS)
                print("done", flush=True)
                continue
            os.write(files[pad], struct.pack(
                "<I128s64s64sHHIIII", CREATE, f"Test controller {pad}".encode(), f"test/{pad}".encode(),
                f"serial{pad}".encode(), len(REPORTS), 3, 0x1209, int(pad), 0, 0) + REPORTS)
        elif what == "unplug":
            os.write(files[pad], struct.pack("<I", DESTROY))
            os.close(files.pop(pad))
        else:
            if what in ("press", "down"):
                if pad == "3":
                    send(pad, 0)  # a real one sends this all the time
                send(pad, bit)
                time.sleep(0.06)
            if what in ("press", "up"):
                send(pad, 0)
                time.sleep(0.06)
        print("done", flush=True)


class Pads:
    def __init__(self):
        self.process = subprocess.Popen(["sudo", sys.executable, "-B", __file__, "--root"],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def do(self, pad, what, number=""):
        self.process.stdin.write(f"{pad} {what} {number}\n")
        self.process.stdin.flush()
        if self.process.stdout.readline() != "done\n":
            raise Broken("the virtual controllers stopped")

    def press(self, pad, button):
        self.do(pad, "press", button)

    def several(self, pad, button, times, hold):
        for _ in range(times - 1):
            self.press(pad, button)
        self.do(pad, "down", button)
        time.sleep(hold)
        self.do(pad, "up", button)

    def close(self):
        self.process.stdin.close()
        self.process.wait(10)


# --- The screen

class Screen:
    """A desktop without a monitor: KWin from the player image, which has no other one around it."""

    CONTAINER = "real-desktop"
    SCREENSHOT = ("rm -f shot; exec 3> shot; busctl --user --json=short call org.kde.KWin.ScreenShot2 "
                  "/org/kde/KWin/ScreenShot2 org.kde.KWin.ScreenShot2 CaptureWorkspace 'a{sv}h' 0 3")

    def __init__(self, folder):
        self.place = Path(os.environ["XDG_RUNTIME_DIR"], self.CONTAINER)  # the same path inside
        self.place.mkdir(mode=0o700, exist_ok=True)
        self.bus = f"DBUS_SESSION_BUS_ADDRESS=unix:path={self.place}/bus"
        self.log = open(folder / "desktop.log", "w")  # pylint: disable=consider-using-with
        self.process = subprocess.Popen(
            ["podman", "run", "--rm", "--replace", "--init", "--name", self.CONTAINER, "--network", "none",
             "--userns", "keep-id:uid=1000,gid=1000", "--volume", f"{self.place}:{self.place}",
             "--workdir", self.place, "--env", f"XDG_RUNTIME_DIR={self.place}", "--env", self.bus,
             "--env", "KWIN_SCREENSHOT_NO_PERMISSION_CHECKS=1", IMAGE, "sh", "-c",
             f"dbus-daemon --session --fork --nopidfile --address=unix:path={self.place}/bus; "
             "exec kwin_wayland --virtual --no-lockscreen --no-global-shortcuts --socket wayland-0 "
             f"--width {WIDTH} --height {HEIGHT}"], stdout=self.log, stderr=self.log)
        until("the desktop opens", (self.place / "wayland-0").is_socket)
        until("the desktop draws", self.picture)

    def environ(self):
        environ = {**os.environ, "WAYLAND_DISPLAY": str(self.place / "wayland-0"), "XDG_CURRENT_DESKTOP": "KDE"}
        environ.pop("DISPLAY", None)
        return environ

    def picture(self):
        """Rows of bytes: red, green and blue for each pixel. None if KWin has no answer yet."""
        done = subprocess.run(["podman", "exec", self.CONTAINER, "sh", "-c", self.SCREENSHOT], check=False,
                              stdout=subprocess.PIPE, stderr=self.log, text=True)
        if done.returncode:
            return None
        found = {name: value["data"] for name, value in json.loads(done.stdout)["data"][0].items()}
        if (found["width"], found["height"]) != (WIDTH, HEIGHT):
            raise Broken(f"the desktop has another size: {found}")
        shot, across = self.place / "shot", found["stride"]
        until("the picture is complete", lambda: shot.stat().st_size >= across * HEIGHT, 10)
        data = shot.read_bytes()
        # QImage::Format. In memory, the first ones are blue, green, red, and the others the other way.
        order = {4: (2, 1, 0), 5: (2, 1, 0), 6: (2, 1, 0), 16: (0, 1, 2), 17: (0, 1, 2), 18: (0, 1, 2)}
        if found["format"] not in order:
            raise Broken(f"the picture has an unknown format: {found}")
        rows = []
        for row in range(HEIGHT):
            line = data[across * row:][:4 * WIDTH]
            pixels = bytearray(3 * WIDTH)
            for place, source in enumerate(order[found["format"]]):
                pixels[place::3] = line[source::4]
            rows.append(pixels)
        return rows

    def shows(self, where):
        """Is each of these areas filled? where: {(left, top, width, height): colour}"""
        rows = self.picture()
        for (left, top, width, height), color in where.items():
            for x in (left + 4, left + width // 2, left + width - 5):
                for y in (top + 4, top + height * 2 // 3, top + height - 5):  # a mouse is in the middle
                    if any(abs(have - want) > 6 for have, want in zip(rows[y][3 * x:3 * x + 3], color)):
                        return False
        return True

    def describe(self):
        """A small picture in letters: each player's number, # for other colours, . for black."""
        letters = {color: player[1] for player, color in COLORS.items()}
        rows = self.picture()
        lines = []
        for y in range(HEIGHT // 24, HEIGHT, HEIGHT // 12):
            pixels = [tuple(rows[y][3 * x:3 * x + 3]) for x in range(8, WIDTH, 16)]
            lines.append("".join(letters.get(pixel, "#" if max(pixel) > 30 else ".") for pixel in pixels))
        return "\n".join(lines)

    def save(self, path):
        raw = b"".join(b"\0" + row for row in self.picture())

        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        path.write_bytes(b"\x89PNG\r\n\x1a\n"
                         + chunk(b"IHDR", struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0))
                         + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    def close(self):
        subprocess.run(["podman", "rm", "--force", "--ignore", "--time", "2", self.CONTAINER], check=False,
                       stdout=subprocess.DEVNULL)
        self.process.wait(10)
        self.log.close()
        shutil.rmtree(self.place)


# --- SplitSteam

class Play:
    """splitsteam play, as Steam starts it."""

    def __init__(self, environ):
        self.lines, self.rest, self.seen = [], b"", 0
        self.process = subprocess.Popen([HOME / ".local/bin/splitsteam", "play"], env=environ,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, start_new_session=True)

    def read(self):
        while select.select([self.process.stdout], [], [], 0)[0]:
            data = os.read(self.process.stdout.fileno(), 4096)
            if not data:
                break
            *lines, self.rest = (self.rest + data).split(b"\n")
            for line in lines:
                self.lines.append(line.decode())
                print("   |", self.lines[-1], flush=True)

    def says(self, pattern, seconds=SECONDS):
        """Wait for a line after the last one that we waited for."""
        def check():
            ended = self.process.poll() is not None
            self.read()
            for number in range(self.seen, len(self.lines)):
                if re.search(pattern, self.lines[number]):
                    self.seen = number + 1
                    return True
            if ended:
                raise Broken(f"SplitSteam ended, and never said {pattern!r}")
            return False
        until(f"SplitSteam says {pattern!r}", check, seconds)

    def ends(self):
        def check():
            self.read()
            return self.process.poll() is not None
        until("SplitSteam ends", check)
        self.read()
        return self.process.returncode

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            with contextlib.suppress(Broken):
                self.ends()
        self.process.stdout.close()


class Heard:
    """What a player's programs got from their controllers."""

    def __init__(self, player):
        self.player = player
        self.file = DATA / "players" / player / "home/heard"
        self.seen = 0

    def new(self):
        lines = self.file.read_text().splitlines() if self.file.exists() else []
        return lines[self.seen:]

    def gets(self, line):
        def check():
            lines = self.new()
            if line not in lines:
                return False
            self.seen += lines.index(line) + 1
            return True
        try:
            until(f"{self.player} gets {line!r}", check, 15)
        except Broken as problem:
            raise Broken(f"{problem}. But: {self.new()}") from None

    def forget(self):
        self.seen += len(self.new())

    def buttons(self):
        return [line for line in self.new() if re.search(r" 0x[0-9a-f]+ [01]$", line)]


def nobody_hears(*players):
    time.sleep(QUIET_SECONDS)
    for each in players:
        if each.buttons():
            raise Broken(f"{each.player} got what isn't theirs: {each.buttons()}")


def podman(*words):
    return subprocess.run(["podman", *words], check=True, capture_output=True, text=True).stdout.split()


def remains(before=()):
    """What should be gone after a session. before: what was there before it."""
    found = [f"container {name}" for name in podman("ps", "--all", "--format", "{{.Names}}")
             if name.startswith("splitsteam")]
    found += [f"device {path}" for path in Path("/dev/splitsteam").glob("*/*")]
    for path in Path("/proc").glob("[0-9]*/comm"):
        with contextlib.suppress(OSError):
            if re.match(r"gamescope|kwin_wayland|steam$|splitsteam", path.read_text()):
                found.append(f"process {path.parent.name}, {path.read_text().strip()}")
    return [each for each in found if each not in before]


def session(pads, screen, pictures):
    """All of it. Raises Broken."""
    left = (0, 0, WIDTH // 2, HEIGHT)
    right = (WIDTH // 2, 0, WIDTH // 2, HEIGHT)
    one, two = Heard("p1"), Heard("p2")

    def only(pad, button, player, other):
        """What is pressed there reaches this player, also from their own Steam, and no other."""
        player.forget()
        other.forget()
        pads.press(pad, button)
        for name in (NAMES[pad], f"Virtual {player.player}"):
            player.gets(f"{name} {CODES[button]} 1")
        nobody_hears(other)

    def picture(name, where):
        try:
            until(f"the screen looks right: {name}", lambda: screen.shows(where), 30)
        finally:
            screen.save(pictures / f"{name}.png")

    side_by_side = {left: COLORS["p1"], right: COLORS["p2"]}
    before = remains()
    play = Play(screen.environ())
    try:
        play.says("Desktop, 1280x720 at 60 Hz")
        for pad in (1, 2):
            def join(pad=pad):
                pads.press(pad, A)  # until the join screen is there
                time.sleep(1)
                play.read()
                return any(f"Test controller {pad}" in line for line in play.lines)
            until(f"controller {pad} joins", join)
            play.says(f"Controller {pad}: Test controller {pad}")
        time.sleep(1)
        screen.save(pictures / "join-screen.png")
        pads.press(1, A)
        play.says("Starting 2 screens")
        ok("two controllers join, and start the session")

        for player, pad in (one, 1), (two, 2):
            player.gets(f"found Test controller {pad}")
            player.gets(f"found Virtual {player.player}")
        picture("players", side_by_side)
        ok("each player has a half of the screen")
        only(1, X, one, two)
        only(2, Y, two, one)
        ok("each controller reaches only its own player, and so do the ones that Steam makes")

        def menu(pad, button):
            pads.several(pad, button, 3, 1.5)
            play.says("The menu is open")
            until("the menu is in front", lambda: not screen.shows({left: COLORS["p1"]})
                  and not screen.shows({right: COLORS["p2"]}))
            time.sleep(1.5)  # it ignores presses at first
            one.forget()
            two.forget()

        def resume(pad):
            pads.press(pad, A)
            play.says("Everyone continues")

        menu(1, SELECT)
        screen.save(pictures / "menu.png")
        pads.press(2, X)
        nobody_hears(one, two)
        ok("Select three times opens the menu, and the games get nothing meanwhile")
        pads.press(1, RB)
        resume(2)
        two.gets("found Test controller 1")
        picture("after-the-menu", side_by_side)
        only(1, X, two, one)
        only(2, X, two, one)
        ok("the first controller moves to the second player")
        menu(2, GUIDE)
        pads.press(1, LB)
        resume(2)
        one.gets("found Test controller 1")
        only(1, X, one, two)
        only(2, X, two, one)
        ok("it goes back to the first one, who was alone")

        pads.do(2, "unplug")
        two.gets("lost Test controller 2")
        pads.do(2, "plug")
        # Its file can have the same number as before, so Steam may find it a moment too early.
        play.says(r"p2 connected: Test controller 2 \(physical\)")
        time.sleep(1)
        only(2, X, two, one)
        ok("a controller that reconnects comes back to its player")

        one.forget()
        two.forget()
        podman("exec", "splitsteam-p2", "sh", "-c",
               "dbus-send --system --print-reply --dest=org.freedesktop.login1 /org/freedesktop/login1 "
               "org.freedesktop.login1.Manager.Reboot boolean:true || true")
        play.says("p2 restarts")
        two.gets("started")
        two.gets("found Test controller 2")
        picture("after-a-restart", side_by_side)
        only(2, X, two, one)
        only(1, X, one, two)
        ok("\"Restart\" in Steam's menu restarts that player, and the other one plays on")

        podman("kill", "splitsteam-join")
        time.sleep(1)
        menu(1, SELECT)
        resume(1)
        picture("after-a-new-menu", side_by_side)
        only(1, X, one, two)
        ok("the menu opens again after its window was gone")

        menu(1, SELECT)
        pads.press(3, A)
        play.says("Controller 3: Steam Controller")
        time.sleep(1)
        pads.press(3, X)
        nobody_hears(one, two)
        pads.press(3, RB)
        resume(2)
        until("somebody gets the Steam Controller", lambda: [
            each for each in (one, two) if f"found {NAMES[3]}" in each.new()], 15)
        where = [each for each in (one, two) if f"found {NAMES[3]}" in each.new()]
        if len(where) != 1:
            raise Broken("both players have the Steam Controller")
        mine, other = (one, two) if where == [one] else (two, one)
        only(3, X, mine, other)
        mouse = [path for path in Path("/sys/class/input").glob("event*")
                 if "28DE:1302" in str(path.resolve())]
        if not mouse or any(Path("/dev/input", path.name).stat().st_mode & 0o77 for path in mouse):
            raise Broken(f"the desktop can still use the Steam Controller as a mouse: {mouse}")
        menu(3, GUIDE)
        pads.press(3, X)
        nobody_hears(one, two)
        resume(3)
        only(3, X, mine, other)
        # Many games never notice that a controller came back.
        since = mine.file.read_text().rpartition(f"found {NAMES[3]}")[2]
        if "lost" in since:
            raise Broken(f"{mine.player} lost a controller in the menu: {since}")
        only(1, X, one, two)
        ok("a Steam Controller joins, plays, opens the menu and goes on, never disconnects, and is no mouse")

        pads.several(1, SELECT, 5, 2.5)
        play.says("everything stops")
        code = play.ends()
        if code not in (0, 143):
            raise Broken(f"SplitSteam ended with {code}")
        until("everything of the session is gone", lambda: not remains(before), 10)
        ok("Select five times ends everything, and nothing is left")
    except BaseException:
        screen.save(pictures / "broken.png")
        print(screen.describe(), flush=True)
        raise
    finally:
        play.close()


def run(folder):
    """folder: for the pictures and logs."""
    image = re.search("^image=(.*)$", (DATA / "current/release.txt").read_text(), re.MULTILINE)[1]
    subprocess.run(["podman", "build", "--quiet", "--build-arg", f"IMAGE={image}", "--tag",
                    IMAGE, REPO / "tests/standin"], check=True)
    # As prepare_image in install.sh: the first container is slow.
    podman("run", "--rm", "--network", "none", "--userns", "keep-id:uid=1000,gid=1000",
           "--entrypoint", "/bin/true", IMAGE)
    release = DATA / "current/release.txt"
    before = release.read_text()
    release.write_text(before.replace(f"image={image}", f"image={IMAGE}:latest"))
    screen = pads = None
    try:
        screen, pads = Screen(folder), Pads()
        for pad in NAMES:
            pads.do(pad, "plug")
        session(pads, screen, folder)
    finally:
        for each in (pads, screen):
            if each:
                each.close()
        release.write_text(before)
        subprocess.run(["podman", "rmi", "--force", IMAGE], check=False,
                       stdout=subprocess.DEVNULL)


if __name__ == "__main__" and sys.argv[1:] == ["--root"]:
    as_root()
