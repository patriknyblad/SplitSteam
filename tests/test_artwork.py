"""Tests for SplitSteam's pictures in the PC's Steam library."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("HOME", "/nonexistent")
sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import artwork, shortcuts  # noqa: E402


def entry(number, exe):
    return {b"appid": (shortcuts.NUMBER, number), b"AppName": b"x", b"Exe": exe.encode()}


class ArtworkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.steam = Path(folder.name, "steam")
        account = self.steam / "userdata/42"
        self.grid = account / "config/grid"
        shortcuts.write(account / shortcuts.FILE, [
            entry(-5, '"/home/me/.local/bin/splitsteam"'), entry(-6, "/usr/bin/other")])
        patch = mock.patch.object(artwork, "RECORD", Path(folder.name, "record.json"))
        patch.start()
        self.addCleanup(patch.stop)
        self.id = str(2**32 - 5)

    def files(self):
        return sorted(path.name for path in self.grid.iterdir())

    def test_add_and_remove(self):
        self.assertEqual(artwork.add(self.steam), 6)
        self.assertEqual(self.files(), sorted(self.id + end for end in (
            ".jpg", "p.jpg", "_hero.jpg", "_logo.png", "_icon.png", ".json")))
        place = json.loads((self.grid / f"{self.id}.json").read_text())["logoPosition"]
        self.assertEqual(place["pinnedPosition"], "BottomLeft")
        self.assertEqual(artwork.add(self.steam), 0)
        artwork.remove()
        self.assertFalse(self.grid.exists())
        self.assertFalse(artwork.RECORD.exists())

    def test_the_users_own_stay(self):
        self.grid.mkdir()
        (self.grid / f"{self.id}p.png").write_text("mine")  # another kind of file
        (self.grid / f"{self.id}_hero.jpg").write_text("mine")
        self.assertEqual(artwork.add(self.steam), 4)
        self.assertNotIn(f"{self.id}p.jpg", self.files())
        (self.grid / f"{self.id}_logo.png").write_text("changed later")
        (self.grid / f"{self.id}.jpg").unlink()
        self.assertEqual(artwork.add(self.steam), 0)  # deleted stays deleted
        artwork.remove()
        self.assertEqual(self.files(), sorted(
            f"{self.id}{end}" for end in ("p.png", "_hero.jpg", "_logo.png")))
        self.assertEqual((self.grid / f"{self.id}_hero.jpg").read_text(), "mine")

    def test_new_pictures(self):
        artwork.add(self.steam)
        with mock.patch.object(artwork, "LOGO_PLACE", b"{}"):
            self.assertEqual(artwork.add(self.steam), 1)
        self.assertEqual((self.grid / f"{self.id}.json").read_text(), "{}")

    def test_not_in_steam(self):
        shortcuts.write(self.grid.parent / "shortcuts.vdf", [entry(-6, "/usr/bin/other")])
        self.assertEqual(artwork.add(self.steam), 0)
        self.assertFalse(self.grid.exists())


if __name__ == "__main__":
    unittest.main()
