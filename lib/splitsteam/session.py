"""One two-player session, from joining to cleaning up."""
import contextlib
import fcntl
import os
import shutil
import signal
import subprocess
import threading
import uuid
from pathlib import Path

from . import paths
from .client import BrokerClient
from .paths import PLAYERS, Problem

NETWORK = "splitsteam"
STOP_SECONDS = 15  # Steam needs a moment to save its state
HOST_STEAM_VARIABLES = ("LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT")


def container(player):
    return f"splitsteam-{player}"


def clean_environ(environ):
    """Drop what the host's Steam adds; it breaks other programs."""
    for name in HOST_STEAM_VARIABLES:
        environ.pop(name, None)


def host_socket(name, runtime):
    return name if name.startswith("/") else f"{runtime}/{name}"


def podman_args(player, image, settings, data, wayland, runtime, ntsync=False):
    """The podman command line for one player."""
    width, height, refresh = (settings[key] for key in ("width", "height", "refresh"))
    args = [
        "podman", "run", "--rm", "--replace", "--init", "--pull=never",
        "--name", container(player), "--hostname", container(player),
        "--label", f"splitsteam.player={player}",
        "--network", NETWORK,
        "--userns", "keep-id:uid=1000,gid=1000",
        "--shm-size", "2g",
        # Steam sandboxes games with bubblewrap, which needs nested namespaces
        # and an unmasked /proc.
        "--security-opt", "seccomp=unconfined",
        "--security-opt", "unmask=ALL",
        "--security-opt", "label=disable",
        "--device", "/dev/dri",
        "--device", "/dev/uinput",
        # Private input directory. The broker adds and removes nodes live.
        "-v", f"/dev/splitsteam/{player}:/dev/input:rw,dev",
        "-v", f"{data}/{player}/home:/home/player",
        "-v", f"{data}/{player}/machine-id:/etc/machine-id:ro",
        "-v", f"{wayland}:/hostsock/wayland",
        "-v", f"{runtime}/pulse/native:/hostsock/pulse",
        "-e", f"SPLITSTEAM_PLAYER={player}",
        "-e", "XDG_RUNTIME_DIR=/tmp/xdg",
        "-e", "WAYLAND_DISPLAY=/hostsock/wayland",
        "-e", "PULSE_SERVER=unix:/hostsock/pulse",
        # udev events don't reach the container, so SDL must watch /dev/input.
        "-e", "SDL_JOYSTICK_DISABLE_UDEV=1",
        "-e", f"WIDTH={width}", "-e", f"HEIGHT={height}", "-e", f"REFRESH={refresh}",
        "-e", f"GAMESCOPE_ARGS={settings['gamescope_args']}",
    ]
    if ntsync:
        args += ["--device", "/dev/ntsync"]
    return args + [image]


def prepare_player(folder):
    """Create a player's folder on first use. Never changes an existing one."""
    (folder / "home").mkdir(parents=True, exist_ok=True)
    # Each player needs a stable machine ID of their own.
    machine_id = folder / "machine-id"
    if not machine_id.exists() or not machine_id.stat().st_size:
        machine_id.write_text(uuid.uuid4().hex + "\n")


@contextlib.contextmanager
def session_lock():
    """Allow one session at a time, and none during an install."""
    paths.STATE.mkdir(parents=True, exist_ok=True)
    with open(paths.LOCK, "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("splitsteam is already running, or being updated.\n"
                          "To end a session: splitsteam stop") from None
        lock.truncate(0)
        lock.write(str(os.getpid()))
        lock.flush()
        try:
            yield
        finally:
            lock.truncate(0)


def session_pid():
    """Return the running session's process ID, or None.

    Only a held lock counts, so a number left by a crash is never used.
    """
    try:
        with open(paths.LOCK) as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                text = lock.read().strip()
                return int(text) if text.isdigit() else None
    except FileNotFoundError:
        pass
    return None


def check_ready(image):
    if not os.environ.get("WAYLAND_DISPLAY") or not os.environ.get("XDG_RUNTIME_DIR"):
        raise Problem("no Wayland session here. Run this from Desktop Mode")
    if not os.access("/dev/uinput", os.W_OK):
        raise Problem("/dev/uinput is not writable, so Steam Input can't work.\n"
                      "Run: splitsteam doctor")
    if subprocess.run(["podman", "image", "exists", image], check=False).returncode:
        raise Problem("the player image is missing. Run the installer again to repair it")


def join(broker, say):
    for player in PLAYERS:
        broker.ask("assign", player=player)
        say(f"🎮 {player}: press a button on your controller")
        while True:
            event = broker.event()
            if event["event"] == "joined":
                say(f"   ✓ {event['name']}")
                break


def start_logged(args, log):
    """Start a program, and copy its output to a log file.

    Through a pipe, because SELinux doesn't let Podman's network helpers write
    to a file in the home folder, and their errors would be lost.
    """
    # Its own process group, so that Ctrl+C reaches only us.
    process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, bufsize=0, start_new_session=True)

    def copy():
        with process.stdout, open(log, "wb", buffering=0) as output:
            shutil.copyfileobj(process.stdout, output)

    # A daemon, so that a helper that outlives Podman can't keep us running.
    process.logger = threading.Thread(target=copy, daemon=True)
    process.logger.start()
    return process


def start_players(image, settings):
    runtime = os.environ["XDG_RUNTIME_DIR"]
    wayland = host_socket(os.environ["WAYLAND_DISPLAY"], runtime)
    if subprocess.run(["podman", "network", "exists", NETWORK], check=False).returncode:
        subprocess.run(["podman", "network", "create", NETWORK], check=True,
                       stdout=subprocess.DEVNULL)
    running = {}
    try:
        for player in PLAYERS:
            prepare_player(paths.PLAYER_DATA / player)
            args = podman_args(player, image, settings, paths.PLAYER_DATA, wayland,
                               runtime, ntsync=Path("/dev/ntsync").exists())
            log = paths.STATE / f"{player}.log"
            if log.exists():
                log.replace(log.with_suffix(".old.log"))
            running[player] = start_logged(args, log)
    except BaseException:
        stop_players(running)
        raise
    return running


def watch(broker, running, say):
    """Return when both players have quit. Return the exit codes."""
    codes = {}
    while len(codes) < len(running):
        event = broker.event(timeout=0.5)
        if event and event["event"] in ("connected", "disconnected"):
            say(f"   {event['player']} {event['event']}: {event['name']} ({event['kind']})")
        for player, process in running.items():
            if player not in codes and process.poll() is not None:
                codes[player] = process.returncode
                say(f"   {player} has quit")
    return codes


def stop_players(running=None):
    names = [container(player) for player in PLAYERS]
    subprocess.run(["podman", "stop", "--ignore", "--time", str(STOP_SECONDS), *names],
                   check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for process in (running or {}).values():
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:  # stopped before its container existed
            process.kill()
            process.wait()
        process.logger.join(1)  # the last lines
    # Catches a container that appeared after the stop.
    subprocess.run(["podman", "rm", "--force", "--ignore", *names],
                   check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def interrupt(number, _frame):
    # Once is enough: a second signal must not interrupt the cleanup.
    for each in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(each, signal.SIG_IGN)
    raise SystemExit(128 + number)


def play(say):
    image, settings = paths.image(), paths.config()
    clean_environ(os.environ)
    check_ready(image)
    with session_lock():
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(number, interrupt)
        with contextlib.closing(BrokerClient()) as broker:
            broker.ask("start")
            join(broker, say)
            say("🚀 Starting both players. The first start takes a few minutes.")
            running = start_players(image, settings)
            try:
                codes = watch(broker, running, say)
            finally:
                say("   Cleaning up")
                stop_players(running)
        failed = [player for player, code in codes.items() if code]
        if failed:
            raise Problem(f"{' and '.join(failed)} ended with an error. "
                          f"See: splitsteam logs {failed[0]}")
