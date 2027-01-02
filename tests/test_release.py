"""Tests for scripts/next-version.sh, which the tag workflow runs."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CHANGELOG = """# Changelog

Text.

## Unreleased

- One
- Two

## 0.1.9

- Old
"""


class NextVersionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.write("0.1.9", CHANGELOG)

    def write(self, version, changelog):
        (self.top / "VERSION").write_text(version + "\n")
        (self.top / "CHANGELOG.md").write_text(changelog)

    def run_script(self, *arguments):
        return subprocess.run([REPO / "scripts/next-version.sh", *arguments, self.top],
                              capture_output=True, text=True, check=False)

    def test_versions(self):
        for size, expected in (("patch", "0.1.10"), ("minor", "0.2.0"), ("major", "1.0.0")):
            with self.subTest(size):
                self.write("0.1.9", CHANGELOG)
                self.assertEqual(self.run_script(size).stdout, expected + "\n")
                self.assertEqual((self.top / "VERSION").read_text(), expected + "\n")

    def test_changelog(self):
        self.run_script("patch")
        self.assertEqual((self.top / "CHANGELOG.md").read_text(), CHANGELOG.replace(
            "## Unreleased\n", "## Unreleased\n\n## 0.1.10\n"))
        # Now there's nothing left to release.
        self.assertIn("nothing to release", self.run_script("patch").stderr)

    def test_the_notes_reach_the_release(self):
        for name in ("LICENSE", "README.md", "install.sh"):
            shutil.copy(REPO / name, self.top)
        for name in ("bin", "lib", "broker", "kwin", "art"):
            shutil.copytree(REPO / name, self.top / name)
        self.run_script("minor")
        digest = "sha256:" + "0" * 64
        podman = self.top / "podman-6.2.1-x86_64.tar.gz"
        podman.write_text("podman")
        subprocess.run([REPO / "scripts/package.sh", self.top, self.top / "dist"], check=True,
                       capture_output=True, env={"PATH": "/usr/bin:/bin", "IMAGE": f"x@{digest}",
                                                 "IMAGE_LAYERS": f"{digest}:0", "PODMAN_FILE": str(podman)})
        release = (self.top / "dist/release.txt").read_text()
        self.assertIn("version=0.2.0\n", release)
        self.assertIn("podman=6.2.1\npodman_id=", release)
        self.assertEqual((self.top / "dist" / podman.name).read_text(), "podman")
        self.assertTrue(release.endswith("note=One\nnote=Two\n"), release)

    def test_workflows_bring_podman_for_packaging(self):
        found = 0
        for workflow in sorted((REPO / ".github/workflows").glob("*.yml")):
            text = workflow.read_text()
            if "make package" in text:
                found += 1
                self.assertLess(-1, text.find("scripts/podman.sh podman-out"), workflow.name)
                self.assertLess(text.find("scripts/podman.sh podman-out"), text.find("make package"),
                                workflow.name)
        self.assertEqual(found, 2)

    def test_mistakes_change_nothing(self):
        empty = CHANGELOG.replace("- One\n- Two\n", "")
        for size, version, changelog in (
                ("huge", "0.1.9", CHANGELOG), ("patch", "x", CHANGELOG),
                ("patch", "0.1.9", empty),
                ("patch", "0.1.9", CHANGELOG.replace("Unreleased", "0.1.8")),
                ("patch", "0.1.9", CHANGELOG.replace("- One", "## Unreleased\n\n- One")),
                ("patch", "0.1.8", CHANGELOG)):  # 0.1.9 exists
            with self.subTest(size=size, version=version):
                self.write(version, changelog)
                done = self.run_script(size)
                self.assertTrue(done.returncode)
                self.assertTrue(done.stderr)
                self.assertEqual((self.top / "VERSION").read_text(), version + "\n")
                self.assertEqual((self.top / "CHANGELOG.md").read_text(), changelog)


if __name__ == "__main__":
    unittest.main()
