"""container/picture-size.py, which asks Gamescope for another resolution."""
import importlib.util
import itertools
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import paths, session, tiling  # noqa: E402

spec = importlib.util.spec_from_file_location("picture_size", REPO / "container/picture-size.py")
picture_size = importlib.util.module_from_spec(spec)
spec.loader.exec_module(picture_size)


class Gamescope:
    """Its first X server, with a new size of the window at some polls."""

    def __init__(self, windows, deaf=()):
        self.windows, self.deaf = windows, deaf
        self.poll, self.now, self.asked, self.sizes = 0, None, [], []

    def running(self):
        if self.poll:
            self.sizes.append(self.now)
        self.now = self.windows.get(self.poll, self.now)
        self.poll += 1
        return self.poll < 12

    def size(self):
        return self.now

    def ask(self, size):
        self.asked.append(size)
        if self.poll not in self.deaf:
            self.now = size


class PictureTests(unittest.TestCase):
    def test_the_same_as_at_the_start(self):
        """session.picture decides the first size, and this all later ones."""
        screen = tiling.Screen("DP-1", 3840, 2160, 60)
        for grid, shape, height in itertools.product(
                ((2, 1), (1, 2), (3, 1), (2, 2)), tiling.SHAPES.values(), ("", "720", "9999")):
            settings = {**paths.DEFAULTS, "height": height}
            sizes = session.picture(settings, screen, tiling.arrange(grid, 2), 0, shape)
            with self.subTest(grid=grid, shape=shape, height=height):
                environ = {name: str(value) for name, value in sizes.items()}
                window = sizes["OUTPUT_WIDTH"], sizes["OUTPUT_HEIGHT"]
                self.assertEqual(picture_size.wanted(window, environ),
                                 (int(sizes["WIDTH"]), int(sizes["HEIGHT"])))

    def follow(self, gamescope, **environ):
        with mock.patch.object(picture_size.time, "sleep"):
            picture_size.follow(gamescope, environ, gamescope.running)
        return gamescope

    def test_it_follows_the_window(self):
        found = self.follow(Gamescope({0: (960, 1080), 5: (1920, 540)}), PICTURE_SHAPE="16:9")
        self.assertEqual(found.asked, [(960, 540), (960, 540)])
        found = self.follow(Gamescope({0: (960, 1080), 5: (1920, 1080)}), PICTURE_SHAPE="16:9")
        self.assertEqual(found.asked, [(960, 540)], "the new window has the right shape")
        found = self.follow(Gamescope({0: (960, 1080), 5: (1920, 540)}), PICTURE_SHAPE="4:3")
        self.assertEqual(found.asked, [(960, 720), (720, 540)])
        found = self.follow(Gamescope({0: (960, 1080), 5: (1920, 540)}),
                            PICTURE_WIDTH="1280", PICTURE_HEIGHT="720")
        self.assertEqual(found.asked, [(1280, 720), (1280, 720)])

    def test_it_asks_again(self):
        """Gamescope is still busy with the window's size."""
        found = self.follow(Gamescope({0: (960, 1080)}, deaf=(1, 2)), PICTURE_SHAPE="16:9")
        self.assertEqual(found.asked, [(960, 540)] * 3)
        self.assertEqual(found.now, (960, 540))


if __name__ == "__main__":
    unittest.main()
