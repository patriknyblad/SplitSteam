"""Tests for reaching drives below a private folder. The mounts need tests/image_layers.py."""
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

from splitsteam import drives, layers, paths, session  # noqa: E402

TABLE = r"""76 29 0:26 / /run rw - tmpfs tmpfs rw
90 76 0:50 / /run/media/me rw shared:5 - tmpfs splitsteam-drives rw,mode=755
91 90 8:1 / /run/media/me/card rw - ext4 /dev/sda1 rw
92 76 0:51 / /run/user/7/splitsteam-drives rw - tmpfs splitsteam-drives rw
93 76 0:52 / /run/media/a\040b rw - tmpfs splitsteam-drives rw
"""


class DriveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.media = Path(folder.name).resolve() / "media"
        self.card = self.media / "card/splitsteam"
        self.card.mkdir(parents=True)
        self.commands = []
        self.status = 0

    def patch(self, *args, **options):
        patch = mock.patch.object(*args, **options)
        patch.start()
        self.addCleanup(patch.stop)

    def private(self):
        """As if someone else, such as root, owns the folders."""
        self.media.parent.chmod(0o755)
        self.media.chmod(0o750)
        self.patch(drives.os, "getuid", return_value=os.getuid() + 1)

    def run_nothing(self):
        def run(command, **_):
            self.commands.append(command)
            return subprocess.CompletedProcess(command, self.status, stderr="mount: no\n")
        self.patch(drives.subprocess, "run", run)

    def test_folders_that_keep_containers_out(self):
        self.media.chmod(0o750)
        self.assertEqual(drives.private_folders([self.card]), [])  # it's ours
        self.private()
        self.assertEqual(drives.private_folders([self.card, self.card / "players"]), [self.media])
        self.assertEqual(drives.private_folders([self.media.parent]), [])
        self.assertEqual(drives.private_folders([self.media.parent / "gone/drive"]), [])
        self.media.chmod(0o755)
        self.assertEqual(drives.private_folders([self.card]), [])

    def test_find_ours(self):
        self.assertEqual(drives.ours(TABLE), ["/run/media/a b", "/run/user/7/splitsteam-drives",
                                              "/run/media/me"])

    def test_only_if_needed(self):
        self.run_nothing()
        with drives.opened(["podman"], [self.card]) as worked:
            self.assertTrue(worked)
        self.assertEqual(self.commands, [])

    def test_open_and_close(self):
        self.private()
        self.run_nothing()
        podman = ["podman", "--root", "x"]
        with self.assertRaises(KeyError), drives.opened(podman, [self.card]) as worked:
            self.assertTrue(worked)
            raise KeyError
        opening, closing = self.commands
        self.assertEqual(opening[:4], ["podman", "--root", "x", "unshare"])
        self.assertEqual(opening[-2:], ["open", str(self.card)])
        self.assertEqual(closing[-1], "close")

    def test_runs_by_itself(self):
        """The installer uses it before the rest is installed."""
        copy = self.card / "drives.py"
        copy.write_bytes(Path(drives.__file__).read_bytes())
        subprocess.run([sys.executable, "-I", copy, "close"], check=True, cwd="/")

    def open_session(self, storage, game_drive, share="yes"):
        self.run_nothing()
        self.patch(paths, "PLAYER_DATA", storage / "players")
        self.patch(paths, "podman_command", lambda: ("podman",))
        self.patch(layers, "mount_points", lambda: {game_drive, Path("/")})
        self.patch(paths, "HOME", self.media.parent)
        said = []
        with session.open_drives({"share_games": share,
                                  "folders": str(self.media)}, said.append) as settings:
            return settings["share_games"], said

    def test_session(self):
        self.private()
        answer = self.open_session(self.card, self.card.parent)
        self.assertEqual(answer, ("yes", []))
        self.assertEqual(self.commands[0][-3:],
                         [str(self.card), str(self.media), str(self.card.parent)])

    def test_games_on_a_drive_that_cannot_be_opened(self):
        self.private()
        self.status = 1
        with mock.patch("sys.stderr"):
            shared, said = self.open_session(self.media.parent, self.card.parent)
        self.assertEqual(shared, "no")
        self.assertIn("aren't shared", said[0])

    def test_players_on_a_drive_that_cannot_be_opened(self):
        self.private()
        self.status = 1
        with mock.patch("sys.stderr"), self.assertRaisesRegex(paths.Problem, "can't be opened"):
            self.open_session(self.card, self.card.parent)

    def test_only_what_is_shared(self):
        self.private()
        self.open_session(self.media.parent, self.card.parent, share="no")
        self.assertEqual(self.commands, [])


if __name__ == "__main__":
    unittest.main()
