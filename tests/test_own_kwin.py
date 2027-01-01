"""Tests for running KWin in a container of our own. A real one needs a graphics card."""
import contextlib
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import desktop, own_kwin, paths, tiling  # noqa: E402
from splitsteam.paths import Problem  # noqa: E402

SCREEN = tiling.Screen(3840, 2160, 120)
DESKTOP = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "XDG_RUNTIME_DIR": "/run/user/1000",
           "XDG_CURRENT_DESKTOP": "KDE"}
GAME_MODE = {"DISPLAY": ":1", "XDG_RUNTIME_DIR": "/run/user/1000"}


class CommandTests(unittest.TestCase):
    def args(self, environ):
        args = own_kwin.podman_args("image@x", SCREEN, environ, Path("/run/user/1000/splitsteam"))
        at = args.index("image@x")
        return " ".join(args[:at]), " ".join(args[at + 1:])

    def test_desktop(self):
        podman, kwin = self.args(DESKTOP)
        self.assertIn("-v /run/user/1000/wayland-0:/hostsock/wayland", podman)
        self.assertNotIn("X11", podman)
        self.assertIn("--wayland-display /hostsock/wayland --fullscreen true", kwin)
        self.assertIn("--width 3840 --height 2160", kwin)

    def test_game_mode(self):
        podman, kwin = self.args({**GAME_MODE, "XAUTHORITY": "/run/auth"})
        self.assertIn("-v /tmp/.X11-unix:/tmp/.X11-unix", podman)
        self.assertIn("-v /run/auth:/hostsock/xauthority:ro", podman)
        self.assertIn("--x11-display :1", kwin)
        self.assertNotIn("XAUTHORITY", self.args(GAME_MODE)[0])

    def test_it_sees_process_ids_but_no_files_or_controllers(self):
        podman, _ = self.args(DESKTOP)
        self.assertIn("--pid host", podman)
        self.assertIn(f"SPLITSTEAM_PID={os.getpid()}", podman)
        self.assertIn("--network none", podman)
        self.assertNotIn("/dev/input", podman)
        self.assertNotIn("uinput", podman)
        self.assertNotIn("/home", podman)


class GameTests(unittest.TestCase):
    """Who started us, in a fake /proc."""

    def find(self, processes):
        with tempfile.TemporaryDirectory() as folder:
            for pid, parent, group, words in processes:
                Path(folder, pid).mkdir()
                Path(folder, pid, "stat").write_text(f"{pid} (a) name) S {parent} 1 1")
                Path(folder, pid, "cgroup").write_text(f"0::/user.slice/{group}\n")
                Path(folder, pid, "cmdline").write_text("\0".join(words) + "\0")
            with mock.patch.object(own_kwin, "Path",
                                   lambda first, *rest: Path(folder, *rest)):
                return own_kwin.steam_game("self")

    def test_from_the_group(self):
        self.assertEqual(self.find([("self", "1", "app-steam-app3000000001-55.scope", [])]),
                         3000000001)

    def test_from_the_process_that_steam_started(self):
        reaper = ["/home/me/reaper", "SteamLaunch", "AppId=3000000001", "--", "splitsteam", "play"]
        self.assertEqual(self.find([("self", "20", "x.scope", ["python3"]),
                                    ("20", "10", "x.scope", ["sh"]),
                                    ("10", "1", "x.scope", reaper)]), 3000000001)

    def test_not_from_steam(self):
        self.assertEqual(self.find([("self", "20", "x.scope", ["python3", "AppId=5"]),
                                    ("20", "1", "x.scope", ["sh"])]), 0)


class SessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.ours = self.top / "splitsteam"
        self.environ = {**DESKTOP, "XDG_RUNTIME_DIR": folder.name}
        self.said = []
        self.process = mock.Mock(**{"poll.return_value": None})
        for patch in (mock.patch.dict(os.environ, self.environ, clear=True),
                      mock.patch.object(paths, "STATE", self.top),
                      mock.patch.object(own_kwin, "remove"),
                      mock.patch.object(own_kwin, "OPEN_SECONDS", 0.3)):
            patch.start()
            self.addCleanup(patch.stop)

    def start(self, _args, _log):
        """What the container does."""
        place = self.ours / "kwin" / own_kwin.SOCKET
        self.assertFalse(place.exists(), "left over from the last time")
        with contextlib.closing(socket.socket(socket.AF_UNIX)) as listener:
            listener.bind(str(place))
        (self.ours / "kwin/pid").write_text("77\n")
        return self.process

    @contextlib.contextmanager
    def opened(self, start=None, screens=(SCREEN,)):
        """With these screens on the desktop. Our KWin gets the last one."""
        with mock.patch.object(own_kwin, "find_screens", return_value=list(screens)), \
                mock.patch.object(desktop, "screens", return_value=[screens[-1]]), \
                own_kwin.opened("image", start or self.start, self.said.append) as screen:
            yield screen

    def test_everything_inside_uses_it(self):
        for _ in range(2):
            with self.opened() as screen:
                self.assertEqual(os.environ["WAYLAND_DISPLAY"],
                                 str(self.ours / "kwin" / own_kwin.SOCKET))
                self.assertEqual(screen, SCREEN)
            self.assertEqual(dict(os.environ), self.environ)

    def test_it_ends_or_never_answers(self):
        for code in (1, None):
            self.process.poll.return_value = code
            with self.assertRaises(Problem), self.opened(lambda *_: self.process):
                self.fail("it isn't there")
            self.assertEqual(dict(os.environ), self.environ)

    def test_game_mode_shows_the_window_of_our_game(self):
        del os.environ["WAYLAND_DISPLAY"]
        tries = iter([False, True])
        with mock.patch.object(own_kwin, "steam_game", return_value=5), \
                mock.patch.object(own_kwin, "mark_window",
                                  side_effect=lambda *_: next(tries)) as mark, self.opened():
            mark.assert_called_with(":0", 77, 5)
            self.assertEqual(mark.call_count, 2)

    def test_the_screen_that_the_desktop_chose(self):
        other = tiling.Screen(1920, 1080, 75)
        with self.opened(screens=(SCREEN, other)) as screen:
            self.assertEqual(screen, other)

    def test_a_fractional_scale(self):
        ours = tiling.Screen(3838, 2159, 60)
        with mock.patch.object(desktop, "screens", return_value=[ours]):
            self.assertEqual(own_kwin.used_screen([tiling.Screen(1920, 1080, 75), SCREEN], "x"), SCREEN)

    def test_no_desktop_at_all(self):
        with self.assertRaises(Problem):
            own_kwin.find_screens({})

    def test_the_old_setting_does_nothing(self):
        file = self.top / "config"
        file.write_text("kwin=pc\n")
        self.assertEqual(paths.config(file), paths.DEFAULTS)


class TilerTests(unittest.TestCase):
    def test_scripts_go_to_our_container(self):
        calls = []
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": folder}), \
                mock.patch.object(subprocess, "run",
                                  side_effect=lambda args, **_: calls.append(args)):
            tiler = tiling.Tiler(SCREEN, tiling.arrange((2, 1), 2), ["p1", "p2"])
            tiler.reveal()
            tiler.show_menu()
            tiler.close()
            self.assertEqual(list(Path(folder, "splitsteam").iterdir()), [])
        first, second, last = [args[args.index("tile-windows.sh") + 1:] for args in calls]
        self.assertEqual(calls[0][-7:-4], ["podman", "exec", "splitsteam-kwin"])
        self.assertEqual(first[0], "")
        self.assertEqual(second[0], first[1])
        self.assertEqual(last, [second[1]])


if __name__ == "__main__":
    unittest.main()
