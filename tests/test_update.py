"""Tests for updates from the join screen, with a fake download and installer."""
import ast
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import paths, update  # noqa: E402

# Asks like sudo does: again after a wrong password, and gives up without one.
ASKING = '''
echo "Downloading the player image, 5.0MB"
until [ "$answer" = "s3cret å" ]; do
    answer=$("$SUDO_ASKPASS" "Password: ")
    [ -n "$answer" ] || { echo "❌ No permission"; exit 1; }
done
echo "   ✓ Done"
'''


class KeyboardTests(unittest.TestCase):
    def test_typing_with_a_controller(self):
        keyboard = update.Keyboard()
        for word in ("right", "ok", "down", "ok"):  # w, s
            keyboard.press(word)
        self.assertEqual((keyboard.text, keyboard.field()), ("ws", "••"))
        keyboard.press("back")
        self.assertEqual(keyboard.text, "w")
        keyboard.press("back")
        self.assertEqual(keyboard.press("back"), "cancel")

    def test_every_key_is_reachable(self):
        keyboard = update.Keyboard()
        found = set()
        for _ in range(len(keyboard.keys())):
            for _ in keyboard.keys()[keyboard.row]:
                found.add((keyboard.row, keyboard.column))
                keyboard.press("right")
            keyboard.press("down")
        self.assertEqual(len(found), sum(map(len, keyboard.keys())))

    def test_pages_and_actions(self):
        keyboard = update.Keyboard()
        for word in ("click 4 1", "click 1 0", "click 4 3", "click 0 0", "click 5 0", "type 8364"):
            self.assertIsNone(keyboard.press(word))
        self.assertEqual(keyboard.text, "Qå €")
        keyboard.press("click 5 1")
        self.assertEqual(keyboard.text, "Qå ")
        self.assertEqual([keyboard.press(word) for word in ("click 5 3", "enter", "escape")],
                         ["ok", "ok", "cancel"])

    def test_all_of_ascii_can_be_typed(self):
        keys = "".join("".join(page) for page in update.Keyboard.PAGES.values()) + " "
        self.assertEqual({chr(code) for code in range(32, 127)} - set(keys), set())

    def test_the_window_has_the_same_keys(self):
        source = (REPO / "container/join-screen.py").read_text()
        rows = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                    if isinstance(node, ast.Assign) and node.targets[0].id == "KEYBOARD")
        for page in update.Keyboard.PAGES:
            keyboard = update.Keyboard()
            keyboard.page = page
            self.assertEqual(tuple(map(len, keyboard.keys())), rows)


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)

        def curl(name):
            return ["sh", "-c", f"cat {self.top}/{name}; exit $(cat {self.top}/fail)", ""]

        for patch in (mock.patch.object(update, "curl", curl),
                      mock.patch.object(paths, "version", lambda: "0.13.0"),
                      mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.top))):
            patch.start()
            self.addCleanup(patch.stop)
        (self.top / "fail").write_text("0")
        self.release("99.0.0")
        self.updater = update.Updater()
        self.addCleanup(self.updater.close)

    def release(self, version):
        (self.top / "release.txt").write_text(f"version={version}\nnote=One\nnote=Two\n")

    def until(self, check):
        for _ in range(500):
            self.updater.step()
            if check():
                return
            time.sleep(0.01)
        self.fail(self.updater.dialog())

    def check(self):
        self.updater.check()
        self.assertEqual(self.updater.label, "Checking…")
        self.until(lambda: self.updater.phase != "checking")

    def start(self, script):
        (self.top / "install.sh").write_text(script)
        self.check()
        self.updater.press("ok")

    def until_idle(self):
        self.until(lambda: not self.updater.working)

    def test_newest(self):
        self.release(self.updater.version)
        self.check()
        self.assertIsNone(self.updater.dialog())
        self.assertIn("newest version", self.updater.label)

    def test_versions_are_compared_as_numbers(self):
        self.assertTrue(update.newer("0.1.10", "0.1.9"))
        self.assertFalse(update.newer("0.1.9", "0.1.10"))
        ordered = ["from the source", "0.13.9", "0.14.0-test.2", "0.14.0-test.10", "0.14.0", "0.14.1-test.1"]
        for number, version in enumerate(ordered):
            for other, than in enumerate(ordered):
                self.assertEqual(update.newer(version, than), number > other, (version, than))

    def test_offline_and_damaged(self):
        for version, fail in (("99.0.0", "6"), ("../../x", "0")):
            self.release(version)
            (self.top / "fail").write_text(fail)
            self.check()
            self.assertIn("online", self.updater.dialog()["text"])
            self.updater.press("ok")
            self.assertIsNone(self.updater.dialog())

    def test_offer(self):
        self.check()
        dialog = self.updater.dialog()
        self.assertIn("99.0.0", dialog["title"])
        self.assertIn("•  Two", dialog["text"])
        self.updater.press("right")
        self.updater.press("ok")  # Later
        self.assertIsNone(self.updater.dialog())

    def test_update_without_a_password(self):
        with open(self.top / "lock", "w") as lock:
            self.updater.lock = lock
            self.start('[ "$*" = "--yes --no-steam" ] && [ -e /proc/$$/fd/$SPLITSTEAM_LOCK_FD ]')
            self.until_idle()
        self.assertEqual(self.updater.restart, update.UPDATED)
        self.assertEqual(update.Updater(notice=update.UPDATED).label,
                         f"Updated to {self.updater.version}")

    def test_wrong_password_then_the_right_one(self):
        self.start(ASKING)
        self.until(lambda: self.updater.phase == "password")
        self.assertNotIn("wasn't right", self.updater.text)
        self.updater.press("type 120")
        self.updater.press("enter")
        self.assertEqual(self.updater.keyboard.text, "")
        self.until(lambda: self.updater.phase == "password")
        self.assertIn("wasn't right", self.updater.text)
        for letter in "s3cret å":
            self.updater.press(f"type {ord(letter)}")
        self.assertNotIn("s3cret", str(self.updater.dialog()))
        self.updater.press("enter")
        self.until_idle()
        self.assertEqual(self.updater.restart, update.UPDATED)
        self.assertEqual(list(self.top.glob("splitsteam-*")), [])

    def test_the_password_goes_nowhere_else(self):
        """Not to the window, the installer's output or environment, nor an error."""
        self.start(ASKING + 'env; tr "\\0" " " < /proc/$$/cmdline')
        self.until(lambda: self.updater.phase == "password")
        dumpable = Path("/proc/self/coredump_filter").stat().st_uid
        self.assertEqual(dumpable, 0)  # root owns the files of a process without dumps
        shown = []
        for letter in "s3cret å":
            self.updater.press(f"type {ord(letter)}")
            shown.append(json.dumps(self.updater.dialog(), ensure_ascii=False))
        for bad in ("type s3cret", "click 9 9", "type 99999999999"):
            with self.assertRaises(paths.Problem) as caught:
                self.updater.press(bad)
            text = "".join(traceback.format_exception(caught.exception))
            for part in bad.split()[1:]:
                self.assertNotIn(part, text.replace("line 9", ""))
        task = self.updater.task
        self.updater.press("enter")
        self.until_idle()
        self.assertEqual(self.updater.restart, update.UPDATED)
        self.assertIn("SUDO_ASKPASS", task.output.decode())
        for text in (*shown, task.output.decode(), repr(vars(self.updater))):
            self.assertNotIn("s3cret", text)
        for path in self.top.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"s3cret", path.read_bytes().replace(ASKING.encode(), b""))

    def test_cancel_the_password(self):
        self.start(ASKING)
        self.until(lambda: self.updater.phase == "password")
        self.updater.press("back")
        self.until_idle()
        self.assertIsNone(self.updater.restart)
        self.assertIn("cancelled", self.updater.text)

    def test_cancel_a_download(self):
        self.start("exec sleep 30")
        self.until(lambda: self.updater.phase == "installing")
        self.updater.press("back")  # too easy to press by accident
        self.assertTrue(self.updater.working)
        self.updater.press("ok")
        self.until_idle()
        self.assertIn("cancelled", self.updater.text)

    def test_failure_is_explained(self):
        self.start("echo; echo '❌ Not enough disk space.'; echo '   Free some.'; "
                   "echo '   Log: x'; exit 1")
        self.until_idle()
        self.assertEqual(self.updater.text,
                         "The update didn't work.\nNot enough disk space.\nFree some.")

    def test_the_installer_for_something_else(self):
        after = mock.Mock()
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(update.paths, "RELEASE", Path(folder)):
            script = Path(folder, "install.sh")
            script.write_text('[ "$*" = "--podman own --yes" ] && echo "   ✓ Done" && sleep 0.3')
            self.updater.change("Changing Podman", ["--podman", "own"], after)
            self.assertEqual(self.updater.dialog()["title"], "Changing Podman")
            self.until(lambda: not self.updater.working)
            after.assert_called_once_with()
            self.assertIsNone(self.updater.dialog())
            self.assertIsNone(self.updater.restart)

            script.write_text('echo "❌ No room"; exit 1')
            self.updater.change("Changing Podman", ["--podman", "own"], after)
            self.until(lambda: not self.updater.working)
            self.assertEqual(self.updater.dialog()["text"], "This didn't work.\nNo room")
            self.updater.press("ok")
            self.assertEqual(after.call_count, 2)
            self.assertIsNone(self.updater.dialog())

    def test_close_ends_everything(self):
        self.start(ASKING)
        self.until(lambda: self.updater.phase == "password")
        process = self.updater.task.process
        self.updater.close()
        self.assertIsNotNone(process.poll())

    def test_askpass_is_a_program(self):
        self.assertTrue(os.access(REPO / "lib/splitsteam/askpass.py", os.X_OK))
        done = subprocess.run([REPO / "lib/splitsteam/askpass.py"], capture_output=True, check=False,
                              env={**os.environ, "SPLITSTEAM_ASKPASS": str(self.top / "none")})
        self.assertTrue(done.returncode)
        self.assertEqual(done.stdout, b"")


if __name__ == "__main__":
    unittest.main()
