#!/usr/bin/python3 -I
"""splitsteam input broker: gives each player's container only its own pads.

A small root service, started by systemd when the CLI connects to its socket.
A "player" here is a container, which can have several controllers. Each has a
directory, /dev/splitsteam/pN, mounted in the container as /dev/input. The broker
creates device nodes there for:
  * the physical controllers assigned to that player
  * every virtual pad that player's Steam creates through /dev/uinput
  * if asked for, those controllers' hidraw files, which have their gyro and touchpads
A Steam Controller only has a hidraw file that we can use. See steam_controllers().
A controller that has joined, but isn't assigned yet, has a directory of its own,
/dev/splitsteam/cN. The join screen reads it there.
The PC's own Steam loses those devices until the session ends. Otherwise it would
react to the players' buttons too, above all to Guide.

Protocol: one JSON object per line.
  {"cmd": "start"}                    begin a session, owned by this connection
  {"cmd": "listen", "on": true}       from now on, a press on a free controller joins
  {"cmd": "raw", "on": true}          players also get the hidraw files, until "on" is false.
                                      The PC's pointer no longer follows a pad's touchpad
  {"cmd": "menu", "on": true}         nothing from the hidraw files reaches a player, until "on"
                                      is false. See can_be_quiet()
  {"cmd": "assign", "pad": 3, "player": "p1"}   give a joined controller to a player
  {"cmd": "assign", "pad": 3, "player": null}   take it back, to its own directory
  {"cmd": "release", "pad": 3}        give a controller back to the PC
  {"cmd": "status"}                   allowed without a session
  {"cmd": "stop"}                     end this connection's session
Every command gets one {"ok": ...} reply, in order. The session's connection
also gets events: joined, with the controller's number, connected and disconnected.
"""
import argparse
import ctypes
import errno
import fcntl
import json
import os
import re
import selectors
import shutil
import signal
import socket
import stat
import struct
import sys
import time
from pathlib import Path
from typing import NamedTuple

ROOT = Path("/dev/splitsteam")  # devtmpfs: /run is mounted nodev
PLAYERS = tuple(f"p{number}" for number in range(1, 9))
PADS = tuple(f"c{number}" for number in range(1, 17))
SYS_INPUT = Path("/sys/class/input")
SYS_RAW = Path("/sys/class/hidraw")
POLL_SECONDS = 0.5
REPLUG_SECONDS = 1
RAW_FIRST_SECONDS = 1.5  # raw-controllers.sh looks every 0.5 s
IDLE_SECONDS = 30  # exit when unused; systemd starts us again on demand
MAX_LINE = 1024
MAX_CLIENTS = 8

BTN_LEFT = 0x110
BTN_SOUTH = 0x130
EV_KEY = 1
EVENT = struct.Struct("llHHi")
EVIOCREVOKE = (1 << 30) | (4 << 16) | (ord("E") << 8) | 0x91
HIDIOCREVOKE = (1 << 30) | (4 << 16) | (ord("H") << 8) | 0x0D  # Linux 6.12
SYS_PIDFD_GETFD = 438
SYSNAME_LEN = 64
UI_GET_SYSNAME = (2 << 30) | (SYSNAME_LEN << 16) | (ord("U") << 8) | 44

libc = ctypes.CDLL(None, use_errno=True)


def read(path):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return ""


# --- Physical controllers ---------------------------------------------------

class Pad(NamedTuple):
    path: Path  # sysfs input directory, new for every connection
    name: str
    uniq: str   # serial number or Bluetooth address, if the pad has one
    phys: str   # where it is plugged in


def has_key(bitmap, code):
    """Test a bit in a sysfs capability bitmap (64-bit words, highest first)."""
    words = bitmap.split()[::-1]
    index, bit = divmod(code, 64)
    return index < len(words) and bool(int(words[index], 16) >> bit & 1)


def is_uinput(input_dir):
    # Bluetooth pads can live under /sys/devices/virtual/misc/uhid, so match
    # only the uinput location.
    return "/devices/virtual/input/" in str(input_dir)


# Valve's controller of 2026: with a cable, over Bluetooth, and two receivers, which have a
# device for each controller.
STEAM_CONTROLLER = re.compile(r"[0-9A-F]{4}:28DE:130([2345])\.[0-9A-F]+")
RECEIVERS = ("4", "5")
SILENT = "silent-"  # before the name of its file, when only the join screen and menu read it
# The controllers that container/quiet-controllers.c knows. While the file QUIET is in a player's
# directory, it lets them rest for all programs that it's loaded into.
QUIET_KINDS = re.compile(r"[0-9A-F]{4}:(28DE:130[2345]|054C:(05C4|09CC|0BA0|0CE6|0DF2))\.[0-9A-F]+")
QUIET, QUIET_LIBRARY = "quiet", "/quiet-controllers.so"
STEAM_REPORTS = (0x42, 0x45, 0x47)  # the buttons are in the same place in all of them
STEAM_BUTTONS = 0x0CCFFFFF  # without those that only say that a finger is there


def is_steam_controller(path):
    return bool(STEAM_CONTROLLER.fullmatch(path.name))


def steam_controllers():
    """Return {device: its hidraw folder in /sys}.

    Linux makes a keyboard and a mouse of it, and since 7.3 a gamepad, but only while no program
    has the hidraw file open, and Steam always has. So we use that file ourselves. Since 7.3, it
    belongs to a second device next to the first one.
    """
    found = {}
    for raw in SYS_RAW.glob("hidraw*"):
        device = (raw / "device").resolve()
        kind = STEAM_CONTROLLER.fullmatch(device.name)
        if not kind:
            continue
        if kind[1] in RECEIVERS and read(device.parent / "bInterfaceNumber") not in (
                "02", "03", "04", "05"):
            continue  # the receiver itself
        if not (device / "input").exists():
            # Over Bluetooth, all controllers are in one folder. Don't guess which is whose.
            others = [other for other in device.parent.glob(device.name.split(".")[0] + ".*")
                      if (other / "input").exists() and not (other / "hidraw").exists()]
            if len(others) != 1:
                continue
            device = others[0]
        found[device] = raw.resolve()
    return found


def steam_pad(device):
    details = dict(line.split("=", 1) for line in read(device / "uevent").splitlines() if "=" in line)
    return Pad(device, "Steam Controller", details.get("HID_UNIQ", ""), details.get("HID_PHYS", ""))


def physical_pads():
    """Return the connected gamepads. For a receiver, all that it could have."""
    steam = steam_controllers()
    pads = {device: steam_pad(device) for device in steam}
    for event in SYS_INPUT.glob("event*"):
        path = (event / "device").resolve()
        if path in pads or is_uinput(path) or path.parents[1] in steam:
            continue
        if has_key(read(path / "capabilities/key"), BTN_SOUTH):
            pads[path] = Pad(path, read(path / "name"), read(path / "uniq"),
                             read(path / "phys"))
    return list(pads.values())


def match_owners(owners, pads):
    """Return {pad path: owner} for joined pads that are connected.

    owners is {owner: Pad as it was when it joined}. An exact match
    wins. Otherwise the serial number finds a pad that moved to another port,
    unless that is ambiguous: some cheap pads all share one serial number.
    """
    matched = {}
    for owner, own in owners.items():
        for pad in pads:
            same = ((pad.uniq, pad.phys) == (own.uniq, own.phys)
                    if own.uniq or own.phys else pad.path == own.path)
            if same and pad.path not in matched:
                matched[pad.path] = owner
                break
    missing = [owner for owner in owners if owner not in matched.values()]
    for owner in missing:
        uniq = owners[owner].uniq
        rivals = [other for other in missing if owners[other].uniq == uniq]
        spare = [pad for pad in pads if pad.uniq == uniq and pad.path not in matched]
        if uniq and len(rivals) == 1 and len(spare) == 1:
            matched[spare[0].path] = owner
    return matched


def nodes_of(input_dir):
    """Return {node name: (major, minor)} for an input device."""
    nodes = {}
    for child in [*input_dir.glob("event*"), *input_dir.glob("js*")]:
        numbers = read(child / "dev")
        if numbers:
            major, minor = numbers.split(":")
            nodes[child.name] = (int(major), int(minor))
    return nodes


def raw_nodes(input_dir):
    """Return {node name: (major, minor)} for a physical pad's hidraw files."""
    nodes = {}
    for child in raw_folders(input_dir):
        numbers = read(child / "dev")
        if numbers:
            major, minor = numbers.split(":")
            nodes[child.name] = (int(major), int(minor))
    return nodes


def raw_folders(path):
    if is_steam_controller(path):
        raw = steam_controllers().get(path)
        return [raw] if raw else []
    if is_uinput(path):
        return []
    return list(path.parents[1].glob("hidraw/hidraw*"))  # <HID device>/input/inputN


def pointer_nodes(input_dir):
    """Return the PC's device files of a physical pad's touchpad, which moves its pointer.

    For a Steam Controller, all that Linux makes of it.
    """
    if is_steam_controller(input_dir):
        return [DEV / "input" / name for each in input_dir.glob("input/input*") for name in nodes_of(each)]
    if is_uinput(input_dir):
        return []
    return [DEV / "input" / name for other in input_dir.parent.glob("input*")
            if other != input_dir and has_key(read(other / "capabilities/key"), BTN_LEFT)
            for name in nodes_of(other)]


def open_events(input_dir):
    """Open a pad's event nodes for reading. For a Steam Controller, its hidraw file."""
    fds = []
    nodes = ([DEV / name for name in raw_nodes(input_dir)] if is_steam_controller(input_dir)
             else [DEV / "input" / name for name in nodes_of(input_dir)])
    for node in nodes:
        if not node.name.startswith("js"):
            try:
                fds.append(os.open(node, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC))
            except OSError:
                pass  # just unplugged
    return fds


def pressed(fd):
    """Drain an event fd and report whether a button went down."""
    down = False
    while True:
        try:
            data = os.read(fd, EVENT.size * 64)
        except BlockingIOError:
            return down
        if not data:
            return down
        for _, _, kind, _, value in EVENT.iter_unpack(data):
            down |= kind == EV_KEY and value == 1


def steam_pressed(fd, before):
    """The same for a Steam Controller. Returns (whether one went down, the buttons now).

    It sends all of them all the time. before: the buttons last time, or None at first.
    """
    down = False
    while True:
        try:
            data = os.read(fd, 64)  # one report
        except BlockingIOError:
            return down, before
        if not data:
            return down, before
        if data[0] in STEAM_REPORTS and len(data) >= 6:
            now = int.from_bytes(data[2:6], "little") & STEAM_BUTTONS
            down |= before is not None and bool(now & ~before)
            before = now


# --- Virtual pads -----------------------------------------------------------

def uid_of(pid):
    for line in read(f"/proc/{pid}/status").splitlines():
        if line.startswith("Uid:"):
            return int(line.split()[1])
    return None


def player_from_environ(environ):
    for entry in environ.split(b"\0"):
        if entry.startswith(b"SPLITSTEAM_PLAYER="):
            player = entry.split(b"=", 1)[1].decode(errors="replace")
            return player if player in PLAYERS else None
    return None


def player_of(pid, uid):
    # The container maps its user to the desktop user, so other users'
    # processes cannot belong to a player.
    if uid_of(pid) != uid:
        return None
    try:
        return player_from_environ(Path(f"/proc/{pid}/environ").read_bytes())
    except OSError:
        return None


def copy_fd(pid, fd):
    """Duplicate another process's file descriptor into this one."""
    pidfd = os.pidfd_open(pid)
    try:
        copy = libc.syscall(SYS_PIDFD_GETFD, pidfd, fd, 0)
        if copy < 0:
            raise OSError(ctypes.get_errno(), "pidfd_getfd")
        return copy
    finally:
        os.close(pidfd)


def virtual_pads(uid):
    """Return {input directory: player} for the uinput devices they created.

    The kernel doesn't record which process made a uinput device, but the
    creator's open fd can report the device's name.
    """
    found = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        pid = int(proc.name)
        player = player_of(pid, uid)
        if not player:
            continue
        try:
            fds = os.listdir(proc / "fd")
        except OSError:
            continue
        for number in fds:
            try:
                if os.readlink(proc / "fd" / number).rsplit("/", 1)[-1] != "uinput":
                    continue
                fd = copy_fd(pid, int(number))
            except OSError:
                continue
            buffer = bytearray(SYSNAME_LEN)
            try:
                fcntl.ioctl(fd, UI_GET_SYSNAME, buffer)
            except OSError:
                continue  # opened, but no device created yet
            finally:
                os.close(fd)
            name = buffer.split(b"\0", 1)[0].decode(errors="replace")
            path = (SYS_INPUT / name).resolve()
            if name and is_uinput(path):
                found.setdefault(path, player)
    return found


# --- Hiding pads from the PC's own programs ----------------------------------

DEV = Path("/dev")
OTHERS = 0o077  # with an ACL, the group bits limit what the ACL may give


def host_nodes(input_dir):
    """Return the PC's own device files of a pad. Steam prefers hidraw."""
    nodes = (pointer_nodes(input_dir) if is_steam_controller(input_dir)
             else [DEV / "input" / name for name in nodes_of(input_dir)])
    return nodes + [DEV / each.name for each in raw_folders(input_dir)]


def hide(node):
    """Keep all but root from opening a device file.

    Returns its file number and old permissions, or None if there was nothing to do.
    """
    try:
        info = node.stat()
        if not info.st_mode & OTHERS:
            return None
        node.chmod(stat.S_IMODE(info.st_mode) & ~OTHERS)
    except OSError:
        return None  # just unplugged
    return info.st_ino, stat.S_IMODE(info.st_mode)


def show(node, number, mode):
    """Undo hide, unless the file has been replaced since."""
    try:
        info = node.stat()
        if info.st_ino != number or info.st_mode & OTHERS:
            return
        node.chmod(mode)
    except OSError:
        pass  # just unplugged


def replug(input_dirs):
    """Let go of physical pads, and pick them up again.

    For Steam that's a new controller. It ignores one that only became readable
    again. The connection itself, such as Bluetooth, stays up.
    """
    drivers = {}  # device name -> its driver's folder
    for path in input_dirs:
        device = path if is_steam_controller(path) else path.parents[1]  # <device>/input/inputN
        if not is_uinput(path) and (device / "driver/unbind").exists():
            drivers[device.name] = (device / "driver").resolve()
    if not drivers:
        return
    try:
        for name, driver in drivers.items():
            tell_driver(driver, "unbind", name)
        time.sleep(REPLUG_SECONDS)  # Steam has to notice
    finally:  # even if we're told to stop now
        for name, driver in drivers.items():
            tell_driver(driver, "bind", name)


def tell_driver(driver, action, device):
    try:
        (driver / action).write_text(device)
    except OSError as error:
        print(f"can't {action} {device}: {error.strerror}", flush=True)


def revoke(nodes, uid, program="steam"):
    """Disconnect the PC's own Steam, if it already has these files open. None: any program.

    The players are safe: their containers have files of their own, in ROOT.
    """
    targets = {}
    for node in nodes:
        try:
            info = node.stat()
        except OSError:
            continue
        targets[info.st_dev, info.st_ino] = node
    # Normally only Steam. Others, such as Sunshine, may need the pads they made.
    revoke_files(targets, uid, program)


def revoke_files(targets, uid, program=None):
    """Disconnect the user's programs from these files: (device, inode) -> path."""
    for proc in Path("/proc").iterdir():
        if (not proc.name.isdigit() or program and read(proc / "comm") != program
                or uid_of(proc.name) != uid):
            continue
        try:
            numbers = os.listdir(proc / "fd")
        except OSError:
            continue
        for number in numbers:
            try:
                info = os.stat(proc / "fd" / number)
                node = targets.get((info.st_dev, info.st_ino))
                if not node:
                    continue
                fd = copy_fd(int(proc.name), int(number))
            except OSError:
                continue
            try:
                fcntl.ioctl(fd, HIDIOCREVOKE if "hidraw" in node.name
                            else EVIOCREVOKE, 0)
            except OSError as error:
                # Expected for jsN, which can't be revoked and Steam doesn't use, and
                # for a pad that was just unplugged.
                if not node.name.startswith("js") and error.errno != errno.ENODEV:
                    print(f"can't take {node.name} from {read(proc / 'comm')}: {error.strerror}",
                          flush=True)
            finally:
                os.close(fd)


def is_hidden(input_dir):
    # Only event files: udev leaves some hidraw files to root on its own.
    for node in host_nodes(input_dir):
        try:
            if node.name.startswith("event") and not node.stat().st_mode & OTHERS:
                return True
        except OSError:
            pass
    return False


# --- Player directories -----------------------------------------------------

def set_quiet(place, on):
    if on:
        (ROOT / place / QUIET).touch(mode=0o644)
    else:
        (ROOT / place / QUIET).unlink(missing_ok=True)


def can_be_quiet(path, place):
    """Whether a player can keep a pad's hidraw file in the menu, and still hear nothing.

    Nobody can silence such a file from outside. But our library can, in each program of the
    player that has the file open. If it's missing in one of them, the file has to go away.
    The menu reads the file too. It isn't in a container, so it has our user namespace.
    """
    device = path if is_steam_controller(path) else path.parents[1]
    if not QUIET_KINDS.fullmatch(device.name):
        return False
    files = set()
    for name in raw_nodes(path):
        try:
            info = (ROOT / place / name).stat()
        except OSError:
            continue
        files.add((info.st_dev, info.st_ino))
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if os.readlink(proc / "ns/user") == os.readlink("/proc/self/ns/user"):
                continue
            fds = os.listdir(proc / "fd")
        except OSError:
            continue
        for number in fds:
            try:
                info = os.stat(proc / "fd" / number)
            except OSError:
                continue
            if (info.st_dev, info.st_ino) in files:
                if QUIET_LIBRARY not in read(proc / "maps"):
                    return False
                break
    return True


def reset_dirs():
    remove_dirs()
    ROOT.mkdir(mode=0o755)
    for place in PLAYERS + PADS:
        (ROOT / place).mkdir(mode=0o755)


def remove_dirs():
    if ROOT.exists():
        shutil.rmtree(ROOT)


def add_node(place, name, numbers, uid, gid):
    path = ROOT / place / name
    os.mknod(path, stat.S_IFCHR | 0o600, os.makedev(*numbers))
    os.chown(path, uid, gid)  # also signals SDL's inotify watch


def remove_nodes(nodes, uid):
    """Remove (place, name) nodes, also for programs that have them open.

    Without that, a game would go on reading a controller that has moved.
    """
    files = {}
    for place, name in nodes:
        path = ROOT / place / name
        try:
            info = path.stat()
            path.unlink()
        except OSError:
            continue
        files[info.st_dev, info.st_ino] = path
    if files:
        revoke_files(files, uid)


# --- Session ----------------------------------------------------------------

class Session:
    """Who owns which pad, and which nodes are in each directory right now.

    hw provides the functions above; the tests pass a fake.
    """

    def __init__(self, hw, uid, gid, emit):
        self.hw, self.uid, self.gid, self.emit = hw, uid, gid, emit
        self.with_raw = False    # players also get the hidraw files
        self.in_menu = False     # but not now
        self.raw_since = {}      # (path, player) -> when that player got its hidraw file
        self.no_pointer = False  # touchpads don't move the PC's pointer. Stays on
        self.pads = {}       # number -> Pad, for all that have joined
        self.players = {}    # number -> player, once assigned
        self.joining = False
        self.listening = {}  # fd -> Pad, while anyone can join
        self.buttons = {}    # fd of a Steam Controller -> its buttons
        self.nodes = {place: {} for place in PLAYERS + PADS}  # name -> (path, numbers)
        self.devices = {}    # path -> (place, name, kind, number)
        self.hidden = {}     # the PC's device file -> (path, file number, permissions)
        hw.reset_dirs()

    def close(self):
        self._unlisten()
        self._hide(())
        self.hw.remove_dirs()

    def listen(self, on):
        self.joining = on
        self.tick()

    def raw(self, on):
        self.with_raw = on
        self.no_pointer |= on
        self.tick()

    def menu(self, on):
        self.in_menu = on
        if on:
            for place in PLAYERS:
                self.hw.set_quiet(place, True)
        self.tick()
        if not on:
            for place in PLAYERS:
                self.hw.set_quiet(place, False)

    def assign(self, number, player):
        if number not in self.pads:
            raise ProtocolError("unknown controller")
        if player:
            self.players[number] = player
        else:
            self.players.pop(number, None)
        self.tick()

    def release(self, number):
        if number not in self.pads:
            raise ProtocolError("unknown controller")
        del self.pads[number]
        self.players.pop(number, None)
        self.tick()

    def _free_number(self):
        return next((number for number in range(1, len(PADS) + 1)
                     if number not in self.pads), None)

    def _unlisten(self):
        for fd in self.listening:
            os.close(fd)
        self.listening, self.buttons = {}, {}

    def _hide(self, paths):
        """Hide exactly these input devices from the PC's own Steam."""
        nodes = {node: path for path in paths for node in self.hw.host_nodes(path)}
        pointers = {node: path for path in paths if self.no_pointer or is_steam_controller(path)
                    for node in self.hw.pointer_nodes(path)}
        nodes |= pointers
        released = set()
        for node in self.hidden.keys() - nodes.keys():
            path, *before = self.hidden.pop(node)
            self.hw.show(node, *before)
            released.add(path)
        self.hw.replug(released - set(paths))
        fresh = []
        for node, path in nodes.items():
            # Every time, because udev can set the permissions again.
            before = self.hw.hide(node)
            if before:
                self.hidden[node] = (path, *before)
                fresh.append(node)
        if fresh:
            self.hw.revoke(fresh, self.uid)
        if found := [node for node in fresh if node in pointers]:
            self.hw.revoke(found, self.uid, None)  # from the desktop too

    def _listen(self, pads, owned):
        """Listen to free pads, keeping the ones already open."""
        wanted = {}
        if self.joining and self._free_number():
            wanted = {pad.path: pad for pad in pads if pad.path not in owned}
        for fd, pad in list(self.listening.items()):
            if pad.path not in wanted:
                self._ignore(fd)
        opened = {pad.path for pad in self.listening.values()}
        for path, pad in wanted.items():
            if path not in opened:
                for fd in self.hw.open_events(path):
                    self.listening[fd] = pad

    def _ignore(self, fd):
        os.close(fd)
        del self.listening[fd]
        self.buttons.pop(fd, None)

    def input_ready(self, fd):
        """A pad we listen to sent something. It joins on a press."""
        pad = self.listening.get(fd)
        if pad is None:
            return
        try:
            if is_steam_controller(pad.path):
                down, self.buttons[fd] = self.hw.steam_pressed(fd, self.buttons.get(fd))
            else:
                down = self.hw.pressed(fd)
        except OSError:  # unplugged
            self._ignore(fd)
            return
        if not down:
            return
        number = self._free_number()
        if number is None:
            return
        self.pads[number] = pad
        self.emit({"event": "joined", "pad": number, "name": pad.name})
        self.tick()

    def tick(self):
        """Bring the directories up to date with the hardware."""
        pads = self.hw.physical_pads()
        owned = match_owners(self.pads, pads)
        self._listen(pads, owned)

        names = {pad.path: pad.name for pad in pads}
        devices = {path: (self.players.get(number, f"c{number}"), names[path], "physical", number)
                   for path, number in owned.items()}
        for path, player in self.hw.virtual_pads(self.uid).items():
            devices[path] = (player, self.hw.read(path / "name"), "virtual", None)

        wanted = {place: {} for place in self.nodes}
        before, self.raw_since, now = self.raw_since, {}, time.monotonic()
        for path, (place, *_) in devices.items():
            away = self.in_menu and place in PLAYERS and not self.hw.can_be_quiet(path, place)
            if is_steam_controller(path):
                silent = "" if place in PLAYERS and not away else SILENT
                nodes = {silent + name: numbers for name, numbers in self.hw.raw_nodes(path).items()}
                for name, numbers in nodes.items():
                    wanted[place][name] = (path, numbers)
                continue
            nodes = self.hw.nodes_of(path)
            if self.with_raw and not away and place in PLAYERS and (raw := self.hw.raw_nodes(path)):
                # Steam takes whichever file it sees first, and two would be two controllers.
                since = self.raw_since[path, place] = before.get((path, place), now)
                nodes = {**nodes, **raw} if now - since >= RAW_FIRST_SECONDS else raw
            for name, numbers in nodes.items():
                wanted[place][name] = (path, numbers)
        # Remove everywhere before adding, so that a node that changed owner is
        # never in two places. Comparing the path as well catches a pad that
        # reconnected between two polls and got the same node number back.
        old = [(place, name) for place, nodes in self.nodes.items()
               for name in nodes if wanted[place].get(name) != nodes[name]]
        if old:
            self.hw.remove_nodes(old, self.uid)
        for place, name in old:
            del self.nodes[place][name]
        for place, nodes in self.nodes.items():
            for name in wanted[place].keys() - nodes.keys():
                self.hw.add_node(place, name, wanted[place][name][1],
                                 self.uid, self.gid)
                nodes[name] = wanted[place][name]

        self._hide(devices)

        # Moving from the join screen to a player is not worth an event.
        before, self.devices = self.devices, devices
        for old, new, event in ((before, devices, "disconnected"),
                                (devices, before, "connected")):
            for path in old.keys() - new.keys():
                place, name, kind, number = old[path]
                self.emit({"event": event, "player": place, "name": name, "kind": kind,
                           "pad": number})

    def status(self):
        return {player: {
            "joined": player in self.players.values(),
            "devices": [{"name": name, "kind": kind, "pad": number, "files": sorted(
                            file for file, (source, _) in self.nodes[player].items()
                            if source == path)}
                        for path, (owner, name, kind, number) in self.devices.items()
                        if owner == player],
        } for player in PLAYERS}


# --- Protocol ---------------------------------------------------------------

class ProtocolError(Exception):
    pass


def parse_command(line):
    """Validate one request line; return (command, its arguments)."""
    try:
        message = json.loads(line)
    except (ValueError, RecursionError):
        raise ProtocolError("not valid JSON") from None
    if not isinstance(message, dict):
        raise ProtocolError("not an object")
    command = message.pop("cmd", None)
    if command not in ("start", "listen", "assign", "raw", "menu", "release", "status", "stop"):
        raise ProtocolError("unknown command")
    arguments = []
    if command in ("assign", "release"):
        number = message.pop("pad", None)
        if type(number) is not int:  # True is an int too, for isinstance
            raise ProtocolError("unknown controller")
        arguments.append(number)
    if command == "assign":
        player = message.pop("player", "")
        if player is not None and player not in PLAYERS:
            raise ProtocolError("unknown player")
        arguments.append(player)
    if command in ("listen", "raw", "menu"):
        on = message.pop("on", None)
        if not isinstance(on, bool):
            raise ProtocolError("on must be true or false")
        arguments.append(on)
    if message:
        raise ProtocolError("unexpected field")
    return command, arguments


class Client:
    def __init__(self, sock, gid):
        self.sock, self.gid = sock, gid
        self.buffer = b""


class Broker:
    def __init__(self, listener, uid, hw=sys.modules[__name__]):
        self.listener, self.uid, self.hw = listener, uid, hw
        self.clients = {}  # fd -> Client
        self.owner = None  # the Client whose session it is
        self.session = None
        listener.setblocking(False)

    def serve(self):
        """Run until nobody has been connected for a while."""
        last_used = last_tick = time.monotonic()
        while True:
            self.step(POLL_SECONDS)
            now = time.monotonic()
            if self.clients:
                last_used = now
            elif now - last_used > IDLE_SECONDS:
                return
            if self.session and now - last_tick >= POLL_SECONDS:
                last_tick = now
                self.session.tick()

    def step(self, timeout):
        """Wait for input once, and handle it."""
        with selectors.DefaultSelector() as selector:
            selector.register(self.listener, selectors.EVENT_READ)
            for client in self.clients.values():
                selector.register(client.sock, selectors.EVENT_READ, client)
            for fd in self.session.listening if self.session else ():
                selector.register(fd, selectors.EVENT_READ, "pad")
            ready = [(key.fd, key.data) for key, _ in selector.select(timeout)]
        for fd, data in ready:
            if data is None:
                self.accept()
            elif data == "pad":
                if self.session:
                    self.session.input_ready(fd)
            elif self.clients.get(fd) is data:
                self.receive(data)

    def accept(self):
        try:
            sock, _ = self.listener.accept()
        except OSError:
            return
        creds = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        _, uid, gid = struct.unpack("3i", creds)
        if uid != self.uid or len(self.clients) >= MAX_CLIENTS:
            sock.close()
            return
        sock.setblocking(False)
        self.clients[sock.fileno()] = Client(sock, gid)

    def drop(self, client):
        if self.clients.pop(client.sock.fileno(), None):
            client.sock.close()
        if client is self.owner:
            self.end_session()

    def end_session(self):
        session, self.session, self.owner = self.session, None, None
        if session:
            session.close()
            print("session ended", flush=True)

    def send(self, client, message):
        try:
            client.sock.sendall(json.dumps(message).encode() + b"\n")
        except OSError:
            # Gone, or not reading. Its next read reports the end, so the
            # session is never torn down in the middle of a tick.
            try:
                client.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def receive(self, client):
        try:
            data = client.sock.recv(4096)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self.drop(client)
            return
        *lines, client.buffer = (client.buffer + data).split(b"\n")
        for line in lines:
            if client.sock.fileno() < 0:
                return
            try:
                if len(line) > MAX_LINE:
                    raise ProtocolError("line too long")
                self.send(client, {"ok": True, **self.handle(client, line)})
            except ProtocolError as error:
                self.send(client, {"ok": False, "error": str(error)})
        if len(client.buffer) > MAX_LINE:
            self.drop(client)

    def handle(self, client, line):
        command, arguments = parse_command(line)
        if command == "status":
            return {"active": self.session is not None,
                    "players": self.session.status() if self.session else {}}
        if command == "start":
            if self.session:
                raise ProtocolError("a session is already running")
            self.owner = client
            self.session = Session(self.hw, self.uid, client.gid,
                                   lambda event: self.event(client, event))
            print("session started", flush=True)
        elif client is not self.owner:
            raise ProtocolError("this connection has no session")
        elif command == "stop":
            self.end_session()
        else:  # listen, raw, menu, assign or release
            getattr(self.session, command)(*arguments)
        return {}

    def event(self, client, event):
        # Repeated in the journal, for `splitsteam logs broker`.
        print(" ".join(str(value) for value in event.values()), flush=True)
        self.send(client, event)

    def close(self):
        self.end_session()
        for client in list(self.clients.values()):
            self.drop(client)


def main():
    parser = argparse.ArgumentParser(description="splitsteam input broker")
    parser.add_argument("--uid", type=int, required=True,
                        help="the only user allowed to connect")
    uid = parser.parse_args().uid
    if uid <= 0:
        sys.exit("--uid must be a normal user")
    if os.geteuid() != 0:
        sys.exit("the broker is a system service; it needs root")
    if (os.environ.get("LISTEN_PID") != str(os.getpid())
            or os.environ.get("LISTEN_FDS") != "1"):
        sys.exit("start this through splitsteam-broker.socket")

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if ROOT.exists():  # we were killed
        remove_dirs()
        replug([pad.path for pad in physical_pads() if is_hidden(pad.path)])
    with socket.socket(fileno=3) as listener:
        broker = Broker(listener, uid)
        try:
            broker.serve()
        except OSError as error:
            if error.errno == errno.EACCES or error.errno == errno.EPERM:
                print("not permitted: the unit's sandbox may be too strict", flush=True)
            raise
        finally:
            broker.close()


if __name__ == "__main__":
    main()
