"""Sharing installed games. Reflinks need Btrfs, so most tests copy for real."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import games  # noqa: E402


def copy(source, target):
    subprocess.run(["cp", "--archive", "--", source, target], check=True)


class VdfTests(unittest.TestCase):
    def test_library_folders(self):
        parsed = games.parse_vdf(r'''
            "libraryfolders"
            {
                "0" { "path" "/home/x/.local/share/Steam" "label" "" "apps" { "620" "1" } }
                // a comment
                "1" { "path" "/run/media/x/My \"Big\" Drive" }
            }''')["libraryfolders"]
        self.assertEqual(parsed["0"]["apps"], {"620": "1"})
        self.assertEqual(parsed["1"]["path"], '/run/media/x/My "Big" Drive')

    def test_damaged(self):
        for text in ('"a" {', "}", "{ }", '"a" { "b" "c" } }'):
            with self.subTest(text), self.assertRaises(ValueError):
                games.parse_vdf(text)


class ShareTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.host, self.player = self.top / "host", self.top / "p1"
        self.library = self.player / "home" / games.STEAM / "steamapps"
        self.library.mkdir(parents=True)
        self.drive = self.top / "drive"
        self.install(self.host, "620", "Portal 2")
        self.install(self.drive, "105600", "Terraria")
        (self.host / "steamapps/libraryfolders.vdf").write_text(
            f'"libraryfolders" {{ "0" {{ "path" "{self.host}" }} "1" {{ "path" "{self.drive}" }}'
            ' "2" { "path" "/not/plugged/in" } }')
        patch = mock.patch.object(games, "reflink", side_effect=copy)
        self.reflink = patch.start()
        self.addCleanup(patch.stop)
        self.said = []

    def install(self, steam, app, name, state="4", folder=None):
        folder = name if folder is None else folder
        path = steam / "steamapps/common" / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "game.bin").write_text(name)
        (steam / f"steamapps/appmanifest_{app}.acf").write_text(
            f'"AppState"\n{{\n"appid" "{app}"\n"name" "{name}"\n'
            f'"StateFlags" "{state}"\n"installdir" "{folder}"\n}}\n')

    def share(self):
        self.said.clear()
        games.share(self.host, self.player, self.said.append)

    def shared(self):
        return sorted(path.name for path in self.library.iterdir())

    def test_games_from_all_drives(self):
        self.share()
        self.assertEqual(self.shared(),
                         ["appmanifest_105600.acf", "appmanifest_620.acf", "common"])
        self.assertEqual((self.library / "common/Portal 2/game.bin").read_text(), "Portal 2")
        self.assertIn("2 new", self.said[0])
        self.share()
        self.assertEqual(self.said, [])

    def test_only_complete_and_sane_games(self):
        self.install(self.host, "1", "Updating", state="1026")
        self.install(self.host, "2", "Evil", folder="../../..")
        self.install(self.host, "3", "Dots", folder="..")
        self.install(self.host, "4", "Gone", folder="Missing")
        (self.host / "steamapps/appmanifest_5.acf").write_text('"AppState" {')
        (self.host / "steamapps/appmanifest_6.acf").write_text('"AppState" "x"')
        self.assertEqual([game.app for game in games.installed(self.host / "steamapps")], ["620"])

    def test_nothing_of_the_player_is_replaced(self):
        mine = self.library / "common/Portal 2/save"
        mine.parent.mkdir(parents=True)
        mine.write_text("precious")
        (self.library / "appmanifest_105600.acf").write_text("mine")
        self.share()
        self.assertEqual(self.said, [])
        self.assertEqual(mine.read_text(), "precious")
        self.assertEqual((self.library / "appmanifest_105600.acf").read_text(), "mine")

    def test_removed_game_stays_removed(self):
        self.share()
        (self.library / "appmanifest_620.acf").unlink()
        (self.library / "common/Portal 2/game.bin").unlink()
        (self.library / "common/Portal 2").rmdir()
        self.share()
        self.assertFalse((self.library / "common/Portal 2").exists())

    def test_drive_without_reflinks(self):
        def fail(source, target):
            if self.drive in Path(source).parents:
                raise OSError("Invalid cross-device link")
            copy(source, target)

        self.reflink.side_effect = fail
        self.share()
        self.assertEqual(self.shared(), ["appmanifest_620.acf", "common"])
        self.assertIn("Terraria: Invalid cross-device link", self.said[-1])
        self.reflink.side_effect = copy  # it is tried again
        self.share()
        self.assertIn("appmanifest_105600.acf", self.shared())

    def test_interrupted(self):
        """Steam must never see half a game."""
        def stop(source, target):
            copy(source, target)
            if Path(target).name == "game":
                raise SystemExit(130)

        self.reflink.side_effect = stop
        with self.assertRaises(SystemExit):
            self.share()
        self.assertEqual(self.shared(), [])
        self.reflink.side_effect = copy
        self.share()
        self.assertIn("appmanifest_620.acf", self.shared())

    def test_before_the_first_login(self):
        self.library.rmdir()
        self.share()
        self.assertFalse(self.library.exists())
        self.assertIn("next time", self.said[0])


class ReflinkTests(unittest.TestCase):
    def test_never_a_full_copy(self):
        with mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(returncode=1, stderr="cp: failed to clone\nmore\n")
            with self.assertRaisesRegex(OSError, "^cp: failed to clone$"):
                games.reflink("a", "b")
        self.assertIn("--reflink=always", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
