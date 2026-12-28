"""scripts/image.sh against a fake registry: a folder with a manifest per tag."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

SKOPEO = '''#!/bin/bash
[[ ! -e $FAKE/offline ]] || { echo "connection refused" >&2; exit 1; }
tag=${!#}; tag=$FAKE/registry/${tag##*:}
[[ -e $tag ]] || { echo "reading manifest: manifest unknown" >&2; exit 1; }
cat "$tag"
'''
# A built image has the layers of its base, plus one of its own.
PODMAN = '''#!/bin/bash
echo "$1 ${!#}" | sed 's/ .*:/ /' >> "$FAKE/calls"
own="{\\"digest\\": \\"sha256:$(printf '%064d' $RANDOM$RANDOM)\\", \\"size\\": 5}"
if [[ $1 == build ]]; then
    base=""
    for argument; do [[ $argument != BASE=* ]] || base=${argument##*sha256:}; done
    for tag in "$FAKE"/registry/*; do
        [[ -z $base || $(sha256sum < "$tag") != "$base"* ]] || own="$(jq -c '.layers[]' "$tag" | paste -sd,), $own"
    done
    echo "{\\"layers\\": [$own]}" > "$FAKE/built"
else
    cp "$FAKE/built" "$FAKE/registry/${2##*:}"
fi
'''


class ImageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.repo, stubs = self.top / "repo", self.top / "bin"
        shutil.copytree(REPO / "container", self.repo / "container")
        (self.repo / "scripts").mkdir()
        shutil.copy(REPO / "scripts/image.sh", self.repo / "scripts")
        (self.top / "registry").mkdir()
        stubs.mkdir()
        for name, text in (("skopeo", SKOPEO), ("podman", PODMAN)):
            (stubs / name).write_text(text)
            (stubs / name).chmod(0o755)
        self.environ = {**os.environ, "FAKE": str(self.top), "PATH": f"{stubs}:{os.environ['PATH']}",
                        "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
        self.git("init", "-q")
        self.commit()

    def git(self, *arguments):
        subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *arguments],
                       cwd=self.repo, env=self.environ, check=True, capture_output=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def change(self, name):
        with open(self.repo / name, "a") as file:
            file.write("# changed\n")

    def publish(self, status=0):
        """Returns what was printed, and which folders were built."""
        calls = self.top / "calls"
        calls.write_text("")
        done = subprocess.run([self.repo / "scripts/image.sh", "ghcr.io/x/y"], env=self.environ,
                              check=False, capture_output=True, text=True)
        self.assertEqual(done.returncode, status, done.stderr)
        return done.stdout, [line.split()[1] for line in calls.read_text().splitlines()
                             if line.startswith("build ")]

    def test_only_what_changed(self):
        first, built = self.publish()
        self.assertEqual(built, ["container/base", "container"])
        self.assertRegex(first, r"\AIMAGE=ghcr.io/x/y@sha256:[0-9a-f]{64}\n"
                                r"IMAGE_LAYERS=sha256:[0-9a-f]{64}:5,sha256:[0-9a-f]{64}:5\n\Z")

        (self.repo / "README.md").write_text("not in the image")
        self.commit()
        self.assertEqual(self.publish(), (first, []))

        self.change("container/entrypoint.sh")
        self.commit()
        second, built = self.publish()
        self.assertEqual(built, ["container"])
        big = first.split("IMAGE_LAYERS=")[1].split(",")[0]
        self.assertIn(f"IMAGE_LAYERS={big},", second)
        self.assertNotEqual(first, second)

        self.change("container/base/Containerfile")
        self.commit()
        third, built = self.publish()
        self.assertEqual(built, ["container/base", "container"])
        self.assertNotIn(big, third)

    def test_trouble_never_causes_a_rebuild(self):
        (self.top / "offline").touch()
        self.assertEqual(self.publish(status=1), ("", []))

    def test_uncommitted_changes(self):
        self.change("container/entrypoint.sh")
        self.assertEqual(self.publish(status=1), ("", []))


if __name__ == "__main__":
    unittest.main()
