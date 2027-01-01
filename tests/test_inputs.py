"""splitsteam doctor --input, with pipes as pads. Real pads are a hardware test."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "lib"))

from splitsteam import inputs, paths  # noqa: E402


def device(player, kind, number=1):
    return inputs.Device(player, Path(f"/x/event{number}"), (number, 1), f"Pad {number}", kind)


def event(when, code=inputs.BTN_SOUTH, value=1, kind=inputs.EV_KEY):
    return inputs.EVENT.pack(int(when), round(when % 1 * 1e6), kind, code, value)


P1, V1 = device("p1", "physical", 1), device("p1", "virtual", 2)
P2, V2 = device("p2", "physical", 3), device("p2", "virtual", 4)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.said = []
        self.report = inputs.Report(self.said.append, ["p1", "p2"])

    def press(self, *presses):
        self.report.add([inputs.Press(when, pad, "A") for when, pad in presses])

    def result(self):
        return self.report.finish(), "\n".join(self.said)

    def test_proven(self):
        self.press((1, P1), (1.004, V1), (5, P2), (5.004, V2))
        status, said = self.result()
        self.assertEqual(status, 0)
        self.assertIn("✅", said)

    def test_press_reaches_the_other_player(self):
        self.press((1, P1), (1.004, V1), (1.006, V2), (5, P2), (5.004, V2))
        status, said = self.result()
        self.assertEqual(status, 1)
        self.assertIn("a press by p1 reached p2, through Pad 4", said)

    def test_order_of_reading_does_not_matter(self):
        self.press((1.004, V2), (1, P1))
        self.assertEqual(len(self.report.problems), 1)

    def test_pad_that_nobody_has(self):
        self.press((1, device(None, "physical", 9)), (1.004, V1))
        self.assertIn("a press by nobody reached p1", self.report.problems[0])

    def test_both_at_once_proves_nothing(self):
        self.press((1, P1), (1.001, P2), (1.004, V1), (1.005, V2))
        status, said = self.result()
        self.assertEqual((status, self.report.problems), (1, []))
        self.assertIn("isn't proof", said)

    def test_doubts(self):
        self.assertEqual(self.report.doubts(), ["p1 pressed nothing", "p2 pressed nothing"])
        self.press((1, P1), (1.004, V1), (5, P2))
        self.assertIn("Is Steam Input on", self.report.doubts()[0])
        self.press((5.004, V2))
        self.assertEqual(self.report.doubts(), [])
        self.press((9, V1))
        self.assertIn("1 presses on virtual pads had no", self.report.doubts()[0])
        self.press((20, P1), (20.01, device(None, "virtual", 9)))
        self.assertIn("Steam running on the PC", self.report.doubts()[1])

    def test_same_device_twice(self):
        self.report.check([P1, V1, P2])
        self.assertEqual(self.report.problems, [])
        for _ in range(2):  # reported once
            self.report.check([P1, P1._replace(player="p2")])
        self.assertEqual(self.report.problems, ["more than one player has Pad 1 (event1)"])


class GrabTests(unittest.TestCase):
    """With a fake kernel. Only a real controller shows that games let go of their buttons."""

    def grab(self, held, ranges, busy=False):
        done = []

        def ioctl(_fd, request, argument):
            number = request & 0xff
            if request == inputs.EVIOCGRAB:
                if busy:
                    raise OSError("busy")
                done.append("grab")
            elif number == 0x18:
                for code in held:
                    argument[code // 8] |= 1 << code % 8
            else:
                if number - 0x40 not in ranges:
                    raise OSError("no such axis")
                argument[:] = inputs.ABSINFO.pack(99, *ranges[number - 0x40], 0, 0, 0)

        def write(_fd, data):
            done.extend(each[2:] for each in inputs.EVENT.iter_unpack(data))

        with mock.patch.object(inputs.fcntl, "ioctl", ioctl), \
                mock.patch.object(inputs.os, "write", write):
            inputs.grab(3)
        return done

    def test_everything_is_let_go_of_first(self):
        stick, trigger, hat = (-32768, 32767), (0, 1023), (-1, 1)
        done = self.grab([0x130, 0x13a], {0: stick, 1: stick, 2: trigger, 3: stick, 4: stick,
                                         5: trigger, 0x10: hat, 0x11: hat})
        self.assertEqual(done, [
            (1, 0x130, 0), (1, 0x13a, 0), (3, 0, 0), (3, 1, 0), (3, 2, 0), (3, 3, 0), (3, 4, 0),
            (3, 5, 0), (3, 0x10, 0), (3, 0x11, 0), (0, 0, 0), "grab"])

    def test_the_right_stick_of_other_controllers(self):
        """Z and RZ are not the triggers if it has no RX."""
        byte = (0, 255)
        self.assertEqual(inputs.at_rest({0: byte, 1: byte, 2: byte, 5: byte, 9: byte, 10: byte}),
                         {0: 128, 1: 128, 2: 128, 5: 128, 9: 0, 10: 0})

    def test_another_program_has_it(self):
        with self.assertRaises(OSError):
            self.grab([], {}, busy=True)

    def test_the_number_is_the_right_one(self):
        """EVIOCGRAB is _IOW('E', 0x90, int)."""
        self.assertEqual(inputs.EVIOCGRAB, 1 << 30 | 4 << 16 | ord("E") << 8 | 0x90)


class DeviceTests(unittest.TestCase):
    """Links to /dev/null and /dev/zero stand in for device nodes."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        top = Path(folder.name)
        self.players, self.host, self.sys = top / "players", top / "host", top / "sys"
        for name, value in (("PLAYER_INPUT", self.players), ("HOST_INPUT", self.host),
                            ("SYS_INPUT", self.sys)):
            patch = mock.patch.object(inputs, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.host.mkdir()
        for player in paths.PLAYERS:
            (self.players / player).mkdir(parents=True)

    def plug(self, node, target, *players, keys="7cdb000000000000 0 0 0 0"):
        real = self.sys / "devices/virtual/input" / node
        if target != "/dev/null":
            real = self.sys / "devices/usb" / node
        (real / "capabilities").mkdir(parents=True)
        (real / "capabilities/key").write_text(keys)
        (real / "name").write_text(f"Name of {node}\n")
        (self.sys / node).mkdir()
        (self.sys / node / "device").symlink_to(real)
        for folder in (self.host, *(self.players / player for player in players)):
            (folder / node).symlink_to(target)

    def test_find_devices(self):
        self.plug("event1", "/dev/null", "p1")
        self.plug("event2", "/dev/zero", "p2")
        self.plug("event3", "/dev/full")
        self.plug("event4", "/dev/random", keys="ffff 0")  # a keyboard
        self.plug("event5", "/dev/urandom", keys=" ".join(["ffffffffffffffff"] * 12))  # and one
        # that claims to have every button, like Sunshine's
        found = [(pad.player, pad.name, pad.kind) for pad in inputs.find_devices()]
        self.assertEqual(found, [("p1", "Name of event1", "virtual"),
                                 ("p2", "Name of event2", "physical"),
                                 (None, "Name of event3", "physical")])
        self.assertEqual(inputs.shared(inputs.find_devices()), [])

    def test_shared(self):
        self.plug("event1", "/dev/null", "p1", "p2")
        self.assertEqual(len(inputs.shared(inputs.find_devices())), 2)

    def test_same_format_inside_and_outside(self):
        self.plug("event1", "/dev/null", "p1")
        line = subprocess.run(["stat", "-c", "%n %t:%T", "/dev/null"],
                              check=True, capture_output=True, text=True).stdout
        self.assertEqual(inputs.given_to("p1"),
                         [line.strip().replace("/dev/null", "/dev/input/event1")])

    def test_containers(self):
        self.plug("event1", "/dev/null", "p1")
        said = []
        report = inputs.Report(said.append, ["p1", "p2"])
        views = {"p1": ["/dev/input/event1 1:3"], "p2": []}
        with mock.patch.object(inputs, "seen_inside", views.get), mock.patch("time.sleep"):
            inputs.check_containers(report, said.append)
            self.assertEqual(report.problems, [])
            views["p2"] = ["/dev/hidraw0 f1:0"]
            inputs.check_containers(report, said.append)
            self.assertIn("p2's container doesn't see exactly", report.problems[0])
            views["p1"] = None
            inputs.check_containers(report, said.append)
            self.assertIn("Can't look inside p1", "\n".join(said))


class MonitorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.said, self.found = [], []
        self.report = inputs.Report(self.said.append, ["p1", "p2"])
        self.monitor = inputs.Monitor(self.report, self.said.append)
        self.addCleanup(self.monitor.close)
        patch = mock.patch.object(inputs, "find_devices", lambda: list(self.found))
        patch.start()
        self.addCleanup(patch.stop)
        self.pads = {}
        for pad in (P1, V1):
            path = Path(folder.name, pad.path.name)
            os.mkfifo(path)
            self.pads[pad] = pad._replace(path=path)

    def write(self, pad, data):
        with open(self.pads[pad].path, "wb", buffering=0) as file:
            file.write(data)

    def test_presses(self):
        self.found = list(self.pads.values())
        self.monitor.scan()
        self.monitor.scan()
        self.write(V1, event(1.004))
        self.write(P1, event(1) + event(1.1, value=0) + event(1.2, 0, 300, inputs.EV_ABS)
                   + event(2, inputs.HAT_X, -1, inputs.EV_ABS) + event(3, 0x2c0))
        self.monitor.read(1)
        self.assertEqual([line.split()[:2] for line in self.said],
                         [["p1", "has"], ["p1", "has"], ["p1", "A"], ["p1", "A"],
                          ["p1", "left"], ["p1", "button"]])
        self.assertEqual(self.report.proven, {"p1"})

    def test_reconnect(self):
        self.found = [self.pads[P1]]
        self.monitor.scan()
        self.found = [self.pads[P1]._replace(file=(1, 2))]
        self.monitor.scan()
        self.assertEqual([line.split()[1] for line in self.said], ["has", "lost", "has"])
        self.assertEqual(len(self.monitor.open), 1)

    def test_unplugged_while_reading(self):
        self.found = [self.pads[P1]]
        self.monitor.scan()
        self.write(P1, event(1))
        with mock.patch("os.read", side_effect=OSError(19, "No such device")):
            self.monitor.read(1)
        self.assertEqual(self.monitor.open, {})

    def test_unreadable(self):
        self.found = [self.pads[P1]._replace(path=Path("/nonexistent"))]
        for scans, warnings in ((1, 0), (2, 1), (2, 1)):
            for _ in range(scans):
                self.monitor.scan()
            self.assertEqual(sum("Can't read" in line for line in self.said), warnings)


class WatchTests(unittest.TestCase):
    def test_needs_a_session(self):
        with mock.patch.object(inputs, "playing", return_value=None), \
                self.assertRaisesRegex(paths.Problem, "splitsteam play first"):
            inputs.watch(print)

    def test_result_after_ctrl_c_and_after_the_session(self):
        with tempfile.TemporaryDirectory() as folder:
            for here, scan in ((Path(folder), KeyboardInterrupt), (Path("/nonexistent"), None)):
                said = []
                with mock.patch.object(inputs, "playing", return_value=["p1", "p2"]), \
                        mock.patch.object(inputs, "PLAYER_INPUT", here), \
                        mock.patch.object(inputs, "check_containers") as look, \
                        mock.patch.object(inputs.Monitor, "scan", side_effect=scan):
                    self.assertEqual(inputs.watch(said.append), 1)
                self.assertIn("p1 pressed nothing", said[-2])
                self.assertEqual(look.call_count, 2 if scan else 1)


if __name__ == "__main__":
    unittest.main()
