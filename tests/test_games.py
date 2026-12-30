"""Sharing installed games. tests/image_layers.py tries the layers themselves."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import games  # noqa: E402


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
        self.host, self.drive = self.top / "host", self.top / "drive"
        self.player = self.top / "p1"
        self.steamapps = self.player / "home" / games.STEAM / "steamapps"
        self.steamapps.mkdir(parents=True)
        self.store = self.top / "layers/p1/games"
        self.library = games.Library(self.player, self.store)
        self.install(self.host / "steamapps", "620", "Portal 2")
        self.install(self.drive / "steamapps", "105600", "Terraria")
        (self.host / "steamapps/libraryfolders.vdf").write_text(
            f'"libraryfolders" {{ "0" {{ "path" "{self.host}" }} "1" {{ "path" "{self.drive}" }}'
            ' "2" { "path" "/not/plugged/in" } }')
        self.said = []

    def install(self, steamapps, app, name, state="4", folder=None, build="1"):
        path = steamapps / "common" / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "game.bin").write_text(name)
        self.manifest(steamapps, app, name, state, name if folder is None else folder, build)

    def manifest(self, steamapps, app, name="Portal 2", state="4", folder=None, build="1"):
        (steamapps / f"appmanifest_{app}.acf").write_text(
            f'"AppState"\n{{\n"appid" "{app}"\n"name" "{name}"\n"buildid" "{build}"\n'
            f'"StateFlags" "{state}"\n"installdir" "{folder or name}"\n}}\n')

    def on_pc(self, **changes):
        self.manifest(self.host / "steamapps", "620", **changes)

    def by_player(self, **changes):
        self.manifest(self.steamapps, "620", **changes)

    def start(self, usable=None):
        """Returns what is mounted: the folder's name in the library -> the PC's folder."""
        self.said.clear()
        found = games.on_this_pc(self.host)
        folders = {game.folder.parent for game in found.values()}
        args = games.share(found, self.library, folders if usable is None else usable,
                           self.said.append)
        self.assertEqual(args[::2], ["-v"] * (len(args) // 2))
        mounts = {}
        for volume in args[1::2]:
            source, target, options = volume.split(":")
            self.assertTrue(options.startswith("O,upperdir="))
            self.assertEqual(volume.count(","), 2 + target.count(","))
            place = self.steamapps / "common" / target.rpartition("/")[2]
            self.assertTrue(place.is_dir())
            mounts[place.name] = Path(source).resolve()
        return mounts

    def version(self):
        """What Steam thinks that the player has."""
        return games.build(self.steamapps / "appmanifest_620.acf")[0]

    def files(self):
        return sorted(str(path.relative_to(self.steamapps))
                      for path in self.steamapps.rglob("*"))

    def test_games_from_all_drives(self):
        self.assertEqual(self.start(), {
            "Portal 2": self.host / "steamapps/common/Portal 2",
            "Terraria": self.drive / "steamapps/common/Terraria"})
        self.assertIn("2 new", self.said[0])
        self.assertEqual(self.files(), ["appmanifest_105600.acf", "appmanifest_620.acf", "common",
                                        "common/Portal 2", "common/Terraria"])
        self.library.collect()
        self.assertEqual(self.files(), ["common"])
        self.assertEqual(len(self.start()), 2)
        self.assertEqual(self.said, [])  # nothing new

    def test_after_a_crash(self):
        self.start()
        self.by_player(build="1", state="6")
        self.assertEqual(len(self.start()), 2)  # without collect()
        self.assertEqual(games.build(self.steamapps / "appmanifest_620.acf"), ("1", "6"))

    def test_updated_on_the_pc(self):
        self.start()
        self.library.collect()
        self.on_pc(build="2")
        self.start()
        self.assertEqual((self.version(), self.said), ("2", []))

    def test_updated_by_the_player(self):
        self.start()
        self.by_player(build="2")
        self.library.collect()
        self.start()
        self.assertEqual(self.version(), "2")
        self.library.collect()
        self.on_pc(build="2")  # now the PC has it too
        self.start()
        self.assertEqual((self.version(), self.said), ("2", []))
        self.library.collect()
        self.on_pc(build="3")
        self.start()
        self.assertEqual((self.version(), self.said), ("3", []))

    def test_updated_by_both(self):
        for changes in ({"build": "2"}, {"build": "1", "state": "1026"}):
            with self.subTest(changes):
                self.on_pc(build="1")
                self.start()
                self.by_player(**changes)
                self.library.collect()
                self.on_pc(build="3")
                for _ in range(2):  # it stays like that until they do it
                    self.assertIn("Portal 2", self.start())
                    self.assertIn("Choose Install", self.said[0])
                    self.assertFalse((self.steamapps / "appmanifest_620.acf").exists())
                    self.library.collect()
                self.start()
                self.by_player(build="3")  # they did
                self.library.collect()
                self.assertIn("Portal 2", self.start())
                self.assertEqual((self.version(), self.said), ("3", []))
                self.library.collect()
                games.shutil.rmtree(self.store)

    def test_removed_by_the_player_stays_removed(self):
        self.start()
        (self.steamapps / "appmanifest_620.acf").unlink()
        self.library.collect()
        for _ in range(2):
            self.assertEqual(list(self.start()), ["Terraria"])
            self.library.collect()
        self.on_pc(build="2")
        self.assertEqual(list(self.start()), ["Terraria"])

    def test_removed_from_the_pc(self):
        self.start()
        self.library.collect()
        (self.host / "steamapps/appmanifest_620.acf").unlink()
        self.assertEqual(list(self.start()), ["Terraria"])
        self.library.collect()
        self.on_pc()
        self.assertEqual(sorted(self.start()), ["Portal 2", "Terraria"])

    def test_own_games_are_never_touched(self):
        self.install(self.steamapps, "620", "Portal 2", build="7")
        before = self.files()
        self.assertEqual(list(self.start()), ["Terraria"])
        self.assertEqual(self.version(), "7")
        self.library.collect()
        self.assertEqual(self.files(), sorted(before))
        # Files that Steam doesn't know about are theirs too.
        (self.steamapps / "appmanifest_620.acf").unlink()
        self.assertEqual(list(self.start()), ["Terraria"])

    def test_copies_from_before(self):
        """Until 0.2 we made copies. Those stay, and so do the removals."""
        (self.player / "shared-games").write_text("620\n105600\n")
        self.install(self.steamapps, "620", "Portal 2")
        self.assertEqual(self.start(), {})

    def test_drive_without_layers(self):
        self.assertEqual(list(self.start(usable=[self.host / "steamapps/common"])), ["Portal 2"])
        self.assertEqual(self.start(usable=[]), {})
        self.assertEqual(self.files(), ["common"])

    def test_strange_names(self):
        self.install(self.host / "steamapps", "1", "War 40,000")
        self.install(self.host / "steamapps", "2", "Half: Life")
        self.assertEqual(sorted(self.start()), ["Portal 2", "Terraria", "War 40,000"])

    def test_unusable_games_are_skipped(self):
        for number, (state, folder) in enumerate(
                [("1026", "Busy"), ("4", ".."), ("4", "../../x"), ("4", "Missing")]):
            self.manifest(self.host / "steamapps", str(number), "Busy", state, folder)
        self.assertEqual(sorted(self.start()), ["Portal 2", "Terraria"])

    def test_a_new_player(self):
        """Their Steam isn't installed yet, and finds the games when it is."""
        shutil.rmtree(self.player / "home")
        self.assertEqual(sorted(self.start()), ["Portal 2", "Terraria"])
        self.assertTrue((self.steamapps / "appmanifest_620.acf").is_file())
        self.assertFalse(self.steamapps.parent.stat().st_mode & 0o077, "as Steam makes it")

    def test_nothing_to_share_changes_nothing(self):
        self.steamapps.rmdir()
        self.assertEqual(games.share({}, self.library, [], self.said.append), [])
        self.assertFalse(self.steamapps.exists())
        self.assertEqual(self.said, [])

    def test_a_link_above_the_library(self):
        shutil.rmtree(self.player / "home/.local")
        (self.top / "elsewhere").mkdir()
        (self.player / "home/.local").symlink_to(self.top / "elsewhere")
        self.assertEqual(self.start(), {})
        self.assertEqual(list((self.top / "elsewhere").iterdir()), [])
        self.assertIn("is a link", self.said[0])

    def test_library_that_is_a_link(self):
        """It could lead to the PC's own files."""
        self.steamapps.rmdir()
        (self.top / "elsewhere").mkdir()
        self.steamapps.symlink_to(self.top / "elsewhere")
        self.assertEqual(self.start(), {})
        self.assertEqual(list((self.top / "elsewhere").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
