"""Runs a session in Game Mode, inside a KWin of its own.

Game Mode shows one window per game, so it can't show several players at once. We
start KWin as that one window, and it starts `splitsteam play` again inside:

    Steam -> SplitSteam (this file) -> kwin_wayland -> SplitSteam -> containers
"""
import ctypes
import os
import shlex
import shutil
import signal
import subprocess

from . import paths, session
from .paths import Problem
from .tiling import FALLBACK, SCREEN_VARIABLE, Screen

SOCKET = "splitsteam-0"
QUIT_SECONDS = session.STOP_SECONDS + 15


def needed(environ):
    """Whether we're in Game Mode, where programs only get an X11 display."""
    if SCREEN_VARIABLE in environ or not environ.get("DISPLAY"):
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
    return Screen("Game Mode", width, height, rate if rate > 0 else FALLBACK.refresh)


def kwin_command(display, screen, inside):
    """inside is the command that KWin runs. KWin quits when it does."""
    return ["kwin_wayland", "--x11-display", display,
            "--width", str(screen.width), "--height", str(screen.height),
            "--socket", SOCKET, "--no-lockscreen", "--no-global-shortcuts",
            "--exit-with-session", shlex.join(inside)]


def inside_command(environ, layout):
    """Start us again, without the settings folder that is only for this KWin."""
    folder = environ.get("XDG_CONFIG_HOME")
    restore = [f"XDG_CONFIG_HOME={folder}"] if folder else ["-u", "XDG_CONFIG_HOME"]
    command = ["env", *restore, str(paths.RELEASE / "bin/splitsteam"), "play"]
    return command + (["--layout", layout] if layout else [])


def play(say, layout=None):
    """Run the session inside KWin, and return its exit code."""
    if not shutil.which("kwin_wayland"):
        raise Problem("kwin_wayland is missing, and Game Mode needs it")
    display = os.environ["DISPLAY"]
    session.clean_environ(os.environ)
    screen = read_screen(display)
    say(f"   Game Mode, {screen.width}x{screen.height} at {screen.refresh} Hz")

    # KWin saves its settings and screens. Keep those away from the desktop's.
    settings = paths.STATE / "kwin"
    settings.mkdir(parents=True, exist_ok=True)
    command = kwin_command(display, screen, inside_command(os.environ, layout))
    environ = {**os.environ, "XDG_CONFIG_HOME": str(settings),
               SCREEN_VARIABLE: f"{screen.width}x{screen.height}@{screen.refresh}"}
    environ.pop("WAYLAND_DISPLAY", None)

    stopping = []
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda number, _frame: stopping.append(number))
    kwin = session.start_logged(command, paths.STATE / "kwin.log", environ)
    try:
        while kwin.poll() is None and not stopping:
            wait(kwin, 0.5)
        if stopping:
            say("   Asked to stop")
            # The session cleans up by itself, and then KWin quits.
            inner = session.session_pid()
            if inner:
                os.kill(inner, signal.SIGTERM)
            else:
                kwin.terminate()
            wait(kwin, QUIT_SECONDS)
    finally:
        if kwin.poll() is None:
            kwin.kill()
            kwin.wait()
        kwin.logger.join(1)
        # Left over if KWin or the session was killed. If a session is still
        # running, then it isn't ours.
        if session.session_pid() is None:
            session.stop_players()
    return 128 + stopping[0] if stopping else kwin.returncode


def wait(process, seconds):
    try:
        process.wait(seconds)
    except subprocess.TimeoutExpired:
        pass
