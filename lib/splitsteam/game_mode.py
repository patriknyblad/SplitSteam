"""Game Mode: what we can find out there, without a desktop."""
import ctypes

from .paths import Problem
from .tiling import FALLBACK, Screen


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
