"""Reading the screen, and telling KWin where the windows go."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import tiling  # noqa: E402
from splitsteam.paths import Problem  # noqa: E402


def output(**changes):
    """What kscreen-doctor 6.6 printed for a real KWin, shortened."""
    return {
        "connected": True, "currentModeId": "1", "enabled": True, "name": "DP-1",
        "modes": [{"id": "0", "refreshRate": 60, "size": {"height": 1080, "width": 1920}},
                  {"id": "1", "refreshRate": 143.99, "size": {"height": 1440, "width": 2560}}],
        "priority": 1, "rotation": 1, "scale": 1.5,
        "size": {"height": 1440, "width": 2560}, **changes}


def parse(*outputs):
    return tiling.parse_screens(json.dumps({"features": 255, "outputs": outputs}))


class ScreenTests(unittest.TestCase):
    def test_current_mode_in_real_pixels(self):
        self.assertEqual(parse(output()), ("DP-1", 2560, 1440, 144))

    def test_main_screen(self):
        self.assertEqual(parse(output(name="A", priority=2), output(name="B")).name, "B")
        self.assertEqual(parse(output(name="A", enabled=False), output(name="B", priority=0)).name,
                         "B")

    def test_rotated(self):
        self.assertEqual(parse(output(rotation=8))[1:3], (1440, 2560))
        self.assertEqual(parse(output(rotation=4))[1:3], (2560, 1440))

    def test_unusable(self):
        for text in ("", "{}", '{"outputs": []}', '{"outputs": [{"connected": true}]}', "[]"):
            done = mock.Mock(stdout=text)
            with self.subTest(text), mock.patch("subprocess.run", return_value=done), \
                    self.assertRaises(Problem):
                tiling.main_screen()
        with mock.patch("subprocess.run", side_effect=FileNotFoundError), \
                self.assertRaises(Problem):
            tiling.main_screen()

    def test_half(self):
        screen = tiling.Screen("DP-1", 2560, 1440, 60)
        self.assertEqual(tiling.half(screen, "side-by-side"), (1280, 1440))
        self.assertEqual(tiling.half(screen, "top-bottom"), (2560, 720))


class ProcessTests(unittest.TestCase):
    def test_children(self):
        child = subprocess.Popen(["sleep", "30"])
        try:
            self.assertIn((child.pid, "sleep"), tiling.children()[os.getpid()])
        finally:
            child.kill()
            child.wait()

    def test_gamescopes(self):
        tree = {1: [(10, "catatonit"), (20, "catatonit")],
                10: [(11, "dbus-run-sessio")], 11: [(12, "gamescope-wl")],
                12: [(13, "gamescopereaper"), (14, "steam")],
                20: [(21, "gamescope-wl")]}
        self.assertEqual(tiling.gamescopes(10, tree), [12, 13])
        self.assertEqual(tiling.gamescopes(20, tree), [21])
        self.assertEqual(tiling.gamescopes(99, tree), [])


class TilerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.calls = []
        self.tree = {}
        for patch in (
                mock.patch.dict(os.environ, XDG_RUNTIME_DIR=folder.name),
                mock.patch.object(tiling, "children", lambda: self.tree),
                mock.patch.object(tiling.Tiler, "_container_pid",
                                  lambda _, name: {"splitsteam-p1": 10, "splitsteam-p2": 20}[name]),
                mock.patch.object(tiling.Tiler, "_kwin",
                                  lambda _, *call: self.kwin(*call))):
            patch.start()
            self.addCleanup(patch.stop)
        self.tiler = tiling.Tiler(tiling.Screen("DP-1", 2560, 1440, 60), "top-bottom")
        self.both = {"p1": "splitsteam-p1", "p2": "splitsteam-p2"}

    def kwin(self, method, *arguments):
        self.calls.append(method)
        if method == "loadScript":
            line, code = Path(arguments[0]).read_text().split("\n", 1)
            self.config = json.loads(line.removeprefix("const config = ").removesuffix(";"))
            self.assertEqual(code, (REPO / "kwin/tile.js").read_text())

    def test_loads_only_when_a_window_can_appear(self):
        self.tiler.update(self.both)
        self.assertEqual(self.calls, [])
        self.tree = {20: [(21, "gamescope")]}
        self.tiler.update(self.both)
        self.assertEqual(self.config, {"screen": "DP-1", "layout": "top-bottom",
                                       "players": {"21": 1}})
        self.tiler.update(self.both)
        self.assertEqual(self.calls, ["loadScript", "start"])
        self.tree = {10: [(11, "gamescope")], 20: [(21, "gamescope")]}
        self.tiler.update(self.both)
        self.assertEqual(self.config["players"], {"11": 0, "21": 1})
        self.assertEqual(self.calls[2:], ["unloadScript", "loadScript", "start"])
        # One player quits: nothing to do.
        self.tree = {20: [(21, "gamescope")]}
        self.tiler.update({"p2": "splitsteam-p2"})
        self.assertEqual(len(self.calls), 5)
        self.tiler.close()
        self.assertEqual(self.calls[5:], ["unloadScript"])
        self.assertEqual(list((self.top / "splitsteam").iterdir()), [])

    def test_failure_is_reported_once(self):
        self.tree = {10: [(11, "gamescope")]}
        self.kwin = mock.Mock(side_effect=Problem("no KWin"))
        with self.assertRaises(Problem):
            self.tiler.update(self.both)
        self.tiler.update(self.both)
        self.tiler.close()
        self.assertEqual(list((self.top / "splitsteam").iterdir()), [])


class ScriptTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_tile_js(self):
        done = subprocess.run(["node", REPO / "tests/tile_test.js", REPO / "kwin/tile.js"],
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
