"""The Settings page of the join screen."""
import ast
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
                      mock.patch.object(paths, "podman_command", lambda *_: ("podman",)),
                      mock.patch.object(settings, "ask", lambda *_:
                                        "gamescope 3.16.17-1\nkwin 6.8.4-1\n"),
                      mock.patch.object(settings, "has_image", lambda kind: kind in self.images)):
            patch.start()
            self.addCleanup(patch.stop)
        self.room = lobby.Lobby(names={})
        self.updater = mock.Mock(restart=None)
        self.pages = settings.Settings(self.room, self.updater)
        self.pages.open()

    def shown(self):
        return self.room.page.dialog()

    def item(self, title):
        return next(item for item in self.shown()["settings"] if item["title"] == title)

    def go(self, title):
        """Go to a setting or a button with a controller."""
        shown = self.shown()
        names = [item["title"] for item in shown["settings"]]
        for _ in range(len(names) + 1):
            self.pages.press("up")
        for _ in range(names.index(title) if title in names else len(names)):
            self.pages.press("down")
        if title not in names:
            self.pages.press("left")
            for _ in range(shown["buttons"].index(title)):
                self.pages.press("right")

    def test_what_it_shows(self):
        shown = self.shown()
        self.assertIn("eight players", shown["about"])
        self.assertIn("github.com/patriknyblad/splitsteam", shown["link"])
        facts = {name: version for name, version, _ in shown["facts"]}
        for name, _, use in shown["facts"]:
            self.assertTrue(0 < len(use) <= 60, name)  # one line, or the first setting is out of view
        self.assertEqual((facts["SplitSteam"], facts["Podman"]), ("0.12.0", "This PC’s, 5.6.0"))
        self.assertEqual((facts["Gamescope"], facts["KWin"], facts["Mesa"]),
                         ("3.16.17-1", "6.8.4-1", "unknown"))
        self.assertEqual(self.item("Podman")["now"], "Now: This PC’s, 5.6.0")
        self.assertEqual(self.item("This PC’s games and files")["now"], "Now: On")
        self.assertEqual(shown["buttons"], ["Back"])

    def test_the_window_has_room_for_all(self):
        source = (REPO / "container/join-screen.py").read_text()
        room = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                    if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]).startswith("(ITEMS"))
        self.images.add("own")
        self.pages.open()
        shown = self.shown()
        for most, count in zip(room, (
                len(shown["settings"]), max(len(item["options"]) for item in shown["settings"]),
                len(shown["facts"]), len(shown["file"])), strict=True):
            self.assertLessEqual(count, most)

    def test_going_back(self):
        self.go("Back")
        self.pages.press("ok")
        self.assertIsNone(self.room.page)
        self.pages.open()
        self.pages.press("back")
        self.assertIsNone(self.room.page)

    def test_a_switch(self):
        title = "This PC’s games and files"
        self.go(title)
        self.pages.press("right")  # it's there already
        self.assertFalse(paths.CONFIG.exists())
        self.pages.press("left")
        self.assertEqual(paths.config(paths.CONFIG)["share_games"], "no")
        item = self.item(title)
        self.assertEqual((item["now"], item["later"]), ("Now: On. After a restart: Off", True))
        self.assertEqual(item["options"][item["chosen"]], "Off")
        self.assertEqual(self.shown()["focus"], 1)  # they can go on with the next one
        self.pages.press("ok")  # the other one
        self.assertEqual(paths.config(paths.CONFIG)["share_games"], "yes")
        self.assertEqual(self.item(title)["now"], "Now: On")
        self.assertEqual(self.shown()["buttons"], ["Back"])  # nothing to restart for

    def test_gyro_and_a_restart(self):
        self.go("Gyro and touchpads")
        self.pages.press("right")
        self.assertEqual(paths.config(paths.CONFIG)["gyro"], "yes")
        self.pages.press("down")
        self.pages.press("ok")  # it's chosen
        self.assertEqual(self.updater.restart, "")
        self.assertIsNone(self.room.page)

    def test_a_mouse(self):
        self.pages.press("option 2 1")
        self.assertEqual(paths.config(paths.CONFIG)["gyro"], "yes")
        self.pages.press("option 2 1")
        for word in ("option 9 0", "option 2 9", "row 1", "next", "click 1 1"):
            self.pages.press(word)
        self.assertEqual(paths.config(paths.CONFIG)["gyro"], "yes")
        self.pages.press("button 1")
        self.assertEqual(self.updater.restart, "")

    def test_a_file_that_cannot_be_changed(self):
        with mock.patch.object(paths, "change_setting", side_effect=PermissionError("read-only")):
            self.pages.press("option 1 0")
        self.assertIn("read-only", self.room.page.text)
        self.room.page.press("ok")
        self.assertIs(self.room.page, self.pages)

    def test_changing_podman(self):
        self.pages.press("right")
        question = self.room.page
        self.assertIn("1.3 GB to download", question.text)
        self.assertIn(settings.RESCUE, question.text)
        question.press("ok")  # Cancel comes first
        self.assertIs(self.room.page, self.pages)
        self.assertEqual(self.item("Podman")["chosen"], 0)
        self.updater.change.assert_not_called()
        self.pages.press("right")
        self.room.page.press("right")
        self.room.page.press("ok")
        _, flags, then = self.updater.change.call_args[0]
        self.assertEqual(flags, ["--podman", "own"])
        # As the installer does it.
        paths.change_setting("podman", "own")
        self.images.add("own")
        then()
        self.assertEqual(self.item("Podman")["now"],
                         "Now: This PC’s, 5.6.0. After a restart: SplitSteam’s own, 6.2.1")
        self.assertEqual(len(self.shown()["settings"]), 3)  # we still run from the other image
        self.assertIn("Restart SplitSteam", self.shown()["buttons"])

    def test_the_unused_image(self):
        self.images.add("own")
        self.pages.open()
        self.go("Unused player image")
        self.pages.press("right")
        self.assertIs(self.room.page, self.pages)  # it's a button
        self.pages.press("ok")
        self.room.page.press("right")
        self.room.page.press("ok")
        self.assertEqual(self.updater.change.call_args[0][1], ["--remove-unused-image"])
        self.images.remove("own")
        self.updater.change.call_args[0][2]()
        self.assertEqual(self.shown()["focus"], 3)  # the button, as the row is gone

    def test_only_one_podman(self):
        self.pc, self.used = None, "own"
        self.pages.open()
        item = self.item("Podman")
        self.assertEqual((item["options"], item["now"]), ([], "Now: SplitSteam’s own, 6.2.1"))
        self.assertIn("This PC has none", item["text"])
        for word in ("left", "right", "ok"):
            self.pages.press(word)
        self.assertIs(self.room.page, self.pages)

    def test_what_is_only_in_the_file(self):
        paths.CONFIG.write_text("refresh=60\nwidth=960\nheight=1080\nfolders=~:/data\n")
        self.pages.open()
        found = [value for _, value in self.shown()["file"]]
        self.assertEqual(found, ["~:/data", "960 × 1080", "60", "side-by-side", "None"])
        self.assertIn(str(paths.CONFIG), self.shown()["how"])


if __name__ == "__main__":
    unittest.main()
