"""Tests for adding SplitSteam to the PC's Steam library."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from splitsteam import games, library, paths  # noqa: E402
from splitsteam.paths import Problem  # noqa: E402

OURS = b"\x00shortcuts\x00\x000\x00\x01Exe\x00/home/me/.local/bin/splitsteam\x00\x08\x08"


class PlaceTests(unittest.TestCase):
    def test_where_the_pc_has_its_steam(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            self.assertEqual(games.pc_steam(home), home / games.STEAM)
            for name in (games.OTHER_STEAMS[1], games.OTHER_STEAMS[0], games.STEAM):
                (home / name / "steamapps").mkdir(parents=True)
                self.assertEqual(games.pc_steam(home), home / name)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.steam = self.home / ".local/share/Steam"
        for account in ("1", "2"):
            (self.steam / "userdata" / account / "config").mkdir(parents=True)
        (self.steam / "config").mkdir()

    def shortcuts(self, account, data):
        (self.steam / "userdata" / account / "config/shortcuts.vdf").write_bytes(data)

    def test_only_the_account_in_use_counts(self):
        self.assertFalse(library.added(self.steam))
        self.shortcuts("1", OURS)
        self.shortcuts("2", b"\x00shortcuts\x00\x08\x08")
        self.assertTrue(library.added(self.steam))  # can't tell which is in use
        (self.steam / "config/loginusers.vdf").write_text(
            '"users" { "76561197960265729" { "MostRecent" "0" }\n'
            '"76561197960265730" { "MostRecent" "1" } }')
        self.assertFalse(library.added(self.steam))

    def test_running(self):
        self.assertFalse(library.running(self.home))
        (self.home / ".steam").mkdir()
        # Left over: the number belongs to another program now.
        (self.home / ".steam/steam.pid").write_text(str(os.getpid()))
        self.assertFalse(library.running(self.home))

    def test_never_starts_steam(self):
        with mock.patch.object(paths, "HOME", self.home), \
                mock.patch.object(library.subprocess, "run") as run, \
                self.assertRaises(Problem):
            library.add(print)
        run.assert_not_called()

    def test_desktop_file(self):
        self.assertIn("\nExec=/home/me/.local/bin/splitsteam play\n",
                      library.desktop_file(Path("/home/me")))
        self.assertIn('\nExec="/home/a b/.local/bin/splitsteam" play\n',
                      library.desktop_file(Path("/home/a b")))


if __name__ == "__main__":
    unittest.main()
