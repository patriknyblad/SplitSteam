"""container/power-menu.sh on a real bus, with the message that Steam sends."""
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOLS = ("dbus-daemon", "dbus-monitor", "dbus-send")


@unittest.skipUnless(all(map(shutil.which, TOOLS)), "needs D-Bus")
class PowerMenuTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.bus, self.calls = self.top / "bus", self.top / "calls"
        self.calls.touch()
        for name in ("steam", "pkill"):
            stub = self.top / name
            stub.write_text(f'#!/bin/bash\necho "{name} $*" >> "{self.calls}"\n')
            stub.chmod(0o755)
        config = self.top / "bus.conf"
        text = (REPO / "container/system-bus.conf").read_text()
        config.write_text(text.replace("/run/dbus/system_bus_socket", str(self.bus)))
        self.environ = {**os.environ, "PATH": f"{self.top}:{os.environ['PATH']}",
                        "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={self.bus}"}
        # Its own process group, to stop whatever it leaves running.
        self.script = subprocess.Popen(
            [REPO / "container/power-menu.sh", config, "0.3"], env=self.environ,
            start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop)
        self.assertEqual(self.script.wait(10), 0)
        self.assertTrue(self.bus.exists(), "it must be ready before Steam starts")
        time.sleep(0.5)  # the listener connects

    def stop(self):
        try:
            os.killpg(self.script.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        subprocess.run(["pkill", "-f", f"dbus-daemon --config-file={self.top}"], check=False)

    def send(self, member, *arguments):
        return subprocess.run(
            ["dbus-send", "--system", "--print-reply", "--dest=org.freedesktop.login1",
             "/org/freedesktop/login1", f"org.freedesktop.login1.Manager.{member}", *arguments],
            env=self.environ, check=False, capture_output=True, text=True, timeout=10)

    def wait_for(self, *calls):
        for _ in range(50):
            if self.calls.read_text().splitlines() == list(calls):
                return
            time.sleep(0.1)
        self.assertEqual(self.calls.read_text().splitlines(), list(calls))

    def test_shut_down(self):
        self.send("PowerOff", "boolean:true")
        self.wait_for("steam -shutdown", "pkill -TERM -x gamescope(-wl)?")

    def test_restart(self):
        self.send("Reboot", "boolean:true")
        self.wait_for("steam -shutdown", "pkill -TERM -x gamescope(-wl)?")

    def test_everything_else_is_ignored(self):
        self.assertIn("ServiceUnknown", self.send("CanPowerOff").stderr)
        self.send("Suspend", "boolean:true")
        time.sleep(0.5)
        self.assertEqual(self.calls.read_text(), "")


if __name__ == "__main__":
    unittest.main()
