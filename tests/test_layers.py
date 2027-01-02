"""Tests for showing the PC's files to the players in layers."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import layers, paths  # noqa: E402


class LayersTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        self.home = self.top / "home"
        self.data = self.home / ".local/share/splitsteam"
        for name in (".local/share/splitsteam/players/p1/home", ".local/share/Steam/steamapps",
                     ".local/share/keyrings", ".local/share/dolphin-emu", ".local/bin", ".ssh",
                     ".config/EmuDeck", ".config/chromium", ".var/app/org.mozilla.firefox",
                     ".var/app/app.xemu.xemu", "Applications", "Emulation/roms", "Documents",
                     "Pictures", "odd:name"):
            (self.home / name).mkdir(parents=True)
        self.use(self.data)

    def use(self, storage):
        for patch in (mock.patch.object(paths, "DATA", self.data),
                      mock.patch.object(paths, "STATE", self.home / ".local/state/splitsteam"),
                      mock.patch.object(paths, "PLAYER_DATA", storage / "players")):
            patch.start()
            self.addCleanup(patch.stop)
        self.store = storage / "players/layers"

    def plan(self, wanted="", mounts=(), drives=(), folders=None):
        with mock.patch.object(layers, "DRIVES", tuple(map(str, drives))):
            return layers.make_plan(self.home, self.store, wanted,
                                    folders or [self.home, *drives], set(mounts))

    def names(self, folders, base=None):
        return {str(folder.relative_to(base or self.home)) for folder in folders}

    def test_home(self):
        plan = self.plan()
        self.assertEqual(self.names(plan.layers), {
            ".local/share/dolphin-emu", ".local/bin", ".config", ".var",
            "Applications", "Emulation"})
        self.assertEqual(self.names(plan.covers), {
            ".config/chromium", ".var/app/org.mozilla.firefox"})
        # The kernel refuses a layer that contains its own storage.
        self.assertFalse([f for f in plan.layers if layers.inside(self.store, f)])

    def test_personal_folders(self):
        (self.home / "Bilder").mkdir()
        (self.home / ".config/user-dirs.dirs").write_text(
            'XDG_PICTURES_DIR="$HOME/Bilder"\nXDG_DOCUMENTS_DIR="$HOME/"\n')
        names = self.names(self.plan().layers)
        self.assertNotIn("Bilder", names)
        self.assertIn("Applications", names)  # $HOME itself is never "personal"
        # But a game can be there.
        self.assertIn("Bilder", self.names(self.plan(f'"{self.home}/Bilder/game.sh"').layers))

    def test_drives(self):
        media = self.top / "media"
        card, disk = media / "deck/card", media / "deck/My Disk"
        for path in (card / "splitsteam/containers", card / "splitsteam/players/p2",
                     card / "Emulation", disk / "roms"):
            path.mkdir(parents=True)
        (media / "mmcblk0p1").symlink_to("deck/card")
        # The big files are at home: whole drives, and each on its own.
        plan = self.plan(mounts=[card, disk], drives=[media])
        found = self.names([f for f in plan.layers if media in f.parents], media)
        self.assertEqual(found, {"deck", "deck/card", "deck/My Disk"})
        # They are on the card: only what's next to them.
        self.use(card / "splitsteam")
        plan = self.plan(mounts=[card, disk], drives=[media])
        found = self.names([f for f in plan.layers if media in f.parents], media)
        self.assertEqual(found, {"deck/card/Emulation", "deck/My Disk"})
        self.assertEqual(plan.links, [media / "mmcblk0p1"])

    def test_only_chosen_folders(self):
        other, library = self.top / "srv/roms", self.top / "srv/library"
        for folder in (other / "snes", library / "steamapps", self.home / "Documents/ROMs"):
            folder.mkdir(parents=True)
        chosen = [self.home / "Emulation", self.home / "Documents/ROMs", other, library,
                  self.top / "gone", self.data]
        with mock.patch.object(paths, "folders", return_value=chosen):
            plan = self.plan(folders=chosen)
        # Nothing else of the home folder, and never the players themselves.
        self.assertEqual(set(plan.layers), {self.home / "Emulation", self.home / "Documents/ROMs",
                                            other, library})
        self.assertEqual(plan.covers, [library / "steamapps"])  # its games come another way
        self.assertEqual(plan.frames, [self.home])  # programs still have a home to write to
        args = layers.podman_args(plan, plan.layers, self.store / "p1")
        frame = next((self.store / "p1/frames").iterdir())
        self.assertTrue((frame / "Documents/ROMs").is_dir())
        self.assertIn(f"{other}:{other}:O,", "\n".join(args))
        self.assertNotIn("/var/lib/flatpak", "\n".join(args))

    def test_choosing_what_is_normally_hidden(self):
        (self.home / "Documents/ROMs").mkdir()
        names = self.names(self.plan(folders=[self.home, self.home / "Documents/ROMs",
                                              self.home / "Pictures",
                                              self.home / "Emulation/roms"]).layers)
        self.assertIn("Documents/ROMs", names)
        self.assertNotIn("Documents", names)
        self.assertIn("Pictures", names)
        self.assertNotIn("Emulation/roms", names)  # in a layer already

    def test_mount_inside_a_layer(self):
        inner = self.home / "Emulation/roms"
        deeper = inner / "a/b"
        deeper.mkdir(parents=True)
        hidden = self.home / ".var/app/org.mozilla.firefox/x"
        hidden.mkdir()
        plan = self.plan(mounts=[inner, deeper, hidden])
        names = [str(f.relative_to(self.home)) for f in plan.layers]
        for name in ("Emulation", "Emulation/roms", "Emulation/roms/a/b"):
            self.assertEqual(names.count(name), 1, name)
        self.assertNotIn(".var/app/org.mozilla.firefox/x", names)

    def test_podman_args(self):
        (self.home / "roms").symlink_to("Emulation/roms")
        plan = self.plan()
        folder = self.store / "p1"
        args = layers.podman_args(plan, plan.layers, folder, flatpak=self.top)
        text = "\n".join(args)
        self.assertIn(f"{self.home}/Emulation:{layers.target(self.home)}/Emulation:O,upperdir="
                      f"{folder}/changes/", text)
        self.assertIn(f"{self.top}:/var/lib/flatpak:ro", text)
        self.assertEqual(text.count("type=tmpfs"), 2)
        self.assertEqual(text.count("notmpcopyup"), 2)  # or they are not empty
        frame = next((folder / "frames").iterdir())
        self.assertEqual(os.readlink(frame / "roms"), "Emulation/roms")
        self.assertTrue((frame / ".local/share/dolphin-emu").is_dir())
        self.assertTrue((frame / ".ssh").is_dir())  # empty, for programs that need it
        # Again, with what's there now, and without a layer that doesn't work.
        layers.podman_args(plan, plan.layers[1:], folder, flatpak="/none")
        # Nothing on the PC has changed.
        self.assertEqual(list((self.home / "Emulation").iterdir()), [self.home / "Emulation/roms"])

    def test_target(self):
        for path, expected in (("/var/home/me/x", "/home/me/x"), ("/home/me", "/home/me"),
                               ("/mnt/disk", "/var/mnt/disk"), ("/mntx", "/mntx"),
                               ("/run/media/deck/A", "/run/media/deck/A")):
            self.assertEqual(layers.target(Path(path)), expected)

    def test_mount_points(self):
        table = ("36 35 98:0 / /run/media/deck/My\\040Card rw - ext4 /dev/x rw\n"
                 "37 35 98:0 / /home/me/remote rw shared:1 - fuse.sshfs x rw\n")
        self.assertEqual(layers.mount_points(table), {Path("/run/media/deck/My Card")})
        self.assertTrue(layers.mount_points())

    def test_usable(self):
        with mock.patch.object(layers.paths, "podman_command", lambda: ("podman",)), \
                mock.patch.object(layers.subprocess, "run", return_value=subprocess.CompletedProcess(
                    [], 1, stdout="/a\n", stderr="")):
            self.assertEqual(layers.usable([Path("/a"), Path("/b")], self.store), [Path("/a")])


if __name__ == "__main__":
    unittest.main()
