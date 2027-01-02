"""Game Mode: what we can find out there, without a desktop."""
import ctypes
import threading
from pathlib import Path

from .paths import Problem
from .tiling import FALLBACK, Screen

X_SOCKETS = Path("/tmp/.X11-unix")
COUNTER = b"GAMESCOPE_INPUT_COUNTER"
AWAKE_SECONDS = 20  # Steam's shortest times are longer
CARDINAL = 6  # XA_CARDINAL


def needed(environ):
    """Whether we're in Game Mode, where programs only get an X11 display."""
    # Versions until 0.9.2 had a desktop in there. An update from those starts us inside it.
    if "SPLITSTEAM_SCREEN" in environ or not environ.get("DISPLAY"):
        return False
    return (not environ.get("WAYLAND_DISPLAY")
            or "gamescope" in environ.get("XDG_CURRENT_DESKTOP", "").lower())


def read_screen(display):
    """Return the size and refresh rate of an X11 display."""
    pointer = ctypes.c_void_p
    try:
        x11, randr = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXrandr.so.2")
        for function, result, *arguments in (
                (x11.XOpenDisplay, pointer, ctypes.c_char_p),
                (x11.XDefaultScreen, ctypes.c_int, pointer),
                (x11.XDefaultRootWindow, ctypes.c_ulong, pointer),
                (x11.XDisplayWidth, ctypes.c_int, pointer, ctypes.c_int),
                (x11.XDisplayHeight, ctypes.c_int, pointer, ctypes.c_int),
                (x11.XCloseDisplay, ctypes.c_int, pointer),
                (randr.XRRGetScreenInfo, pointer, pointer, ctypes.c_ulong),
                (randr.XRRConfigCurrentRate, ctypes.c_short, pointer),
                (randr.XRRFreeScreenConfigInfo, None, pointer)):
            function.restype, function.argtypes = result, arguments
    except (OSError, AttributeError) as error:
        raise Problem(f"can't read the size of the screen: {error}") from None
    connection = x11.XOpenDisplay(display.encode())
    if not connection:
        raise Problem(f"can't open the display {display}")
    try:
        number = x11.XDefaultScreen(connection)
        width = x11.XDisplayWidth(connection, number)
        height = x11.XDisplayHeight(connection, number)
        info = randr.XRRGetScreenInfo(connection, x11.XDefaultRootWindow(connection))
        rate = 0
        if info:
            rate = randr.XRRConfigCurrentRate(info)
            randr.XRRFreeScreenConfigInfo(info)
    finally:
        x11.XCloseDisplay(connection)
    return Screen(width, height, rate if rate > 0 else FALLBACK.refresh)


# --- The screen saver is Steam's

def displays():
    """The X11 displays of this PC. Steam's is another one than that of its games."""
    return sorted(f":{path.name[1:]}" for path in X_SOCKETS.glob("X*") if path.name[1:].isdigit())


def raise_counter(display):
    """Do as if somebody had pressed a key, without pressing one. Returns False if it isn't Steam's.

    Gamescope counts what comes from the keyboard and mouse, and writes that number on the
    display of Steam, which starts its screen saver if it stays the same for too long.
    """
    pointer, number = ctypes.c_void_p, ctypes.c_ulong
    try:
        x11 = ctypes.CDLL("libX11.so.6")
    except OSError:
        return False
    x11.XOpenDisplay.restype, x11.XOpenDisplay.argtypes = pointer, [ctypes.c_char_p]
    x11.XDefaultRootWindow.restype, x11.XDefaultRootWindow.argtypes = number, [pointer]
    x11.XInternAtom.restype = number
    x11.XInternAtom.argtypes = [pointer, ctypes.c_char_p, ctypes.c_int]
    x11.XGetWindowProperty.argtypes = [
        pointer, number, number, ctypes.c_long, ctypes.c_long, ctypes.c_int, number,
        ctypes.POINTER(number), ctypes.POINTER(ctypes.c_int), *[ctypes.POINTER(number)] * 2,
        ctypes.POINTER(pointer)]
    x11.XChangeProperty.argtypes = [pointer, number, number, number, ctypes.c_int, ctypes.c_int,
                                    pointer, ctypes.c_int]
    x11.XFree.argtypes = x11.XCloseDisplay.argtypes = [pointer]
    connection = x11.XOpenDisplay(display.encode())
    if not connection:
        return False
    try:
        root, counter = x11.XDefaultRootWindow(connection), x11.XInternAtom(connection, COUNTER, 1)
        if not counter:  # nobody has ever used that word there
            return False
        kind, size, items, rest = number(), ctypes.c_int(), number(), number()
        value = pointer()
        x11.XGetWindowProperty(connection, root, counter, 0, 1, 0, CARDINAL,
                               *map(ctypes.byref, (kind, size, items, rest, value)))
        found = ctypes.cast(value, ctypes.POINTER(number))[0] if value and items.value else None
        if value:
            x11.XFree(value)
        if found is None:
            return False
        data = number((found + 1) % 2 ** 32)
        x11.XChangeProperty(connection, root, counter, CARDINAL, 32, 0, ctypes.byref(data), 1)
        return True
    finally:
        x11.XCloseDisplay(connection)  # also sends what is waiting


class Awake:
    """Keeps Steam's screen saver away until it's closed. Steam can't see the players' controllers."""

    def __init__(self, missing):
        self.missing = missing  # called if there is no counter
        self.ended = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        told = False
        while True:
            if not sum(map(raise_counter, displays())) and not told:
                told = True
                self.missing()
            if self.ended.wait(AWAKE_SECONDS):
                return

    def close(self):
        self.ended.set()
        self.thread.join(1)
