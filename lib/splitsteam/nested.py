"""Runs a session in Game Mode, inside a second KWin of the PC.

For kwin=pc. With kwin=own, see own_kwin.py.

Game Mode shows one window per game, so it can't show several players at once. We
start KWin as that one window, and it starts `splitsteam play` again inside:

    Steam -> SplitSteam (this file) -> kwin_wayland -> SplitSteam -> containers
"""
import os
import shlex
import shutil
import signal
import subprocess

from . import paths, session
from .game_mode import needed, read_screen  # noqa: F401
from .paths import Problem
from .tiling import SCREEN_VARIABLE

SOCKET = "splitsteam-0"
QUIT_SECONDS = session.STOP_SECONDS + 15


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
