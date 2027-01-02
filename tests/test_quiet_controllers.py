"""What Steam gets from a raw file in the menu. Builds the library, so it needs gcc."""
import ctypes
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PS4, PS5, STEAM = (0x054C, 0x09CC), (0x054C, 0x0CE6), (0x28DE, 0x1304)
BUSY = bytes(range(1, 65)) + bytes(range(1, 15))  # no byte is at rest


class QuietTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["gcc", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", f"{folder}/quiet.so",
                            REPO / "container/quiet-controllers.c"], check=True)
            cls.library = ctypes.CDLL(f"{folder}/quiet.so")

    def quiet(self, device, kind, size):
        """Returns the report, and where it's different from before."""
        before = bytes([kind]) + BUSY[1:size]
        data = ctypes.create_string_buffer(before, size)
        self.assertEqual(self.library.quiet_report(*device, data, ctypes.c_size_t(size)), 1)
        return data.raw, {at for at in range(size) if data.raw[at] != before[at]}

    def test_ps5(self):
        for kind, size, start in ((0x01, 64, 1), (0x31, 78, 2)):
            data, _ = self.quiet(PS5, kind, size)
            body = data[start:]
            self.assertEqual(body[:6], b"\x80\x80\x80\x80\0\0")
            self.assertEqual(body[7:11], b"\x08\0\0\0")
            self.assertEqual(struct.unpack("<6h", body[15:27]), (0, 0, 0, 0, 8192, 0))
            self.assertTrue(body[32] & body[36] & 0x80, "no finger")
            # The counter, the clock and the battery go on, or Steam drops it.
            for first, last in ((6, 7), (27, 32), (52, 54)):
                self.assertEqual(body[first:last], BUSY[start + first:start + last])

    def test_ps4(self):
        for kind, size, start, touches in ((0x01, 64, 1, 3), (0x11, 78, 3, 4)):
            data, _ = self.quiet(PS4, kind, size)
            body = data[start:]
            self.assertEqual(body[:6] + body[7:9], b"\x80\x80\x80\x80\x08\0\0\0")
            self.assertEqual(body[6], BUSY[start + 6] & 0xFC, "a counter")
            self.assertEqual(struct.unpack("<6h", body[12:24]), (0, 0, 0, 0, 8192, 0))
            self.assertEqual(body[9:11], BUSY[start + 9:start + 11], "the clock")
            for touch in range(touches):
                self.assertTrue(body[34 + 9 * touch] & body[38 + 9 * touch] & 0x80)

    def test_short_reports(self):
        for device in (PS4, PS5):
            data, changed = self.quiet(device, 0x01, 10)
            self.assertEqual(data[1:7] + data[8:], b"\x80\x80\x80\x80\x08\0\0\0")
            self.assertLessEqual(changed, set(range(1, 10)))

    def test_checksum(self):
        """As Linux checks it in hid-playstation.c."""
        for device, kind in ((PS4, 0x11), (PS5, 0x31)):
            data, _ = self.quiet(device, kind, 78)
            self.assertEqual(struct.unpack("<I", data[-4:])[0], zlib.crc32(b"\xa1" + data[:-4]))

    def test_steam_controller(self):
        for kind, size, clocks in ((0x42, 54, range(30, 34)), (0x45, 46, range(30, 34)),
                                   (0x47, 46, (18, 19, 32, 33))):
            data, changed = self.quiet(STEAM, kind, size)
            self.assertEqual(data[2:18], bytes(16), "buttons, triggers and sticks")
            self.assertEqual(struct.unpack("<6h", data[34:46]), (0, 0, 16384, 0, 0, 0))
            self.assertEqual(changed, set(range(2, 46)) - set(clocks))
        self.assertEqual(self.quiet(STEAM, 0x43, 15)[1], set(), "the battery")

    def test_unknown(self):
        data = ctypes.create_string_buffer(BUSY[:64], 64)
        self.assertEqual(self.library.quiet_report(0x057E, 0x2009, data, ctypes.c_size_t(64)), 0)
        self.assertEqual(data.raw, BUSY[:64])


if __name__ == "__main__":
    unittest.main()
