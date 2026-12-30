"""Reading the screen, and telling KWin where the windows go."""
import itertools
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


class GridTests(unittest.TestCase):
    def test_every_grid(self):
        """No overlap, no gap between neighbours, and nothing off the screen."""
        for count, grids in tiling.GRIDS.items():
            for grid, larger in itertools.product(grids, (True, False)):
                tiles = tiling.arrange(grid, count, larger)
                for width, height in ((2560, 1440), (1366, 769), (1280, 800)):
                    with self.subTest(count=count, grid=grid, width=width, larger=larger):
                        self.assertEqual(len(tiles.places), count)
                        self.assertEqual(tiles.full, larger or not tiling.spare(grid, count))
                        found = [tiles.rectangle(index, width, height) for index in range(count)]
                        area = 0
                        for number, (x, y, w, h) in enumerate(found):
                            self.assertTrue(0 <= x < x + w <= width and 0 <= y < y + h <= height)
                            area += w * h
                            for a, b, c, d in found[:number]:
                                self.assertFalse(x < a + c and a < x + w and y < b + d and b < y + h)
                        self.assertEqual(area == width * height, tiles.full)

    def test_short_row_is_centred(self):
        tiles = tiling.arrange((3, 2), 5, larger=False)
        self.assertEqual([tiles.rectangle(n, 600, 400) for n in range(5)], [
            (0, 0, 200, 200), (200, 0, 200, 200), (400, 0, 200, 200),
            (100, 200, 200, 200), (300, 200, 200, 200)])
        self.assertFalse(tiles.full)

    def test_the_first_screen_takes_what_is_left(self):
        for grid, count, size in (((2, 2), 3, (800, 200)), ((3, 2), 5, (533, 200)),
                                  ((2, 3), 5, (400, 266)), ((4, 2), 7, (400, 200)),
                                  ((2, 4), 7, (400, 200)), ((3, 3), 7, (800, 133)),
                                  ((3, 3), 8, (533, 133)), ((4, 2), 8, (200, 200))):
            with self.subTest(grid=grid, count=count):
                tiles = tiling.arrange(grid, count)
                self.assertEqual(tiles.rectangle(0, 800, 400), (0, 0, *size))
        self.assertEqual(tiling.arrange((2, 3), 5).places,
                         [(0, 0, 2, 2), (2, 0, 2, 1), (2, 1, 2, 1), (0, 2, 2, 1), (2, 2, 2, 1)])

    def test_shape_of_the_picture(self):
        for tile, name, expected in (((1920, 2160), "16:9", (1920, 1080)),
                                     ((1920, 2160), "4:3", (1920, 1440)),
                                     ((1920, 1080), "4:3", (1440, 1080)),
                                     ((3840, 1080), "21:9", (2560, 1080)),
                                     ((1920, 1080), "16:9", (1920, 1080)),
                                     ((1367, 769), "16:9", (1366, 768)),
                                     ((853, 721), "Fill", (853, 721))):
            with self.subTest(tile=tile, name=name):
                self.assertEqual(tiling.fit(*tile, tiling.SHAPES[name]), expected)

    def test_names(self):
        for name, grid in (("side-by-side", (2, 1)), ("top-bottom", (1, 2)), ("4x2", (4, 2))):
            self.assertEqual(tiling.parse_grid(name), grid)
        for name in ("", "diagonal", "9x9", "2x", "0x1", "²x1"):
            with self.subTest(name), self.assertRaises(ValueError):
                tiling.parse_grid(name)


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
        self.tiler = tiling.Tiler(tiling.Screen("DP-1", 2560, 1440, 60),
                                  tiling.arrange((1, 2), 2), ["p1", "p2"])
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
        self.assertEqual(self.config, {
            "screen": "DP-1", "units": [2, 2], "tiles": [[0, 0, 2, 1], [0, 1, 2, 1]],
            "players": {"21": 1}, "backdrop": False,
            "menu": False, "leaving": []})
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
        self.assertEqual(self.tiler.have_windows(), 2)
        self.tiler.reveal()
        self.assertTrue(self.config["backdrop"])
        del self.calls[5:]
        self.tiler.close()
        self.assertEqual(self.calls[5:], ["unloadScript"])
        self.assertEqual(list((self.top / "splitsteam").iterdir()), [])

    def test_a_player_who_restarts(self):
        self.tree = {10: [(11, "gamescope")], 20: [(21, "gamescope")]}
        self.tiler.update(self.both)
        self.tiler.forget("p1")
        self.assertEqual(self.tiler.have_windows(), 1)
        self.tree = {20: [(21, "gamescope")], 30: [(31, "gamescope")]}
        with mock.patch.object(tiling.Tiler, "_container_pid", lambda _, name: 30):
            self.tiler.update(self.both)
        self.assertEqual(self.config["players"], {"21": 1, "31": 0})
        self.tiler.close()

    def test_the_menu_and_other_tiles(self):
        self.tree = {10: [(11, "gamescope")], 20: [(21, "gamescope")]}
        self.tiler.update(self.both)
        self.tiler.show_menu()
        self.assertEqual((self.config["menu"], self.config["players"]), (True, {"11": 0, "21": 1}))
        # p1 goes, p2 moves to the first screen, and p3 is new.
        self.tiler.rearrange(tiling.arrange((2, 1), 2), ["p2", "p3"])
        self.assertEqual(self.config["players"], {"21": 0})
        self.assertEqual(self.config["leaving"], [11])
        self.assertEqual(self.config["tiles"], [list(place) for place in
                                                tiling.arrange((2, 1), 2).places])
        self.assertEqual((self.config["menu"], self.config["backdrop"]), (False, True))
        self.assertEqual(self.tiler.have_windows(), 1)
        self.tiler.close()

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
