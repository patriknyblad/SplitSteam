"""Tests for the way out with only a controller."""
import os
import signal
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

from splitsteam import force_quit, inputs, lobby, session, tiling  # noqa: E402

GUIDE, SELECT, SOUTH = force_quit.GUIDE, force_quit.SELECT, inputs.BTN_SOUTH


class PatternTests(unittest.TestCase):
    def setUp(self):
        self.pattern = force_quit.Pattern()

    def press(self, *times, button=GUIDE):
        for when in times:
            self.pattern.feed(when, button, 1)
            self.pattern.feed(when + 0.1, button, 0)

    def test_five_presses_and_hold(self):
        self.press(0, 0.5, 1, 1.5)
        self.pattern.feed(2, GUIDE, 1)
        self.pattern.feed(3, GUIDE, 2)  # some repeat while they are held
        self.assertIsNone(self.pattern.wish(3.9))
        self.assertEqual(self.pattern.wish(4), "quit")

    def test_not_without_the_hold(self):
        self.press(0, 0.3, 0.6, 0.9, 1.2, 1.5, 1.8)
        self.assertNotEqual(self.pattern.wish(9), "quit")
        self.pattern.feed(2, GUIDE, 1)
        self.pattern.feed(3.5, GUIDE, 0)
        self.assertNotEqual(self.pattern.wish(9), "quit")

    def test_not_too_few_or_too_slowly(self):
        self.press(0, 0.5, 1)
        self.pattern.feed(1.5, GUIDE, 1)
        self.assertNotEqual(self.pattern.wish(9), "quit")
        self.setUp()
        self.press(0, 1.2, 2.4, 3.6)
        self.pattern.feed(4.8, GUIDE, 1)
        self.assertNotEqual(self.pattern.wish(9), "quit")

    def test_three_presses_and_hold_open_the_menu(self):
        for count in (3, 4):
            self.setUp()
            self.press(*[2 - 0.4 * number for number in range(count - 1, 0, -1)])
            self.pattern.feed(2, GUIDE, 1)
            self.assertIsNone(self.pattern.wish(2.9))
            self.assertEqual(self.pattern.wish(3), "menu")
            self.assertIsNone(self.pattern.wish(5), "only once")

    def test_two_presses_do_nothing(self):
        self.press(0)
        self.pattern.feed(0.5, GUIDE, 1)
        self.assertIsNone(self.pattern.wish(9))
        self.setUp()
        self.press(0, 1)  # and these are too long ago
        self.pattern.feed(5.5, GUIDE, 1)
        self.assertIsNone(self.pattern.wish(9))

    def test_a_pause_before_the_hold(self):
        """Somebody presses Guide impatiently, waits, and then holds it."""
        for count in (2, 4, 5, 9):
            self.setUp()
            self.press(*[0.3 * number for number in range(count)])
            start = 0.3 * (count - 1) + 1.1
            self.pattern.feed(start, GUIDE, 1)
            self.assertIsNone(self.pattern.wish(start + 5), count)

    def test_a_pause_starts_the_count_again(self):
        self.press(0, 0.3, 0.6, 0.9, 3, 3.4)
        self.pattern.feed(3.8, GUIDE, 1)
        self.assertEqual(self.pattern.wish(6), "menu")

    def test_more_than_five_is_fine(self):
        self.press(0, 0.9, 1.8, 2.7, 3.6, 4.5)
        self.pattern.feed(5.4, GUIDE, 1)
        self.assertEqual(self.pattern.wish(7.4), "quit")

    def test_not_with_other_buttons(self):
        """Steam has shortcuts with Guide and another button."""
        self.press(0, 0.4, 0.8, 1.2)
        self.pattern.feed(1.4, SOUTH, 1)
        self.pattern.feed(1.6, GUIDE, 1)
        self.assertNotEqual(self.pattern.wish(9), "quit")

    def test_select_does_the_same(self):
        for before, wish in (((0, 0.4), "menu"), ((0, 0.4, 0.8, 1.2), "quit")):
            self.setUp()
            self.press(*before, button=SELECT)
            self.pattern.feed(1.6 if wish == "quit" else 0.8, SELECT, 1)
            self.assertEqual(self.pattern.wish(4), wish)

    def test_guide_and_select_do_not_add_up(self):
        self.press(0, 0.4)
        self.press(0.8, 1.2, button=SELECT)
        self.pattern.feed(1.6, GUIDE, 1)
        self.assertIsNone(self.pattern.wish(9))

    def test_the_other_button_does_not_end_the_hold(self):
        """Nor does it go on counting for the first one."""
        self.press(0, 0.4)
        self.pattern.feed(0.8, SELECT, 1)
        self.pattern.feed(0.9, GUIDE, 1)
        self.pattern.feed(1, SELECT, 0)
        self.assertIsNone(self.pattern.wish(9))

    def test_select_in_a_game(self):
        """A map that is opened and closed, and a scoreboard that is held."""
        self.press(0, 0.3, 0.6, 0.9, 1.2, 1.5, button=SELECT)
        self.assertIsNone(self.pattern.wish(5))
        self.pattern.feed(6, SELECT, 1)
        self.assertIsNone(self.pattern.wish(20))

    def test_select_with_another_button(self):
        """RetroArch's shortcuts hold Select."""
        self.press(0, 0.4, button=SELECT)
        self.pattern.feed(0.8, SELECT, 1)
        self.pattern.feed(1, SOUTH, 1)
        self.assertIsNone(self.pattern.wish(9))

    def test_not_what_games_and_emulators_use(self):
        for code in (0x136, 0x137, SOUTH, 0x13a, 0x13b):  # L, R, A, Select, Start
            self.pattern.feed(1, code, 1)
        self.assertIsNone(self.pattern.wish(60))

    def test_shorter_than_what_turns_a_controller_off(self):
        self.assertLess(force_quit.HOLD_SECONDS, 5)


class WatcherTests(unittest.TestCase):
    """With pipes for controllers, and less patience."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.devices = []
        self.pads = []
        for number, kind in enumerate(("physical", "physical", "virtual")):
            path = Path(folder.name, f"event{number}")
            os.mkfifo(path)
            self.pads.append(os.open(path, os.O_RDWR | os.O_NONBLOCK))
            self.addCleanup(os.close, self.pads[-1])
            # The second one belongs to nobody.
            self.devices.append(inputs.Device("p1" if number != 1 else None, path, (number,),
                                              f"Pad {number}", kind))
        for patch in (mock.patch.object(inputs, "find_devices", lambda: self.devices),
                      mock.patch.object(inputs, "SCAN_SECONDS", 0.05),
                      mock.patch.object(inputs, "PLAYER_INPUT", Path(folder.name)),
                      mock.patch.object(force_quit, "HOLD_SECONDS", 0.2),
                      mock.patch.object(force_quit, "MENU_HOLD_SECONDS", 0.1)):
            patch.start()
            self.addCleanup(patch.stop)

    def way_out(self, number, presses=force_quit.PRESSES):
        data = b""
        for _ in range(presses):
            data += inputs.EVENT.pack(0, 0, inputs.EV_KEY, GUIDE, 0)
            data += inputs.EVENT.pack(0, 0, inputs.EV_KEY, GUIDE, 1)
        os.write(self.pads[number], data)

    def watch(self):
        found, names = threading.Event(), []
        watcher = force_quit.Watcher(lambda name: (names.append(name), found.set()))
        self.addCleanup(watcher.close)
        self.watcher, self.menu = watcher, watcher.menu
        return found, names

    def test_a_player(self):
        found, names = self.watch()
        self.way_out(0)
        self.assertTrue(found.wait(5))
        self.assertEqual(names, ["Pad 0"])

    def test_a_controller_that_nobody_has(self):
        found, _ = self.watch()
        self.way_out(1)
        self.assertTrue(found.wait(5))

    def test_the_menu_and_then_the_way_out(self):
        found, _ = self.watch()
        self.way_out(1, 3)
        self.assertTrue(self.menu.wait(5))
        self.assertFalse(found.is_set())
        self.way_out(1)
        self.assertTrue(found.wait(5))

    def test_while_the_menu_has_the_controller(self):
        found, _ = self.watch()
        for _ in range(200):  # until it knows the controller
            if self.devices[0] in self.watcher.pads:
                break
            time.sleep(0.02)
        self.assertIn(self.devices[0], self.watcher.pads)
        down, up = (inputs.EVENT.pack(0, 0, inputs.EV_KEY, GUIDE, value) for value in (1, 0))
        self.watcher.hear(self.devices[0], (up + down) * force_quit.PRESSES)
        self.watcher.hear(self.devices[2], down)  # unknown, and no problem
        self.assertTrue(found.wait(5))

    def test_one_that_came_later(self):
        devices, self.devices = self.devices, []
        found, _ = self.watch()
        time.sleep(0.1)
        self.devices = devices
        self.way_out(0)
        self.assertTrue(found.wait(5))

    def test_presses_of_two_players_do_not_add_up(self):
        found, _ = self.watch()
        self.way_out(0, 3)
        self.way_out(1, 3)
        self.assertFalse(found.wait(0.6))

    def test_virtual_pads_do_not_count(self):
        found, _ = self.watch()
        self.way_out(2)
        self.assertFalse(found.wait(0.6))

    def play(self, watch):
        """Run a session of which everything but this is fake. Returns what it cleaned up."""
        self.done = done = []
        before = signal.signal(signal.SIGTERM, session.interrupt)
        others = {each: signal.getsignal(each) for each in (signal.SIGINT, signal.SIGHUP)}
        try:
            with mock.patch.multiple(
                    session, collect_pc_games=lambda *_: done.append("games"),
                    start_players=lambda *_: {"p1": None},
                    stop_players=lambda running: done.append(running)), \
                    mock.patch.object(session.Table, "watch", watch), \
                    mock.patch.object(tiling, "Tiler"), \
                    mock.patch.dict(os.environ, XDG_RUNTIME_DIR="/tmp"):
                session.run_players(None, "image", {"share_games": "no", "gyro": "no", "width": "", "height": "",
                                                    "refresh": "", "gamescope_args": ""},
                                    lobby.Choices(1), tiling.FALLBACK, lambda _: None, None)
        finally:
            signal.signal(signal.SIGTERM, before)
            for each, handler in others.items():
                signal.signal(each, handler)
        return done

    def test_it_ends_the_session_and_cleans_up(self):
        def stuck(*_):
            self.way_out(0)
            time.sleep(5)
            self.fail("it wasn't stopped")
        with self.assertRaises(SystemExit) as stopped:
            self.play(stuck)
        self.assertEqual(stopped.exception.code, 128 + signal.SIGTERM)
        self.assertEqual(self.done, ["games", {"p1": None}, "games"])

    def test_it_does_not_interrupt_the_cleanup(self):
        def quits(*_):
            self.way_out(0)
            return {}
        self.assertEqual(self.play(quits), ["games", {"p1": None}, "games"])


if __name__ == "__main__":
    unittest.main()
