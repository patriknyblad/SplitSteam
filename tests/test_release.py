"""Tests for scripts/next-version.sh and package.sh, which the tag and release workflows run."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
AS = {f"GIT_{who}_{what}": "x@example.com" for who in ("AUTHOR", "COMMITTER")
      for what in ("NAME", "EMAIL")}


class NextVersionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.git("init", "--quiet", "--initial-branch", "main")
        self.commit("Start")
        self.git("tag", "v0.1.9")

    def git(self, *arguments):
        subprocess.run(["git", "-c", "tag.gpgSign=false", "-c", "commit.gpgSign=false", *arguments],
                       cwd=self.top, check=True, capture_output=True,
                       env={**os.environ, **AS, "GIT_CONFIG_GLOBAL": "/dev/null"})

    def commit(self, title):
        self.git("commit", "--quiet", "--allow-empty", "--cleanup=verbatim", "-m", title)

    def run_script(self, size, branch="main", **env):
        return subprocess.run([REPO / "scripts/next-version.sh", size, branch], cwd=self.top,
                              capture_output=True, text=True, check=False,
                              env={**os.environ, **env})

    def version(self, *arguments):
        done = self.run_script(*arguments)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.splitlines()[0]

    def test_versions(self):
        self.commit("New")
        self.git("tag", "v0.1.9-test.7")  # never counts as the last one
        self.git("tag", "vacation")
        for size, expected in (("patch", "0.1.10"), ("minor", "0.2.0"), ("major", "1.0.0")):
            self.assertEqual(self.version(size), expected)

    def test_versions_for_testing(self):
        self.commit("New")
        for number in (1, 2):
            self.assertEqual(self.version("minor", "my/branch"), f"0.2.0-test.{number}")
            self.git("tag", f"v0.2.0-test.{number}")
        self.git("tag", "v0.2.0-test.10")
        self.assertEqual(self.version("minor", "other"), "0.2.0-test.11")
        self.assertEqual(self.version("patch", "other"), "0.1.10-test.1")
        self.assertEqual(self.version("minor"), "0.2.0")

    def test_notes(self):
        self.commit("First thing (#12)\n\nIts description\n\n- Not this")
        self.commit("Internal: nobody sees this (#13)")
        self.commit("With (brackets), \"quotes\" and $(date) (#14)")
        self.commit("A \x1b[31mcolour\x07 (#15)")
        self.assertEqual(self.run_script("patch").stdout,
                         "0.1.10\n- A [31mcolour\n- With (brackets), \"quotes\" and $(date)\n- First thing\n")

    def test_only_what_is_directly_on_the_branch(self):
        """A merged pull request is one line, its title, however many commits it has."""
        self.git("checkout", "--quiet", "-b", "feature")
        self.commit("Work in progress")
        self.commit("Fix a typo")
        self.git("checkout", "--quiet", "main")
        self.commit("A squashed one (#14)\n\nIts description\n\n* Work in progress")
        self.git("merge", "--quiet", "--no-ff", "feature", "-m", "A merged one (#15)\n\nIts description")
        self.assertEqual(self.run_script("patch").stdout, "0.1.10\n- A merged one\n- A squashed one\n")

    def test_news_of_a_version_that_was_never_released(self):
        self.commit("One")
        self.git("tag", "v0.1.10")
        self.commit("Two")
        self.assertEqual(self.run_script("patch").stdout, "0.1.11\n- Two\n")
        self.assertEqual(self.run_script("patch", SINCE="v0.1.9").stdout, "0.1.11\n- Two\n- One\n")

    def test_only_what_nobody_sees(self):
        self.commit("internal: tidy (#13)")
        self.assertEqual(self.run_script("patch").stdout,
                         "0.1.10\n- Nothing that you notice while you play\n")

    def test_mistakes(self):
        self.assertIn("Nothing has changed", self.run_script("patch").stderr)
        self.commit("New")
        self.assertIn("usage", self.run_script("huge").stderr)
        self.git("checkout", "--quiet", "-b", "old", "v0.1.9")
        self.commit("Without the next version")
        self.git("tag", "v0.1.10", "main")
        self.assertIn("v0.1.10 isn't part of this branch", self.run_script("patch", "old").stderr)
        self.git("tag", "--delete", "v0.1.9", "v0.1.10")
        for size in ("patch", "huge"):
            done = self.run_script(size)
            self.assertIn("no version in git", done.stderr)
            self.assertEqual((done.returncode, done.stdout), (1, ""))


class PackageTests(unittest.TestCase):
    def package(self, version, notes):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        top = Path(folder.name)
        (top / "notes").write_text(notes)
        podman = top / "podman-6.2.1-x86_64.tar.gz"
        podman.write_text("podman")
        digest = "sha256:" + "0" * 64
        done = subprocess.run([REPO / "scripts/package.sh", REPO, top / "dist"], check=False,
                              capture_output=True, text=True,
                              env={"PATH": "/usr/bin:/bin", "IMAGE": f"x@{digest}", "VERSION": version,
                                   "IMAGE_LAYERS": f"{digest}:0", "PODMAN_FILE": str(podman),
                                   "NOTES": str(top / "notes")})
        return done, top / "dist"

    def test_the_version_and_notes_reach_the_release(self):
        for version in ("0.2.0", "0.2.0-test.12"):
            done, dist = self.package(version, "- One\n- Two\n")
            self.assertEqual(done.returncode, 0, done.stderr)
            release = (dist / "release.txt").read_text()
            self.assertIn(f"version={version}\n", release)
            self.assertIn("podman=6.2.1\npodman_id=", release)
            self.assertEqual((dist / "podman-6.2.1-x86_64.tar.gz").read_text(), "podman")
            self.assertTrue(release.endswith("note=One\nnote=Two\n"), release)
            inside = subprocess.run(["tar", "-xzOf", dist / f"splitsteam-{version}.tar.gz",
                                     f"splitsteam-{version}/VERSION"], check=True, capture_output=True)
            self.assertEqual(inside.stdout.decode(), version + "\n")

    def test_mistakes(self):
        for version, notes in (("v0.2.0", "- One\n"), ("0.2", "- One\n"), ("0.2.0-rc1", "- One\n"),
                               ("0.2.0", "One\n"), ("0.2.0", "")):
            done, dist = self.package(version, notes)
            self.assertTrue(done.returncode and done.stderr)
            self.assertFalse(dist.exists())

    def test_the_source_has_no_version(self):
        self.assertFalse((REPO / "VERSION").exists())


if __name__ == "__main__":
    unittest.main()
