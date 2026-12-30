"""The services in container/, on a real bus, with the messages that Steam sends."""
import ctypes.util
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import session  # noqa: E402

TOOLS = ("dbus-daemon", "dbus-monitor", "dbus-send")


@unittest.skipUnless(all(map(shutil.which, TOOLS)), "needs D-Bus")
@unittest.skipUnless(ctypes.util.find_library("gio-2.0"), "needs GLib")
class SystemBusTests(unittest.TestCase):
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
        self.note = self.top / session.RESTART_NOTE
        self.environ = {**os.environ, "HOME": str(self.top), "PATH": f"{self.top}:{os.environ['PATH']}",
                        "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={self.bus}",
                        "SPLITSTEAM_QUIT_SECONDS": "0.3"}
        # Its own process group, to stop whatever it leaves running.
        self.script = subprocess.Popen(
            [REPO / "container/system-bus.sh", config], env=self.environ,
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

    def ask(self, name, path, method, *arguments):
        return subprocess.run(
            ["dbus-send", "--system", "--print-reply", f"--dest={name}", path, method, *arguments],
            env=self.environ, check=False, capture_output=True, text=True, timeout=10)

    def send(self, member, *arguments):
        return self.ask("org.freedesktop.login1", "/org/freedesktop/login1",
                        f"org.freedesktop.login1.Manager.{member}", *arguments)

    def wait_for(self, *calls):
        for _ in range(50):
            if self.calls.read_text().splitlines() == list(calls):
                return
            time.sleep(0.1)
        self.assertEqual(self.calls.read_text().splitlines(), list(calls))

    def test_shut_down(self):
        self.send("PowerOff", "boolean:true")
        self.wait_for("steam -shutdown", "pkill -TERM -x gamescope(-wl)?")
        self.assertFalse(self.note.exists())
        self.assertTrue((self.top / session.CLOSING_NOTE).exists())

    def test_restart(self):
        self.send("Reboot", "boolean:true")
        self.wait_for("steam -shutdown", "pkill -TERM -x gamescope(-wl)?")
        self.assertTrue(self.note.exists())
        self.assertFalse((self.top / session.CLOSING_NOTE).exists())

    def test_everything_else_is_ignored(self):
        self.assertIn("ServiceUnknown", self.send("CanPowerOff").stderr)
        self.send("Suspend", "boolean:true")
        time.sleep(0.5)
        self.assertEqual(self.calls.read_text(), "")

    def test_online(self):
        name, root = "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager"

        def get(path, interface, key):
            return self.ask(name, path, "org.freedesktop.DBus.Properties.Get",
                            f"string:{interface}", f"string:{key}").stdout

        self.assertIn("uint32 70", get(root, name, "State"))
        self.assertIn("uint32 4", get(root, name, "Connectivity"))
        self.assertIn("ActiveConnection/1", get(root, name, "PrimaryConnection"))
        self.assertIn("uint32 100", get(f"{root}/Devices/1", f"{name}.Device", "State"))
        everything = self.ask(name, "/org/freedesktop",
                              "org.freedesktop.DBus.ObjectManager.GetManagedObjects").stdout
        self.assertEqual(everything.count("object path \"/org/freedesktop/NetworkManager/Devices/1\""),
                         4)  # itself, and in Devices, AllDevices and the connection
        refused = self.ask(name, root, f"{name}.Enable", "boolean:false")
        self.assertIn("UnknownMethod", refused.stderr)
        self.assertEqual(refused.returncode, 1)


if __name__ == "__main__":
    unittest.main()
