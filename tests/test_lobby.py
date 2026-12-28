"""Tests for the join screen: the choices, the controllers and the conversation."""
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import client, inputs, lobby, update  # noqa: E402

DUALSENSE = "DualSense Wireless Controller"
XBOX = "Xbox Wireless Controller"
A, B = 0x130, 0x131


def event(kind, code, value):
    return inputs.EVENT.pack(0, 0, kind, code, value)


class LobbyTests(unittest.TestCase):
    def setUp(self):
        self.room = lobby.Lobby("side-by-side")

    def both(self):
        self.room.joined("p1", DUALSENSE, 0)
        self.room.joined("p2", XBOX, 0)

    def slots(self):
        return [slot["state"] for slot in self.room.state()["slots"].values()]

    def test_slots(self):
        self.assertEqual(self.slots(), ["waiting", "empty"])
        self.room.joined("p1", DUALSENSE, 0)
        self.assertEqual(self.slots(), ["joined", "waiting"])
        self.room.joined("p2", XBOX, 0)
        self.assertTrue(self.room.ready)
        self.room.left("p1")
        self.assertEqual(self.slots(), ["waiting", "joined"])
        self.assertFalse(self.room.ready)

    def test_buttons_are_named_after_the_controller(self):
        self.both()
        state = self.room.state()
        self.assertEqual([slot["back"] for slot in state["slots"].values()], ["○", "B"])
        self.assertEqual(state["confirm"], "A / ✕")

    def test_start_needs_both(self):
        self.room.joined("p1", DUALSENSE, 0)
        for _ in range(3):  # impatient, but never exits or starts
            self.assertIsNone(self.room.press("ok", 5, "p1"))
        self.room.joined("p2", XBOX, 5)
        self.assertEqual(self.room.press("ok", 6, "p1"), "start")

    def test_the_joining_press_does_not_start(self):
        self.both()
        self.assertIsNone(self.room.press("ok", 0.1, "p2"))
        self.assertIsNone(self.room.press("back", 0.1, "p2"))
        self.assertEqual(self.room.press("ok", 1, "p2"), "start")

    def test_everything_is_reachable(self):
        self.both()
        self.room.press("up", 1, "p1")
        self.room.press("right", 1, "p2")
        self.assertEqual(self.room.layout, "top-bottom")
        self.room.press("left", 1, "p1")
        self.assertEqual(self.room.layout, "side-by-side")
        self.room.press("down", 1, "p1")
        self.assertEqual(self.room.focus, "start")
        self.room.press("right", 1, "p1")
        self.assertEqual(self.room.press("ok", 1, "p1"), "exit")

    def test_one_player_can_exit_but_not_reach_start(self):
        self.room.joined("p1", DUALSENSE, 0)
        self.room.press("down", 1, "p1")
        self.room.press("left", 1, "p1")
        self.assertEqual(self.room.focus, "exit")
        self.assertEqual(self.room.press("ok", 1, "p1"), "exit")

    def test_updates_are_above_the_layouts(self):
        self.room.joined("p1", DUALSENSE, 0)
        self.room.press("up", 1, "p1")
        self.assertEqual(self.room.press("ok", 1, "p1"), "update")
        self.room.press("down", 1, "p1")
        self.assertEqual(self.room.focus, "layout")

    def test_back(self):
        self.both()
        self.assertEqual(self.room.press("back", 1, "p1"), "leave")
        self.assertEqual(self.room.press("back", 1), "exit")  # Escape

    def test_lost_controller(self):
        self.both()
        self.room.connection("p2", False)
        self.assertEqual(self.slots(), ["joined", "lost"])
        self.assertIsNone(self.room.press("ok", 1, "p1"))
        self.room.connection("p2", True)
        self.assertEqual(self.room.press("ok", 1, "p1"), "start")


class StickTests(unittest.TestCase):
    def test_one_move_for_each_push(self):
        def ioctl(_fd, _request, buffer):
            buffer[:] = lobby.Stick.ABSINFO.pack(128, 0, 255, 0, 0, 0)

        with mock.patch.object(lobby.fcntl, "ioctl", ioctl):
            stick = lobby.Stick(0)

        def tilt(axis, *values):
            return stick.moves(b"".join(event(inputs.EV_ABS, axis, value) for value in values))

        self.assertEqual(tilt(0, 140, 180, 255, 250, 200, 255), ["right"])
        self.assertEqual(tilt(0, 128, 0), ["left"])
        self.assertEqual(tilt(1, 0, 128, 255), ["up", "down"])
        self.assertEqual(tilt(5, 255), [])


class FakeWindow:
    """Stands in for the window. Tests type words into it."""

    def __init__(self):
        self.reader, self.writer = os.pipe2(os.O_NONBLOCK)
        self.states = []

    def fileno(self):
        return self.reader

    def words(self):
        try:
            return os.read(self.reader, 4096).decode().splitlines()
        except BlockingIOError:
            return []

    def show(self, state):
        self.states.append(state)

    def close(self):
        os.close(self.reader)
        os.close(self.writer)


class RunTests(unittest.TestCase):
    """The whole conversation, with a fake broker and pads that are pipes."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        patch = mock.patch.object(inputs, "PLAYER_INPUT", self.top)
        patch.start()
        self.addCleanup(patch.stop)
        listener = socket.socket(socket.AF_UNIX)
        self.addCleanup(listener.close)
        listener.bind(str(self.top / "broker.sock"))
        listener.listen()
        self.broker = client.BrokerClient(str(self.top / "broker.sock"))
        self.addCleanup(self.broker.close)
        accepted = listener.accept()[0]
        self.other = accepted.makefile("rw")
        accepted.close()  # the file keeps it open
        self.addCleanup(self.other.close)
        self.window = FakeWindow()
        self.addCleanup(self.window.close)
        self.room = lobby.Lobby("side-by-side")
        self.pads = {}
        self.addCleanup(lambda: [os.close(fd) for fd in self.pads.values()])

    def start(self):
        result = []
        thread = threading.Thread(target=lambda: result.append(
            lobby.run(self.broker, self.window, self.room, update.Updater(), lambda text: None)), daemon=True)
        thread.start()

        def finish():
            thread.join(5)
            self.assertFalse(thread.is_alive())
            return result[0]
        return finish

    def expect_assign(self, player):
        self.assertEqual(json.loads(self.other.readline()), {"cmd": "assign", "player": player})
        self.other.write('{"ok": true}\n')
        self.other.flush()

    def join(self, player, name):
        path = self.top / player / "event1"
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            os.mkfifo(path)
            self.pads[player] = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        self.other.write(json.dumps({"event": "joined", "player": player, "name": name}) + "\n")
        self.other.flush()

    def wait(self, check):
        for _ in range(200):
            if self.window.states and check(self.window.states[-1]):
                return
            threading.Event().wait(0.02)
        self.fail(self.window.states[-1:])

    def press(self, player, *codes):
        for code in codes:
            os.write(self.pads[player], event(inputs.EV_KEY, code, 1))

    def test_join_choose_and_start(self):
        with mock.patch.object(lobby, "CALM_SECONDS", 0):
            finish = self.start()
            self.expect_assign("p1")
            self.join("p1", DUALSENSE)
            self.expect_assign("p2")
            self.join("p2", XBOX)
            self.wait(lambda state: state["ready"])
            self.press("p2", 0x220, 0x223)  # up, right
            self.wait(lambda state: state["layout"] == "top-bottom")
            self.press("p1", 0x221, A)
            self.assertEqual(finish(), "start")
        self.assertTrue(self.window.states[-1]["starting"])
        self.assertEqual(self.room.layout, "top-bottom")

    def test_leave_and_join_again(self):
        with mock.patch.object(lobby, "CALM_SECONDS", 0):
            finish = self.start()
            self.expect_assign("p1")
            self.join("p1", DUALSENSE)
            self.expect_assign("p2")
            self.press("p1", B)
            self.expect_assign("p1")  # frees the controller, and waits for a new one
            self.wait(lambda state: state["slots"]["p1"]["state"] == "waiting")
            self.join("p1", XBOX)
            self.expect_assign("p2")
            os.write(self.window.writer, b"start\n")  # ignored: not ready
            self.wait(lambda state: state["slots"]["p1"]["name"] == XBOX)
            os.write(self.window.writer, b"top-bottom\n")
            self.wait(lambda state: state["layout"] == "top-bottom")
            os.write(self.window.writer, b"exit\n")
            self.assertEqual(finish(), "exit")


    def test_an_update_that_replaces_the_broker(self):
        """The broker goes away halfway, and that must not end the session."""
        curl = mock.patch.object(update, "curl", lambda name: ["sh", "-c", f"cat {self.top / name}"])
        curl.start()
        self.addCleanup(curl.stop)
        (self.top / "release.txt").write_text("version=99.0.0\nnote=News\n")
        (self.top / "install.sh").write_text(f"read -r < {self.top}/go; exit $(< {self.top}/code)")
        os.mkfifo(self.top / "go")
        for code, expected in (("0", update.UPDATED), ("1", "The update didn't work.")):
            with self.subTest(code=code), mock.patch.object(lobby, "CALM_SECONDS", 0):
                (self.top / "code").write_text(code)
                updater = update.Updater()
                result = []
                room, window = lobby.Lobby("side-by-side"), FakeWindow()
                self.addCleanup(window.close)
                ours, theirs = socket.socketpair()
                broker = client.BrokerClient.__new__(client.BrokerClient)
                broker.sock, broker.buffer, broker.events = ours, b"", []
                theirs.sendall(b'{"ok": true}\n')
                thread = threading.Thread(target=lambda: result.append(lobby.run(
                    broker, window, room, updater, lambda text: None)), daemon=True)
                thread.start()
                self.window = window
                os.write(window.writer, b"update\n")
                self.wait(lambda state: state["dialog"] and "99.0.0" in state["dialog"]["title"])
                os.write(window.writer, b"ok\n")
                self.wait(lambda state: state["dialog"]["title"].startswith("Updating"))
                theirs.close()
                self.wait(lambda state: updater.phase == "installing")
                (self.top / "go").write_text("\n")
                thread.join(5)
                self.assertEqual(result, ["restart"])
                self.assertIn(expected, updater.restart)
                ours.close()


class WindowTests(unittest.TestCase):
    def test_conversation_and_close(self):
        with tempfile.TemporaryDirectory() as folder:
            window = lobby.Window([sys.executable, "-c",
                                   "print('ready', flush=True)\nprint(len(input()), flush=True)"
                                   "\ninput()"], Path(folder, "log"))
            window.wait_until_ready()
            window.show({"a": 1})
            lobby.select.select([window], [], [], 5)
            self.assertEqual(window.words(), ["8"])
            window.close()
            window.close()

    def test_program_that_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            window = lobby.Window([sys.executable, "-c", ""], Path(folder, "log"))
            with self.assertRaises(lobby.NoWindow):
                window.wait_until_ready()
            window.close()

    def test_it_only_gets_the_screen(self):
        args = lobby.podman_args("image", "/run/user/1/wayland-0", mock.Mock(name="screen"))
        self.assertEqual([args[i + 1] for i, arg in enumerate(args) if arg == "-v"],
                         ["/run/user/1/wayland-0:/hostsock/wayland"])
        self.assertNotIn("--device", args)
        self.assertEqual(args[args.index("--log-driver") + 1], "none")  # keys go through it
        self.assertEqual(args[args.index("--network") + 1], "none")


if __name__ == "__main__":
    unittest.main()
