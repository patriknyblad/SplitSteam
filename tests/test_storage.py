"""Unit tests for lib/splitsteam/storage.py, cleaner.py and "splitsteam storage"."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("HOME", "/nonexistent")
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from splitsteam import cleaner, cli, paths, storage  # noqa: E402

BIG = 400_000


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.data = self.top / "players"
        for player in ("p1", "p2"):
            self.make(player)

    def write(self, path, size=BIG):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)

    def make(self, player):
        steam = self.data / player / "home" / storage.games.STEAM
        self.write(steam / "steamapps/common/Half Life/hl2")
        self.write(steam / "steamapps/common/Left over/file")
        self.write(steam / "steamapps/workshop/content/220/map")
        self.write(steam / "steamapps/compatdata/220/save")
        self.write(steam / "steamapps/shadercache/220/cache")
        self.write(steam / "config/loginusers.vdf")
        self.write(steam / "ubuntu12_32/steam")
        (steam / "local.vdf").write_text("the login")
        dot = self.data / player / "home/.steam"
        dot.mkdir()
        (dot / "registry.vdf").write_text("also the login")
        (dot / "steam").symlink_to("../.local/share/Steam")
        layers = self.data / "layers" / player
        self.write(layers / "games/620/changes/config")
        (layers / "games/620/state.json").write_text('{"name": "Portal 2"}')
        for number, state in (("730", '{"name": "CS", "removed": true}'), ("440", "{}")):
            (layers / f"games/{number}/changes").mkdir(parents=True)
            (layers / f"games/{number}/state.json").write_text(state)
        (layers / "work/%2Fhome%2Fme/work").mkdir(parents=True)
        self.write(self.data / player / "home/.cache/thing")
        self.write(self.data / "layers" / player / "changes/%2Fhome%2Fme/roms")
        (steam / "steamapps/appmanifest_220.acf").write_text(
            '"AppState" { "appid" "220" "name" "Half-Life 2" "installdir" "Half Life" }')
        (self.data / player / "shared-games").write_text("220\n570\n")

    def player(self, name="p1"):
        return storage.Player(self.data, name)

    def left(self, player="p1"):
        """The files of BIG size that are still there."""
        return {path.name for top in (self.data / player, self.data / "layers" / player)
                for path in top.rglob("*") if path.is_file() and path.stat().st_size == BIG}


class StorageTests(Files):
    def test_scan(self):
        scan = self.player().scan()
        self.assertEqual({game["id"]: game["name"] for game in scan["games"]},
                         {"220": "Half-Life 2", "folder Left over": "Left over"})
        self.assertGreater(scan["games"][0]["size"], 2 * BIG)  # with the workshop
        for name, count in (("caches", 2), ("client", 1), ("data", 1), ("changes", 2)):
            with self.subTest(name):
                self.assertTrue(count * BIG <= scan["parts"][name] < count * BIG + 99_999)
        self.assertEqual(scan["size"], sum(scan["parts"].values())
                         + sum(game["size"] for game in scan["games"]))

    def test_sorted_by_what_deleting_frees(self):
        sizes = {"Left over": (9_000_000, 8_900_000), "Half Life": (500_000, 0)}

        def of(_self, *roots, look=False):
            return next((size for name, size in sizes.items()
                         if any(root.name == name for root in roots)), (0, 0))

        with mock.patch.object(storage.Size, "of", of):
            found = self.player().scan()["games"]
        self.assertEqual([(game["name"], game["back"]) for game in found],
                         [("Half-Life 2", 500_000), ("Left over", 100_000)])
        self.assertNotIn("on_pc", found[0])

    def test_what_the_pc_has_too(self):
        steam = self.top / "pc"
        (steam / "steamapps/common/Left over").mkdir(parents=True)
        (steam / "steamapps/appmanifest_9.acf").write_text(
            '"AppState" { "appid" "9" "name" "Nine" "installdir" "Left over" "StateFlags" "4" }')
        with mock.patch.object(storage.games, "pc_steam", return_value=steam), \
                mock.patch.object(paths, "folders", return_value=[]):
            pc_games = storage.on_this_pc()
        self.assertEqual(pc_games, {"9", "folder Left over"})
        self.assertEqual({game["id"]: game["on_pc"] for game in self.player().scan(pc_games)["games"]},
                         {"220": False, "folder Left over": True})

    def test_delete(self):
        everything = self.left()
        self.player().delete("caches")
        self.assertEqual(everything - self.left(), {"cache", "thing"})
        self.player().delete("game 220")
        self.assertEqual(self.left(), {"file", "save", "loginusers.vdf", "steam", "config",
                                       "roms"})
        self.assertEqual((self.data / "p1/shared-games").read_text(), "570\n")
        self.player().delete("game folder Left over")
        self.assertNotIn("file", self.left())
        self.player().delete("player")
        self.assertEqual(sorted(path.name for path in self.data.iterdir()), ["layers", "p2"])
        self.assertEqual([path.name for path in (self.data / "layers").iterdir()], ["p2"])
        self.assertEqual(self.left("p2"), everything)

    def test_changes(self):
        shown = {item["id"]: (item["name"], item["detail"])
                 for item in self.player().scan()["changes"]}
        self.assertEqual(shown, {
            "game 620": ("Portal 2", ""), "game 730": ("CS", "Uninstalled by this player"),
            "folder %2Fhome%2Fme": ("/home/me", "")})  # without 440, which has none
        everything = self.left()
        self.player().delete("changes game 620")
        self.assertEqual(everything - self.left(), {"config"})
        self.player().delete("changes folder %2Fhome%2Fme")
        self.assertEqual(everything - self.left(), {"config", "roms"})
        self.assertEqual(list((self.data / "layers/p1/work").iterdir()), [])
        (self.data / "p1/shared-games").write_text("730\n570\n")
        self.player().delete("changes game 730")
        self.assertEqual((self.data / "p1/shared-games").read_text(), "570\n")
        self.assertEqual(self.player().scan()["changes"], [])
        self.assertEqual(self.left("p2"), everything)

    def test_everything_of_one_kind(self):
        everything = self.left()
        self.player().delete("game all")
        self.assertEqual(everything - self.left(), {"hl2", "file", "map"})
        self.assertEqual((self.data / "p1/shared-games").read_text(), "570\n")
        self.player().delete("changes all")
        self.assertEqual(everything - self.left(), {"hl2", "file", "map", "config", "roms"})
        self.player().delete("data all")
        self.assertEqual(self.left(), {"cache", "thing", "loginusers.vdf", "steam"})
        self.assertEqual(self.left("p2"), everything)
        for what in ("game all", "changes all", "data all", "caches all"):
            with self.subTest(what), self.assertRaises(storage.Gone):
                self.player().delete(what)

    def test_data_of_games(self):
        for app in ("620", "999"):
            self.write(self.player().steamapps / f"compatdata/{app}/file{app}")
        self.assertEqual({item["id"]: item["name"] for item in self.player().scan()["data"]},
                         {"220": "Half-Life 2", "620": "Portal 2", "999": "Game 999"})
        everything = self.left()
        self.player().delete("data 220")
        self.assertEqual(everything - self.left(), {"save"})

    def test_reinstall_steam(self):
        everything = self.left()
        self.player().delete("steam")
        self.assertEqual(everything - self.left(), {"steam"})
        home = self.data / "p1/home"
        self.assertEqual(sorted(path.name for path in (home / storage.games.STEAM).iterdir()),
                         ["config", "local.vdf", "steamapps"])
        self.assertEqual([path.name for path in (home / ".steam").iterdir()], ["registry.vdf"])

    def test_only_what_is_there(self):
        before = self.left()
        for what in ("", "game", "game 570", "game ../../..", "game folder ..", "game folder ",
                     "everything", "game folder Half Life", "data", "data ..", "data 1",
                     "changes", "changes game 440", "changes game ../../p2", "changes folder ..",
                     "changes folder /", "steam now"):
            with self.subTest(what), self.assertRaises(storage.Gone):
                self.player().delete(what)
        for name in ("..", "layers", "p9", ""):
            with self.subTest(name), self.assertRaises(storage.Gone):
                self.player(name)
        self.assertEqual(self.left(), before)

    def test_links_to_the_pc(self):
        """A player could replace any folder with a link to the PC's files."""
        pc = self.top / "pc"
        steam = self.data / "p1/home" / storage.games.STEAM
        for place in ("steamapps", "steamapps/common", "steamapps/shadercache",
                      "steamapps/common/Half Life"):
            self.write(pc / "Half Life/hl2")
            self.write(pc / "common/Half Life/hl2")
            self.write(pc / "shadercache/x")
            (pc / "appmanifest_220.acf").write_text(
                '"AppState" { "appid" "220" "installdir" "Half Life" }')
            before = sorted(pc.rglob("*"))
            (steam / place).rename(self.top / "aside")
            (steam / place).symlink_to(pc)
            for what in ("caches", "game 220", "data 220", "game all", "data all", "steam",
                         "player"):
                with self.subTest(place=place, what=what):
                    if what == "player":
                        self.player().scan()
                    with contextlib.suppress(storage.Gone):
                        self.player().delete(what)
                    self.assertEqual(sorted(pc.rglob("*")), before)
            storage.shutil.rmtree(self.top / "aside")
            self.make("p1")
        (self.data / "p1").rename(self.top / "aside")
        (self.data / "p1").symlink_to(pc)
        self.player().delete("player")
        self.assertEqual(sorted(pc.rglob("*")), before)

    def test_manifest_that_points_elsewhere(self):
        manifest = self.player().steamapps / "appmanifest_220.acf"
        for folder in ("..", "../..", "/etc", ".", ""):
            manifest.write_text(f'"AppState" {{ "appid" "220" "installdir" "{folder}" }}')
            with self.subTest(folder):
                files = self.player().games()["220"][1]
                self.assertFalse([path for path in files if "common" in path.parts])

    def test_what_an_interruption_leaves_is_deleted_later(self):
        self.write(self.data / storage.TRASH / "abc/file")
        with contextlib.redirect_stdout(io.StringIO()):
            storage.worker(self.data, ["scan"])
        self.assertFalse((self.data / storage.TRASH).exists())

    def test_worker(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            storage.worker(self.data, ["scan"])
        scans, finished, error = storage.read_answers(output.getvalue().encode())
        self.assertEqual((list(scans), finished, error), (["p1", "p2"], True, None))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            storage.worker(self.data, ["delete", "p1", "game 1"])
        scans, finished, error = storage.read_answers(b"warning\n[]\n" + output.getvalue().encode())
        self.assertEqual((scans, finished), ({}, False))
        self.assertIn("doesn't have that", error)

    def test_worker_command(self):
        """It runs as it is, only without Podman."""
        with mock.patch.object(paths, "PLAYER_DATA", self.data):
            command = storage.worker_command("scan", "p2")
        self.assertEqual(command[:2], ["podman", "unshare"])
        done = subprocess.run(command[2:], check=True, capture_output=True)
        self.assertEqual(list(storage.read_answers(done.stdout)[0]), ["p2"])

    def test_hard_links_count_once(self):
        first = self.top / "links/first"
        self.write(first)
        os.link(first, first.with_name("second"))
        self.assertLess(storage.Size().of(first.parent)[0], 2 * BIG)

    def test_text(self):
        for number, expected in ((0, "0 B"), (999, "999 B"), (1500, "2 kB"),
                                 (123_400_000, "123.4 MB"), (2 * 10**15, "2000.0 TB")):
            self.assertEqual(storage.text(number), expected)

    def test_shared_with_the_pc(self):
        """On a real Btrfs, if we may mount one."""
        image, place = self.top / "image", self.top / "btrfs"
        place.mkdir()
        with open(image, "wb") as file:
            file.truncate(200 << 20)
        try:
            subprocess.run(["mkfs.btrfs", "-q", image], check=True, capture_output=True)
            subprocess.run(["mount", "-o", "loop", image, place], check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("can't mount Btrfs here")
        self.addCleanup(subprocess.run, ["umount", place], check=True)
        (place / "pc").write_bytes(os.urandom(10_000_000))
        subprocess.run(["cp", "--reflink=always", place / "pc", place / "copy"], check=True)
        with open(place / "copy", "r+b") as file:
            file.write(os.urandom(1 << 20))
        os.sync()
        size, shared = storage.Size().of(place / "copy", look=True)
        self.assertTrue(size >= 10_000_000 and size - (1 << 20) - 9000 < shared < size)


class ResetTests(Files):
    """Letting an app start over, and getting back what it had."""

    def setUp(self):
        super().setUp()
        self.home = self.data / "p1/home"
        for name in (".config/dolphin-emu/settings", ".config/unity3d/Ved/Megabonk/prefs",
                     ".config/unity3d/Ved/Other/prefs", ".local/share/Terraria/world",
                     ".var/app/org.example.Game/config/file", ".local/share/applications/x.desktop",
                     ".config/pulse/cookie", ".config/GTK-3.0/settings.ini",
                     ".var/app/com.valvesoftware.Steam/x", ".config/splitsteam/config"):
            self.write(self.home / name, 1000)
        self.write(self.home / ".config/a file", 1000)

    def apps(self):
        return {item["id"]: item for item in self.player().scan()["apps"]}

    def backups(self):
        return self.player().scan()["backups"]

    def test_list(self):
        os.utime(self.home / ".config/unity3d/Ved/Megabonk/prefs", (1, 1_700_000_000))
        apps = self.apps()
        self.assertEqual({number: (item["name"], item["detail"]) for number, item in apps.items()}, {
            "config dolphin-emu": ("dolphin-emu", ".config"),
            "unity3d Ved/Megabonk": ("Megabonk", ".config/unity3d/Ved"),
            "unity3d Ved/Other": ("Other", ".config/unity3d/Ved"),
            "share Terraria": ("Terraria", ".local/share"),
            "flatpak org.example.Game": ("org.example.Game", ".var/app"),
            "proton 220": ("Half-Life 2", "Windows folder, by Proton")})
        self.assertEqual(apps["unity3d Ved/Megabonk"]["changed"], 1_700_000_000)
        self.assertGreater(apps["proton 220"]["size"], BIG)

    def test_sizes_count_once(self):
        scan = self.player().scan()
        self.assertEqual(scan["size"], storage.Size().of(
            self.data / "p1", self.data / "layers/p1")[0])
        self.assertLess(scan["parts"]["apps"], BIG)  # without Proton's

    def test_names_of_non_steam_games(self):
        entry = {b"appid": (2, -5), b"appname": b"My emulator"}
        file = self.home / storage.games.STEAM / "userdata/1/config/shortcuts.vdf"
        self.write(file)
        file.write_bytes(storage.shortcuts.build({b"shortcuts": {b"0": entry}}))
        number = (1 << 32) - 5
        self.write(self.player().steamapps / f"compatdata/{number}/x", 10)
        self.assertEqual(self.apps()[f"proton {number}"]["name"], "My emulator")
        file.write_bytes(b"broken")
        self.assertEqual(self.apps()[f"proton {number}"]["name"], f"Game {number}")

    def test_reset_and_put_back(self):
        everything = self.left()
        for app, file in (("unity3d Ved/Megabonk", ".config/unity3d/Ved/Megabonk/prefs"),
                          ("proton 220", f"{storage.APPS['proton']}/220/save")):
            with self.subTest(app):
                before = (self.home / file).read_bytes()
                self.player().reset(app)
                self.assertFalse((self.home / file).parent.exists())
                self.assertTrue((self.home / file).parent.parent.exists())
                self.assertEqual(self.left(), everything)  # nothing is deleted
                (backup,) = self.backups()
                self.assertFalse(backup["there"])
                self.assertEqual(backup["detail"], "Windows folder, by Proton" if "proton" in app
                                 else ".config/unity3d/Ved")
                self.assertAlmostEqual(backup["when"], time.time(), delta=60)
                self.player().put_back(backup["id"])
                self.assertEqual((self.home / file).read_bytes(), before)
                self.assertEqual((self.backups(), list((self.data / "p1/backups").iterdir())), ([], []))

    def test_put_back_when_the_app_has_new_files(self):
        place = self.home / ".local/share/Terraria"
        self.player().reset("share Terraria")
        self.write(place / "new", 10)
        (old,) = self.backups()
        self.assertTrue(old["there"])
        self.player().put_back(old["id"])
        self.assertEqual([path.name for path in place.iterdir()], ["world"])
        (new,) = self.backups()
        self.assertEqual([path.name for path in
                          (self.data / "p1/backups" / new["id"] / "files").iterdir()], ["new"])
        self.assertEqual(new["name"], "Terraria")

    def test_put_back_makes_the_folders_above_again(self):
        self.player().reset("flatpak org.example.Game")
        storage.shutil.rmtree(self.home / ".var")
        self.player().put_back(self.backups()[0]["id"])
        self.assertTrue((self.home / ".var/app/org.example.Game/config/file").exists())

    def test_several_backups_and_deleting_them(self):
        place = self.home / ".local/share/Terraria"
        for number in range(3):
            self.write(place / f"new{number}", 10)
            self.player().reset("share Terraria")
        first, *others = [backup["id"] for backup in self.backups()]
        self.player().delete(f"backup {first}")
        self.assertEqual({backup["id"] for backup in self.backups()}, set(others))
        self.write(place / "now", 10)
        self.player().delete("backup all")
        self.assertEqual(self.backups(), [])
        self.assertTrue((place / "now").exists())
        self.player().reset("share Terraria")
        self.player().delete("player")
        self.assertFalse((self.data / "p1").exists())

    def test_only_apps(self):
        self.write(self.home / ".ssh/key", 10)
        before = sorted(self.data.rglob("*"))
        for app in ("", "config", "config ", "config ..", "config .", "config unity3d", "share Steam",
                    "share steam", "share applications", "config pulse", "config GTK-3.0",
                    "config a file", "config dolphin-emu/settings", "config ../.ssh", "config missing",
                    "unity3d Ved", "unity3d Ved/..", "unity3d ../dolphin-emu", "unity3d Ved/Megabonk/prefs",
                    "flatpak com.valvesoftware.Steam", "proton ..", "proton 1", "home .ssh", "/etc", "all"):
            with self.subTest(app), self.assertRaises(storage.Gone):
                self.player().reset(app)
        for number in ("", "..", "../home", "all", "x"):
            with self.subTest(number), self.assertRaises(storage.Gone):
                self.player().put_back(number)
            with self.subTest(number), self.assertRaises(storage.Gone):
                self.player().delete(f"backup {number}")
        self.assertEqual(sorted(self.data.rglob("*")), before)

    def test_links_are_no_apps(self):
        pc = self.top / "pc"
        self.write(pc / "Terraria/world", 10)
        self.write(pc / "Ved/Megabonk/prefs", 10)
        before = sorted(pc.rglob("*"))
        (self.home / ".config/link").symlink_to(pc / "Terraria")
        (self.home / ".config/inside").symlink_to(self.home / storage.games.STEAM)
        for place, link in ((".config/unity3d/Ved", pc / "Ved"), (".config/unity3d", pc),
                            (".local/share/Terraria", pc / "Terraria"), (".var/app", pc),
                            (".local", self.home / ".local-real")):
            with self.subTest(place):
                aside = self.home / (place.replace("/", "-").lstrip("-") + "-real")
                (self.home / place).rename(self.home / ".local-real" if place == ".local" else aside)
                (self.home / place).symlink_to(link)
                for number in self.apps():
                    self.assertFalse(number in ("config link", "config inside"))
                    self.assertFalse(self.player().app_folder(number).is_symlink())
                for app in ("unity3d Ved/Megabonk" if "unity" in place else "share Terraria",
                            "flatpak Terraria" if "var" in place else "config link"):
                    with self.assertRaises(storage.Gone):
                        self.player().reset(app)
                self.assertEqual(sorted(pc.rglob("*")), before)

    def test_put_back_never_follows_a_link(self):
        pc = self.top / "pc"
        pc.mkdir()
        self.player().reset("share Terraria")
        (backup,) = self.backups()
        for place in (".local/share/Terraria", ".local/share"):
            with self.subTest(place):
                if place == ".local/share":
                    (self.home / ".local/share/Terraria").unlink()
                    (self.home / place).rename(self.home / "aside")
                (self.home / place).symlink_to(pc)
                with self.assertRaises(storage.Gone):
                    self.player().put_back(backup["id"])
                self.assertEqual(list(pc.iterdir()), [])
                self.assertEqual(len(self.backups()), 1)

    def test_backups_folder_that_is_a_link(self):
        (self.top / "pc").mkdir()
        (self.data / "p1/backups").symlink_to(self.top / "pc")
        with self.assertRaises(storage.Gone):
            self.player().reset("share Terraria")
        self.assertEqual(list((self.top / "pc").iterdir()), [])
        self.assertTrue((self.home / ".local/share/Terraria/world").exists())

    def test_notes_are_not_trusted(self):
        self.player().reset("share Terraria")
        (backup,) = self.backups()
        note = self.data / "p1/backups" / backup["id"] / storage.BACKUP_NOTE
        for text in ("broken", "[]", '{"app": "share ../../x", "name": "x", "when": 1}',
                     '{"app": "share Steam", "name": "x", "when": 1}'):
            note.write_text(text)
            self.assertEqual(self.backups()[0]["detail"], "")
            with self.subTest(text), self.assertRaises(storage.Gone):
                self.player().put_back(self.backups()[0]["id"])
        self.assertTrue((note.parent / "files/world").exists())

    def test_failing_changes_nothing(self):
        with mock.patch.object(Path, "rename", side_effect=OSError("no")), self.assertRaises(OSError):
            self.player().reset("share Terraria")
        self.assertTrue((self.home / ".local/share/Terraria/world").exists())
        self.assertEqual(list((self.data / "p1/backups").iterdir()), [])

    def test_worker(self):
        for command, what in (("reset", "share Terraria"), ("put-back", None)):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                storage.worker(self.data, [command, "p1", what or self.backups()[0]["id"]])
            scans, finished, error = storage.read_answers(output.getvalue().encode())
            self.assertEqual((len(scans["p1"]["backups"]), finished, error),
                             (1 if what else 0, True, None))

    def test_still_runs(self):
        for command, expected in ((("echo", "true"), False), (("sh", "-c", "echo true"), True),
                                  (("false",), False), (("/nonexistent",), True)):
            with self.subTest(command), \
                    mock.patch.object(paths, "podman_command", return_value=command):
                self.assertEqual(storage.still_runs("p1"), expected)


def scan(player="p1", games=2, size=5_000_000_000):
    listed = [{"id": str(number), "name": f"Game {number}", "size": size, "back": size // 5,
               "on_pc": number == 0}
              for number in range(games)]
    parts = dict.fromkeys(("caches", "client", "data", "changes", "apps", "backups", "rest"), 1_000_000)
    data = [{"id": "7", "name": "Seven", "size": 1000}]
    changes = [{"id": "game 8", "name": "Eight", "detail": "", "size": 1000},
               {"id": "folder x", "name": "/x", "detail": "", "size": 1}]
    return {"player": player, "games": listed, "parts": parts, "data": data, "changes": changes,
            "apps": [{"id": "config nine", "name": "nine", "detail": ".config", "size": 9, "changed": 0},
                     {"id": "proton 7", "name": "Seven", "detail": "Windows folder, by Proton",
                      "size": 5, "changed": 86400 * 365}],
            "backups": [], "size": 5_000_000 + size * games, "back": 5_000_000 + size // 5 * games}


class FakeWorker:
    """Prints what the test tells it to."""

    def __init__(self):
        self.commands, self.answers = [], []

    def __call__(self, *words):
        self.commands.append(words)
        text = "\n".join(line if isinstance(line, str) else json.dumps(line)
                         for line in self.answers.pop(0))
        return [sys.executable, "-c", f"print({text!r})"]


class CleanerTests(unittest.TestCase):
    def setUp(self):
        self.worker = FakeWorker()
        self.running = mock.Mock(return_value=False)
        self.existing = ["p1", "p2"]
        for patch in (mock.patch.object(storage, "worker_command", self.worker),
                      mock.patch.object(storage, "free", return_value=10**11),
                      mock.patch.object(storage, "still_runs", self.running),
                      mock.patch.object(storage, "image_size", return_value=2_200_000_000)):
            patch.start()
            self.addCleanup(patch.stop)
        self.cleaner = cleaner.Cleaner({"p1": "Ann", "p2": "Bo"}.get, lambda: self.existing)
        self.addCleanup(self.cleaner.close)

    def finish(self):
        deadline = time.monotonic() + 10
        while self.cleaner.files() and time.monotonic() < deadline:
            self.cleaner.step()
            time.sleep(0.01)
        self.assertFalse(self.cleaner.files())

    def open(self, **options):
        self.worker.answers.append([scan("p1", **options), scan("p2"), {"done": True}])
        self.cleaner.open()
        self.finish()

    def press(self, *words):
        for word in words:
            self.cleaner.press(word)

    def shown(self):
        dialog = self.cleaner.dialog()
        focused = [row["text"] for row in dialog["rows"] if row["focused"]]
        if not focused and dialog["focus"] >= 0:
            focused = [dialog["buttons"][dialog["focus"]]]
        self.assertEqual(len(focused), 1)
        return dialog["title"], focused[0]

    def test_measuring(self):
        self.worker.answers.append([scan("p1"), scan("p2"), {"done": True}])
        self.cleaner.open()
        self.assertEqual([row["size"] for row in self.cleaner.dialog()["rows"]],
                         ["Measuring…"] * 2 + ["2.2 GB"])
        self.assertEqual(self.shown(), ("Storage", "Back"))
        self.finish()
        self.assertEqual(self.shown(), ("Storage", "Ann"))
        self.assertEqual(self.cleaner.dialog()["rows"][0]["size"], "2.0 GB + 8.0 GB shared")

    def test_leaving_while_measuring(self):
        self.worker.answers.append([])
        self.cleaner.open()
        self.press("back")
        self.assertIsNone(self.cleaner.dialog())
        self.assertFalse(self.cleaner.files())

    def test_no_players(self):
        self.existing = []
        self.open()
        self.assertIn("no players yet", self.cleaner.dialog()["text"])
        self.press("ok")
        self.assertIsNone(self.cleaner.dialog())

    def test_clear_caches(self):
        self.open()
        self.press("ok")
        self.assertEqual(self.shown(), ("Ann", "Remove games"))
        self.press("down", "ok")
        self.assertEqual(self.shown(), ("Clear the caches?", "Cancel"))
        self.assertIn("Ann", self.cleaner.dialog()["text"])
        self.press("ok")
        self.assertEqual(self.shown(), ("Ann", "Clear caches"))
        self.worker.answers.append([scan("p1"), {"done": True}])
        self.press("ok", "right", "ok")
        self.assertEqual(self.cleaner.dialog()["title"], "Deleting…")
        self.press("back", "ok", "left")  # it can't be stopped
        self.assertEqual(self.cleaner.dialog()["title"], "Deleting…")
        self.finish()
        self.assertEqual(self.worker.commands[-1], ("delete", "p1", "caches"))
        self.assertEqual(self.shown(), ("Ann", "Clear caches"))
        self.assertFalse(self.cleaner.changed)

    def test_rows_that_are_only_information_are_skipped(self):
        self.open(games=0)
        self.press("ok")
        self.assertEqual(self.shown(), ("Ann", "Clear caches"))
        self.press("up")
        self.assertEqual(self.shown(), ("Ann", "Clear caches"))
        self.press(*["down"] * 6)
        self.assertEqual(self.shown(), ("Ann", "Back"))
        self.press("up")
        self.assertEqual(self.shown(), ("Ann", "Delete player"))
        self.press("row 7")
        self.assertEqual(self.shown(), ("Ann", "Delete player"))

    def test_long_list_of_games(self):
        self.open(games=30)
        self.press("ok", "ok", *["down"] * 20)
        self.assertEqual(self.shown(), ("Ann: games", "Game 20"))
        dialog = self.cleaner.dialog()
        self.assertEqual((len(dialog["rows"]), dialog["above"], dialog["below"]), (8, 18, 6))
        self.press("row 1")
        self.assertEqual(self.shown(), ("Remove Game 17?", "Cancel"))
        self.assertIn("they have to download it", self.cleaner.dialog()["text"])
        self.worker.answers.append([scan("p1", games=17), {"done": True}])
        self.press("button 1")
        self.finish()
        self.assertEqual(self.worker.commands[-1], ("delete", "p1", "game 17"))
        self.assertEqual(self.shown(), ("Ann: games", "Game 16"))  # the last one now
        self.press(*["down"] * 40)
        self.assertEqual(self.shown(), ("Ann: games", "Back"))

    def test_everything_in_a_list(self):
        self.open(games=3)
        self.press("ok", "ok")
        self.assertEqual(self.shown(), ("Ann: games", "Game 0"))
        self.assertEqual([row["detail"] for row in self.cleaner.dialog()["rows"][2:]],
                         ["Also on this PC", "Not on this PC", "Not on this PC"])
        self.press("up", "up")
        self.assertEqual(self.shown(), ("Ann: games", "Remove all games"))
        self.press("ok")
        self.assertEqual(self.shown(), ("Remove all 3 games?", "Cancel"))
        self.press("ok")
        self.assertEqual(self.shown(), ("Ann: games", "Remove all games"))
        self.worker.answers.append([scan("p1", games=0), {"done": True}])
        self.press("ok", "right", "ok")
        self.finish()
        self.assertEqual(self.worker.commands[-1], ("delete", "p1", "game all"))
        self.assertEqual(self.shown(), ("Ann", "Clear caches"))

    def test_sorting(self):
        self.open(games=3)
        games = self.cleaner.scans["p1"]["games"]
        for game, name in zip(games, ("Zed", "abc", "Mid")):
            game["name"] = name
        self.press("ok", "ok", "up", "ok")
        self.assertEqual(self.shown(), ("Ann: games", "Sorted by name"))
        self.assertEqual([row["text"] for row in self.cleaner.dialog()["rows"][2:]],
                         ["abc", "Mid", "Zed"])
        self.press("down", "ok")
        self.assertEqual(self.shown(), ("Remove abc?", "Cancel"))
        self.press("back", "up", "ok")
        self.assertEqual([row["text"] for row in self.cleaner.dialog()["rows"][2:]],
                         ["Zed", "abc", "Mid"])

    def test_the_last_game(self):
        self.open(games=1)
        self.press("ok", "ok", "ok", "right")
        self.worker.answers.append([scan("p1", games=0), {"done": True}])
        self.press("ok")
        self.finish()
        self.assertEqual(self.shown(), ("Ann", "Clear caches"))

    def test_delete_player(self):
        self.open()
        self.press("ok", *["down"] * 6, "ok", "right")
        self.assertEqual(self.shown(), ("Delete this player?", "Delete"))
        self.worker.answers.append([{"done": True}])
        self.existing = ["p2"]
        self.press("ok")
        self.finish()
        self.assertEqual(self.worker.commands[-1], ("delete", "p1", "player"))
        self.assertEqual(self.shown(), ("Storage", "Bo"))
        self.assertTrue(self.cleaner.changed)

    def test_the_other_actions(self):
        for steps, title, what in (
                (2, "Undo changes to Eight?", "changes game 8"),
                (4, "Delete the data of Seven?", "data 7"),
                (5, "Reinstall Steam for this player?", "steam")):
            with self.subTest(what):
                self.open()
                self.press("ok", *["down"] * steps, "ok")
                if steps < 5:  # the first one in a list
                    self.press("ok")
                self.assertEqual(self.shown(), (title, "Cancel"))
                self.worker.answers.append([scan("p1"), {"done": True}])
                self.press("right", "ok")
                self.finish()
                self.assertEqual(self.worker.commands[-1], ("delete", "p1", what))
                self.press(*["back"] * (3 if steps < 5 else 2))
                self.assertIsNone(self.cleaner.dialog())

    def test_reset(self):
        self.open()
        self.press("ok", *["down"] * 3)
        self.assertEqual(self.shown(), ("Ann", "Reset an app or game"))
        self.press("ok")
        self.assertEqual(self.shown(), ("Ann: reset an app or game", "nine"))
        details = [row["detail"] for row in self.cleaner.dialog()["rows"][1:]]
        self.assertEqual(details[0], ".config")
        self.assertRegex(details[1], r"^Windows folder, by Proton, changed \d+ \w+ 197[01]$")
        self.press("down", "ok")
        self.assertEqual(self.shown(), ("Reset Seven?", "Cancel"))
        for part in ("Ann", "settings", "saves", "put it back", "Steam Cloud"):
            self.assertIn(part, self.cleaner.dialog()["text"])
        backup = {"id": "1-a", "name": "Seven", "size": 5, "when": 86400 * 365, "there": True,
                  "detail": ".config"}
        self.worker.answers.append([scan("p1") | {"backups": [backup]}, {"done": True}])
        self.press("right", "ok")
        self.assertEqual(self.cleaner.dialog()["title"], "Resetting…")
        self.finish()
        self.assertEqual(self.worker.commands[-1], ("reset", "p1", "proton 7"))
        self.press("back", "down", "ok")
        self.assertEqual(self.shown(), ("Ann: backups", "Seven"))
        self.assertRegex(self.cleaner.dialog()["rows"][0]["detail"],
                         r"^\.config, reset on \d+ \w+ 197[01], \d\d:\d\d$")
        self.press("ok", "down", "ok")
        self.assertEqual(self.shown(), ("Delete the backup of Seven?", "Cancel"))
        self.press("ok")
        self.assertEqual(self.shown(), ("Ann: Seven", "Delete the backup"))
        self.press("up", "ok")
        self.assertEqual(self.shown(), ("Put Seven back?", "Cancel"))
        self.assertIn("backup of its own", self.cleaner.dialog()["text"])
        self.worker.answers.append([scan("p1"), {"done": True}])
        self.press("right", "ok")
        self.finish()
        self.assertEqual(self.worker.commands[-1], ("put-back", "p1", "1-a"))
        self.assertEqual(self.cleaner.dialog()["title"], "Ann")
        self.press("back", "back")
        self.assertIsNone(self.cleaner.dialog())

    def test_a_player_that_still_runs(self):
        self.running.return_value = True
        self.open()
        self.press("ok", "down", "ok", "right", "ok")
        self.assertIn("still running", self.cleaner.dialog()["text"])
        self.assertEqual(len(self.worker.commands), 1)
        self.press("ok")
        self.assertEqual(self.cleaner.dialog()["title"], "Ann")

    def test_failures(self):
        for answer, reason in (([{"error": "it broke"}], "it broke"),
                               (["Error: no such thing"], "Error: no such thing")):
            with self.subTest(reason):
                self.open()
                self.press("ok", "down", "ok", "right")
                self.worker.answers.append(answer)
                self.press("ok")
                self.finish()
                self.assertIn(reason, self.cleaner.dialog()["text"])
                self.press("ok", "back")
                self.assertIsNone(self.cleaner.dialog())


class CommandTests(Files):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(paths, "PLAYER_DATA", self.data),
                      mock.patch.object(paths, "STATE", self.top / "state"),
                      mock.patch.object(paths, "LOCK", self.top / "state/lock"),
                      mock.patch.object(paths, "podman_command", return_value=("env", "-C", "/")),
                      mock.patch.object(storage, "worker_command", self.command)):
            patch.start()
            self.addCleanup(patch.stop)

    def command(self, *words):
        program = ("import sys; sys.path.insert(0, sys.argv[1]); from splitsteam import storage; "
                   "storage.worker(storage.Path(sys.argv[2]), sys.argv[3:])")
        return [sys.executable, "-c", program, str(Path(storage.__file__).parents[1]),
                str(self.data), *words]

    def run_it(self, *words, answer=""):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), \
                mock.patch("builtins.input", side_effect=[answer]):
            args = cli.parser().parse_args(["storage", *words])
            args.run(args)
        return output.getvalue()

    def test_overview(self):
        self.assertIn("New player 2", self.run_it())
        text = self.run_it("p1")
        for line in ("220  Half-Life 2  (Not on this PC)", "'game 620'  Portal 2", "'folder %2Fhome%2Fme'  /home/me"):
            self.assertIn(line, text)

    def test_asks_first(self):
        before = self.left()
        for answer in ("", "n", "y"):
            with self.subTest(answer), self.assertRaises(paths.Problem):
                self.run_it("p1", "--clear-caches", answer=answer)
        self.assertEqual(self.left(), before)
        self.run_it("p1", "--clear-caches", answer="yes")
        self.assertNotIn("cache", self.left())

    def test_actions(self):
        self.assertIn("Remove Half-Life 2?", self.run_it("p1", "--remove-game", "220", "--yes"))
        self.assertNotIn("hl2", self.left())
        self.run_it("p1", "--undo-changes", "game 620", "--yes")
        self.run_it("p1", "--delete-data", "220", "--yes")
        self.run_it("p1", "--reinstall-steam", "--yes")
        self.assertEqual(self.left(), {"file", "loginusers.vdf", "roms", "cache", "thing"})
        for words in (("p1", "--remove-game", "220", "--yes"), ("p1", "--delete-data", "2", "--yes"), ("--delete", "--yes"),
                      ("p3", "--delete", "--yes")):
            with self.subTest(words), self.assertRaises(paths.Problem):
                self.run_it(*words)
        self.run_it("p2", "--delete", "--yes")
        self.assertFalse((self.data / "p2").exists())

    def test_all_of_them(self):
        self.assertIn("Undo all 3 changes?", self.run_it("p1", "--undo-changes", "all", "--yes"))
        self.assertNotIn("--undo-changes", self.run_it("p1"))
        self.assertIn("Half-Life 2", self.run_it("p1"))
        self.run_it("p1", "--remove-game", "all", "--yes")
        self.run_it("p1", "--delete-data", "all", "--yes")
        self.assertEqual(self.left() & {"hl2", "Left over", "roms"}, set())
        self.assertIn("loginusers.vdf", self.left())
        for option in ("--remove-game", "--undo-changes", "--delete-data"):
            with self.subTest(option), self.assertRaises(paths.Problem):
                self.run_it("p1", option, "all", "--yes")

    def test_reset(self):
        prefs = self.data / "p1/home/.config/unity3d/Ved/Megabonk/prefs"
        self.write(prefs, 10)
        self.assertIn("'unity3d Ved/Megabonk'  Megabonk  (.config/unity3d/Ved, changed ", self.run_it("p1"))
        self.assertIn("Reset Megabonk?", self.run_it("p1", "--reset", "unity3d Ved/Megabonk", "--yes"))
        self.assertFalse(prefs.exists())
        (backup,) = self.player().backups()
        self.assertIn(backup, self.run_it("p1"))
        self.run_it("p1", "--put-back", backup, "--yes")
        self.assertTrue(prefs.exists())
        self.run_it("p1", "--reset", "unity3d Ved/Megabonk", "--yes")
        (backup,) = self.player().backups()
        self.run_it("p1", "--delete-backup", backup, "--yes")
        self.assertEqual(self.player().backups(), {})
        for option in ("--reset", "--put-back", "--delete-backup"):
            for name in ("all", "nothing"):
                with self.subTest((option, name)), self.assertRaises(paths.Problem):
                    self.run_it("p1", option, name, "--yes")

    def test_not_while_their_steam_runs(self):
        with mock.patch.object(storage, "still_runs", return_value=True), \
                self.assertRaises(paths.Problem):
            self.run_it("p1", "--clear-caches", "--yes")
        self.assertIn("cache", self.left())

    def test_not_while_playing(self):
        with cli.session.session_lock(), self.assertRaises(paths.Problem):
            self.run_it("p1", "--delete", "--yes")
        self.assertTrue((self.data / "p1").exists())


if __name__ == "__main__":
    unittest.main()
