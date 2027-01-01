"""Tests for running a session inside our own KWin, in Game Mode."""
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from splitsteam import cli, nested, paths, session, tiling  # noqa: E402
from splitsteam.paths import Problem  # noqa: E402

SCREEN = tiling.Screen("Game Mode", 3840, 2160, 120)


class NeededTests(unittest.TestCase):
    def test_game_mode(self):
        self.assertTrue(nested.needed({"DISPLAY": ":0"}))
        self.assertTrue(nested.needed({"DISPLAY": ":0", "WAYLAND_DISPLAY": "gamescope-0",
                                       "XDG_CURRENT_DESKTOP": "gamescope"}))

    def test_desktop(self):
        self.assertFalse(nested.needed({"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0",
                                        "XDG_CURRENT_DESKTOP": "KDE"}))

    def test_never_inside_itself(self):
        self.assertFalse(nested.needed({"DISPLAY": ":0", tiling.SCREEN_VARIABLE: "1x1@60"}))

    def test_without_any_screen(self):
        self.assertFalse(nested.needed({}))


class CommandTests(unittest.TestCase):
    def test_kwin(self):
        command = nested.kwin_command(":1", SCREEN, ["/a folder/splitsteam", "play"])
        self.assertEqual(command[:7], ["kwin_wayland", "--x11-display", ":1",
                                       "--width", "3840", "--height", "2160"])
        # KWin splits this like a shell does.
        self.assertEqual(shlex.split(command[command.index("--exit-with-session") + 1]),
                         ["/a folder/splitsteam", "play"])

    def test_settings_folder_is_restored_inside(self):
        self.assertEqual(nested.inside_command({}, None)[:3], ["env", "-u", "XDG_CONFIG_HOME"])
        command = nested.inside_command({"XDG_CONFIG_HOME": "/mine"}, "top-bottom")
        self.assertEqual(command[:2], ["env", "XDG_CONFIG_HOME=/mine"])
        self.assertEqual(command[-3:], ["play", "--layout", "top-bottom"])


class ScreenTests(unittest.TestCase):
    def test_size_is_passed_on(self):
        with mock.patch.dict(os.environ, {tiling.SCREEN_VARIABLE: "3840x2160@120"}):
            self.assertEqual(tiling.main_screen(), SCREEN)

    def test_no_display(self):
        with self.assertRaises(Problem):
            nested.read_screen(":987")


class LogTests(unittest.TestCase):
    def test_problems_are_logged(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(paths, "STATE", Path(folder)), \
                mock.patch.object(paths, "LOCK", Path(folder, "lock")), \
                mock.patch.object(cli, "say"), \
                mock.patch.object(nested, "needed", return_value=False), \
                mock.patch.object(session, "play", side_effect=Problem("no image")):
            self.assertEqual(cli.cmd_play(mock.Mock(layout=None, kwin=None)), 1)
            self.assertIn("❌ no image", Path(folder, "play.log").read_text())

    def test_the_session_inside_kwin_writes_to_the_same_log(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(paths, "STATE", Path(folder)), \
                mock.patch.object(paths, "LOCK", Path(folder, "lock")), \
                mock.patch.object(cli, "say"), \
                mock.patch.object(nested, "needed", return_value=True):
            log = Path(folder, "play.log")
            log.write_text("the last session\n")

            def play(say, _layout):
                say("Game Mode")
                with open(log, "a") as inside:
                    inside.write("Starting\n")
                say("Asked to stop")
                return 0

            with mock.patch.object(nested, "play", play), \
                    mock.patch.object(paths, "config", return_value={"kwin": "pc"}):
                cli.cmd_play(mock.Mock(layout=None, kwin=None))
            self.assertEqual(log.read_text(), "Game Mode\nStarting\nAsked to stop\n")


if __name__ == "__main__":
    unittest.main()
