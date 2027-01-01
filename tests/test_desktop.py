"""Tests for asking the desktop, with small stand-ins for Wayland, D-Bus and Game Mode."""
import contextlib
import os
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from splitsteam import desktop, game_mode  # noqa: E402
from splitsteam.paths import Problem  # noqa: E402


class ServerCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.place = Path(folder.name, "socket")
        self.errors = []

    def serve(self, talk):
        """Let talk(connection) answer one connection, in the background."""
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(str(self.place))
        listener.listen(1)

        def run():
            connection, _ = listener.accept()
            listener.close()
            with contextlib.closing(connection):
                try:
                    talk(connection)
                except Exception as error:
                    self.errors.append(error)

        thread = threading.Thread(target=run)
        thread.start()
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        self.addCleanup(thread.join, 10)


def text(value):
    data = value.encode() + b"\0"
    return struct.pack("=I", len(data)) + data + bytes(-len(data) % 4)


class ScreenTests(ServerCase):
    def desktop(self, *outputs):
        """A desktop with these outputs: (transform, [(flags, width, height, mHz)])."""
        def talk(connection):
            def read():
                thing, request, size = struct.unpack("=IHH", desktop.receive(connection, 8))
                return thing, request, desktop.receive(connection, size - 8)

            def event(thing, number, content):
                connection.sendall(struct.pack("=IHH", thing, number, 8 + len(content)) + content)

            self.assertEqual(read()[:2], (1, 1))
            _, _, callback = read()
            for name, interface in ((7, "wl_seat"), *((20 + n, "wl_output")
                                                      for n in range(len(outputs)))):
                event(2, 0, struct.pack("=I", name) + text(interface) + struct.pack("=I", 4))
            event(*struct.unpack("=I", callback), 0, bytes(4))
            for number, (transform, modes) in enumerate(outputs):
                thing, request, content = read()
                self.assertEqual((thing, request), (2, 0))
                self.assertEqual(content[:4], struct.pack("=I", 20 + number))
                self.assertEqual(content[4:-8], text("wl_output"))
                mine = struct.unpack("=I", content[-4:])[0]
                self.assertEqual(mine, 4 + number)  # KWin refuses a gap
                event(mine, 0, struct.pack("=5i", 0, 0, 600, 340, 0) + text("Maker")
                      + text("Model") + struct.pack("=i", transform))
                for mode in modes:
                    event(mine, 1, struct.pack("=Iiii", *mode))
            event(*struct.unpack("=I", read()[2]), 0, bytes(4))

        self.serve(talk)
        return desktop.screens(str(self.place))

    def test_the_current_mode_in_real_pixels(self):
        self.assertEqual(self.desktop((0, [(2, 1920, 1080, 60000), (1, 2560, 1440, 143990)])),
                         [(2560, 1440, 144)])

    def test_rotated_and_more_than_one(self):
        self.assertEqual(self.desktop((1, [(3, 800, 1280, 60000)]), (2, [(1, 3840, 2160, 0)])),
                         [(1280, 800, 60), (3840, 2160, 60)])

    def test_no_screen_or_no_desktop(self):
        with self.assertRaises(Problem):
            self.desktop()
        with self.assertRaises(Problem):
            desktop.screens("/nonexistent")

    def test_a_desktop_that_goes_away(self):
        self.serve(lambda connection: connection.recv(10))
        with self.assertRaises(Problem):
            desktop.screens(str(self.place))


class AwakeTests(ServerCase):
    def bus(self, *answers):
        """A message bus that answers each call: 2 is a result, and 3 an error."""
        self.calls, self.closed = [], threading.Event()

        def talk(connection):
            def line():
                found = b""
                while not found.endswith(b"\r\n"):
                    found += desktop.receive(connection, 1)
                return found

            self.assertEqual(line(), f"\0AUTH EXTERNAL {str(os.getuid()).encode().hex()}\r\n"
                             .encode())
            connection.sendall(b"OK 1234\r\n")
            self.assertEqual(line(), b"BEGIN\r\n")
            for answer in answers:
                head = desktop.receive(connection, 16)
                body, _, fields = struct.unpack("<III", head[4:])
                self.calls.append(desktop.receive(connection, fields + -fields % 8 + body))
                # A signal first, which isn't an answer.
                for kind in (4, answer):
                    connection.sendall(struct.pack("<cBBBII", b"l", kind, 0, 1, 4, 9)
                                       + struct.pack("<I", 3) + bytes(8) + bytes(4))
            self.assertEqual(connection.recv(1), b"")
            self.closed.set()

        self.serve(talk)
        return desktop.keep_awake({"DBUS_SESSION_BUS_ADDRESS": f"unix:path={self.place},guid=1"})

    def test_until_it_closes(self):
        connection = self.bus(2, 2, 3)
        self.assertFalse(self.closed.wait(0.1))
        connection.close()
        self.assertTrue(self.closed.wait(5))
        self.assertIn(b"org.freedesktop.ScreenSaver", self.calls[1])
        self.assertIn(b"SplitSteam", self.calls[1])

    def test_a_desktop_that_cannot(self):
        self.assertIsNone(self.bus(2, 3, 3))
        self.assertIsNone(desktop.keep_awake({"XDG_RUNTIME_DIR": "/nonexistent"}))

    def test_addresses(self):
        for address, place in (("unix:abstract=/tmp/a%20b", "\0/tmp/a b"),
                               ("tcp:host=x;unix:path=/run/bus", "/run/bus"),
                               ("", "/run/user/1/bus")):
            self.assertEqual(desktop.bus_socket({"DBUS_SESSION_BUS_ADDRESS": address,
                                                 "XDG_RUNTIME_DIR": "/run/user/1"}), place)


class GameModeTests(unittest.TestCase):
    def test_game_mode(self):
        self.assertTrue(game_mode.needed({"DISPLAY": ":0"}))
        self.assertTrue(game_mode.needed({"DISPLAY": ":0", "WAYLAND_DISPLAY": "gamescope-0",
                                          "XDG_CURRENT_DESKTOP": "gamescope"}))

    def test_desktop(self):
        self.assertFalse(game_mode.needed({"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0",
                                           "XDG_CURRENT_DESKTOP": "KDE"}))
        self.assertFalse(game_mode.needed({}))

    def test_an_update_from_inside_the_old_kwin(self):
        self.assertFalse(game_mode.needed({
            "DISPLAY": ":1", "WAYLAND_DISPLAY": "splitsteam-0", "SPLITSTEAM_SCREEN": "1x1@60",
            "XDG_CURRENT_DESKTOP": "gamescope"}))

    def test_no_display(self):
        with self.assertRaises(Problem):
            game_mode.read_screen(":987")


if __name__ == "__main__":
    unittest.main()
