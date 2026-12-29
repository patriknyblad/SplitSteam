"""The splitsteam command."""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from . import inputs, library, nested, paths, session, tiling, update
from .client import BrokerClient
from .paths import PLAYERS, Problem


def say(text):
    try:
        print(text, flush=True)
    except OSError:
        pass  # the terminal is gone; cleaning up matters more


def cmd_play(args):
    """Everything is also logged, because nobody sees our output in Steam."""
    paths.STATE.mkdir(parents=True, exist_ok=True)
    outer = nested.needed(os.environ)
    keep = tiling.SCREEN_VARIABLE in os.environ or session.session_pid()
    with open(paths.STATE / "play.log", "a" if keep else "w", buffering=1) as log:
        def tell(text):
            say(text)
            log.write(text + "\n")

        try:
            return (nested if outer else session).play(tell, args.layout)
        except Problem as problem:
            tell(f"❌ {problem}")
            return 1
        except Exception:
            tell(traceback.format_exc())
            return 1


def cmd_stop(_args):
    pid = session.session_pid()
    if pid is None:
        session.stop_players()  # left over if a session was killed
        say("No session is running.")
        return
    os.kill(pid, signal.SIGTERM)
    for _ in range(80):
        if session.session_pid() != pid:
            say("✅ Session ended.")
            return
        time.sleep(0.5)
    raise Problem("the session is still shutting down. Try again in a moment")


def checks():
    """Yield (what, passed, what to do about it)."""
    yield f"splitsteam {paths.version()}", True, ""
    yield "podman", bool(shutil.which("podman")), "run the installer again"
    if paths.STORAGE.is_symlink():
        yield (f"storage: {os.readlink(paths.STORAGE)}",
               (paths.STORAGE / paths.STORAGE_MARKER).exists(), "connect that drive")
    try:
        image = paths.image()
        present = subprocess.run([*paths.podman_command(), "image", "exists", image],
                                 check=False).returncode == 0
    except (Problem, OSError):
        present = False
    yield "player image", present, "run the installer again"
    try:
        broker = BrokerClient()
        broker.ask("status")
        broker.close()
        yield "controller service", True, ""
    except Problem:
        yield "controller service", False, "run the installer again"
    yield "Wayland session", bool(os.environ.get("WAYLAND_DISPLAY")), "use Desktop Mode"
    try:
        screen = tiling.main_screen()
        yield (f"screen {screen.name}, {screen.width}x{screen.height} "
               f"at {screen.refresh} Hz"), True, ""
    except Problem as problem:
        yield "screen", False, str(problem)
    yield ("sound", Path(os.environ.get("XDG_RUNTIME_DIR", "/"), "pulse/native").exists(),
           "check that PipeWire is running")
    yield "/dev/dri", Path("/dev/dri").is_dir(), "no graphics driver is loaded"
    yield ("/dev/uinput is writable", os.access("/dev/uinput", os.W_OK),
           "log out and in; if that doesn't help, Steam's udev rules are missing")


def cmd_doctor(args):
    if args.input:
        return inputs.watch(say)
    if args.gpu:
        command = [*paths.podman_command(), "run", "--rm", "--pull=never",
                   "--userns", "keep-id:uid=1000,gid=1000",
                   "--security-opt", "label=disable", "--device", "/dev/dri",
                   "-e", "XDG_RUNTIME_DIR=/tmp/xdg", paths.image(),
                   "vulkaninfo", "--summary"]
        return subprocess.run(command, check=False).returncode
    failed = False
    for what, passed, advice in checks():
        say(f"  ✓ {what}" if passed else f"  ❌ {what}: {advice}")
        failed |= not passed
    return int(failed)


def cmd_logs(args):
    if args.which == "broker":
        return subprocess.run(["journalctl", "--no-pager", "-n", "100",
                               "-u", "splitsteam-broker.service"], check=False).returncode
    path = paths.STATE / f"{args.which}.log"
    if not path.exists():
        raise Problem(f"no log yet: {path}")
    say(path.read_text(errors="replace").rstrip())
    print(path, file=sys.stderr)


def cmd_add_to_steam(args):
    if args.check:  # for the installer
        if library.added(paths.HOME / library.games.STEAM):
            return 0
        if not shutil.which(library.TOOL):
            return 5
        return 3 if library.running(paths.HOME) else 4
    return library.add(say)


def cmd_update(args):
    """The same as the one-liner in README.md: run the newest installer."""
    with tempfile.TemporaryFile() as script:
        try:
            done = subprocess.run(update.curl("install.sh"), check=False, stdout=script)
        except FileNotFoundError:
            raise Problem("curl is missing. Run: splitsteam doctor") from None
        if done.returncode:
            raise Problem("can't download the installer. Nothing was changed.\n"
                          "Check your connection, and try again")
        script.seek(0)
        os.dup2(script.fileno(), 0)
    # Become the installer: it may delete the release that we're running from, and
    # Ctrl+C must reach only it. Its questions use the terminal, not stdin.
    os.execvp("bash", ["bash", "-s", "--"] + ["--yes"] * args.yes)


def cmd_rollback(args):
    # The installer owns releases, so it also does this.
    command = ["bash", str(paths.RELEASE / "install.sh"), "--rollback"]
    return subprocess.run(command + ["--yes"] * args.yes, check=False).returncode


def cmd_version(_args):
    say(paths.version())


def layout_name(text):
    tiling.parse_grid(text)  # argparse reports the ValueError
    return text


def parser():
    top = argparse.ArgumentParser(prog="splitsteam",
                                  description="Up to eight players. One screen.")
    commands = top.add_subparsers(dest="command", required=True, metavar="command")
    play = commands.add_parser("play", help="start a session")
    play.add_argument("--layout", type=layout_name, metavar="LAYOUT",
                      help="how to split the screen: side-by-side, top-bottom, or columns "
                           "and rows such as 3x2 (default: what you chose last)")
    play.set_defaults(run=cmd_play)
    commands.add_parser("stop", help="end the session").set_defaults(run=cmd_stop)
    doctor = commands.add_parser("doctor", help="check that everything is ready")
    tests = doctor.add_mutually_exclusive_group()
    tests.add_argument("--gpu", action="store_true",
                       help="show the graphics driver the players get")
    tests.add_argument("--input", action="store_true",
                       help="show which player receives each button press")
    doctor.set_defaults(run=cmd_doctor)
    logs = commands.add_parser("logs", help="show a log")
    logs.add_argument("which", choices=["play", "join", *PLAYERS, "kwin", "broker", "install"])
    logs.set_defaults(run=cmd_logs)
    add = commands.add_parser("add-to-steam", help="add splitsteam to your Steam library")
    add.add_argument("--check", action="store_true", help=argparse.SUPPRESS)
    add.set_defaults(run=cmd_add_to_steam)
    updating = commands.add_parser("update", help="install the newest version")
    updating.add_argument("--yes", action="store_true", help="don't ask")
    updating.set_defaults(run=cmd_update)
    rollback = commands.add_parser("rollback", help="go back to the previous version")
    rollback.add_argument("--yes", action="store_true", help="don't ask")
    rollback.set_defaults(run=cmd_rollback)
    commands.add_parser("version", help="show the version").set_defaults(run=cmd_version)
    return top


def main():
    args = parser().parse_args()
    if os.geteuid() == 0:
        sys.exit("error: run this as your normal user, not as root")
    try:
        sys.exit(args.run(args))
    except Problem as problem:
        sys.exit(f"❌ {problem}")
