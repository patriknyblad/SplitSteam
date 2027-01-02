"""The Settings pages of the join screen."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import lobby, paths, settings  # noqa: E402


class SettingsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        top = Path(folder.name)
        (top / "VERSION").write_text("0.12.0\n")
        (top / "release.txt").write_text("image_size=1300000000\n")
        self.pc, self.own, self.images = "5.6.0", ("6.2.1", "/own/podman"), {"pc"}
        self.used = "pc"
        for patch in (mock.patch.object(paths, "CONFIG", top / "config"),
                      mock.patch.object(paths, "RELEASE", top),
                      mock.patch.object(paths, "pc_podman", lambda: self.pc),
                      mock.patch.object(paths, "own_podman", lambda: self.own),
                      mock.patch.object(paths, "podman_kind", lambda: self.used),
                      mock.patch.object(settings, "has_image", lambda kind: kind in self.images)):
            patch.start()
            self.addCleanup(patch.stop)
        self.room = lobby.Lobby(names={})
        self.updater = mock.Mock(restart=None)
        self.pages = settings.Settings(self.room, self.updater)
        self.pages.open()

    def rows(self):
        return {row["text"]: row["detail"] for row in self.room.page.dialog()["rows"]}

    def choose(self, text):
        """Go there with a controller, and press A."""
        page = self.room.page
        names = [row[0] for row in (*page.rows, *page.buttons)]
        for _ in range(len(page.rows) + 1):
            page.press("up")
        for _ in range(min(names.index(text), len(page.rows))):
            page.press("down")
        for _ in page.buttons:
            page.press("left")
        for _ in range(names.index(text) - len(page.rows)):
            page.press("right")
        return page.press("ok")

    def test_the_first_page(self):
        self.assertEqual(self.rows()["Podman"], "This PC’s, 5.6.0")
        self.assertEqual(self.rows()["Versions"], "SplitSteam 0.12.0")
        self.assertEqual(self.room.page.dialog()["buttons"], ["Back"])
        self.assertLessEqual(len(self.rows()) + 1, 8)  # the window has no more
        self.choose("Back")
        self.assertIsNone(self.room.page)
        self.pages.open()
        self.room.page.press("back")
        self.assertIsNone(self.room.page)

    def test_sharing(self):
        self.choose("This PC’s games and files")
        self.assertEqual(paths.config(paths.CONFIG)["share_games"], "no")
        self.assertIn("Not shared", self.rows()["This PC’s games and files"])
        self.choose("Restart SplitSteam")
        self.assertEqual(self.updater.restart, "")
        self.pages.open()
        self.choose("This PC’s games and files")
        self.assertEqual(paths.config(paths.CONFIG)["share_games"], "yes")
        self.assertEqual(self.room.page.dialog()["buttons"], ["Back"])  # nothing to restart for

    def test_gyro(self):
        self.assertIn("Off", self.rows()["Gyro and touchpads"])
        self.choose("Gyro and touchpads")
        self.assertEqual(paths.config(paths.CONFIG)["gyro"], "yes")
        self.assertIn("On", self.rows()["Gyro and touchpads"])
        self.assertIn("Restart SplitSteam", self.room.page.dialog()["buttons"])

    def test_a_file_that_cannot_be_changed(self):
        with mock.patch.object(paths, "change_setting", side_effect=PermissionError("read-only")):
            self.choose("This PC’s games and files")
        self.assertIn("read-only", self.room.page.text)

    def test_changing_podman(self):
        self.choose("Podman")
        self.assertEqual(self.rows(), {
            "This PC’s, 5.6.0": "Updated with your system",
            "SplitSteam’s own, 6.2.1": "Updated with SplitSteam. Doesn’t touch your PC’s"})
        self.choose("This PC’s, 5.6.0")  # as it is
        self.assertEqual(self.room.page.title, "Settings")
        self.choose("Podman")
        self.choose("SplitSteam’s own, 6.2.1")
        self.assertIn("1.3 GB to download", self.room.page.text)
        self.assertIn(settings.RESCUE, self.room.page.text)
        self.room.page.press("ok")  # Cancel comes first
        self.assertEqual(self.room.page.title, "Which Podman?")
        self.room.page.press("back")
        self.assertEqual(self.room.page.title, "Settings")
        self.choose("Podman")
        self.assertEqual(self.room.page.title, "Which Podman?")
        self.updater.change.assert_not_called()
        self.choose("SplitSteam’s own, 6.2.1")
        self.choose("Change")
        _, flags, then = self.updater.change.call_args[0]
        self.assertEqual(flags, ["--podman", "own"])
        # As the installer does it.
        paths.change_setting("podman", "own")
        self.images.add("own")
        then()
        self.assertEqual(self.rows()["Podman"], "SplitSteam’s own, 6.2.1")
        self.assertNotIn("Remove the unused player image", self.rows())  # we still run from it
        self.assertIn("Restart SplitSteam", self.room.page.dialog()["buttons"])

    def test_the_unused_image(self):
        self.images.add("own")
        self.pages.open()
        self.choose("Remove the unused player image")
        self.choose("Remove")
        self.assertEqual(self.updater.change.call_args[0][1], ["--remove-unused-image"])

    def test_only_one_podman(self):
        self.pc, self.used = None, "own"
        self.pages.open()
        self.assertEqual(self.rows()["Podman"], "SplitSteam’s own, 6.2.1")
        self.choose("Podman")
        self.assertIn("This PC has no Podman", self.room.page.text)
        self.assertEqual(self.room.page.dialog()["buttons"], ["Back"])

    def test_versions(self):
        with mock.patch.object(settings, "ask", return_value="gamescope 3.16.17-1\nkwin 6.8.4-1\n"), \
                mock.patch.object(paths, "podman_command", lambda: ("podman",)):
            self.choose("Versions")
        for line in ("SplitSteam 0.12.0", "Podman: This PC’s, 5.6.0", "Gamescope 3.16.17-1, in",
                     "KWin 6.8.4-1, in", "Mesa unknown"):
            self.assertIn(line, self.room.page.text)

    def test_other_settings(self):
        paths.CONFIG.write_text("refresh=60\nwidth=960\nheight=1080\nfolders=~:/data\n")
        self.choose("Other settings")
        for line in ("players: ~:/data", "960 × 1080", "per second: 60", "side-by-side",
                     "Gamescope: none", str(paths.CONFIG)):
            self.assertIn(line, self.room.page.text)


if __name__ == "__main__":
    unittest.main()
