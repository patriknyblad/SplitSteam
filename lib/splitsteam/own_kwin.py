"""KWin from the player image, in a container next to the players'.

It shows one window on the desktop or in Game Mode, and the players and the join screen are
windows inside. So it doesn't matter which KWin the PC has, or if it has one.

It shares the PC's list of processes, because kwin/tile.js tells the players' windows apart by
their process IDs. In a list of its own, those of other containers would all be 0.
"""
import contextlib
import ctypes
import os
import re
import subprocess
import time
from pathlib import Path

from . import desktop, game_mode, paths, tiling
from .paths import Problem

CONTAINER = tiling.KWIN
SOCKET = "wayland-splitsteam"
OPEN_SECONDS = 20  # normally 1
SETTLE_SECONDS = 2
STOP_SECONDS = 5


def folder():
    """Our sockets, and the scripts for KWin. At the same path inside."""
    return Path(os.environ["XDG_RUNTIME_DIR"], "splitsteam")


def podman_args(image, screen, environ, ours):
    """Needs no network, home or input devices: the PC gives it the keyboard and mouse."""
    args = [*paths.podman_command(), "run", "--rm", "--replace", "--pull=never",
            "--name", CONTAINER, "--network", "none", "--pid", "host",
            "--userns", "keep-id:uid=1000,gid=1000",
            "--security-opt", "label=disable", "--device", "/dev/dri",
            "-v", f"{ours}:{ours}",
            "-e", f"SPLITSTEAM_PID={os.getpid()}",  # it ends when we do
            "-e", f"XDG_RUNTIME_DIR={ours}/kwin",
            "-e", f"DBUS_SESSION_BUS_ADDRESS=unix:path={ours}/kwin/bus"]
    if game_mode.needed(environ):
        display = environ["DISPLAY"]
        args += ["-v", "/tmp/.X11-unix:/tmp/.X11-unix"]
        if environ.get("XAUTHORITY"):
            args += ["-v", f"{environ['XAUTHORITY']}:/hostsock/xauthority:ro",
                     "-e", "XAUTHORITY=/hostsock/xauthority"]
        where = ["--x11-display", display]
    else:
        args += ["-v", f"{desktop.wayland_socket(environ)}:/hostsock/wayland"]
        # It takes the size and the scale from the desktop.
        where = ["--wayland-display", "/hostsock/wayland", "--fullscreen", "true"]
    return [*args, image, "own-kwin.sh", *where,
            "--width", str(screen.width), "--height", str(screen.height),
            "--socket", SOCKET, "--no-lockscreen", "--no-global-shortcuts"]


def remove():
    subprocess.run([*paths.podman_command(), "rm", "--force", "--ignore", "--time",
                    str(STOP_SECONDS), CONTAINER], check=False, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --- Game Mode shows the window of the game that runs

def steam_game(pid="self"):
    """The number that Steam has for us, or 0. Gamescope looks for it in the same two places."""
    while pid not in ("0", "1"):
        try:
            group = Path("/proc", pid, "cgroup").read_text()
            words = Path("/proc", pid, "cmdline").read_text(errors="replace").split("\0")
            stat = Path("/proc", pid, "stat").read_text(errors="replace")
        except OSError:
            break
        found = re.search(r"/app-steam-app(\d+)-\d+\.scope$", group, re.MULTILINE)
        if not found and "SteamLaunch" in words:
            found = next(filter(None, (re.fullmatch(r"AppId=(\d+)", word) for word in words)), None)
        if found and int(found[1]):
            return int(found[1])
        pid = stat[stat.rindex(")") + 1:].split()[1]
    return 0


def mark_window(display, pid, game):
    """Say that the window of this process belongs to that game. Returns False if it has none yet.

    Gamescope finds out by itself for programs that Steam started, but Podman did that here.
    """
    number, pointer = ctypes.c_ulong, ctypes.c_void_p
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype, x11.XOpenDisplay.argtypes = pointer, [ctypes.c_char_p]
    x11.XDefaultRootWindow.restype, x11.XDefaultRootWindow.argtypes = number, [pointer]
    x11.XInternAtom.restype = number
    x11.XInternAtom.argtypes = [pointer, ctypes.c_char_p, ctypes.c_int]
    x11.XQueryTree.argtypes = [pointer, number, *[ctypes.POINTER(number)] * 2,
                               ctypes.POINTER(ctypes.POINTER(number)),
                               ctypes.POINTER(ctypes.c_uint)]
    x11.XGetWindowProperty.argtypes = [
        pointer, number, number, ctypes.c_long, ctypes.c_long, ctypes.c_int, number,
        ctypes.POINTER(number), ctypes.POINTER(ctypes.c_int), *[ctypes.POINTER(number)] * 2,
        ctypes.POINTER(pointer)]
    x11.XChangeProperty.argtypes = [pointer, number, number, number, ctypes.c_int, ctypes.c_int,
                                    pointer, ctypes.c_int]
    x11.XFree.argtypes = x11.XCloseDisplay.argtypes = [pointer]
    # Without this, a window that closes meanwhile would end the whole program.
    handler = ctypes.CFUNCTYPE(ctypes.c_int, pointer, pointer)(lambda *_: 0)
    x11.XSetErrorHandler.restype, x11.XSetErrorHandler.argtypes = pointer, [pointer]
    connection = x11.XOpenDisplay(display.encode())
    if not connection:
        raise Problem(f"can't open the display {display}")
    cardinal = 6  # XA_CARDINAL
    before = x11.XSetErrorHandler(handler)
    marked = False
    try:
        root, parent = number(), number()
        windows, count = ctypes.POINTER(number)(), ctypes.c_uint()
        x11.XQueryTree(connection, x11.XDefaultRootWindow(connection), ctypes.byref(root),
                       ctypes.byref(parent), ctypes.byref(windows), ctypes.byref(count))
        owner = x11.XInternAtom(connection, b"_NET_WM_PID", 0)
        for window in windows[:count.value]:
            kind, size, items, rest = number(), ctypes.c_int(), number(), number()
            value = pointer()
            x11.XGetWindowProperty(connection, window, owner, 0, 1, 0, cardinal,
                                   *map(ctypes.byref, (kind, size, items, rest, value)))
            if value and items.value:
                if ctypes.cast(value, ctypes.POINTER(number))[0] == pid:
                    data = number(game)
                    x11.XChangeProperty(connection, window,
                                        x11.XInternAtom(connection, b"STEAM_GAME", 0), cardinal,
                                        32, 0, ctypes.byref(data), 1)
                    marked = True
            if value:
                x11.XFree(value)
        if windows:
            x11.XFree(windows)
    finally:
        x11.XCloseDisplay(connection)  # also sends what is waiting
        x11.XSetErrorHandler(before)
    return marked


# --- From the start to the end

def wait_until_ready(process, ours):
    deadline = time.monotonic() + OPEN_SECONDS
    while not (ours / "kwin" / SOCKET).is_socket():
        if process.poll() is not None or time.monotonic() > deadline:
            raise Problem("SplitSteam's own KWin didn't start. See: splitsteam logs kwin")
        time.sleep(0.05)
    return deadline


def find_screens(environ):
    """The screens that it can be on. Raises Problem."""
    if game_mode.needed(environ):
        return [game_mode.read_screen(environ["DISPLAY"])]
    if not environ.get("WAYLAND_DISPLAY"):
        raise Problem("there is no desktop here. Start SplitSteam in Desktop Mode or Game Mode")
    return desktop.screens(desktop.wayland_socket(environ))


def used_screen(screens, place):
    """Which one the desktop has put our KWin on. Then it has the same size."""
    if len(screens) == 1:
        return screens[0]
    deadline = time.monotonic() + SETTLE_SECONDS
    while True:
        ours = desktop.screens(str(place))[0]
        for screen in screens:
            # A fractional scale can leave it a few pixels off.
            if abs(screen.width - ours.width) < 5 and abs(screen.height - ours.height) < 5:
                return screen
        if time.monotonic() > deadline:
            return ours
        time.sleep(0.05)


@contextlib.contextmanager
def opened(image, start_logged, say):
    """Everything in here happens inside our KWin. Gives the screen that it's on. Raises Problem.

    start_logged is the one of session.py, which imports this.
    """
    before = os.environ.get("WAYLAND_DISPLAY")
    screens = find_screens(os.environ)
    playing = game_mode.needed(os.environ)
    ours = folder()
    remove()  # left over from a crash
    (ours / "kwin").mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in (SOCKET, f"{SOCKET}.lock", "bus", "pid"):
        (ours / "kwin" / name).unlink(missing_ok=True)
    process = start_logged(podman_args(image, screens[0], os.environ, ours),
                           paths.STATE / "kwin.log")
    try:
        deadline = wait_until_ready(process, ours)
        game = steam_game() if playing else 0
        if game:
            pid = int((ours / "kwin/pid").read_text())
            while not mark_window(os.environ["DISPLAY"], pid, game):
                if time.monotonic() > deadline:
                    raise Problem("SplitSteam's own KWin has no window")
                time.sleep(0.05)
        screen = used_screen(screens, ours / "kwin" / SOCKET)
        say(f"   {'Game Mode' if playing else 'Desktop'}, "
            f"{screen.width}x{screen.height} at {screen.refresh} Hz")
        os.environ["WAYLAND_DISPLAY"] = str(ours / "kwin" / SOCKET)
        yield screen
    finally:
        os.environ.pop("WAYLAND_DISPLAY", None)
        if before is not None:
            os.environ["WAYLAND_DISPLAY"] = before
        remove()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(STOP_SECONDS)
        if process.poll() is None:
            process.kill()
            process.wait()
        process.logger.join(1)
