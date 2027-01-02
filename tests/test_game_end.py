"""Steam must notice that SplitSteam has ended."""
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import game_end  # noqa: E402

# As Steam does it: whatever we leave running then belongs to this process, which waits for it.
REAPER = """
import ctypes, os, sys
ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)  # PR_SET_CHILD_SUBREAPER
if not os.fork():
    os.execvp("sh", sys.argv[sys.argv.index("--") + 1:])
while True:
    try:
        os.wait()
    except ChildProcessError:
        break
"""


class Tests(unittest.TestCase):
    def play(self, before):
        code = f"import subprocess; {before}; from splitsteam import game_end; game_end.report(print)"
        return subprocess.run(
            [sys.executable, "-c", REAPER, "SteamLaunch", "AppId=5", "--",
             "sh", "-c", '"$@"; exit $?', "sh", sys.executable, "-c", code],
            env={**os.environ, "PYTHONPATH": str(REPO / "lib"), "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True, text=True, check=True, timeout=30).stdout

    def test_says_what_steam_waits_for(self):
        leave = "subprocess.run(['sh', '-c', 'sleep {} >/dev/null 2>&1 &'])"
        self.assertEqual(self.play("pass"), "")
        self.assertEqual(self.play(leave.format(0.5)), "")  # it only needed a moment
        self.assertRegex(self.play(leave.format(4)), r"^   ⚠️  Steam still waits for: sleep \(\d+\)$")

    def test_without_steam(self):
        said = mock.Mock()
        with mock.patch.object(game_end, "reaper", return_value=None):
            game_end.report(said)
        said.assert_not_called()

    def test_podman_starts_outside_of_the_game(self):
        with mock.patch.object(game_end.paths, "podman_program", return_value="/usr/bin/podman"), \
                mock.patch.object(game_end.subprocess, "run") as run:
            game_end.start_podman()
            command = run.call_args[0][0]
            self.assertEqual((command[0], command[-3:]),
                             ("systemd-run", ["/usr/bin/podman", "unshare", "true"]))
            run.side_effect = FileNotFoundError  # then it's as before
            game_end.start_podman()


if __name__ == "__main__":
    unittest.main()
