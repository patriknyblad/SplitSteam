#!/usr/bin/python3
"""Keeps the picture in the shape or size that the players chose.

When Gamescope's window gets another size, Gamescope gives that to Steam and the games.
If the picture should be 16:9, or smaller to be faster, we ask Gamescope for that instead,
in the way that Steam does. Gamescope scales it to the window, and makes the rest black.

X11 comes with Gamescope, so this uses it through ctypes instead of adding a package.
"""
import ctypes
import os
import sys
import time

PROPERTY = b"GAMESCOPE_XWAYLAND_MODE_CONTROL"  # which X server, width, height, may be larger
XA_CARDINAL, REPLACE = 6, 0  # from X11/Xatom.h and X11/X.h
WAIT_SECONDS = 0.5


def number(text):
    return int(text) if text and text.isdigit() and int(text) else 0


def wanted(size, environ):
    """The picture for a window of this size. The same as picture() in session.py."""
    width, height = size
    limit = number(environ.get("PICTURE_HEIGHT"))
    if not environ.get("PICTURE_SHAPE"):
        return number(environ.get("PICTURE_WIDTH")) or width, limit or height
    across, down = map(int, environ["PICTURE_SHAPE"].split(":"))
    if limit and limit < height:  # nothing changes if the picture is lower already
        height = limit
    if width * down > height * across:
        width = height * across // down
    else:
        height = width * down // across
    return max(2, width // 2 * 2), max(2, height // 2 * 2)


class Display:
    """The X server that Steam uses."""

    def __init__(self):
        self.x11 = ctypes.CDLL("libX11.so.6")
        pointer, word, whole = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int
        for name, result, arguments in (
                ("XOpenDisplay", pointer, (ctypes.c_char_p,)),
                ("XDefaultRootWindow", word, (pointer,)),
                ("XInternAtom", word, (pointer, ctypes.c_char_p, whole)),
                ("XGetGeometry", whole, (pointer, word, *[pointer] * 7)),
                ("XSync", whole, (pointer, whole)),
                ("XChangeProperty", whole,
                 (pointer, word, word, word, whole, whole, pointer, whole))):
            function = getattr(self.x11, name)
            function.restype, function.argtypes = result, arguments
        self.display = self.x11.XOpenDisplay(None)
        if not self.display:
            sys.exit("splitsteam: the picture's shape can't be set, without a display")
        self.root = self.x11.XDefaultRootWindow(self.display)
        self.atom = self.x11.XInternAtom(self.display, PROPERTY, 0)

    def size(self):
        # If the display is gone, Xlib ends this program.
        numbers = [ctypes.c_ulong() for _ in range(7)]  # window, x, y, width, height, ...
        self.x11.XGetGeometry(self.display, self.root, *map(ctypes.byref, numbers))
        return numbers[3].value, numbers[4].value

    def ask(self, size):
        values = (ctypes.c_ulong * 4)(0, *size, 1)  # Xlib wants longs for 32 bits
        self.x11.XChangeProperty(self.display, self.root, self.atom, XA_CARDINAL, 32, REPLACE,
                                 values, 4)
        self.x11.XSync(self.display, 0)


def follow(display, environ, running):
    """Whenever the size isn't what we asked for, it's the new size of the window."""
    asked = None
    while running():
        size = display.size()
        if size != asked:
            asked = wanted(size, environ)
            if asked != size:
                display.ask(asked)
        time.sleep(WAIT_SECONDS)


if __name__ == "__main__":
    steam = os.getppid()
    follow(Display(), os.environ, lambda: os.getppid() == steam)
