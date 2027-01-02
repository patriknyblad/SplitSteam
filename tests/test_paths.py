"""Tests for keeping the big files on another drive."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import paths  # noqa: E402


class StorageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.drive = Path(folder.name, "SD Card/splitsteam")
        self.link = Path(folder.name, "storage")
        self.calls = []
        self.pc_podman = "5.6.0"
        for patch in (mock.patch.object(paths, "STORAGE", self.link),
                      mock.patch.object(paths, "DATA", Path(folder.name)),
                      mock.patch.object(paths, "CONFIG", Path(folder.name, "config")),
                      mock.patch.object(paths, "RELEASE", Path(folder.name)),
                      mock.patch.object(paths, "pc_podman", lambda: self.pc_podman),
                      mock.patch.dict("os.environ", XDG_RUNTIME_DIR="/run/user/7"),
                      mock.patch.object(subprocess, "run",
                                        lambda args, **_: self.calls.append(args))):
            patch.start()
            self.addCleanup(patch.stop)
        self.top = Path(folder.name)
        self.clear()
        self.addCleanup(self.clear)

    def clear(self):
        paths.podman_command.cache_clear()
        paths.podman_kind.cache_clear()

    def bring_podman(self):
        (self.top / "release.txt").write_text("podman=6.2.1\npodman_id=abc\n")
        program = self.top / "podman/abc/podman"
        program.parent.mkdir(parents=True)
        program.touch()
        return str(program)

    def test_home_folder(self):
        paths.check_storage()
        self.assertEqual(paths.podman_command(), ("podman",))
        self.assertEqual(self.calls, [])

    def test_another_drive(self):
        self.link.symlink_to(self.drive)
        with self.assertRaisesRegex(paths.Problem, "isn't there.*SD Card"):
            paths.check_storage()
        self.assertFalse(self.drive.exists())
        self.drive.mkdir(parents=True)
        (self.drive / paths.STORAGE_MARKER).touch()
        paths.check_storage()
        command = paths.podman_command()
        self.assertEqual(command, ("podman", "--root", f"{self.drive.resolve()}/containers",
                                   "--runroot", "/run/user/7/splitsteam-containers"))
        paths.podman_command()
        # The user's own containers first, and once.
        self.assertEqual(self.calls, [["podman", "ps", "--quiet"]])

    def test_our_podman_has_its_own_locks(self):
        """In shared memory, the PC's Podman has them too, and ours would wait forever."""
        self.assertIn('\nlock_type = "file"\n', (REPO / "podman/containers.conf").read_text())

    def test_which_podman_was_used(self):
        self.assertTrue(paths.has_used("pc"))
        with mock.patch.object(paths, "own_podman", lambda: ("6.2.1", "/own/podman")):
            self.assertFalse(paths.has_used("own"))  # no folder yet, and this doesn't make one
            paths.image_folder("own").mkdir()
            self.assertTrue(paths.has_used("own"))
        self.assertFalse(paths.has_used("own"))
        self.pc_podman = None
        self.assertFalse(paths.has_used("pc"))

    def test_own_podman(self):
        self.pc_podman = None
        with self.assertRaisesRegex(paths.Problem, "own Podman is missing"):
            paths.podman_command()
        program = self.bring_podman()
        own = (program, "--root", f"{self.top.resolve()}/own-containers",
               "--runroot", "/run/user/7/splitsteam-podman/containers",
               "--tmpdir", "/run/user/7/splitsteam-podman/tmp")
        self.assertEqual(paths.podman_command(), own)
        self.assertEqual(paths.podman_program(), program)
        # Only if it's asked for, when the PC has one.
        self.pc_podman = "5.6.0"
        self.clear()
        self.assertEqual(paths.podman_command(), ("podman",))
        (self.top / "config").write_text("podman=own\n")
        self.clear()
        self.assertEqual(paths.podman_command(), own)
        self.link.symlink_to(self.drive)
        self.clear()
        self.assertEqual(paths.podman_command()[2], f"{self.drive.resolve()}/own-containers")
        self.assertEqual(self.calls, [])

    def test_the_installer_uses_the_same_places(self):
        script = (REPO / "install.sh").read_text()
        self.assertIn('--root "$STORAGE/containers"', script)
        self.assertRegex(script, r'--runroot "\$runtime/splitsteam-containers"')
        self.assertIn('--root "${STORAGE:-$DATA}/own-containers"', script)
        self.assertIn('"$runtime/splitsteam-podman/containers" --tmpdir "$runtime/splitsteam-podman/tmp"',
                      script)
        self.assertIn(f"STORAGE_MARKER={paths.STORAGE_MARKER}\n", script)
        self.assertIn("STORAGE_LINK=$DATA/storage ", script)

    def test_podman_is_always_told_where(self):
        for file in (REPO / "lib/splitsteam").glob("*.py"):
            if file.name != "paths.py":
                self.assertEqual(re.findall(r'\["podman",.*', file.read_text()), [], file.name)


class PcPodmanTests(unittest.TestCase):
    def test_versions(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict("os.environ", PATH=folder):
            self.addCleanup(paths.pc_podman.cache_clear)
            paths.pc_podman.cache_clear()
            self.assertIsNone(paths.pc_podman())
            for said, expected in (("podman version 5.6.0", "5.6.0"), ("podman version 4.3.1", "4.3.1"),
                                   ("podman version 4.2.9", None), ("podman version 3.4.4", None),
                                   ("podman version 10.0.0-dev", "10.0.0-dev"), ("", None)):
                with self.subTest(said):
                    program = Path(folder, "podman")
                    program.write_text(f"#!/bin/sh\necho '{said}'\n")
                    program.chmod(0o755)
                    paths.pc_podman.cache_clear()
                    self.assertEqual(paths.pc_podman(), expected)


class ChangeSettingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name, "sub/config")
        patch = mock.patch.object(paths, "CONFIG", self.file)
        patch.start()
        self.addCleanup(patch.stop)

    def test_only_that_line_changes(self):
        paths.change_setting("podman", "own")
        self.assertEqual(self.file.read_text(),
                         paths.SETTINGS.replace("#podman=own\n", "#podman=own\npodman=own\n"))
        self.assertEqual(paths.config(paths.CONFIG)["podman"], "own")
        paths.change_setting("podman", "auto")
        self.assertEqual(self.file.read_text(), paths.SETTINGS)

    def test_a_file_of_the_user(self):
        self.file.parent.mkdir()
        self.file.write_text("# mine\nshare_games = yes\nrefresh=60\nshare_games=yes")
        self.file.chmod(0o600)
        paths.change_setting("share_games", "no")
        self.assertEqual(self.file.read_text(), "# mine\nshare_games=no\nrefresh=60\n")
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        paths.change_setting("podman", "own")
        self.assertEqual(self.file.read_text(), "# mine\nshare_games=no\nrefresh=60\n\npodman=own\n")
        self.assertEqual([path.name for path in self.file.parent.iterdir()], ["config"])

    def test_a_link_stays_a_link(self):
        real = self.file.parent.parent / "dotfiles"
        real.write_text("refresh=60\n")
        self.file.parent.mkdir()
        self.file.symlink_to(real)
        paths.change_setting("refresh", "")
        self.assertTrue(self.file.is_symlink())
        self.assertEqual(real.read_text(), "")


if __name__ == "__main__":
    unittest.main()
