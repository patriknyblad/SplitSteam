#!/usr/bin/env python3
"""Does SDL in the player image find a controller's raw file (hidraw), only for its player,
and again after it moves or reconnects? Steam uses SDL too.

Makes a virtual controller with /dev/uhid and runs our real broker, so it needs root through
sudo, and a PC where nothing else matters, such as CI. Usage: tests/raw_controllers.py IMAGE
"""
import ctypes
import json
import os
import select
import struct
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
SECONDS = 20
CREATE, DESTROY, INPUT = 11, 1, 12  # UHID_CREATE2, UHID_DESTROY, UHID_INPUT2, from linux/uhid.h
# An Amazon Luna controller: SDL reads the raw file of that one itself, as of a PS5 controller, and
# Linux needs no driver for it. 16 buttons and seven axes. The last one stands for a gyro here.
VENDOR, PRODUCT = 0x1949, 0x0419
REPORTS = bytes.fromhex("05010905a1018501" "05091901291015002501750195108102"
                        "05011930293626ff00750895078102" "c0")


class Controller:
    def __init__(self):
        self.fd = os.open("/dev/uhid", os.O_RDWR | os.O_CLOEXEC)
        os.write(self.fd, struct.pack("<I128s64s64sHHIIII", CREATE, b"Test controller", b"test",
                                      b"serial", len(REPORTS), 3, VENDOR, PRODUCT, 0, 0) + REPORTS)

    def send(self, buttons, gyro):
        os.write(self.fd, struct.pack("<IHBHB6B", INPUT, 10, 1, buttons, 8,
                                      127, 127, 127, 127, 0, gyro))

    def close(self):
        os.write(self.fd, struct.pack("<I", DESTROY))
        os.close(self.fd)


def as_root(uid, gid):
    """The controller and the broker. Takes one command in each line."""
    sys.path.insert(0, str(REPO / "broker"))
    import broker  # pylint: disable=import-outside-toplevel
    session = broker.Session(broker, uid, gid, lambda event: print(json.dumps(event), flush=True))
    controller = Controller()
    try:
        session.listen(True)
        session.raw(True)
        while True:
            ready = select.select([sys.stdin, *session.listening], [], [], 0.2)[0]
            for fd in ready:
                if fd is not sys.stdin:
                    session.input_ready(fd)
            session.tick()
            if sys.stdin not in ready:
                continue
            command, *values = os.read(0, 100).decode().split() or ["end"]
            if command == "end":
                return
            if command == "press":
                controller.send(1, 0)
                controller.send(0, 0)
            elif command == "button":  # hold the first one, or let go
                controller.send(int(values[0]), 0)
            elif command == "gyro":
                controller.send(0, int(values[0]))
            elif command == "assign":
                session.assign(1, values[0])
            elif command == "raw":
                session.raw(values[0] == "on")
            elif command == "reconnect":
                controller.close()
                controller = Controller()
    finally:
        controller.close()
        session.close()


def as_player():
    """In the container: says what SDL finds and reads."""
    sdl = ctypes.CDLL("libSDL3.so.0")

    class Info(ctypes.Structure):
        _fields_ = [("path", ctypes.c_char_p), ("vendor", ctypes.c_ushort)]

    sdl.SDL_hid_enumerate.restype = ctypes.POINTER(Info)
    sdl.SDL_hid_enumerate.argtypes = [ctypes.c_ushort, ctypes.c_ushort]
    sdl.SDL_hid_free_enumeration.argtypes = [ctypes.POINTER(Info)]
    sdl.SDL_hid_open_path.restype = ctypes.c_void_p
    sdl.SDL_hid_open_path.argtypes = [ctypes.c_char_p]
    sdl.SDL_hid_close.argtypes = [ctypes.c_void_p]
    sdl.SDL_hid_read_timeout.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]
    if sdl.SDL_hid_init():
        print("SDL can't start", flush=True)
        return
    print("ready", flush=True)
    device = count = None
    buffer = ctypes.create_string_buffer(64)
    while True:
        # Only if SDL says that something has changed, as Steam would notice it.
        now = sdl.SDL_hid_device_change_count()
        if device is None and now != count:
            count = now
            found = sdl.SDL_hid_enumerate(VENDOR, PRODUCT)
            if found:
                device = sdl.SDL_hid_open_path(found.contents.path)
                if device:
                    print("open", flush=True)
                sdl.SDL_hid_free_enumeration(found)
        if device is None:
            time.sleep(0.05)
            continue
        size = sdl.SDL_hid_read_timeout(device, buffer, 64, 100)
        if size < 0:
            sdl.SDL_hid_close(device)
            device = None
            print("gone", flush=True)
        elif size and buffer.raw[9]:
            print("gyro", buffer.raw[9], flush=True)


def as_game():
    """In the container: a program that lets SDL choose between the files, as Steam does."""
    sdl = ctypes.CDLL("libSDL3.so.0")
    number = ctypes.c_uint32
    sdl.SDL_GetJoysticks.restype = ctypes.POINTER(number)
    sdl.SDL_GetJoysticks.argtypes = [ctypes.POINTER(ctypes.c_int)]
    sdl.SDL_OpenJoystick.restype, sdl.SDL_OpenJoystick.argtypes = ctypes.c_void_p, [number]
    sdl.SDL_CloseJoystick.argtypes = sdl.SDL_JoystickConnected.argtypes = [ctypes.c_void_p]
    sdl.SDL_GetJoystickButton.argtypes = [ctypes.c_void_p, ctypes.c_int]
    sdl.SDL_JoystickConnected.restype = sdl.SDL_GetJoystickButton.restype = ctypes.c_bool
    sdl.SDL_GetJoystickPathForID.restype = ctypes.c_char_p
    sdl.SDL_GetJoystickPathForID.argtypes = [number]
    sdl.SDL_free.argtypes = [ctypes.c_void_p]
    sdl.SDL_Init.restype, sdl.SDL_Init.argtypes = ctypes.c_bool, [number]
    sdl.SDL_SetHint.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    sdl.SDL_SetHint(b"SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", b"1")
    print("ready", flush=True)
    time.sleep(3)  # Steam needs longer. Its files are there by then
    if not sdl.SDL_Init(0x200):  # SDL_INIT_JOYSTICK
        print("SDL can't start", flush=True)
        return
    pad, held = None, False
    while True:
        time.sleep(0.02)
        sdl.SDL_UpdateJoysticks()
        count = ctypes.c_int()
        found = sdl.SDL_GetJoysticks(ctypes.byref(count))
        first = found[0] if count.value else None
        sdl.SDL_free(found)
        if count.value > 1:
            print("more than one controller", flush=True)
        if pad and not sdl.SDL_JoystickConnected(pad):
            sdl.SDL_CloseJoystick(pad)
            pad, held = None, False
            print("gone", flush=True)
        if not pad:
            if first:
                pad = sdl.SDL_OpenJoystick(first)
                print("open", sdl.SDL_GetJoystickPathForID(first).decode(), flush=True)
        elif sdl.SDL_GetJoystickButton(pad, 0) != held:
            held = not held
            print("down" if held else "up", flush=True)


class Lines:
    """Waits for a line from a program, and remembers all of them."""

    def __init__(self, name, process):
        self.name, self.process, self.all, self.rest = name, process, [], b""

    def wait(self, wanted):
        end = time.monotonic() + SECONDS
        while time.monotonic() < end:
            if select.select([self.process.stdout], [], [], 0.2)[0]:
                data = os.read(self.process.stdout.fileno(), 4096)
                *lines, self.rest = (self.rest + data).split(b"\n")
                self.all += [line.decode() for line in lines]
                if not data:
                    break
            for number, line in enumerate(self.all):
                if wanted in line:
                    del self.all[:number + 1]
                    return
        raise SystemExit(f"❌ {self.name} never said {wanted!r}, but: {self.all}")

    def quiet(self):
        """Nothing came since the last wait."""
        time.sleep(1)
        if select.select([self.process.stdout], [], [], 0)[0] or self.all:
            raise SystemExit(f"❌ {self.name} got something: {self.all} "
                             f"{os.read(self.process.stdout.fileno(), 4096)}")

    def say(self, text):
        self.process.stdin.write(f"{text}\n".encode())
        self.process.stdin.flush()
        time.sleep(0.1)


def start_player(image, player, what):
    """A container as in session.py. what: --player or --game."""
    name = f"raw-test-{player}"
    lines = Lines(player, subprocess.Popen(
        ["podman", "run", "--rm", "--init", "--replace", "--name", name, "--network", "none",
         "--userns", "keep-id:uid=1000,gid=1000", "--security-opt", "label=disable",
         "--security-opt", "seccomp=unconfined", "--security-opt", "unmask=ALL",
         "-v", f"/dev/splitsteam/{player}:/dev/input:rw,dev", "-v", f"{REPO}:/repo:ro",
         "-e", "XDG_RUNTIME_DIR=/tmp/xdg", "-e", "SDL_HIDAPI_UDEV=0",
         "-e", "SDL_JOYSTICK_DISABLE_UDEV=1",
         "--mount", "type=tmpfs,tmpfs-mode=755,notmpcopyup,destination=/sys/class/hidraw", image,
         "python3", "/repo/tests/raw_controllers.py", what],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE))
    lines.wait("ready")
    subprocess.run(["podman", "exec", "--detach", "--user", "0", name, "raw-controllers.sh"],
                   check=True, stdout=subprocess.DEVNULL)
    return lines


def stop_players():
    subprocess.run(["podman", "rm", "--force", "--ignore", "--time", "0", "raw-test-p1", "raw-test-p2"],
                   check=False, stdout=subprocess.DEVNULL)


def steam_follows(root, image):
    """It reads the raw file, and the normal one while the menu is open. Never both, and never none.

    The first player's controller is there before their Steam starts. The others' come later.
    """
    root.say("assign p1")
    one, two = (start_player(image, player, "--game") for player in ("p1", "p2"))

    def works(player, other):
        time.sleep(3)  # until the normal file is there too
        root.say("button 1")
        player.wait("down")
        root.say("button 0")
        player.wait("up")
        player.quiet()
        other.quiet()

    one.wait("open /dev/hidraw")
    works(one, two)
    print("✓ Steam has a controller that was there before it")
    for turn in ("once", "twice"):
        root.say("raw off")
        one.wait("gone")
        one.wait("open /dev/input")
        root.say("raw on")
        one.wait("gone")
        one.wait("open /dev/hidraw")
        works(one, two)
        print(f"✓ it has it again after the menu, {turn}")
        for name, player, other in (("p2", two, one), ("p1", one, two)):
            root.say("raw off")
            other.wait("gone")
            other.wait("open /dev/input")
            root.say(f"assign {name}")
            other.wait("gone")
            player.wait("open /dev/input")
            root.say("raw on")
            player.wait("gone")
            player.wait("open /dev/hidraw")
            works(player, other)
        print(f"✓ it goes to another player in the menu and back, {turn}")
    root.say("raw off")
    one.wait("open /dev/input")
    root.say("assign p2")
    two.wait("open /dev/input")
    root.say("assign p1")
    one.wait("open /dev/input")
    root.say("raw on")
    one.wait("open /dev/hidraw")
    two.wait("gone")
    works(one, two)
    print("✓ it goes away and back while the menu is open")
    root.say("reconnect")
    one.wait("gone")
    one.wait("open /dev/hidraw")
    works(one, two)
    print("✓ it reconnects there")


def main(image):
    subprocess.run(["sudo", "modprobe", "uhid"], check=True)
    pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE}
    root = Lines("the broker", subprocess.Popen(["sudo", sys.executable, __file__, "--root",
                                                 str(os.getuid()), str(os.getgid())], **pipes))
    try:
        time.sleep(2)  # the broker makes the folders
        one, two = (start_player(image, player, "--player") for player in ("p1", "p2"))

        root.say("press")
        root.wait("joined")
        one.quiet()
        two.quiet()
        print("✓ nobody has it before the start")

        root.say("assign p1")
        one.wait("open")
        root.say("gyro 77")
        one.wait("gyro 77")
        two.quiet()
        print("✓ only its player reads it")

        root.say("assign p2")
        one.wait("gone")
        two.wait("open")
        root.say("gyro 78")
        two.wait("gyro 78")
        one.quiet()
        print("✓ it moves to another player, and the first one loses it")

        root.say("assign p1")
        two.wait("gone")
        one.wait("open")
        root.say("gyro 82")
        one.wait("gyro 82")
        two.quiet()
        root.say("assign p2")
        one.wait("gone")
        two.wait("open")
        print("✓ it goes back to the first one, and there again")

        root.say("raw off")
        two.wait("gone")
        root.say("gyro 80")
        two.quiet()
        root.say("gyro 0")
        root.say("raw on")
        two.wait("open")
        root.say("gyro 81")
        two.wait("gyro 81")
        one.quiet()
        print("✓ nothing gets through while the menu is open, and it works again after that")

        root.say("reconnect")
        two.wait("gone")
        two.wait("open")
        root.say("gyro 79")
        two.wait("gyro 79")
        one.quiet()
        print("✓ it comes back to the same player")
        stop_players()
        steam_follows(root, image)
    finally:
        root.process.stdin.close()
        root.process.wait(SECONDS)
        stop_players()


if __name__ == "__main__":
    if sys.argv[1] == "--root":
        as_root(int(sys.argv[2]), int(sys.argv[3]))
    elif sys.argv[1] == "--player":
        as_player()
    elif sys.argv[1] == "--game":
        as_game()
    else:
        main(sys.argv[1])
