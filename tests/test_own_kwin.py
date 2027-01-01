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

from splitsteam import cli, lobby, nested, own_kwin, paths, session, tiling  # noqa: E402
from splitsteam.paths import Problem  # noqa: E402

SCREEN = tiling.Screen("DP-1", 3840, 2160, 120)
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

    def opened(self, start=None):
        return own_kwin.opened("image", SCREEN, start or self.start, self.said.append)

    def test_everything_inside_uses_it(self):
        for _ in range(2):
            with self.opened():
                self.assertEqual(os.environ["WAYLAND_DISPLAY"],
                                 str(self.ours / "kwin" / own_kwin.SOCKET))
                self.assertEqual(tiling.main_screen()[1:], SCREEN[1:])
                self.assertEqual(tiling.Tiler(SCREEN, None, []).own, own_kwin.CONTAINER)
                self.assertFalse(nested.needed(os.environ))
                self.assertEqual(lobby.Lobby(lobby.Choices(2)).state()["kwin"], "own")
            self.assertEqual(dict(os.environ), self.environ)
            self.assertEqual(lobby.Lobby(lobby.Choices(2)).state()["kwin"], "pc")

    def test_it_ends_or_never_answers(self):
        for code in (1, None):
            self.process.poll.return_value = code
            with self.assertRaises(own_kwin.NoKWin), self.opened(lambda *_: self.process):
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

    def chosen(self, kwin, error=None):
        opened = mock.patch.object(own_kwin, "opened", side_effect=error)
        with opened as called, session.chosen_kwin("image", {"kwin": kwin}, SCREEN,
                                                   self.said.append):
            return called.called

    def test_only_if_chosen(self):
        self.assertFalse(self.chosen("pc"))
        with mock.patch.dict(os.environ, {tiling.SCREEN_VARIABLE: "1x1@1"}):
            self.assertFalse(self.chosen("own", AssertionError("already inside one")))

    def test_otherwise_the_one_of_the_pc(self):
        self.assertTrue(self.chosen("own", own_kwin.NoKWin("broken")))
        self.assertIn("broken. Using the PC's", self.said[0])

    def test_in_game_mode_too(self):
        del os.environ["WAYLAND_DISPLAY"]
        with self.assertRaises(own_kwin.NoKWin):
            self.chosen("own", own_kwin.NoKWin("broken"))
        with mock.patch.object(paths, "config", return_value={"kwin": "own"}), \
                mock.patch.object(session, "play", side_effect=own_kwin.NoKWin("broken")), \
                mock.patch.object(nested, "play", return_value=0) as other, \
                mock.patch.object(cli, "say"), \
                mock.patch.object(session, "session_pid", return_value=None):
            self.assertEqual(cli.cmd_play(mock.Mock(layout=None, kwin=None)), 0)
            other.assert_called_once()

    def test_the_setting(self):
        file = self.top / "config"
        file.write_text("kwin=pc\n")
        for words, kwin in (([], "pc"), (["--kwin", "own"], "own"), (["--kwin", "pc"], "pc")):
            args = cli.parser().parse_args(["play", *words])
            with mock.patch.object(session, "play", return_value=0) as play:
                cli.cmd_play(args)
            play.assert_called_once()
            self.assertEqual(paths.config(file)["kwin"], kwin)  # also after starting again
        del os.environ[paths.KWIN_CHOICE]
        file.write_text("")
        self.assertEqual(paths.config(file)["kwin"], "own")
        file.write_text("kwin=mine\n")
        with self.assertRaises(Problem):
            paths.config(file)


class TilerTests(unittest.TestCase):
    def test_scripts_go_to_our_container(self):
        calls = []
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": folder,
                                             tiling.KWIN_VARIABLE: "splitsteam-kwin"}), \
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
