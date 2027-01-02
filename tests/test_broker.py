"""Broker logic, with fake hardware. Isolation on a real PC is Phase 2."""
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("broker", REPO / "broker/broker.py")
broker = importlib.util.module_from_spec(spec)
sys.modules["broker"] = broker
sys.dont_write_bytecode = True
spec.loader.exec_module(broker)

Pad = broker.Pad
BUTTON = broker.EVENT.pack(0, 0, broker.EV_KEY, broker.BTN_SOUTH, 1)
STICK = broker.EVENT.pack(0, 0, 3, 0, 1)


class FakeHardware:
    """Pads as pipes, player directories as dictionaries."""

    def __init__(self):
        self.pads, self.virtual, self.numbers, self.raw = [], {}, {}, {}
        self.pointers, self.taken = {}, []
        self.pipes = {}
        self.dirs = None
        self.added = []
        self.can_be_quiet = lambda path, place: False
        self.modes, self.revoked, self.replugged = {}, [], []
        self.pressed, self.steam_pressed = broker.pressed, broker.steam_pressed

    def plug(self, pad, number):
        self.pads.append(pad)
        self.numbers[pad.path] = {f"event{number}": (13, 64 + number)}
        self.modes[f"event{number}"] = 0o660

    def unplug(self, pad):
        self.pads.remove(pad)

    def send(self, pad, data=BUTTON):
        os.write(self.pipes[pad.path], data)

    def physical_pads(self):
        return list(self.pads)

    def virtual_pads(self, uid):
        return dict(self.virtual)

    def nodes_of(self, path):
        return self.numbers.get(path, {})

    def pointer_nodes(self, path):
        return self.pointers.get(path, [])

    def raw_nodes(self, path):
        return self.raw.get(path, {})

    def read(self, path):
        return "Virtual pad"

    def open_events(self, path):
        reader, writer = os.pipe2(os.O_NONBLOCK)
        if path in self.pipes:
            os.close(self.pipes[path])
        self.pipes[path] = writer
        return [reader]

    def reset_dirs(self):
        self.dirs = {place: {} for place in broker.PLAYERS + broker.PADS}

    def remove_dirs(self):
        self.dirs = None

    def set_quiet(self, place, on):
        self.quiet = on

    def add_node(self, player, name, numbers, uid, gid):
        assert not any(name in nodes for nodes in self.dirs.values()), "node in two places"
        self.dirs[player][name] = numbers
        self.added.append(name)

    def host_nodes(self, path):
        return list(self.nodes_of(path))

    def hide(self, node):
        mode = self.modes.get(node, 0o600)
        self.modes[node] = 0o600
        return (1, mode) if mode != 0o600 else None

    def show(self, node, number, mode):
        self.modes[node] = mode

    def revoke(self, nodes, uid, program="steam"):
        if program:
            self.revoked += nodes
        else:
            self.taken += nodes

    def replug(self, paths):
        self.replugged += sorted(paths)

    def remove_nodes(self, nodes, uid):
        for player, name in nodes:
            del self.dirs[player][name]


def pad(number, uniq="", phys=""):
    return Pad(Path(f"/sys/devices/usb/input/input{number}"), f"Pad {number}", uniq, phys)


class SysfsTests(unittest.TestCase):
    def test_has_key(self):
        # An Xbox pad's real bitmap, and a keyboard's.
        self.assertTrue(broker.has_key("7cdb000000000000 0 0 0 0", broker.BTN_SOUTH))
        self.assertFalse(broker.has_key("ffffffffffffffff fffffffffffffffe", broker.BTN_SOUTH))
        self.assertFalse(broker.has_key("", broker.BTN_SOUTH))

    def test_bluetooth_is_not_uinput(self):
        self.assertTrue(broker.is_uinput("/sys/devices/virtual/input/input30"))
        self.assertFalse(broker.is_uinput("/sys/devices/virtual/misc/uhid/0005:1/input/input31"))

    def test_player_from_environ(self):
        parse = broker.player_from_environ
        self.assertEqual(parse(b"A=1\0SPLITSTEAM_PLAYER=p2\0"), "p2")
        self.assertIsNone(parse(b"SPLITSTEAM_PLAYER=../etc\0"))
        self.assertIsNone(parse(b"XSPLITSTEAM_PLAYER=p1\0"))

    def test_copy_fd(self):
        """pidfd_getfd really copies a descriptor out of another process."""
        ready, ready_child = os.pipe()
        done_child, done = os.pipe()
        with tempfile.TemporaryFile() as file:
            file.write(b"hello")
            file.flush()
            pid = os.fork()
            if pid == 0:
                os.write(ready_child, b"x")
                os.read(done_child, 1)
                os._exit(0)
            try:
                os.read(ready, 1)
                copy = broker.copy_fd(pid, file.fileno())
                self.assertEqual(os.pread(copy, 5, 0), b"hello")
                os.close(copy)
            finally:
                os.write(done, b"x")
                os.waitpid(pid, 0)
                for fd in (ready, ready_child, done, done_child):
                    os.close(fd)


class SteamControllerTests(unittest.TestCase):
    """A folder like /sys, with what a real one has."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        (self.top / "class").mkdir()
        patch = mock.patch.object(broker, "SYS_RAW", self.top / "class")
        patch.start()
        self.addCleanup(patch.stop)

    def device(self, path, raw=None, events=(), phys=""):
        device = self.top / path
        device.mkdir(parents=True)
        (device / "uevent").write_text(f"HID_NAME=Valve\nHID_PHYS={phys}\nHID_UNIQ=FX\n")
        for number in events:
            event = device / f"input/input{number}/event{number}"
            event.mkdir(parents=True)
            (event / "dev").write_text(f"13:{number}")
        if raw is not None:
            (device / f"hidraw/hidraw{raw}").mkdir(parents=True)
            (device / f"hidraw/hidraw{raw}/dev").write_text(f"243:{raw}")
            (device / f"hidraw/hidraw{raw}/device").symlink_to(device)
            (self.top / f"class/hidraw{raw}").symlink_to(device / f"hidraw/hidraw{raw}")
        return device

    def interface(self, number):
        folder = self.top / f"5-1:1.{number}"
        folder.mkdir()
        (folder / "bInterfaceNumber").write_text(f"0{number}\n")

    def puck(self):
        for number in (2, 3, 6):
            self.interface(number)
        self.device("5-1:1.6/0003:28DE:1304.0005", raw=4)  # the puck itself
        return [self.device("5-1:1.2/0003:28DE:1304.0001", events=[3], phys="usb-1/input2"),
                self.device("5-1:1.2/0003:28DE:1304.0007", raw=0),
                self.device("5-1:1.3/0003:28DE:1304.0002", events=[5, 9], phys="usb-1/input3"),
                self.device("5-1:1.3/0003:28DE:1304.000B", raw=7)]

    def test_puck(self):
        """From a real PC with Linux 7.3: a second device has the raw file."""
        one, _, two, _ = self.puck()
        self.device("0005:054C:0CE6.0010", raw=9)
        self.assertEqual({path: raw.name for path, raw in broker.steam_controllers().items()},
                         {one: "hidraw0", two: "hidraw7"})
        with mock.patch.object(broker, "SYS_INPUT", self.top / "none"):
            self.assertEqual(sorted(broker.physical_pads()), [
                Pad(one, "Steam Controller", "FX", "usb-1/input2"),
                Pad(two, "Steam Controller", "FX", "usb-1/input3")])
        self.assertEqual(broker.raw_nodes(two), {"hidraw7": (243, 7)})
        self.assertEqual(sorted(broker.host_nodes(two)),
                         [Path("/dev/hidraw7"), Path("/dev/input/event5"), Path("/dev/input/event9")])
        self.assertEqual(len(broker.pointer_nodes(two)), 2)

    def test_its_gamepad_is_not_another_controller(self):
        """Linux makes one as soon as no program has the raw file open."""
        one, *_ = self.puck()
        pad = one / "input/input8"
        (pad / "capabilities").mkdir(parents=True)
        (pad / "capabilities/key").write_text("7fdb000000000000 0 0 0 0")
        (self.top / "inputs/event8").mkdir(parents=True)
        (self.top / "inputs/event8/device").symlink_to(pad)
        with mock.patch.object(broker, "SYS_INPUT", self.top / "inputs"):
            self.assertEqual(len(broker.physical_pads()), 2)

    def test_who_has_it_open(self):
        device = self.device("uhid/0003:28DE:1302.0001", raw=1, events=[4])
        (self.top / "p1").mkdir()
        file, library = self.top / "p1/hidraw1", self.top / "quiet-controllers.so"
        file.touch()
        source = REPO / "container/quiet-controllers.c"
        subprocess.run(["gcc", "-shared", "-fPIC", "-o", library, source], check=True)
        here = os.readlink("/proc/self/ns/user")

        def check(library=None, inside=True):
            environ = {**os.environ, **({"LD_PRELOAD": str(library)} if library else {})}
            with open(file, "rb") as opened, subprocess.Popen(
                    ["sh", "-c", "echo; read x"], env=environ, pass_fds=[opened.fileno()],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE) as program:
                program.stdout.readline()
                real = os.readlink

                def readlink(path):
                    return ("another" if inside and str(path) == f"/proc/{program.pid}/ns/user"
                            else here if str(path).endswith("ns/user") else real(path))
                with mock.patch.object(broker, "ROOT", self.top), \
                        mock.patch.object(broker.os, "readlink", readlink):
                    return broker.can_be_quiet(device, "p1")
        self.assertTrue(check(inside=False), "the menu itself")
        self.assertFalse(check())
        self.assertTrue(check(library))
        other = self.device("uhid/0005:057E:2009.0001", raw=2, events=[5])
        self.assertFalse(broker.can_be_quiet(other / "input/input5", "p1"), "the library can't do it")

    def test_older_linux(self):
        device = self.device("uhid/0003:28DE:1302.0001", raw=1, events=[4])
        self.assertEqual(broker.raw_nodes(device), {"hidraw1": (243, 1)})

    def test_bluetooth(self):
        one = self.device("uhid/0005:28DE:1303.0001", events=[4])
        self.device("uhid/0005:28DE:1303.0002", raw=1)
        self.assertEqual(list(broker.steam_controllers()), [one])
        self.device("uhid/0005:28DE:1303.0003", events=[5])
        self.device("uhid/0005:28DE:1303.0004", raw=2)
        self.assertEqual(broker.steam_controllers(), {}, "a guess could mix up the players")

    def test_pressed(self):
        reader, writer = os.pipe2(os.O_NONBLOCK)
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)

        def send(*buttons, before):
            for each in buttons:
                os.write(writer, (b"\x42\0" + each.to_bytes(4, "little")).ljust(64, b"\0"))
            return broker.steam_pressed(reader, before)
        self.assertEqual(send(before=None), (False, None))
        self.assertEqual(send(1, 1, before=None), (False, 1), "held since before")
        self.assertEqual(send(0, 1, before=1), (True, 1))
        self.assertEqual(send(1, before=1), (False, 1))
        self.assertEqual(send(1 << 20, 1 << 29, before=0), (False, 0), "only touched")


class MatchTests(unittest.TestCase):
    def match(self, owners, *pads):
        return {path.name: player
                for path, player in broker.match_owners(owners, list(pads)).items()}

    def test_same_port(self):
        self.assertEqual(self.match({"p1": pad(1, phys="usb-1")}, pad(9, phys="usb-1")),
                         {"input9": "p1"})

    def test_serial_follows_to_another_port(self):
        self.assertEqual(self.match({"p1": pad(1, "AA", "usb-1")}, pad(9, "AA", "usb-2")),
                         {"input9": "p1"})

    def test_bluetooth_shares_phys(self):
        owners = {"p1": pad(1, "AA", "host"), "p2": pad(2, "BB", "host")}
        self.assertEqual(self.match(owners, pad(8, "BB", "host"), pad(9, "AA", "host")),
                         {"input8": "p2", "input9": "p1"})

    def test_identical_serials_stay_apart(self):
        owners = {"p1": pad(1, "0", "usb-1"), "p2": pad(2, "0", "usb-2")}
        self.assertEqual(self.match(owners, pad(2, "0", "usb-2"), pad(1, "0", "usb-1")),
                         {"input1": "p1", "input2": "p2"})
        # Both moved: guessing could swap the players, so match neither.
        self.assertEqual(self.match(owners, pad(8, "0", "usb-3"), pad(9, "0", "usb-4")), {})

    def test_unknown_pad_and_no_identity(self):
        owners = {"p1": pad(1)}
        self.assertEqual(self.match(owners, pad(1)), {"input1": "p1"})
        self.assertEqual(self.match(owners, pad(2)), {})


class CommandTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(broker.parse_command(b'{"cmd":"start"}'), ("start", []))
        self.assertEqual(broker.parse_command(b'{"cmd":"raw","on":true}'), ("raw", [True]))
        self.assertEqual(broker.parse_command(b'{"cmd":"assign","pad":16,"player":"p8"}'),
                         ("assign", [16, "p8"]))
        self.assertEqual(broker.parse_command(b'{"cmd":"assign","pad":1,"player":null}'),
                         ("assign", [1, None]))
        self.assertEqual(broker.parse_command(b'{"cmd":"listen","on":false}'), ("listen", [False]))

    def test_invalid(self):
        for line in (b"", b"[]", b"1", b"\xff", b'{"cmd":"run"}', b'{"cmd":["start"]}',
                     b'{"cmd":"assign"}', b'{"cmd":"assign","pad":1,"player":"p9"}',
                     b'{"cmd":"assign","pad":1,"player":["p1"]}', b'{"cmd":"assign","player":"p1"}',
                     b'{"cmd":"assign","pad":true,"player":"p1"}', b'{"cmd":"release","pad":"1"}',
                     b'{"cmd":"listen"}', b'{"cmd":"listen","on":1}',
                     b'{"cmd":"release","pad":1,"player":"p1"}',
                     b'{"cmd":"start","path":"/etc"}', b'{"cmd":"raw","on":1}', b'{"cmd":"raw"}', b"[" * 900):
            with self.subTest(line=line), self.assertRaises(broker.ProtocolError):
                broker.parse_command(line)


class HideTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dev = Path(folder.name)
        self.node = self.dev / "event7"
        self.node.touch()
        self.node.chmod(0o660)

    def mode(self):
        return self.node.stat().st_mode & 0o777

    def test_hide_and_show(self):
        before = broker.hide(self.node)
        self.assertEqual(self.mode(), 0o600)
        self.assertIsNone(broker.hide(self.node))
        broker.show(self.node, *before)
        self.assertEqual(self.mode(), 0o660)

    def test_replaced_or_missing_file_is_left_alone(self):
        number, mode = broker.hide(self.node)
        broker.show(self.node, number + 1, mode)
        self.assertEqual(self.mode(), 0o600)
        self.node.unlink()
        broker.show(self.node, number, mode)
        self.assertIsNone(broker.hide(self.node))

    def replugged(self, sleep):
        """Replug a fake DualSense with two input devices, and an unplugged pad."""
        driver = self.dev / "drivers/playstation"
        driver.mkdir(parents=True)
        for action in ("bind", "unbind"):
            (driver / action).touch()
        device = self.dev / "0005:054C:0CE6.0014"
        for name in ("input9", "input10"):
            (device / "input" / name).mkdir(parents=True)
        (device / "driver").symlink_to(driver)
        calls = []
        real = broker.tell_driver

        def tell(*call):
            calls.append(call[1:])
            real(*call)

        with mock.patch.object(broker, "tell_driver", tell), \
                mock.patch.object(broker.time, "sleep", sleep):
            try:
                broker.replug([device / "input/input9", device / "input/input10",
                               self.dev / "gone/input/input3"])
            finally:
                self.assertEqual(calls, [("unbind", device.name), ("bind", device.name)])
                self.assertEqual((driver / "bind").read_text(), device.name)

    def test_replug(self):
        self.replugged(mock.Mock())

    def test_replug_finishes_when_told_to_stop(self):
        with self.assertRaises(SystemExit):
            self.replugged(mock.Mock(side_effect=SystemExit))

    def test_hidraw_of_a_physical_pad(self):
        pad = self.dev / "0003:054C/input/input9"
        (pad / "event7").mkdir(parents=True)
        (pad / "event7/dev").write_text("13:71")
        (self.dev / "0003:054C/hidraw/hidraw4").mkdir(parents=True)
        self.assertEqual(broker.host_nodes(pad),
                         [Path("/dev/input/event7"), Path("/dev/hidraw4")])
        (self.dev / "0003:054C/hidraw/hidraw4/dev").write_text("243:4\n")
        self.assertEqual(broker.raw_nodes(pad), {"hidraw4": (243, 4)})
        self.assertEqual(broker.raw_nodes(Path("/sys/devices/virtual/input/input9")), {})

    def test_only_the_touchpad_moves_the_pointer(self):
        inputs = self.dev / "0003:054C/input"
        # From a PS5 controller: buttons, touchpad, motion sensors.
        for number, keys in ((9, "7fdb000000000000 0 0 0 0"), (10, "2420 10000 0 0 0 0"), (11, "0")):
            (inputs / f"input{number}/event{number}").mkdir(parents=True)
            (inputs / f"input{number}/event{number}/dev").write_text(f"13:{number}")
            (inputs / f"input{number}/capabilities").mkdir()
            (inputs / f"input{number}/capabilities/key").write_text(keys)
        self.assertEqual(broker.pointer_nodes(inputs / "input9"), [Path("/dev/input/event10")])

    def revoked(self, action, *programs):
        """Do it while these (name, open file) programs run. Returns what lost its file."""
        calls = []

        def ioctl(fd, request, argument):
            calls.append((os.fstat(fd).st_ino, request, argument))

        for name, path in programs:
            code = ("import sys; open('/proc/self/comm', 'w').write(sys.argv[1]);"
                    "f = open(sys.argv[2]); print(flush=True); sys.stdin.read()")
            program = subprocess.Popen([sys.executable, "-c", code, name, path],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.addCleanup(program.communicate)
            program.stdout.readline()
        with mock.patch.object(broker.fcntl, "ioctl", ioctl):
            action()
        return calls

    def test_revoke_only_steams_open_host_files(self):
        players = self.dev / "p1-event7"  # a container's own file for the same pad
        players.touch()
        calls = self.revoked(lambda: broker.revoke([self.node], os.getuid()),
                             ("steam", self.node), ("steam", players), ("sunshine", self.node))
        self.assertEqual(calls, [(self.node.stat().st_ino, broker.EVIOCREVOKE, 0)])

    def test_a_game_loses_a_controller_that_moves(self):
        for place in ("p1", "p2"):
            (self.dev / place).mkdir()
            (self.dev / place / "event7").touch()
        mine, other = self.dev / "p1/event7", self.dev / "p2/event7"
        inode = mine.stat().st_ino
        with mock.patch.object(broker, "ROOT", self.dev):
            calls = self.revoked(
                lambda: broker.remove_nodes([("p1", "event7"), ("p1", "gone")], os.getuid()),
                ("game", mine), ("game", other))
        self.assertEqual(calls, [(inode, broker.EVIOCREVOKE, 0)])
        self.assertEqual((mine.exists(), other.exists()), (False, True))

    def test_request_numbers(self):
        # From linux/input.h and linux/hidraw.h
        self.assertEqual((broker.EVIOCREVOKE, broker.HIDIOCREVOKE), (0x40044591, 0x4004480D))


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.hw = FakeHardware()
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = f"{self.folder.name}/broker.sock"
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(self.path)
        listener.listen()
        self.addCleanup(listener.close)
        self.broker = broker.Broker(listener, os.getuid(), self.hw)
        self.addCleanup(self.broker.close)
        self.addCleanup(lambda: [os.close(fd) for fd in self.hw.pipes.values()])

    def connect(self):
        client = socket.socket(socket.AF_UNIX)
        self.addCleanup(client.close)
        client.connect(self.path)
        client.settimeout(0)
        self.settle()
        return client

    def settle(self):
        for _ in range(4):
            self.broker.step(0)

    def messages(self, client):
        self.settle()
        try:
            return [json.loads(line) for line in client.recv(65536).splitlines()]
        except BlockingIOError:
            return []

    def ask(self, client, **message):
        client.sendall(json.dumps(message).encode() + b"\n")
        return self.messages(client)

    def tick(self):
        self.broker.session.tick()

    def wait(self):
        """Until a player also gets a controller's normal file."""
        later = time.monotonic() + broker.RAW_FIRST_SECONDS
        patch = mock.patch.object(broker.time, "monotonic", lambda: later)
        patch.start()
        self.addCleanup(patch.stop)

    def used(self):
        """The directories that have something in them."""
        return {place: nodes for place, nodes in self.hw.dirs.items() if nodes}

    def joined(self):
        """A session where Pad 1 is p1's and Pad 2 is p2's."""
        self.one, self.two = pad(1, "AA", "usb-1"), pad(2, "BB", "usb-2")
        self.hw.plug(self.one, 1)
        self.hw.plug(self.two, 2)
        client = self.connect()
        self.ask(client, cmd="start")
        self.ask(client, cmd="listen", on=True)
        for number, own in ((1, self.one), (2, self.two)):
            self.hw.send(own)
            self.assertIn({"event": "joined", "pad": number, "name": own.name},
                          self.messages(client))
        self.assertEqual(self.used(), {"c1": {"event1": (13, 65)}, "c2": {"event2": (13, 66)}})
        self.ask(client, cmd="listen", on=False)
        for number in (1, 2):
            self.assertEqual(self.ask(client, cmd="assign", pad=number, player=f"p{number}"),
                             [{"ok": True}])
        return client

    def test_join(self):
        self.joined()
        self.assertEqual(self.used(), {"p1": {"event1": (13, 65)}, "p2": {"event2": (13, 66)}})
        self.assertEqual(self.broker.session.listening, {})

    def test_raw_files_only_if_asked(self):
        quiet = {"event1": (13, 65)}
        for raw, expected in ((False, quiet), (True, {**quiet, "hidraw1": (243, 1)})):
            with self.subTest(raw=raw):
                session = broker.Session(self.hw, 1000, 1000, lambda event: None)
                if raw:
                    session.raw(True)
                one, two = pad(1, phys="a"), pad(2, phys="b")
                self.hw.pads, self.hw.raw = [], {one.path: {"hidraw1": (243, 1)},
                                                 two.path: {"hidraw2": (243, 2)}}
                self.hw.plug(one, 1)
                self.hw.plug(two, 2)  # nobody has joined with it
                session.pads[1] = one
                session.tick()
                self.assertEqual(self.used(), {"c1": quiet})  # the join screen doesn't need it
                for player in ("p1", "p2"):
                    session.assign(1, player)
                    if raw:  # Steam has to see that one first
                        session.tick()
                        self.assertEqual(self.used(), {player: {"hidraw1": (243, 1)}})
                        self.wait()
                        session.tick()
                    self.assertEqual(self.used(), {player: expected})
                session.raw(False)  # the menu. The normal file stays as it is
                self.assertEqual(self.used(), {"p2": quiet})
                self.assertEqual(self.hw.added.count("event1"), 3)
                session.raw(raw)
                self.assertEqual(self.used(), {"p2": {"hidraw1": (243, 1)} if raw else quiet})
                session.raw(False)  # at once again: nobody waits for the normal file
                self.assertEqual(self.used(), {"p2": quiet})
                self.hw.added.clear()
                self.hw.unplug(one)
                session.tick()
                self.assertEqual(self.used(), {})

    def test_steam_controller(self):
        """It only has a raw file, whatever the setting says. Steam never sees it in the menu."""
        joined = []
        session = broker.Session(self.hw, 1000, 1000, joined.append)
        one = Pad(Path("/sys/5-1:1.2/0003:28DE:1304.0001"), "Steam Controller", "FX", "usb-1/input2")
        self.hw.pads, self.hw.raw = [one], {one.path: {"hidraw0": (243, 0)}}
        self.hw.pointers[one.path] = ["event3"]
        self.hw.modes["event3"] = 0o660
        session.listen(True)
        fd, = session.listening
        for buttons in (0, 1):
            self.hw.send(one, (b"\x42\0" + bytes([buttons])).ljust(64, b"\0"))
            session.input_ready(fd)
            self.assertEqual(len(session.pads), buttons)
        self.assertEqual(session.buttons, {})
        self.assertEqual(self.used(), {"c1": {"silent-hidraw0": (243, 0)}})
        self.assertEqual((self.hw.modes["event3"], self.hw.taken), (0o600, ["event3"]), "no mouse")
        session.assign(1, "p2")
        self.assertEqual(self.used(), {"p2": {"hidraw0": (243, 0)}})
        session.menu(True)
        self.assertEqual(self.used(), {"p2": {"silent-hidraw0": (243, 0)}})
        session.menu(False)
        self.assertEqual(self.used(), {"p2": {"hidraw0": (243, 0)}})
        session.close()
        self.assertEqual((self.hw.modes["event3"], self.hw.replugged), (0o660, [one.path]))

    def test_the_menu_with_our_library(self):
        """Then nobody loses a controller. Without it in a program that opens the file, it goes."""
        session = broker.Session(self.hw, 1000, 1000, lambda event: None)
        steam = Pad(Path("/sys/5-1:1.2/0003:28DE:1304.0001"), "Steam Controller", "FX", "usb-1/input2")
        sony = pad(1, phys="a")
        self.hw.plug(sony, 1)
        self.hw.pads.append(steam)
        self.hw.raw = {steam.path: {"hidraw0": (243, 0)}, sony.path: {"hidraw1": (243, 1)}}
        session.pads = {1: sony, 2: steam}
        session.raw(True)
        session.assign(1, "p1")
        session.assign(2, "p2")
        self.wait()
        session.tick()
        before = self.used()
        self.assertEqual(before, {"p1": {"event1": (13, 65), "hidraw1": (243, 1)},
                                  "p2": {"hidraw0": (243, 0)}})
        self.hw.can_be_quiet = lambda path, place: True
        self.hw.added.clear()
        session.menu(True)
        self.assertEqual((self.used(), self.hw.added, self.hw.quiet), (before, [], True))
        self.hw.can_be_quiet = lambda path, place: False
        session.tick()
        self.assertEqual(self.used(), {"p1": {"event1": (13, 65)}, "p2": {"silent-hidraw0": (243, 0)}})
        session.menu(False)
        self.assertFalse(self.hw.quiet)

    def test_the_menu_takes_raw_files(self):
        session = broker.Session(self.hw, 1000, 1000, lambda event: None)
        one = pad(1, phys="a")
        self.hw.plug(one, 1)
        self.hw.raw[one.path] = {"hidraw1": (243, 1)}
        session.pads[1] = one
        session.raw(True)
        session.assign(1, "p1")
        self.assertEqual(self.used(), {"p1": {"hidraw1": (243, 1)}})
        session.menu(True)
        self.assertEqual(self.used(), {"p1": {"event1": (13, 65)}})
        session.menu(False)
        self.assertEqual(self.used(), {"p1": {"hidraw1": (243, 1)}})

    def test_the_pcs_pointer(self):
        session = broker.Session(self.hw, 1000, 1000, lambda event: None)
        one = pad(1, phys="a")
        self.hw.plug(one, 1)
        self.hw.pointers[one.path] = ["event5"]
        self.hw.modes["event5"] = 0o660
        session.pads[1] = one
        session.tick()
        self.assertEqual((self.hw.modes["event5"], self.hw.taken), (0o660, []))
        session.raw(True)
        session.raw(False)  # the menu doesn't give it back
        self.assertEqual((self.hw.modes["event5"], self.hw.taken), (0o600, ["event5"]))
        self.assertEqual(self.used(), {"c1": {"event1": (13, 65)}})
        self.assertEqual(self.hw.replugged, [])
        session.close()
        self.assertEqual(self.hw.modes["event5"], 0o660)
        self.assertEqual(self.hw.replugged, [one.path])

    def test_several_controllers_for_one_player(self):
        client = self.joined()
        self.ask(client, cmd="assign", pad=2, player="p1")
        self.assertEqual(self.used(), {"p1": {"event1": (13, 65), "event2": (13, 66)}})
        self.hw.unplug(self.two)
        self.tick()
        self.assertEqual(self.used(), {"p1": {"event1": (13, 65)}})
        self.hw.plug(self.two, 2)
        self.tick()
        self.assertEqual(set(self.hw.dirs["p1"]), {"event1", "event2"})

    def test_back_to_the_join_screen_and_to_another_player(self):
        client = self.joined()
        self.assertEqual(self.ask(client, cmd="assign", pad=1, player=None), [{"ok": True}])
        self.assertEqual(self.used(), {"c1": {"event1": (13, 65)}, "p2": {"event2": (13, 66)}})
        self.assertEqual(self.hw.modes["event1"], 0o600)  # the PC still doesn't get it
        self.ask(client, cmd="assign", pad=1, player="p3")
        self.assertEqual(self.used(), {"p3": {"event1": (13, 65)}, "p2": {"event2": (13, 66)}})

    def test_release(self):
        client = self.joined()
        self.assertEqual(self.ask(client, cmd="release", pad=1), [
            {"event": "disconnected", "player": "p1", "name": "Pad 1", "kind": "physical",
             "pad": 1}, {"ok": True}])
        self.assertEqual(self.hw.modes["event1"], 0o660)  # the PC has it back
        self.assertFalse(self.ask(client, cmd="release", pad=1)[0]["ok"])
        self.assertFalse(self.ask(client, cmd="assign", pad=1, player="p1")[0]["ok"])
        # It can join again, and gets the first free number.
        self.ask(client, cmd="listen", on=True)
        self.hw.send(self.one)
        self.assertIn({"event": "joined", "pad": 1, "name": "Pad 1"}, self.messages(client))

    def test_not_more_pads_than_numbers(self):
        client = self.connect()
        self.ask(client, cmd="start")
        self.ask(client, cmd="listen", on=True)
        for number in range(1, 18):
            self.hw.plug(pad(number), number)
            self.tick()
            if number < 17:
                self.hw.send(self.hw.pads[-1])
                self.settle()
        self.assertEqual(len(self.broker.session.pads), 16)
        self.assertEqual(self.broker.session.listening, {})
        self.assertEqual(self.hw.modes["event17"], 0o660)

    def test_only_a_button_joins(self):
        self.hw.plug(pad(1), 1)
        client = self.connect()
        self.ask(client, cmd="start")
        self.ask(client, cmd="listen", on=True)
        self.hw.send(self.hw.pads[0], STICK)
        self.assertEqual(self.messages(client), [])
        self.assertEqual(self.used(), {})

    def test_nobody_joins_without_listening(self):
        self.hw.plug(pad(1), 1)
        self.ask(self.connect(), cmd="start")
        self.assertEqual(self.broker.session.listening, {})

    def test_pad_connected_while_joining(self):
        client = self.connect()
        self.ask(client, cmd="start")
        self.ask(client, cmd="listen", on=True)
        late = pad(5)
        self.hw.plug(late, 5)
        self.tick()
        self.hw.send(late)
        self.assertEqual(self.messages(client)[0]["event"], "joined")

    def test_reconnect_returns_to_same_player(self):
        client = self.joined()
        self.hw.unplug(self.two)
        self.tick()
        self.assertEqual(self.hw.dirs["p2"], {})
        self.assertEqual([m["event"] for m in self.messages(client)], ["disconnected"])
        self.hw.plug(pad(7, "BB", "usb-9"), 7)
        self.tick()
        self.assertEqual(self.hw.dirs["p2"], {"event7": (13, 71)})
        self.assertEqual(self.hw.dirs["p1"], {"event1": (13, 65)})
        self.assertEqual(self.messages(client), [
            {"event": "connected", "player": "p2", "name": "Pad 7", "kind": "physical",
             "pad": 2}])

    def test_fast_reconnect_with_the_same_node(self):
        """The node must be recreated, or the game keeps a dead descriptor."""
        client = self.joined()
        self.hw.unplug(self.one)
        self.hw.plug(pad(8, "AA", "usb-1"), 1)
        self.hw.added.clear()
        self.tick()
        self.assertEqual(self.hw.added, ["event1"])
        self.assertEqual([m["event"] for m in self.messages(client)],
                         ["disconnected", "connected"])
        self.assertEqual(self.hw.dirs["p1"], {"event1": (13, 65)})

    def test_virtual_pads(self):
        self.joined()
        path = Path("/sys/devices/virtual/input/input40")
        self.hw.virtual[path] = "p2"
        self.hw.numbers[path] = {"event40": (13, 104), "js0": (13, 0)}
        self.tick()
        self.assertEqual(set(self.hw.dirs["p1"]), {"event1"})
        self.assertEqual(set(self.hw.dirs["p2"]), {"event2", "event40", "js0"})
        self.hw.virtual[path] = "p1"  # the same node numbers, now p1's
        self.tick()
        self.assertEqual(set(self.hw.dirs["p2"]), {"event2"})
        self.assertEqual(set(self.hw.dirs["p1"]), {"event1", "event40", "js0"})

    def test_disconnect_cleans_up(self):
        client = self.joined()
        client.close()
        self.settle()
        self.assertIsNone(self.hw.dirs)
        self.assertIsNone(self.broker.session)

    def test_stop_then_start(self):
        client = self.joined()
        self.assertEqual(self.ask(client, cmd="stop"), [{"ok": True}])
        self.assertIsNone(self.hw.dirs)
        self.assertEqual(self.ask(client, cmd="start"), [{"ok": True}])

    def test_owned_pads_are_hidden_until_the_end(self):
        client = self.joined()
        self.hw.plug(pad(3, "CC", "usb-3"), 3)  # nobody's
        self.tick()
        self.assertEqual(self.hw.modes, {"event1": 0o600, "event2": 0o600, "event3": 0o660})
        self.assertEqual(self.hw.revoked, ["event1", "event2"])
        self.hw.modes["event1"] = 0o660  # udev set it again
        self.tick()
        self.assertEqual(self.hw.revoked, ["event1", "event2", "event1"])
        self.assertEqual(self.hw.replugged, [])
        self.ask(client, cmd="stop")
        self.assertEqual(set(self.hw.modes.values()), {0o660})
        self.assertEqual(self.hw.replugged, [self.one.path, self.two.path])

    def test_second_client(self):
        self.joined()
        other = self.connect()
        self.assertFalse(self.ask(other, cmd="start")[0]["ok"])
        self.assertFalse(self.ask(other, cmd="stop")[0]["ok"])
        self.assertFalse(self.ask(other, cmd="listen", on=True)[0]["ok"])
        status = self.ask(other, cmd="status")[0]
        self.assertTrue(status["active"])
        self.assertEqual(status["players"]["p1"], {
            "joined": True, "devices": [{"name": "Pad 1", "kind": "physical", "pad": 1,
                                         "files": sorted(self.hw.dirs["p1"])}]})
        other.close()
        self.settle()
        self.assertIsNotNone(self.broker.session)

    def test_wrong_user_is_refused(self):
        self.broker.uid = os.getuid() + 1
        client = self.connect()
        self.assertEqual(client.recv(10), b"")
        self.assertEqual(self.broker.clients, {})

    def test_endless_line_is_dropped(self):
        client = self.connect()
        client.sendall(b"x" * 4000)
        self.settle()
        self.assertEqual(self.broker.clients, {})

    def test_split_line(self):
        client = self.connect()
        client.sendall(b'{"cmd":')
        self.assertEqual(self.messages(client), [])
        client.sendall(b'"status"}\n')
        self.assertTrue(self.messages(client)[0]["ok"])


if __name__ == "__main__":
    unittest.main()
