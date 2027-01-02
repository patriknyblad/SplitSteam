"""Tests for the join screen: the choices, the controllers and the conversation."""
import concurrent.futures
import json
import os
import select
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import cleaner, client, inputs, lobby, paths, tiling, update  # noqa: E402

DUALSENSE = "DualSense Wireless Controller"
XBOX = "Xbox Wireless Controller"
A, B = 0x130, 0x131


def event(kind, code, value):
    return inputs.EVENT.pack(0, 0, kind, code, value)


class ChoicesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        patch = mock.patch.object(paths, "STATE", self.top)
        patch.start()
        self.addCleanup(patch.stop)

    def test_remembered_for_each_number_of_screens(self):
        choices = lobby.Choices.load()
        self.assertEqual((choices.screens, choices.grid), (2, (2, 1)))
        choices.grid = (1, 2)
        choices.screens = 4
        self.assertEqual(choices.grid, (2, 2))
        choices.grid = (4, 1)
        choices.players[0], choices.players[4] = "p5", "p1"
        choices.save()
        again = lobby.Choices.load()
        self.assertEqual((again.screens, again.grid), (4, (4, 1)))
        self.assertEqual(again.playing, ["p5", "p2", "p3", "p4"])
        again.screens = 2
        self.assertEqual(again.grid, (1, 2))

    def test_size_of_the_first_screen(self):
        choices = lobby.Choices(5)
        self.assertTrue(choices.larger and choices.spare)
        choices.larger = False
        choices.shape = "4:3"
        choices.save()
        again = lobby.Choices.load()
        self.assertEqual(again.shape, "4:3")
        self.assertFalse(again.larger)
        self.assertEqual(again.tiles, tiling.arrange((3, 2), 5, larger=False))
        again.screens = 7
        self.assertTrue(again.larger)

    def test_files_from_a_version_without_it(self):
        lobby.Choices(5).save()
        file = self.top / lobby.CHOICES
        saved = json.loads(file.read_text())
        del saved["same"], saved["shape"]
        file.write_text(json.dumps(saved))
        self.assertEqual((lobby.Choices.load().screens, lobby.Choices.load().larger,
                          lobby.Choices.load().shape), (5, True, "Fill"))

    def test_files_that_we_cannot_use(self):
        file = self.top / lobby.CHOICES
        for text in ("", "[]", "{}", '{"screens": 99, "players": ["p1"], "grids": {"2": [9, 9]}}',
                     '{"screens": 1, "players": [], "grids": []}'):
            file.write_text(text)
            with self.subTest(text):
                choices = lobby.Choices.load()
                self.assertEqual((choices.screens, choices.grid, choices.players),
                                 (2, (2, 1), list(paths.PLAYERS)))

    def test_from_before(self):
        (self.top / lobby.OLD_LAYOUT).write_text("top-bottom\n")
        self.assertEqual(lobby.Choices.load((2, 1)).grid, (1, 2))

    def test_from_the_settings_and_the_command_line(self):
        choices = lobby.Choices.load((1, 2))
        self.assertEqual(choices.grid, (1, 2))
        choices.screens = 3
        self.assertEqual(choices.grid, (3, 1))  # it's for two
        choices.screens = 1
        choices.prefer((2, 2))
        self.assertEqual((choices.screens, choices.grid), (4, (2, 2)))
        choices.screens = 3
        choices.prefer((2, 2))  # it suits three as well
        self.assertEqual((choices.screens, choices.grid), (3, (2, 2)))

    def test_steam_names(self):
        file = self.top / "p2/home" / lobby.games.STEAM / "config/loginusers.vdf"
        file.parent.mkdir(parents=True)
        file.write_text('"users" { "1" { "PersonaName" "Old" "MostRecent" "0" } '
                        '"2" { "PersonaName" "New" "MostRecent" "1" } }')
        with mock.patch.object(paths, "PLAYER_DATA", self.top):
            self.assertEqual(lobby.steam_names(), {"p2": "New"})


class LobbyTests(unittest.TestCase):
    def setUp(self):
        self.room = lobby.Lobby()

    def join(self, count):
        for number in range(1, count + 1):
            self.room.joined(number, XBOX if number % 2 else DUALSENSE, 0)

    def screens(self):
        return [[pad["number"] for pad in screen["pads"]]
                for screen in self.room.state()["screens"]]

    def waiting(self):
        return [pad["number"] for pad in self.room.state()["waiting"]]

    def press(self, number, *buttons):
        return [self.room.press(button, 5, number) for button in buttons][-1]

    def at(self, number):
        return next(each["at"] for each in self.room.state()["cursors"]
                    if each["number"] == number)

    def test_start_without_controllers(self):
        """With mouse and keyboard, or to try something."""
        self.assertTrue(self.room.ready)
        self.assertEqual(self.at(None), "start")
        self.assertEqual(self.press(None, "ok"), "start")
        self.assertEqual(self.room.click("start"), "start")
        self.join(3)
        self.assertIsNone(self.room.click("start"), "the third one has no screen")
        self.room.left(3)
        self.assertEqual(self.room.click("start"), "start")

    def test_joining(self):
        self.join(3)
        self.assertEqual((self.screens(), self.waiting()), ([[1], [2]], [3]))
        self.assertFalse(self.room.ready)
        self.press(3, "next")
        self.assertEqual((self.screens(), self.waiting()), ([[1, 3], [2]], []))
        self.assertTrue(self.room.ready)
        self.press(3, "next", "next", "previous")
        self.assertEqual(self.screens(), [[1], [2, 3]])
        self.press(1, "previous")
        self.assertEqual(self.screens(), [[], [1, 2, 3]])

    def test_one_controller_can_start(self):
        self.join(1)
        self.assertTrue(self.room.ready)
        # Not by accident: the others may still have to join.
        self.assertEqual(self.at(1), "tile-0")
        self.assertIsNone(self.press(1, "down", "ok"))
        self.assertEqual(self.press(1, "ok"), "start")

    def test_start_is_chosen_when_every_screen_has_a_controller(self):
        self.join(2)
        self.assertEqual((self.at(1), self.at(2)), ("start", "start"))
        self.assertEqual(self.press(2, "ok"), "start")

    def test_the_joining_press_does_nothing(self):
        self.join(2)
        self.assertIsNone(self.room.press("ok", 0.1, 1))
        self.assertIsNone(self.room.press("back", 0.1, 2))

    def test_number_of_screens(self):
        self.join(4)
        self.assertEqual(self.waiting(), [3, 4])
        self.assertEqual(self.at(3), "screens", "they can make room")
        self.press(3, "right", "right")
        self.assertEqual((self.screens(), self.waiting()), ([[1], [2], [3], [4]], []))
        self.press(3, *["right"] * 9)
        self.assertEqual(len(self.screens()), 8)
        self.press(3, *["left"] * 20)
        self.assertEqual((self.screens(), self.waiting()), ([[1]], [2, 3, 4]))

    def test_everyone_has_a_cursor(self):
        self.join(2)
        self.press(1, "up")
        self.press(2, "up", "up", "right")
        self.assertEqual((self.at(1), self.at(2)), ("shape", "grid"))
        self.assertEqual(self.room.choices.grid, (1, 2))
        self.assertEqual(self.press(2, "ok"), None)
        self.assertEqual((self.at(1), self.at(2)), ("shape", "start"))
        self.room.connection(1, False)  # its battery is empty
        self.assertEqual([each["number"] for each in self.room.state()["cursors"]], [2])
        self.room.connection(1, True)
        self.assertEqual(self.at(1), "shape")
        self.assertEqual(self.press(1, "back"), "leave")

    def test_a_cursor_whose_row_goes_away(self):
        self.join(2)
        self.press(1, "up", "up")
        self.assertEqual(self.at(1), "grid")
        self.press(2, "up", "up", "up", "left")  # one screen has no layouts
        self.assertEqual((self.at(1), self.at(2)), ("screens", "screens"))
        self.press(1, "up", "left")
        self.assertEqual(self.at(1), "tile-0")
        self.press(2, "right", "right")
        self.press(1, "left")
        self.assertEqual(self.at(1), "tile-2")
        self.press(2, "left")
        self.assertEqual(self.at(1), "tile-1")

    def test_somebody_joins_while_start_is_chosen(self):
        """The cursor must not slip to Exit."""
        self.join(2)
        self.press(1, "up", "down")
        self.room.joined(3, XBOX, 0)
        self.assertEqual(self.at(1), "start")
        self.assertIsNone(self.press(1, "ok"))

    def test_around_all_screens(self):
        self.room.choices.prefer((2, 2))
        self.join(4)
        self.press(2, *["up"] * 4)
        self.assertEqual(self.at(2), "tile-1", "it begins at their own")
        seen = []
        for _ in range(5):
            self.press(2, "right")
            seen.append(self.at(2))
        self.assertEqual(seen, ["tile-2", "tile-3", "tile-0", "tile-1", "tile-2"])
        self.press(2, "up")
        self.assertEqual(self.at(2), "tile-0")
        self.press(2, "left", "up")
        self.assertEqual(self.at(2), "tile-1")
        self.press(2, "up")
        self.assertEqual(self.at(2), "storage")
        self.press(2, "down", "down")
        self.assertEqual(self.at(2), "tile-3")
        self.press(2, "down")
        self.assertEqual(self.at(2), "screens")

    def test_every_screen_can_be_reached_downwards(self):
        for screens, grids in tiling.GRIDS.items():
            for grid in grids:
                self.room = lobby.Lobby(lobby.Choices(screens, grids={screens: grid}))
                with self.subTest(screens=screens, grid=grid):
                    self.room.keyboard.focus = "players"
                    rows = 0
                    while self.room.keyboard.focus == "players":
                        self.room.press("down", 5)
                        rows += 1
                        self.assertLessEqual(rows, grid[1])
                    self.assertEqual(self.room.keyboard.focus, "screens")

    def test_the_cursor_goes_along_to_another_screen(self):
        self.join(2)
        self.press(1, *["up"] * 4)
        self.press(1, "next")
        self.assertEqual((self.screens(), self.at(1)), ([[], [1, 2]], "tile-1"))
        self.press(1, "left", "next")  # it was somewhere else
        self.assertEqual((self.screens(), self.at(1)), ([[1], [2]], "tile-0"))
        self.press(2, "previous")
        self.assertEqual(self.at(2), "tile-0", "not used yet, and one screen is empty")

    def test_everything_is_reachable(self):
        self.join(2)
        self.press(1, "up")
        self.assertEqual(self.at(1), "shape")
        self.press(1, "right", "right")
        self.assertEqual(self.room.state()["ratio"], (16, 9))
        self.press(1, *["left"] * 5)
        self.assertEqual(self.room.state()["shape"], "Fill")
        self.press(1, "up")
        self.assertEqual(self.at(1), "grid")
        self.press(1, "right", "right")
        self.assertEqual(self.room.choices.grid, (1, 2))
        self.press(1, "left")
        self.assertEqual(self.room.choices.grid, (2, 1))
        self.press(1, "up")
        self.assertEqual(self.at(1), "screens")
        self.press(1, "up", "right", "ok")
        self.assertEqual(self.room.page.title, "Who plays on screen 2?")
        self.room.page.press("down")
        self.room.page.press("ok")
        self.assertEqual(self.room.choices.playing, ["p1", "p3"])
        self.press(1, "up")
        self.assertEqual(self.press(1, "ok"), "storage")
        self.press(1, "left", "right", "right")
        self.assertEqual(self.press(1, "ok"), "settings")
        self.press(1, "left")
        self.assertEqual(self.press(1, "ok"), "update")
        self.press(1, *["down"] * 9)
        self.assertEqual(self.at(1), "start")
        self.press(1, "right")
        self.assertEqual(self.press(1, "ok"), "exit")
        self.press(1, "left")
        self.assertEqual(self.press(1, "ok"), "start")

    def test_size_is_only_a_choice_if_there_are_tiles_left(self):
        self.join(1)
        self.assertNotIn("size", self.room.rows())
        self.room.set_screens(3)
        self.assertNotIn("size", self.room.rows())
        self.press(1, "down", "down", "right", "right", "down")
        self.assertEqual((self.at(1), self.room.choices.grid), ("size", (2, 2)))
        self.press(1, "right")
        self.assertFalse(self.room.state()["larger"])
        self.press(1, "left")
        self.assertTrue(self.room.state()["larger"])
        self.room.click("same")
        self.assertFalse(self.room.state()["larger"])
        self.press(1, "ok")
        self.assertEqual(self.at(1), "start")

    def test_keyboard_and_mouse(self):
        self.assertEqual(self.room.press("back", 0), "exit")
        for word in ("more", "grid 1", "grid 9", "player 0", "player 9", "nonsense", "grid x",
                     "shape 4:3", "shape 9:9"):
            self.assertIsNone(self.room.click(word))
        self.assertEqual(self.room.choices.screens, 3)
        self.assertEqual(self.room.choices.grid, (1, 3))
        self.assertEqual(self.room.choices.shape, "4:3")
        self.assertEqual([row[0] for row in self.room.page.rows],
                         ["New player 2", "New player 3", "New player 4", "Remove this screen"])
        self.assertNotIn("Resume", self.room.page.text)
        self.room.page.press("row 1")  # they swap
        self.assertEqual(self.room.choices.playing, ["p3", "p2", "p1"])
        self.join(1)
        self.assertEqual([each["number"] for each in self.room.state()["cursors"]], [1])
        self.room.press("down", 5)
        self.assertEqual([each["number"] for each in self.room.state()["cursors"]], [1, None])
        self.press(1, "down")
        self.assertEqual([each["number"] for each in self.room.state()["cursors"]], [1])
        self.assertEqual(self.room.click("start"), "start")

    def test_lost_controller(self):
        self.join(2)
        self.room.connection(2, False)
        self.assertIsNone(self.press(1, "ok"))
        self.assertTrue(self.room.state()["screens"][1]["pads"][0]["lost"])
        self.room.connection(2, True)
        self.assertEqual(self.press(1, "ok"), "start")

    def test_waiting_controllers_block_the_start(self):
        self.join(3)
        self.assertIsNone(self.press(1, "ok"))
        self.assertIsNone(self.room.click("start"))
        self.assertEqual(self.press(3, "back"), "leave")
        self.room.left(3)
        self.assertTrue(self.room.ready)

    def test_a_press_lights_up(self):
        self.join(2)
        self.room.press("ok", 5, 2)
        flashes = [self.room.state(now)["screens"][1]["pads"][0]["flash"] for now in (5.1, 9)]
        self.assertEqual(flashes, [True, False])

    def test_names(self):
        self.room = lobby.Lobby(lobby.Choices(4), {"p1": "Ann", "p2": "Bo", "p3": "Ann"})
        self.assertEqual([screen["player"] for screen in self.room.state()["screens"]],
                         ["Ann", "Bo", "Ann (2)", "New player 4"])
        self.join(2)
        state = self.room.state()
        self.assertEqual((state["confirm"], state["back"]), ("A / ✕", "B / ○"))

    def menu(self):
        """Ann and Bo play, each with a controller."""
        room = lobby.Lobby(lobby.Choices(2), {"p1": "Ann", "p2": "Bo", "p5": "Cy"})
        room.joined(1, XBOX, 0)
        room.joined(2, XBOX, 0)
        room.starting = True
        room.open(["p1", "p2"], None)
        return room

    def test_the_menu(self):
        room = self.menu()
        self.assertEqual((room.state()["running"], room.state()["starting"]), (True, False))
        self.assertEqual(room.press("ok", 1e9, 1), "start")  # Resume is chosen already
        room.connection(1, False)
        self.assertTrue(room.ready, "a lost controller must not keep them here")
        self.assertNotIn("shape", room.rows())
        room.set_screens(3)
        self.assertEqual([screen["player"] for screen in room.state()["screens"]],
                         ["Ann", "Bo", "New player 3"])
        self.assertEqual(room.press("back", 1e9), "start")  # Escape

    def test_the_menu_asks_before_it_closes_a_game(self):
        room = self.menu()
        room.set_screens(1)
        self.assertIsNone(room.click("start"))
        self.assertIn("Bo", room.page.dialog()["title"])
        self.assertIsNone(room.page.press("ok"))  # "Cancel" is chosen first
        self.assertIsNone(room.page)
        room.click("start")
        room.page.press("right")
        self.assertEqual(room.page.press("ok"), "start")
        self.assertIsNone(room.click("exit"))
        self.assertEqual(room.page.press("button 1"), "exit")
        room.click("exit")
        room.page.press("escape")
        self.assertIsNone(room.page)

    def test_the_menu_changes_players(self):
        room = self.menu()
        room.click("player 0")
        rows = {row["text"]: row["detail"] for row in room.page.dialog()["rows"]}
        self.assertEqual(rows, {"Bo": "Now on screen 2. The two swap places",
                                "Cy": "Starts their own Steam here",
                                "New player 3": "Starts a new Steam here, and has to log in",
                                "Remove this screen": "Closes the Steam and games of Ann"})
        self.assertEqual(room.page.dialog()["buttons"], ["Cancel"])
        room.page.press("row 0")  # their controllers go with them
        self.assertEqual(room.choices.playing, ["p2", "p1"])
        self.assertEqual((room.on(0), room.on(1), room.closing), ([2], [1], []))
        self.assertEqual(room.state()["pending"], "")
        room.click("player 1")
        room.page.press("down")
        room.page.press("down")
        self.assertEqual([row["focused"] for row in room.page.dialog()["rows"]],
                         [False, False, True, False])
        room.page.press("up")
        room.page.press("up")
        room.page.press("down")
        room.page.press("ok")
        self.assertEqual((room.choices.playing, room.closing), (["p2", "p3"], ["p1"]))
        self.assertEqual(room.state()["pending"], "When you resume: Ann closes, "
                         "New player 3 starts and has to log in to Steam.")
        room.click("player 1")
        self.assertIn(("Ann", "Still running, and continues here"), [(row["text"], row["detail"])
                                           for row in room.page.dialog()["rows"]])
        room.page.press("back")
        room.take_away(0)
        self.assertEqual(room.choices.playing, ["p3"])
        self.assertEqual((room.on(None), room.on(0)), ([2], [1]))
        self.assertEqual(sorted(room.choices.players), sorted(lobby.PLAYERS))
        room.choose_player(0)  # the last screen stays
        self.assertNotIn("Remove this screen", [row[0] for row in room.page.rows])

    def test_who_quit_before_the_menu(self):
        room = lobby.Lobby(lobby.Choices(3))
        for number in (1, 2, 3):
            room.joined(number, XBOX, 0)
        room.open(["p1", "p3"], None)
        self.assertEqual(room.choices.playing, ["p1", "p3"])
        self.assertEqual((room.on(0), room.on(1), room.on(None)), ([1], [3], [2]))
        room.gone("p1")
        room.gone("p3")
        self.assertEqual((room.choices.screens, room.running), (1, set()))

    def test_new_players(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(paths, "PLAYER_DATA", Path(folder)):
            Path(folder, "p1/home", lobby.games.STEAM, "userdata/123").mkdir(parents=True)
            Path(folder, "p2/home", lobby.games.STEAM, "userdata/0").mkdir(parents=True)
            room = lobby.Lobby(lobby.Choices(3), programs=True)
            self.assertEqual(room.state()["new"], [2, 3])
            room.put(0, "p4")
            self.assertEqual(room.state()["new"], [1, 2, 3])
            # Nothing to tell, if the PC has no such games or doesn't share them.
            self.assertEqual(lobby.Lobby(lobby.Choices(3)).state()["new"], [])

    def test_memory(self):
        for memory, tight in ((None, False), (3 << 30, True), (5 << 30, False)):
            self.assertEqual(lobby.Lobby(memory=memory).state()["tight"], tight)


class StickTests(unittest.TestCase):
    def test_one_move_for_each_push(self):
        def ioctl(_fd, _request, buffer):
            buffer[:] = inputs.ABSINFO.pack(128, 0, 255, 0, 0, 0)

        with mock.patch.object(inputs.fcntl, "ioctl", ioctl):
            stick = lobby.Stick(mock.Mock(stick_range=lambda axis: inputs.axis_range(0, axis)))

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
        self.room = lobby.Lobby(lobby.Choices())
        patch = mock.patch.object(cleaner.storage, "image_size", return_value=None)
        patch.start()
        self.addCleanup(patch.stop)
        self.cleaner = cleaner.Cleaner(self.room.player_name, lambda: [])
        patch = mock.patch.object(cleaner.storage, "worker_command", return_value=["echo", '{"done": true}'])
        patch.start()
        self.addCleanup(patch.stop)
        self.pads = {}
        self.addCleanup(lambda: [os.close(fd) for fd in self.pads.values()])

    def start(self):
        result = concurrent.futures.Future()

        def run():
            try:
                result.set_result(lobby.run(self.broker, self.window, self.room,
                                            update.Updater(), self.cleaner,
                                            lambda text: None))
            except Exception as error:
                result.set_exception(error)

        threading.Thread(target=run, daemon=True).start()
        return lambda: result.result(5)

    def expect(self, command, **fields):
        self.assertEqual(json.loads(self.other.readline()), {"cmd": command, **fields})
        self.other.write('{"ok": true}\n')
        self.other.flush()

    def join(self, number, name):
        path = self.top / f"c{number}/event1"
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            os.mkfifo(path)
            self.pads[number] = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        self.other.write(json.dumps({"event": "joined", "pad": number, "name": name}) + "\n")
        self.other.flush()

    def wait(self, check):
        for _ in range(200):
            if self.window.states and check(self.window.states[-1]):
                return
            threading.Event().wait(0.02)
        self.fail(self.window.states[-1:])

    def press(self, number, *codes):
        for code in codes:
            os.write(self.pads[number], event(inputs.EV_KEY, code, 1))

    def wait_until_read(self, number):
        """What the window says after this can't come before the presses."""
        for _ in range(200):
            if not select.select([self.pads[number]], [], [], 0)[0]:
                return
            threading.Event().wait(0.02)
        self.fail("the presses weren't read")

    def test_join_choose_and_start(self):
        with mock.patch.object(lobby, "CALM_SECONDS", 0):
            finish = self.start()
            self.expect("listen", on=True)
            for number, name in ((1, DUALSENSE), (2, XBOX), (3, XBOX)):
                self.join(number, name)
            self.wait(lambda state: state["waiting"])
            self.press(3, 0x137, 0x137)  # R1 twice: to the second screen
            self.wait(lambda state: len(state["screens"][1]["pads"]) == 2)
            self.press(1, 0x220, 0x220, 0x223)  # up, up, right
            self.wait(lambda state: state["grid"] == 1)
            self.press(2, 0x220)  # doesn't matter to the others
            self.press(1, A, A)
            self.expect("listen", on=False)
            self.expect("assign", pad=1, player="p1")
            self.expect("assign", pad=2, player="p2")
            self.expect("assign", pad=3, player="p2")
            self.assertEqual(finish(), "start")
        self.assertTrue(self.window.states[-1]["starting"])
        self.assertEqual(self.room.choices.grid, (1, 2))

    def test_the_menu(self):
        """Someone comes in while the others play, and one who isn't on a screen gets out."""
        self.room.joined(1, DUALSENSE, 0)
        self.room.joined(2, XBOX, 0)
        self.join(1, DUALSENSE)
        self.join(2, XBOX)
        self.room.open(["p1", "p2"], None)
        steps = []
        nothing = lobby.Nothing()
        with mock.patch.object(lobby, "CALM_SECONDS", 0), \
                mock.patch.object(lobby, "RELEASE_SECONDS", 0):
            self.room.calm_until = 0
            result = []
            thread = threading.Thread(target=lambda: result.append(lobby.run(
                self.broker, self.window, self.room, nothing, nothing, lambda text: None,
                lambda: steps.append(1))), daemon=True)
            thread.start()
            self.expect("listen", on=True)
            self.join(3, XBOX)
            self.join(4, XBOX)
            self.wait(lambda state: len(state["waiting"]) == 2)
            os.write(self.window.writer, b"more\n")
            self.wait(lambda state: len(state["waiting"]) == 1)
            os.write(self.window.writer, b"exit\n")
            self.wait(lambda state: state["dialog"])
            self.press(1, B)
            self.wait(lambda state: not state["dialog"])
            self.press(1, A)
            self.expect("listen", on=False)
            for number in (1, 2, 3):
                self.expect("assign", pad=number, player=f"p{number}")
            self.expect("release", pad=4)
            thread.join(5)
        self.assertEqual(result, ["start"])
        self.assertTrue(steps)
        self.assertEqual(list(self.room.pads), [1, 2, 3])

    def test_the_menu_keeps_the_controllers_connected(self):
        """They stay in the player's folder, and only what they send goes to the menu."""
        self.room.joined(1, XBOX, 0)
        self.room.joined(2, DUALSENSE, 0)
        for number in (1, 2):
            path = self.top / f"p{number}/event{number}"
            path.parent.mkdir()
            os.mkfifo(path)
            self.pads[number] = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        self.room.open(["p1", "p2"], None)
        nothing, heard, result = lobby.Nothing(), [], []
        grabbed = mock.Mock(side_effect=[None, OSError("a game has it")])

        def status():
            self.assertEqual(json.loads(self.other.readline()), {"cmd": "status"})
            self.other.write(json.dumps({"ok": True, "players": {f"p{number}": {"devices": [
                {"pad": number, "files": [f"event{number}", "js0"]}]} for number in (1, 2)}}) + "\n")
            self.other.flush()

        with mock.patch.object(lobby, "CALM_SECONDS", 0), \
                mock.patch.object(lobby, "RELEASE_SECONDS", 0), \
                mock.patch.object(inputs, "grab", grabbed):
            self.room.calm_until = 0
            thread = threading.Thread(target=lambda: result.append(lobby.run(
                self.broker, self.window, self.room, nothing, nothing, lambda text: None,
                None, lambda device, data: heard.append(device.player))), daemon=True)
            thread.start()
            self.expect("listen", on=True)
            status()
            # The one that can't be grabbed is unplugged, as a last resort.
            asked = json.loads(self.other.readline())
            self.assertEqual((asked["cmd"], asked["player"]), ("assign", None))
            number = asked["pad"]
            (self.top / f"p{number}/event{number}").rename(self.top / f"gone{number}")
            self.other.write('{"ok": true}\n')
            self.other.flush()
            kept = 3 - number
            self.press(kept, A)
            self.expect("listen", on=False)
            for each in (1, 2):
                self.expect("assign", pad=each, player=f"p{each}")
            thread.join(5)
        self.assertEqual((result, set(heard)), (["start"], {f"p{kept}"}))

    def test_the_window_breaks(self):
        """Without it, everyone has to be able to join again."""
        finish = self.start()
        self.expect("listen", on=True)
        self.join(1, DUALSENSE)
        self.wait(lambda state: state["ready"])
        self.window.words = mock.Mock(side_effect=lobby.NoWindow("gone"))
        os.write(self.window.writer, b"x\n")
        self.expect("release", pad=1)
        with self.assertRaises(lobby.NoWindow):
            finish()

    def test_the_storage_pages(self):
        with mock.patch.object(lobby, "CALM_SECONDS", 0):
            finish = self.start()
            self.expect("listen", on=True)
            self.join(1, DUALSENSE)
            self.join(2, XBOX)
            self.wait(lambda state: len(state["screens"][1]["pads"]) == 1)
            self.press(1, *[0x220] * 5, A)
            self.wait(lambda state: state["dialog"] and "no players" in state["dialog"]["text"])
            self.assertEqual(self.window.states[-1]["chooser"], 1)
            self.press(2, B)  # it's the page of the other one
            self.press(2, 0x137)
            self.wait_until_read(2)
            os.write(self.window.writer, b"start\nback\n")  # Start is hidden behind it
            self.wait(lambda state: not state["dialog"])
            self.assertEqual(len(self.window.states[-1]["screens"][1]["pads"]), 1)
            self.assertTrue(self.cleaner.name("p2").startswith("New player"))
            os.write(self.window.writer, b"exit\n")
            self.assertEqual(finish(), "exit")

    def test_who_uses_a_page(self):
        self.room.joined(1, XBOX, 0)
        self.room.joined(2, XBOX, 0)
        self.assertIsNone(self.room.chooser)
        self.room.owner = 2
        self.assertEqual(self.room.chooser, 2)
        self.room.connection(2, False)
        self.assertIsNone(self.room.chooser, "nobody must be stuck there")

    def test_leave_and_join_again(self):
        with mock.patch.object(lobby, "CALM_SECONDS", 0):
            finish = self.start()
            self.expect("listen", on=True)
            os.write(self.window.writer, b"more\n")
            self.wait(lambda state: len(state["screens"]) == 3)
            self.join(1, DUALSENSE)
            self.wait(lambda state: state["joined"])
            self.press(1, B)
            self.expect("release", pad=1)
            self.wait(lambda state: not state["joined"])
            self.join(1, XBOX)
            self.wait(lambda state: state["joined"])
            os.write(self.window.writer, b"grid 1\n")
            self.wait(lambda state: state["grid"] == 1)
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
                room, window = lobby.Lobby(), FakeWindow()
                self.addCleanup(window.close)
                ours, theirs = socket.socketpair()
                broker = client.BrokerClient.__new__(client.BrokerClient)
                broker.sock, broker.buffer, broker.events = ours, b"", []
                theirs.sendall(b'{"ok": true}\n')
                thread = threading.Thread(target=lambda: result.append(lobby.run(
                    broker, window, room, updater, cleaner.Cleaner(), lambda text: None)), daemon=True)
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
            words, deadline = [], time.monotonic() + 5
            while not words and time.monotonic() < deadline:  # a line can come in parts
                lobby.select.select([window], [], [], 1)
                words += window.words()
            self.assertEqual(words, ["8"])
            window.close()
            window.close()

    def test_program_that_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            window = lobby.Window([sys.executable, "-c", ""], Path(folder, "log"))
            with self.assertRaises(lobby.NoWindow):
                window.wait_until_ready()
            window.close()

    def test_it_only_gets_the_screen(self):
        args = lobby.podman_args("image", "/run/user/1/wayland-0")
        self.assertEqual([args[i + 1] for i, arg in enumerate(args) if arg == "-v"],
                         ["/run/user/1/wayland-0:/hostsock/wayland"])
        self.assertNotIn("--device", args)
        self.assertEqual(args[args.index("--log-driver") + 1], "none")  # keys go through it
        self.assertEqual(args[args.index("--network") + 1], "none")


if __name__ == "__main__":
    unittest.main()
