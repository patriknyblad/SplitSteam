"""Tests for giving the players the PC's non-Steam games."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import games, shortcuts  # noqa: E402


def entry(number, name, exe, options=""):
    return {b"appid": (shortcuts.NUMBER, number), b"AppName": name.encode(),
            b"Exe": exe.encode(), b"StartDir": b'"/home/me/"', b"LaunchOptions": options.encode(),
            b"IsHidden": (shortcuts.NUMBER, 0), b"tags": {b"0": b"Xbox"}}


XEMU = entry(-5, "Halo", '"/home/me/Emulation/tools/launchers/xemu.sh"', '-dvd "/r/Halo 2.iso"')
WINDOWS = entry(-6, "Win", '"/home/me/Games/a b.EXE"', "-x")
OWN = entry(-7, "Mine", '"/home/player/mine"')


class RemoveTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.steam = Path(folder.name)
        self.files = [self.steam / "userdata" / user / shortcuts.FILE for user in ("1", "2")]
        self.ours = [entry(-1, "splitsteam", '"/home/me/.local/bin/splitsteam"', "play"),
                     entry(-2, "again", "/home/me/.local/bin/splitsteam play")]

    def test_only_ours_in_every_account(self):
        lookalike = entry(-3, "other", '"/home/me/.local/bin/splitsteam-tool"')
        shortcuts.write(self.files[0], [XEMU, self.ours[0], lookalike, self.ours[1]])
        shortcuts.write(self.files[1], [WINDOWS])
        before = self.files[1].stat()
        shortcuts.remove_ours(self.steam)
        self.assertEqual(shortcuts.read(self.files[0]), [XEMU, lookalike])
        self.assertEqual(self.files[1].stat(), before)
        self.assertEqual(os.listdir(self.files[0].parent), ["shortcuts.vdf"])

    def test_something_unknown_is_left_alone(self):
        shortcuts.write(self.files[0], self.ours)
        data = self.files[0].read_bytes() + b"new"
        self.files[0].write_bytes(data)
        with self.assertRaises(ValueError):
            shortcuts.remove_ours(self.steam)
        self.assertEqual(self.files[0].read_bytes(), data)


class ShortcutsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.pc = self.top / "pc"
        self.player = self.top / "p1"
        self.theirs = self.player / "home" / games.STEAM / "userdata/42" / shortcuts.FILE
        self.theirs.parent.mkdir(parents=True)
        self.output = []

    def names(self):
        return [shortcuts.get(e, "appname") for e in shortcuts.read(self.theirs)]

    def share(self, *entries, source=None):
        shortcuts.share(list(entries), source, self.player, self.output.append)

    def test_format(self):
        known = (b"\0shortcuts\0" b"\0" b"0\0" b"\2appid\0\xfb\xff\xff\xff" b"\1AppName\0Halo\0"
                 b"\0tags\0" b"\1" b"0\0Xbox\0" b"\x08" b"\x08" b"\x08" b"\x08")
        parsed = shortcuts.parse(known)
        self.assertEqual(parsed[b"shortcuts"][b"0"][b"appid"], (2, -5))
        self.assertEqual(shortcuts.build(parsed), known)
        for size in range(len(known)):  # a file that was cut off
            with self.assertRaises(ValueError):
                shortcuts.parse(known[:size])

    def test_commands(self):
        made = shortcuts.for_player(XEMU)
        self.assertEqual(shortcuts.get(made, "exe"), '"/usr/local/bin/pc-program"')
        self.assertEqual(shortcuts.get(made, "launchoptions"),
                         '"/home/me/Emulation/tools/launchers/xemu.sh" -dvd "/r/Halo 2.iso"')
        self.assertEqual(shortcuts.app_id(made), shortcuts.app_id(XEMU))
        made = shortcuts.for_player(entry(1, "x", '"/usr/bin/flatpak"', "A=1 %command% run x"))
        self.assertEqual(shortcuts.get(made, "launchoptions"),
                         'A=1 %command% "/usr/bin/flatpak" run x')
        # Proton must see a Windows program itself.
        self.assertEqual(shortcuts.get(shortcuts.for_player(WINDOWS), "exe"),
                         '"/home/me/Games/a b.EXE"')

    def test_sharing(self):
        self.share(XEMU, WINDOWS)
        self.assertEqual(self.names(), ["Halo", "Win"])
        self.assertIn("2 new", self.output[-1])
        # The player adds one of their own, and removes one of ours.
        halo = shortcuts.read(self.theirs)[0]
        halo[b"IsHidden"] = (shortcuts.NUMBER, 1)
        shortcuts.write(self.theirs, [OWN, halo])
        self.share(XEMU, WINDOWS)
        self.assertEqual(self.names(), ["Mine", "Halo"])
        # The PC changes one: the player gets that, and keeps their own settings.
        self.share({**XEMU, b"LaunchOptions": b"new"}, WINDOWS)
        halo = shortcuts.read(self.theirs)[1]
        self.assertTrue(shortcuts.get(halo, "launchoptions").endswith("new"))
        self.assertEqual(halo[b"IsHidden"], (shortcuts.NUMBER, 1))
        # Gone from the PC. The player's own stays.
        self.share()
        self.assertEqual(self.names(), ["Mine"])
        backup = self.theirs.with_name("shortcuts.vdf.splitsteam-backup")
        self.assertEqual(len(shortcuts.read(backup)), 2)

    def test_nothing_changes_without_need(self):
        self.share(XEMU)
        before = self.theirs.stat().st_mtime_ns, self.theirs.stat().st_ino
        self.share(XEMU)
        self.assertEqual((self.theirs.stat().st_mtime_ns, self.theirs.stat().st_ino), before)

    def test_damaged_list_is_left_alone(self):
        self.theirs.write_bytes(b"\0shortcuts\0broken")
        self.share(XEMU)
        self.assertEqual(self.theirs.read_bytes(), b"\0shortcuts\0broken")
        self.assertIn("can't be read", self.output[-1])

    def test_artwork(self):
        source = self.top / "source"
        (source / "config/grid").mkdir(parents=True)
        number = shortcuts.app_id(XEMU)
        for name in (f"{number}p.png", f"{number}_hero.png", "1.png", "notes.txt"):
            (source / "config/grid" / name).write_text(name)
        self.share(XEMU, source=source)
        self.assertEqual({p.name for p in (self.theirs.parent / "grid").iterdir()},
                         {f"{number}p.png", f"{number}_hero.png"})

    def test_on_this_pc(self):
        account = self.pc / games.STEAM / "userdata/9"
        self.assertEqual(shortcuts.on_this_pc(self.pc), ([], None))
        ours = entry(-9, "splitsteam", '"/home/me/.local/bin/splitsteam"', "play")
        shortcuts.write(account / shortcuts.FILE, [ours])
        self.assertEqual(shortcuts.on_this_pc(self.pc), ([], None))
        shortcuts.write(account / shortcuts.FILE, [ours, XEMU])
        self.assertEqual(shortcuts.on_this_pc(self.pc), ([XEMU], account))

    def test_runner(self):
        done = subprocess.run(
            [REPO / "container/pc-program.sh", "bash", "-c", 'echo "$HOME $1 ${XDG_DATA_HOME-}"',
             "x", "a b"], capture_output=True, text=True, check=True,
            env={"PATH": os.environ["PATH"], "HOME": "/home/player", "XDG_DATA_HOME": "/wrong",
                 "SPLITSTEAM_PC_HOME": "/home/me"})
        self.assertEqual(done.stdout, "/home/me a b \n")


if __name__ == "__main__":
    unittest.main()
