"""The CLI's logic. Starting real containers is a hardware test."""
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import cli, client, desktop, games, lobby, paths, session, tiling  # noqa: E402
from splitsteam.paths import Problem  # noqa: E402

SIZES = {"WIDTH": 1280, "GAMESCOPE_ARGS": "-F fsr"}


class ConfigTests(unittest.TestCase):
    def config(self, text):
        with tempfile.NamedTemporaryFile("w") as file:
            file.write(text)
            file.flush()
            return paths.config(file.name)

    def test_defaults(self):
        self.assertEqual(paths.config("/nonexistent"), paths.DEFAULTS)

    def test_values(self):
        settings = self.config("# comment\nwidth = 1280\n\ngamescope_args=-F fsr\n")
        self.assertEqual(settings["width"], "1280")
        self.assertEqual(settings["height"], "")
        self.assertEqual(settings["gamescope_args"], "-F fsr")

    def test_folders(self):
        self.assertEqual(paths.folders(paths.DEFAULTS)[:2], [paths.HOME, Path("/run/media")])
        settings = self.config("folders=~/Games : /data/my roms:\n")
        self.assertEqual(paths.folders(settings), [paths.HOME / "Games", Path("/data/my roms")])

    def test_a_link_to_a_folder_of_the_system(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "link").symlink_to("/etc")
            self.assertFalse(paths.can_share(Path(folder, "link")))
            self.assertTrue(paths.can_share(Path(folder)))
        self.assertTrue(paths.can_share(Path("/run/media/me/disk")))

    def test_mistakes_do_not_keep_anybody_from_uninstalling(self):
        with mock.patch.object(paths, "config", side_effect=paths.Problem("wrong")):
            self.assertEqual(paths.folders(), paths.folders(paths.DEFAULTS))

    def test_the_settings_file_to_begin_with(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(paths, "CONFIG", Path(folder, "new/config")):
            paths.write_settings()
            self.assertEqual(paths.config(paths.CONFIG), paths.DEFAULTS)
            examples = re.findall("(?m)^#([a-z_]+=.*)", paths.CONFIG.read_text())
            self.assertEqual({line.split("=")[0] for line in examples}, set(paths.DEFAULTS))
            self.assertIn(f"folders={paths.FOLDERS}", examples)
            guide = Path(paths.__file__).resolve().parents[2].joinpath("docs/SETTINGS.md").read_text()
            examples += re.findall("(?m)^    ([a-z_]+=.*)", guide)
            for line in examples:
                with self.subTest(line):
                    paths.CONFIG.write_text(line)
                    settings = paths.config(paths.CONFIG)
                    tiling.parse_grid(settings["layout"])
            paths.write_settings()
            self.assertEqual(paths.CONFIG.read_text(), examples[-1])

    def test_opening_the_settings(self):
        def opened(*programs, **environ):
            """Which program showed the file, if these are there."""
            with tempfile.TemporaryDirectory() as folder, \
                    mock.patch.object(paths, "CONFIG", Path(folder, "config")), \
                    mock.patch.dict(os.environ, {"PATH": folder, **environ}, clear=True), \
                    mock.patch.object(cli.sys, "stdin", mock.Mock(isatty=lambda: True)), \
                    mock.patch.object(cli, "say") as said, \
                    mock.patch.object(cli.subprocess, "run", side_effect=lambda command, check: (
                        subprocess.Popen(command).wait(), mock.Mock(returncode=0))[1]):
                for name, status in programs:
                    Path(folder, name).write_text(f'#!/bin/sh\n[ -s "$1" ] && echo {name} > {folder}/out\n'
                                                  f"exit {status}\n")
                    Path(folder, name).chmod(0o755)
                cli.cmd_settings(mock.Mock(change=None))
                out = Path(folder, "out")
                return out.read_text().strip() if out.exists() else said.call_args[0][0][:14]

        desktop = {"WAYLAND_DISPLAY": "w"}
        self.assertEqual(opened(("xdg-open", 0), ("nano", 0), **desktop), "xdg-open")
        self.assertEqual(opened(("xdg-open", 3), ("nano", 0), **desktop), "nano")
        self.assertEqual(opened(("xdg-open", 0), ("nano", 0)), "nano")
        self.assertEqual(opened(("vim", 0), ("nano", 0), EDITOR="vim"), "vim")
        self.assertEqual(opened(), "Open this file")

    def test_mistakes(self):
        for text in ("folders=/", "folders=~:/home", "folders=Games", "folders=/usr/share",
                     "folders=/data/../etc", "folders=/run/user/1000", "folders=/var/lib", "width=wide", "refresh=0", "colour=red", "width=-1", "width=²", "share_games=maybe"):
            with self.subTest(text), self.assertRaises(paths.Problem):
                self.config(text)


class PodmanTests(unittest.TestCase):
    def args(self, player="p1", **more):
        return session.podman_args(player, "image@x", SIZES, Path("/data"),
                                   "/run/user/1000/wayland-0", "/run/user/1000", **more)

    def test_players_share_only_the_sockets(self):
        def mounts(player):
            args = self.args(player)
            return {args[i + 1] for i, arg in enumerate(args) if arg == "-v"}

        self.assertIn("/dev/splitsteam/p1:/dev/input:rw,dev", mounts("p1"))
        self.assertEqual({mount.split(":")[1] for mount in mounts("p1") & mounts("p2")},
                         {"/hostsock/wayland", "/hostsock/pulse"})
        self.assertIn("SPLITSTEAM_PLAYER=p2", self.args("p2"))
        self.assertNotIn("SPLITSTEAM_PLAYER=p1", self.args("p2"))

    def test_image_is_last_and_never_pulled(self):
        self.assertEqual(self.args(ntsync=True)[-1], "image@x")
        self.assertIn("/dev/ntsync", self.args(ntsync=True))
        self.assertIn("--pull=never", self.args())

    def test_sizes(self):
        self.assertIn("WIDTH=1280", self.args())
        self.assertIn("GAMESCOPE_ARGS=-F fsr", self.args())
        screen = tiling.Screen(2560, 1440, 144)
        sizes = session.picture(paths.DEFAULTS, screen, tiling.arrange((2, 1), 2), 0)
        self.assertEqual((sizes["OUTPUT_WIDTH"], sizes["OUTPUT_HEIGHT"]), (1280, 1440))
        self.assertEqual((sizes["WIDTH"], sizes["HEIGHT"], sizes["REFRESH"]), (1280, 1440, 144))
        sizes = session.picture({**paths.DEFAULTS, "width": "1280", "height": "360",
                                 "refresh": "60"}, screen, tiling.arrange((1, 2), 2), 1)
        self.assertEqual((sizes["OUTPUT_WIDTH"], sizes["OUTPUT_HEIGHT"]), (2560, 720))
        self.assertEqual((sizes["WIDTH"], sizes["HEIGHT"], sizes["REFRESH"]), ("1280", "360", "60"))

    def test_host_socket(self):
        self.assertEqual(session.host_socket("wayland-0", "/run/user/1"), "/run/user/1/wayland-0")
        self.assertEqual(session.host_socket("/tmp/w", "/run/user/1"), "/tmp/w")

    def test_host_steam_variables_are_dropped(self):
        environ = {"LD_PRELOAD": "x", "LD_LIBRARY_PATH": "y", "HOME": "/h"}
        session.clean_environ(environ)
        self.assertEqual(environ, {"HOME": "/h"})


class SessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        for name, value in {"STATE": self.top, "LOCK": self.top / "lock"}.items():
            patch = mock.patch.object(paths, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_lock(self):
        self.assertIsNone(session.session_pid())
        with session.session_lock():
            self.assertEqual(session.session_pid(), os.getpid())
            with self.assertRaises(paths.Problem), session.session_lock():
                pass
            self.assertEqual(session.session_pid(), os.getpid())
        self.assertIsNone(session.session_pid())
        paths.LOCK.write_text("1")  # left by a crash
        self.assertIsNone(session.session_pid())

    def test_player_folder_is_kept(self):
        session.prepare_player(self.top / "p1")
        first = (self.top / "p1/machine-id").read_text()
        self.assertRegex(first, r"^[0-9a-f]{32}\n$")
        (self.top / "p1/home/save").write_text("x")
        session.prepare_player(self.top / "p1")
        self.assertEqual((self.top / "p1/machine-id").read_text(), first)
        self.assertTrue((self.top / "p1/home/save").exists())

    def test_output_is_logged_through_a_pipe(self):
        log = self.top / "p1.log"
        process = session.start_logged(
            ["sh", "-c", "readlink /proc/self/fd/1; echo problem >&2; read x"], log)
        self.assertEqual(process.wait(5), 1)  # no stdin to read
        process.logger.join(5)
        self.assertRegex(log.read_text(), r"^pipe:\[\d+\]\nproblem\n$")

    def test_log_is_written_at_once(self):
        log = self.top / "p1.log"
        process = session.start_logged(["sh", "-c", "echo early; exec sleep 30"], log)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not (log.exists() and log.read_text()):
                time.sleep(0.01)
            self.assertEqual(log.read_text(), "early\n")
            self.assertIsNone(process.poll())
        finally:
            process.kill()
            process.wait()
            process.logger.join(5)

    def table(self, running, event, tiler=None, window=None, count=2, **more):
        """A session that has started, without containers."""
        with mock.patch.object(tiling, "Tiler", return_value=tiler or mock.Mock()):
            table = session.Table(mock.Mock(event=event), "image", paths.DEFAULTS,
                                  lobby.Choices(count, grids={5: (3, 2)}, same=(5,)),
                                  tiling.FALLBACK, lambda text: None, window, **more)
        table.running = running
        return table

    def test_one_player_quitting_leaves_the_other(self):
        running = {"p1": subprocess.Popen(["true"]), "p2": subprocess.Popen(["cat"],
                   stdin=subprocess.PIPE)}
        polls = []

        def event(timeout):
            if running["p1"].poll() is not None:
                polls.append(running["p2"].poll())
                if len(polls) == 3:
                    running["p2"].stdin.close()
                    running["p2"].wait()

        # The windows can't be placed, which must not end the session.
        tiler = mock.Mock()
        tiler.update.side_effect = paths.Problem("no KWin")
        self.assertEqual(self.table(running, event, tiler).watch(), {"p1": 0, "p2": 0})
        self.assertGreaterEqual(len(polls), 3)


    def test_restarting_one_player(self):
        """A stand-in for Podman: p1 is new, restarts once, and then shuts down.

        The PC gets a game in between."""
        with tempfile.TemporaryDirectory() as folder:
            top = Path(folder)
            calls, data = top / "calls", top / "players"
            podman = top / "podman"
            podman.write_text(f"""#!/bin/bash
echo "$*" >> "{calls}"
[[ $1 == run ]] || exit 0
[[ $* == *splitsteam-p1* ]] || exec sleep 1.5
home="{data}/p1/home"
[[ ! -e $home/{session.RESTART_NOTE} ]] || echo "old note" >> "{calls}"
[[ ! -e "{top}/ready" ]] || exit 0
mv "{top}/new.acf" "{top}/{games.STEAM}/steamapps/appmanifest_500.acf"
touch "{top}/ready"
touch "$home/{session.RESTART_NOTE}"
exit 3
""")
            podman.chmod(0o755)
            steamapps = top / games.STEAM / "steamapps"
            (steamapps / "common/Portal").mkdir(parents=True)
            (steamapps / "appmanifest_400.acf").write_text(
                '"AppState" { "appid" "400" "name" "Portal" "installdir" "Portal" '
                '"StateFlags" "4" "buildid" "1" }')
            (steamapps / "common/Later").mkdir()
            (top / "new.acf").write_text((steamapps / "appmanifest_400.acf").read_text()
                                         .replace("400", "500").replace("Portal", "Later"))
            tiler = mock.Mock(tiles=tiling.arrange((2, 1), 2))
            tiler.have_windows.return_value = 0
            lent = []
            with mock.patch.multiple(paths, PLAYER_DATA=data, STATE=top, HOME=top,
                                     podman_command=lambda: [str(podman)]), \
                    mock.patch.object(session.layers, "usable", lambda folders, store: folders), \
                    mock.patch.object(session, "share_pc_programs",
                                      lambda settings, players, say: {each: [] for each in players}), \
                    mock.patch.object(session.force_quit, "watch"), \
                    mock.patch.object(tiling, "Tiler", return_value=tiler), \
                    mock.patch.dict(os.environ, XDG_RUNTIME_DIR=folder, WAYLAND_DISPLAY="w"):
                codes = session.run_players(
                    mock.Mock(event=lambda timeout: time.sleep(0.01)), "image",
                    {**paths.DEFAULTS, "share_games": "yes"}, lobby.Choices(2),
                    tiling.FALLBACK, lent.append, None)
            self.assertEqual(codes, {"p1": 0, "p2": 0})
            tiler.forget.assert_called_once_with("p1")
            done = calls.read_text().splitlines()
            self.assertNotIn("old note", done)
            first, second = [line for line in done if line.startswith("run")
                             and "--name splitsteam-p1 " in line]
            self.assertEqual(sum("--name splitsteam-p2 " in line for line in done), 1)
            self.assertIn("common/Portal", first)  # new players have the games at once
            self.assertNotIn("common/Later", first)
            self.assertIn("common/Portal", second)
            self.assertIn("common/Later", second)
            removed = done.index("rm --force --ignore splitsteam-p1")
            self.assertLess(done.index(first), removed)
            self.assertLess(removed, done.index(second))
            self.assertFalse((data / "p1/home" / games.STEAM
                              / "steamapps/appmanifest_400.acf").exists(), "taken back")

    def test_raw_controllers(self):
        with mock.patch.object(session, "share_pc", lambda settings, players, say:
                               {player: ["-v", "x"] for player in players}):
            self.assertEqual(session.options(paths.DEFAULTS, ["p1"], None), {"p1": ["-v", "x"]})
            for folder, mounts in (("/nowhere", []), ("/", [
                    "--mount", "type=tmpfs,tmpfs-mode=755,notmpcopyup,destination=/"])):
                with mock.patch.object(session, "RAW_LIST", Path(folder)):
                    self.assertEqual(
                        session.options({**paths.DEFAULTS, "gyro": "yes"}, ["p1"], None),
                        {"p1": ["-v", "x", "-e", "SDL_HIDAPI_UDEV=0", *mounts]})
        said, calls = [], []

        def link(codes, ended=None):
            codes = iter(codes)
            with mock.patch.object(session.time, "sleep"), \
                    mock.patch.object(paths, "podman_command", lambda: ["podman"]), \
                    mock.patch.object(session.subprocess, "run", lambda command, **_: calls.append(
                        command) or mock.Mock(returncode=next(codes), stderr="no container\n")):
                session.link_raw_controllers("p2", mock.Mock(poll=lambda: ended), said.append)

        link([125, 125, 0])  # the container takes a moment
        self.assertEqual(calls, [["podman", "exec", "--detach", "--user", "0", "splitsteam-p2",
                                  "raw-controllers.sh"]] * 3)
        link([], ended=1)
        self.assertEqual(said, [])
        link([125] * session.RAW_TRIES)
        self.assertIn("p2 has no gyro or touchpads: no container", said[0])

    def test_links_to_raw_controllers(self):
        with tempfile.TemporaryDirectory() as folder:
            given, seen, listed, devices = (Path(folder, name) for name in
                                            ("given", "seen", "listed", "devices"))
            for each in (given, seen, listed, devices, devices / "0:0"):  # 0:0: no device
                each.mkdir()
            (given / "event3").touch()
            (given / "hidraw3").write_text("one")

            def until(check):
                for _ in range(100):
                    if check():
                        return
                    time.sleep(0.05)
                self.fail(f"only {list(seen.iterdir())}")

            def link():  # a new one can get the old one's number
                info = (seen / "hidraw3").lstat()
                return info.st_ino, info.st_ctime_ns

            with subprocess.Popen([REPO / "container/raw-controllers.sh", given, seen, listed,
                                   devices]) as helper:
                try:
                    until(lambda: (seen / "hidraw3").exists())
                    self.assertEqual([path.name for path in seen.iterdir()], ["hidraw3"])
                    self.assertEqual((listed / "hidraw3").resolve(), (devices / "0:0").resolve())
                    before, event = link(), (given / "event3").stat().st_mtime_ns
                    time.sleep(1.2)
                    self.assertEqual(link(), before, "only if it changed")
                    # It came back between two looks.
                    (given / "new").write_text("two")
                    (given / "new").replace(given / "hidraw3")
                    until(lambda: (seen / "hidraw3").exists() and link() != before)
                    self.assertEqual((seen / "hidraw3").read_text(), "two")
                    (given / "hidraw3").unlink()
                    until(lambda: not list(seen.iterdir()) and not list(listed.iterdir()))
                    until(lambda: (given / "event3").stat().st_mtime_ns != event)
                finally:
                    helper.kill()

    def test_a_restart_that_fails_leaves_the_others(self):
        running = {"p1": mock.Mock(returncode=0), "p2": mock.Mock(returncode=0)}
        polls = iter([None] * 5)
        running["p2"].poll = lambda: next(polls, 0)
        with mock.patch.object(session, "wants_restart", lambda player: player == "p1"), \
                mock.patch.object(session, "restart_player", side_effect=OSError("full")):
            codes = self.table(running, lambda timeout: None).watch()
        self.assertEqual(codes, {"p1": 0, "p2": 0})
        self.assertIsNone(next(polls, None))

    def test_shape_of_the_picture(self):
        """The window stays as large as the tile. Gamescope makes the rest black."""
        screen, tiles = tiling.Screen(3840, 2160, 60), tiling.arrange((2, 1), 2)
        for settings, seen in (({}, (1920, 1080)), ({"height": "720"}, (1280, 720)),
                               ({"width": "100", "height": "9999"}, (1920, 1080)),
                               ({"height": "much"}, (1920, 1080))):
            with self.subTest(settings):
                sizes = session.picture({**paths.DEFAULTS, **settings}, screen, tiles, 1, (16, 9))
                self.assertEqual((sizes["WIDTH"], sizes["HEIGHT"]), seen)
                self.assertEqual((sizes["OUTPUT_WIDTH"], sizes["OUTPUT_HEIGHT"]), (1920, 2160))

    def test_the_join_screen_stays_behind_the_players(self):
        for grid, count in (((2, 1), 2), ((3, 2), 5)):
            with self.subTest(count=count), mock.patch.object(session, "REVEAL_SECONDS", 0):
                running = {f"p{number}": mock.Mock(returncode=0) for number in range(1, count + 1)}
                polls = iter([None] * 9)
                for process in running.values():
                    process.poll = lambda: next(polls, 0)
                tiler = mock.Mock(tiles=tiling.arrange(grid, count, larger=False))
                tiler.have_windows.return_value = count
                window = mock.Mock()
                table = self.table(running, lambda timeout: time.sleep(0.01), tiler, window, count)
                table.watch()
                first, last = window.show.call_args_list[0][0][0], window.show.call_args[0][0]
                self.assertTrue(first["backdrop"])
                self.assertEqual({title for title, _ in first["texts"]}, {"Starting Steam…"})
                self.assertEqual(first["places"], tiling.arrange(grid, count, larger=False).places)
                self.assertEqual(last["texts"][0][0], "New player 1 has closed Steam")
                tiler.reveal.assert_called_once_with()
                window.close.assert_not_called()

    def test_what_an_empty_screen_says(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(paths, "PLAYER_DATA", Path(folder)):
            table = self.table({"p1": None, "p2": None}, None, room=mock.Mock(),
                               way_out=mock.Mock())
            table.names = {"p1": "Ann"}
            self.assertEqual(table.what_happens("p1"), ("Starting Steam…", ""))
            self.assertIn("first time", table.what_happens("p2")[1])
            home = Path(folder) / "p1/home"
            home.mkdir(parents=True)
            (home / session.CLOSING_NOTE).touch()
            self.assertEqual(table.what_happens("p1")[0], "Closing Steam…")
            (home / session.RESTART_NOTE).touch()
            self.assertEqual(table.what_happens("p1")[0], "Restarting Steam…")
            table.codes = {"p1": 0, "p2": 1}
            title, text = table.what_happens("p1")
            self.assertEqual(title, "Ann has closed Steam")
            self.assertIn("exits when all", text)
            self.assertIn("three times", text)
            self.assertIn("unexpectedly", table.what_happens("p2")[0])
            table.room = None  # then there is no menu
            self.assertNotIn("three times", table.what_happens("p1")[1])

    def menu(self, change, action="start"):
        """Open the menu while p1 and p2 play. Returns the table, and what started."""
        self.stopped, self.started = [], []
        room = lobby.Lobby(lobby.Choices(2), {"p1": "Ann", "p2": "Bo"})
        room.joined(1, "Pad", 0)
        room.joined(2, "Pad", 0)
        running = {player: mock.Mock(name=player, returncode=0) for player in ("p1", "p2")}
        for process in running.values():
            process.poll.return_value = None
        window = mock.Mock()
        table = self.table(dict(running), lambda timeout: None, window=window, room=room,
                           way_out=mock.Mock())
        table.choices = room.choices
        self.asked = table.broker.ask.call_args_list

        def run(broker, _window, room, _updater, _cleaner, _say, step, _hear):
            step()
            change(room, table)
            if isinstance(action, Exception):
                raise action
            if action == "start":
                lobby.hand_over(broker, room)
            return action

        def restart(player, *_):
            self.started.append(player)
            return mock.Mock(poll=mock.Mock(return_value=None))

        with mock.patch.object(lobby, "run", run), mock.patch.object(lobby, "RELEASE_SECONDS", 0), \
                mock.patch.object(lobby.Choices, "save"), \
                mock.patch.object(session, "restart_player", restart), \
                mock.patch.object(session, "collect_pc_games"), \
                mock.patch.object(session.subprocess, "Popen", lambda args, **_:
                                  self.stopped.append(args[-1])):
            self.result = table.menu()
        table.way_out.menu.clear.assert_called_once_with()
        return table, running

    def pads(self):
        """Who got each controller at the end."""
        found = {1: "p1", 2: "p2"}
        for call in self.asked:
            if call.args[0] == "assign":
                found[call.kwargs["pad"]] = call.kwargs["player"]
            elif call.args[0] == "release":
                del found[call.kwargs["pad"]]
        return found

    def test_leftovers_in_the_other_podman(self):
        for used, other in (("pc", "own"), ("own", "pc")):
            for there in (True, False):
                with self.subTest(used=used, there=there), \
                        mock.patch.object(paths, "podman_kind", lambda: used), \
                        mock.patch.object(paths, "has_used", lambda kind: there), \
                        mock.patch.object(paths, "podman_command", lambda kind=None: [f"podman-{kind}"]), \
                        mock.patch.object(session.subprocess, "run") as run:
                    session.stop_other_podman(lambda _: None)
                    self.assertEqual(run.called, there)
                    if there:
                        command = run.call_args.args[0]
                        self.assertEqual(command[:3], [f"podman-{other}", "rm", "--force"])
                        for name in ("splitsteam-kwin", "splitsteam-join", "splitsteam-p1", "splitsteam-p8"):
                            self.assertIn(name, command)

    def test_the_menu_without_a_change(self):
        table, running = self.menu(lambda room, table: None)
        self.assertTrue(self.result)
        self.assertEqual((table.running, self.stopped, self.started), (running, [], []))
        # The games must never lose them: some don't notice when they come back.
        self.assertNotIn(None, [call.kwargs.get("player", "") for call in self.asked])
        self.assertEqual(self.pads(), {1: "p1", 2: "p2"})

    def test_the_menu_silences_raw_controllers(self):
        order = []
        with mock.patch.dict(paths.DEFAULTS, gyro="yes"):
            self.menu(lambda room, table: order.extend(table.broker.ask.call_args_list))
        self.assertEqual(order, [mock.call("raw", on=False)])  # before anything is chosen
        self.assertEqual(self.asked[-1], mock.call("raw", on=True))
        self.menu(lambda room, table: None)
        self.assertNotIn("raw", [call.args[0] for call in self.asked])

    def test_a_player_joins(self):
        def change(room, _table):
            room.set_screens(3)
            room.joined(3, "Pad", 0)
        table, running = self.menu(change)
        self.assertEqual((self.stopped, self.started), ([], ["p3"]))
        self.assertEqual({player: table.running[player] for player in running}, running)
        self.assertEqual(self.pads(), {1: "p1", 2: "p2", 3: "p3"})
        table.tiler.rearrange.assert_called_once_with(table.tiles, ["p1", "p2", "p3"])
        self.assertEqual(table.sizes("p3")["OUTPUT_WIDTH"], tiling.FALLBACK.width // 3)

    def test_a_player_leaves(self):
        table, running = self.menu(lambda room, _table: room.take_away(0))
        self.assertEqual((self.stopped, self.started), (["splitsteam-p1"], []))
        self.assertEqual((table.active, table.codes), (["p2"], {}))
        self.assertEqual(self.pads(), {2: "p2"})  # the PC has the other one back
        running["p1"].poll.return_value = 137
        with mock.patch.object(session, "collect_pc_games") as collect:
            table.step()
        collect.assert_called_once_with(["p1"], table.say)
        self.assertEqual((table.leaving, table.codes), ({}, {}), "that's no error")

    def test_two_players_swap(self):
        table, running = self.menu(lambda room, _table: room.put(0, "p2"))
        self.assertEqual((self.stopped, self.started, table.running), ([], [], running))
        self.assertEqual(table.players, ["p2", "p1"])
        self.assertEqual(self.pads(), {1: "p1", 2: "p2"})

    def test_a_player_quits_while_the_menu_is_open(self):
        def change(room, table):
            table.running["p2"].poll.return_value = 0
            with mock.patch.object(session, "wants_restart", return_value=False):
                table.step()
            self.assertEqual(room.choices.playing, ["p1"])
        table, _ = self.menu(change)
        self.assertEqual((table.active, self.stopped, self.started), (["p1"], [], []))

    def test_end_for_everyone(self):
        self.menu(lambda room, table: None, "exit")
        self.assertFalse(self.result)

    def test_the_menu_breaks(self):
        """Everything goes on as before."""
        def change(room, _table):
            room.set_screens(1)
            room.put(0, "p5")
        table, running = self.menu(change, lobby.NoWindow("gone"))
        self.assertTrue(self.result)
        self.assertEqual((table.running, self.stopped, self.started), (running, [], []))
        self.assertEqual(self.pads(), {1: "p1", 2: "p2"})

    def test_the_menu_gets_a_new_window(self):
        """If the join screen has stopped, it must not end the session."""
        with mock.patch.object(lobby, "Window") as new, mock.patch.dict(
                os.environ, WAYLAND_DISPLAY="/w/kwin", XDG_RUNTIME_DIR="/run/user/1"):
            table = session.Table(mock.Mock(), "image", {}, lobby.Choices(2), tiling.FALLBACK,
                                  mock.Mock(), window=mock.Mock())
            old = table.window
            old.words.side_effect = lobby.NoWindow("gone")
            table.open_window()
        old.close.assert_called_once_with()
        self.assertIn("/w/kwin:/hostsock/wayland", new.call_args.args[0])
        new.return_value.wait_until_ready.assert_called_once_with()

    def test_joining_without_the_join_screen(self):
        events = [{"event": "joined", "pad": number, "name": "Pad"} for number in (1, 2, 3)]
        broker = mock.Mock()
        broker.event = lambda timeout: events.pop(0) if events else None
        choices = lobby.Choices(8)
        session.join(broker, choices, lambda text: None)
        self.assertEqual(choices.screens, 3)
        self.assertEqual(broker.ask.call_args_list[1:], [
            mock.call("listen", on=False), *(mock.call("assign", pad=n, player=f"p{n}")
                                             for n in (1, 2, 3))])


class LogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name, "play.log")
        self.log.write_text("the last session\n")
        for patch in (mock.patch.object(paths, "STATE", Path(folder.name)),
                      mock.patch.object(paths, "LOCK", Path(folder.name, "lock")),
                      mock.patch.object(cli, "say")):
            patch.start()
            self.addCleanup(patch.stop)

    def play(self, *words):
        return cli.cmd_play(cli.parser().parse_args(["play", *words]))

    def test_problems_are_logged(self):
        with mock.patch.object(session, "play", side_effect=Problem("no image")):
            self.assertEqual(self.play(), 1)
        self.assertEqual(self.log.read_text(), "❌ no image\n")

    def test_a_running_session_keeps_its_log(self):
        with mock.patch.object(session, "session_pid", return_value=5), \
                mock.patch.object(session, "play", side_effect=Problem("running already")):
            self.play()
        self.assertIn("the last session", self.log.read_text())

    def test_launch_options_from_before(self):
        with mock.patch.object(session, "play", return_value=0) as play:
            for choice in ("own", "pc"):
                self.assertEqual(self.play("--kwin", choice), 0)
        self.assertEqual(play.call_count, 2)


class AwakeTests(unittest.TestCase):
    def awake(self, environ, connection):
        said = []
        with mock.patch.dict(os.environ, environ, clear=True), \
                mock.patch.object(desktop, "keep_awake", return_value=connection) as ask:
            with session.stay_awake(said.append):
                if connection:
                    connection.close.assert_not_called()
        return ask.called, said

    def test_as_long_as_the_session(self):
        connection = mock.Mock()
        self.assertEqual(self.awake({"WAYLAND_DISPLAY": "wayland-0"}, connection), (True, []))
        connection.close.assert_called_once()

    def test_a_desktop_that_cannot(self):
        self.assertIn("screen saver can start", self.awake({}, None)[1][0])

    def test_game_mode(self):
        with mock.patch.object(session.game_mode, "Awake") as awake:
            self.assertEqual(self.awake({"DISPLAY": ":0"}, None), (False, []))
        awake.return_value.close.assert_called_once()
        with mock.patch.object(session.game_mode, "displays", lambda: []):
            self.assertIn("under Power", self.awake({"DISPLAY": ":0"}, None)[1][0])


class ClientTests(unittest.TestCase):
    def serve(self, *answers):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = folder.name + "/broker.sock"
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(path)
        listener.listen()

        def run():
            connection, _ = listener.accept()
            with listener, connection:
                for answer in answers:
                    connection.recv(1000)
                    connection.sendall(b"".join(json.dumps(a).encode() + b"\n" for a in answer))

        thread = threading.Thread(target=run)
        thread.start()
        self.addCleanup(thread.join)
        broker = client.BrokerClient(path)
        self.addCleanup(broker.close)
        return broker

    def test_event_before_reply_is_kept(self):
        joined = {"event": "joined", "player": "p1", "name": "Pad"}
        broker = self.serve([joined, {"ok": True}])
        broker.ask("assign", player="p1")
        self.assertEqual(broker.event(0), joined)

    def test_refusal_and_loss(self):
        broker = self.serve([{"ok": False, "error": "a session is already running"}])
        with self.assertRaisesRegex(paths.Problem, "already running"):
            broker.ask("start")
        with self.assertRaises(client.BrokerGone):
            broker.event()

    def test_no_service(self):
        with self.assertRaisesRegex(paths.Problem, "installer"):
            client.BrokerClient("/nonexistent")

    def test_same_players_as_the_broker(self):
        spec = importlib.util.spec_from_file_location("broker_cli", REPO / "broker/broker.py")
        broker = importlib.util.module_from_spec(spec)
        sys.modules["broker_cli"] = broker
        spec.loader.exec_module(broker)
        self.assertEqual(broker.PLAYERS, paths.PLAYERS)


if __name__ == "__main__":
    unittest.main()
