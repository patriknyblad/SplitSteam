#!/usr/bin/env python3
"""Input broker: gives each player's container only its own controllers.

    sudo ./broker.py run      assign controllers, then keep both players in sync
    sudo ./broker.py watch    show which player receives each button press

Every player has a directory, /dev/splitseat/pN, mounted in their container as
/dev/input. The broker creates device nodes there for:
  * the physical controller assigned to that player
  * every virtual pad that player's Steam creates through /dev/uinput
"""
import ctypes
import fcntl
import os
import select
import shutil
import stat
import struct
import sys
import time
from pathlib import Path

ROOT = Path("/dev/splitseat")  # devtmpfs: /run is mounted nodev
PLAYERS = ("p1", "p2")
SYS_INPUT = Path("/sys/class/input")
POLL_SECONDS = 0.5

BTN_SOUTH = 0x130
EV_KEY = 1
EVENT = struct.Struct("llHHi")
SYS_PIDFD_GETFD = 438
SYSNAME_LEN = 64
UI_GET_SYSNAME = (2 << 30) | (SYSNAME_LEN << 16) | (ord("U") << 8) | 44

libc = ctypes.CDLL(None, use_errno=True)


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


# --- Physical controllers ---------------------------------------------------

def has_key(bitmap, code):
    """Test a bit in a sysfs capability bitmap (64-bit words, highest first)."""
    words = bitmap.split()[::-1]
    index, bit = divmod(code, 64)
    return index < len(words) and bool(int(words[index], 16) >> bit & 1)


def is_uinput(input_dir):
    # Bluetooth pads can live under /sys/devices/virtual/misc/uhid, so match
    # only the uinput location.
    return "/devices/virtual/input/" in str(input_dir)


def identity(input_dir):
    """Name a controller in a way that survives a reconnect."""
    return read(input_dir / "uniq") or read(input_dir / "phys") or str(input_dir)


def physical_pads():
    """Return {identity: input directory} for connected gamepads."""
    pads = {}
    for event in SYS_INPUT.glob("event*"):
        input_dir = (event / "device").resolve()
        if is_uinput(input_dir):
            continue
        if has_key(read(input_dir / "capabilities/key"), BTN_SOUTH):
            pads[identity(input_dir)] = input_dir
    return pads


def nodes_of(input_dir):
    """Return {node name: (major, minor)} for an input device."""
    nodes = {}
    for child in [*input_dir.glob("event*"), *input_dir.glob("js*")]:
        numbers = read(child / "dev")
        if numbers:
            major, minor = numbers.split(":")
            nodes[child.name] = (int(major), int(minor))
    return nodes


def pressed(fd):
    """Drain an event fd and report whether a button went down."""
    down = False
    while True:
        try:
            data = os.read(fd, EVENT.size * 64)
        except BlockingIOError:
            return down
        for _, _, kind, _, value in EVENT.iter_unpack(data):
            down |= kind == EV_KEY and value == 1


def assign():
    """Ask each player to press a button; return {identity: player}."""
    owners = {}
    for player in PLAYERS:
        print(f"{player}: press a button on your controller...", flush=True)
        while player not in owners.values():
            fds = {}
            for pad, input_dir in physical_pads().items():
                if pad in owners:
                    continue
                for name in nodes_of(input_dir):
                    if name.startswith("event"):
                        try:
                            fd = os.open(f"/dev/input/{name}", os.O_RDONLY | os.O_NONBLOCK)
                        except OSError:
                            continue
                        fds[fd] = (pad, read(input_dir / "name"))
            try:
                # Time out regularly to notice newly connected controllers.
                for fd in select.select(list(fds), [], [], 2)[0]:
                    try:
                        if not pressed(fd):
                            continue
                    except OSError:
                        continue
                    pad, name = fds[fd]
                    owners[pad] = player
                    print(f"{player}: {name}", flush=True)
                    break
            finally:
                for fd in fds:
                    os.close(fd)
    return owners


# --- Virtual pads -----------------------------------------------------------

def player_of(pid):
    try:
        environ = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return None
    for entry in environ.split(b"\0"):
        if entry.startswith(b"SPLITSEAT_PLAYER="):
            player = entry.split(b"=", 1)[1].decode(errors="replace")
            return player if player in PLAYERS else None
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


def virtual_pads():
    """Yield (player, input directory) for each uinput device they created.

    The kernel doesn't record which process made a uinput device, but the
    creator's open fd can report the device's name.
    """
    seen = set()
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        pid = int(proc.name)
        player = player_of(pid)
        if not player:
            continue
        try:
            links = [(int(f), os.readlink(proc / "fd" / f)) for f in os.listdir(proc / "fd")]
        except OSError:
            continue
        for number, target in links:
            if target.rsplit("/", 1)[-1] != "uinput":
                continue
            try:
                fd = copy_fd(pid, number)
            except OSError:
                continue
            buffer = bytearray(SYSNAME_LEN)
            try:
                fcntl.ioctl(fd, UI_GET_SYSNAME, buffer)
            except OSError:
                continue  # opened, but no device created yet
            finally:
                os.close(fd)
            name = buffer.split(b"\0", 1)[0].decode()
            if name and name not in seen:
                seen.add(name)
                yield player, (SYS_INPUT / name).resolve()


# --- Keeping the player directories up to date ------------------------------

def sync(directory, wanted, uid, gid):
    """Make a directory hold exactly the wanted nodes; return the changes."""
    current = {}
    for path in directory.iterdir():
        info = path.lstat()
        current[path.name] = (os.major(info.st_rdev), os.minor(info.st_rdev))
    removed = [name for name in current if wanted.get(name) != current[name]]
    added = [name for name in wanted if current.get(name) != wanted[name]]
    for name in removed:
        (directory / name).unlink()
    for name in added:
        path = directory / name
        os.mknod(path, stat.S_IFCHR | 0o600, os.makedev(*wanted[name]))
        os.chown(path, uid, gid)  # also signals SDL's inotify watch
    return added, removed


def run():
    uid = int(os.environ.get("SUDO_UID", 0))
    gid = int(os.environ.get("SUDO_GID", 0))
    if not uid:
        sys.exit("start this with sudo from your desktop user")
    if ROOT.exists():
        sys.exit(f"{ROOT} exists: another broker is running, or one crashed.\n"
                 f"If none is running: ./splitseat.sh stop; sudo rm -r {ROOT}")

    owners = assign()
    ROOT.mkdir(mode=0o755)
    try:
        for player in PLAYERS:
            (ROOT / player).mkdir(mode=0o755)
        print("Ready. Start the players, and leave this running (Ctrl+C to quit).", flush=True)
        while True:
            wanted = {player: {} for player in PLAYERS}
            labels = {}
            found = [(owners[pad], path, "physical")
                     for pad, path in physical_pads().items() if pad in owners]
            found += [(player, path, "virtual") for player, path in virtual_pads()]
            for player, input_dir, kind in found:
                for name, numbers in nodes_of(input_dir).items():
                    wanted[player][name] = numbers
                    labels[name] = f"{read(input_dir / 'name')} [{kind}]"
            for player in PLAYERS:
                added, removed = sync(ROOT / player, wanted[player], uid, gid)
                for name in removed:
                    print(f"{player} - {name}", flush=True)
                for name in added:
                    print(f"{player} + {name}  {labels[name]}", flush=True)
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print()
    finally:
        shutil.rmtree(ROOT, ignore_errors=True)


def watch():
    """Read the nodes each container sees and report button presses."""
    if not ROOT.exists():
        sys.exit("the broker isn't running")
    print("Press buttons on each controller (Ctrl+C to quit).", flush=True)
    fds = {}
    try:
        while True:
            paths = {str(p) for p in ROOT.glob("*/event*")}
            for path in [p for p in fds if p not in paths]:
                os.close(fds.pop(path))
            for path in paths - fds.keys():
                try:
                    fds[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                except OSError:
                    pass
            by_fd = {fd: path for path, fd in fds.items()}
            for fd in select.select(list(by_fd), [], [], 0.5)[0]:
                path = Path(by_fd[fd])
                try:
                    if pressed(fd):
                        name = read(SYS_INPUT / path.name / "device/name")
                        print(f"{path.parent.name}  {path.name}  {name}", flush=True)
                except OSError:
                    os.close(fds.pop(str(path)))
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    commands = {"run": run, "watch": watch}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    if os.geteuid() != 0:
        sys.exit("run this with sudo")
    commands[sys.argv[1]]()
