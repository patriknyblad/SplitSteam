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
        for patch in (mock.patch.object(paths, "STORAGE", self.link),
                      mock.patch.dict("os.environ", XDG_RUNTIME_DIR="/run/user/7"),
                      mock.patch.object(subprocess, "run",
                                        lambda args, **_: self.calls.append(args))):
            patch.start()
            self.addCleanup(patch.stop)
        paths.podman_command.cache_clear()
        self.addCleanup(paths.podman_command.cache_clear)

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

    def test_the_installer_uses_the_same_places(self):
        script = (REPO / "install.sh").read_text()
        self.assertIn('--root "$STORAGE/containers"', script)
        self.assertRegex(script, r'--runroot "\$\{XDG_RUNTIME_DIR:-[^"]*\}/splitsteam-containers"')
        self.assertIn(f"STORAGE_MARKER={paths.STORAGE_MARKER}\n", script)
        self.assertIn("STORAGE_LINK=$DATA/storage ", script)

    def test_podman_is_always_told_where(self):
        for file in (REPO / "lib/splitsteam").glob("*.py"):
            if file.name != "paths.py":
                self.assertEqual(re.findall(r'\["podman",.*', file.read_text()), [], file.name)


if __name__ == "__main__":
    unittest.main()
