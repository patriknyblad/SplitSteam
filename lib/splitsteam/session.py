"""One two-player session, from joining to cleaning up."""
import contextlib
import fcntl
import os
import shutil
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import games, layers, lobby, paths, shortcuts, tiling, update
from .client import BrokerClient
from .paths import PLAYERS, Problem, container

NETWORK = "splitsteam"
REVEAL_SECONDS = 2  # from a player's process to a picture
STOP_SECONDS = 15  # Steam needs a moment to save its state
NOTICE_VARIABLE = "SPLITSTEAM_NOTICE"  # for the join screen, after an update
HOST_STEAM_VARIABLES = ("LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT")


def clean_environ(environ):
    """Drop what the host's Steam adds; it breaks other programs."""
    for name in HOST_STEAM_VARIABLES:
        environ.pop(name, None)


def host_socket(name, runtime):
    return name if name.startswith("/") else f"{runtime}/{name}"


def picture(settings, screen):
    """The sizes for a player's Gamescope, as environment variables.

    OUTPUT is the window. WIDTH and HEIGHT are what games see; Gamescope scales
    that to the window if the user chose something else.
    """
    width, height = tiling.half(screen, settings["layout"])
    return {
        "OUTPUT_WIDTH": width, "OUTPUT_HEIGHT": height,
        "WIDTH": settings["width"] or width, "HEIGHT": settings["height"] or height,
        "REFRESH": settings["refresh"] or screen.refresh,
        "GAMESCOPE_ARGS": settings["gamescope_args"],
    }


def podman_args(player, image, sizes, data, wayland, runtime, ntsync=False, extra=()):
    """The podman command line for one player. sizes comes from picture()."""
    args = [
        *paths.podman_command(), "run", "--rm", "--replace", "--init", "--pull=never",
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
    ]
    for key, value in sizes.items():
        args += ["-e", f"{key}={value}"]
    if ntsync:
        args += ["--device", "/dev/ntsync"]
    return [*args, *extra, image]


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
            yield lock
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
    paths.check_storage()
    if subprocess.run([*paths.podman_command(), "image", "exists", image], check=False).returncode:
        raise Problem("the player image is missing. Run the installer again to repair it")


def join(broker, say):
    """Without the join screen: ask in the terminal."""
    for player in PLAYERS:
        broker.ask("assign", player=player)
        say(f"🎮 {player}: press a button on your controller")
        while True:
            event = broker.event()
            if event["event"] == "joined":
                say(f"   ✓ {event['name']}")
                break


def start_logged(args, log, environ=None):
    """Start a program, and copy its output to a log file.

    Through a pipe, because SELinux doesn't let Podman's network helpers write
    to a file in the home folder, and their errors would be lost.
    """
    # Its own process group, so that Ctrl+C reaches only us.
    process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, bufsize=0, start_new_session=True,
                               env=environ)

    def copy():
        with process.stdout, open(log, "wb", buffering=0) as output:
            shutil.copyfileobj(process.stdout, output)

    # A daemon, so that a helper that outlives Podman can't keep us running.
    process.logger = threading.Thread(target=copy, daemon=True)
    process.logger.start()
    return process


def share_pc_programs(say):
    """Give both players the PC's non-Steam games. Returns Podman's options per player.

    Without such games, the containers see nothing of the PC's files. Whatever goes
    wrong here, the players can still play their Steam games.
    """
    none = {player: [] for player in PLAYERS}
    try:
        entries, source = shortcuts.on_this_pc(paths.HOME)
        for player in PLAYERS:
            shortcuts.share(entries, source, paths.PLAYER_DATA / player, say)
        if not entries:
            return none
        home = paths.HOME.resolve()
        if layers.target(home) == layers.PLAYER_HOME:
            say("   ⚠️  Non-Steam games don't work if your user is called \"player\"")
            return none
        store = paths.PLAYER_DATA.resolve() / "layers"
        plan = layers.make_plan(home, store, shortcuts.commands(entries))
        found = layers.usable(plan.layers, store)
        for folder in plan.layers:
            if folder not in found:
                say(f"   ⚠️  The players can't see {folder}: its drive can't have layers")
        return {player: layers.podman_args(plan, found, store / player) for player in PLAYERS}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        say(f"   ⚠️  The PC's non-Steam games don't work this time: {error}")
        return none


def start_players(image, sizes, extra):
    runtime = os.environ["XDG_RUNTIME_DIR"]
    wayland = host_socket(os.environ["WAYLAND_DISPLAY"], runtime)
    if subprocess.run([*paths.podman_command(), "network", "exists", NETWORK], check=False).returncode:
        subprocess.run([*paths.podman_command(), "network", "create", NETWORK], check=True,
                       stdout=subprocess.DEVNULL)
    running = {}
    try:
        for player in PLAYERS:
            prepare_player(paths.PLAYER_DATA / player)
            args = podman_args(player, image, sizes, paths.PLAYER_DATA, wayland,
                               runtime, ntsync=Path("/dev/ntsync").exists(),
                               extra=extra[player])
            log = paths.STATE / f"{player}.log"
            if log.exists():
                log.replace(log.with_suffix(".old.log"))
            running[player] = start_logged(args, log)
    except BaseException:
        stop_players(running)
        raise
    return running


def watch(broker, running, tiler, say, window=None):
    """Return when both players have quit. Return the exit codes.

    The join screen stays until both players have a window to show.
    """
    codes = {}
    close_at = None
    while len(codes) < len(running):
        try:
            tiler.update({player: container(player)
                          for player in running if player not in codes})
        except Problem as problem:  # playable without it
            say(f"   ⚠️  {problem}")
        if window and close_at is None and len(tiler.placed) >= len(running):
            close_at = time.monotonic() + REVEAL_SECONDS
        if window and (codes or close_at and time.monotonic() > close_at):
            window.close()
            window = None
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
    subprocess.run([*paths.podman_command(), "stop", "--ignore", "--time", str(STOP_SECONDS), *names],
                   check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for process in (running or {}).values():
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:  # stopped before its container existed
            process.kill()
            process.wait()
        process.logger.join(1)  # the last lines
    # Catches a container that appeared after the stop.
    subprocess.run([*paths.podman_command(), "rm", "--force", "--ignore", lobby.CONTAINER, *names],
                   check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def interrupt(number, _frame):
    # Once is enough: a second signal must not interrupt the cleanup.
    for each in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(each, signal.SIG_IGN)
    raise SystemExit(128 + number)


def choose(broker, image, settings, screen, updater, say):
    """Let the players join and choose the layout. Return the join screen, or None.

    None means that they left it, or updated. Changes settings["layout"].
    """
    wayland = host_socket(os.environ["WAYLAND_DISPLAY"], os.environ["XDG_RUNTIME_DIR"])
    window = lobby.Window(lobby.podman_args(image, wayland, screen), paths.STATE / "join.log")
    try:
        window.wait_until_ready()
        room = lobby.Lobby(settings["layout"])
        action = lobby.run(broker, window, room, updater, say)
    except BaseException:
        window.close()
        raise
    settings["layout"] = room.layout
    if action != "exit":
        lobby.remember_layout(room.layout)
    if action == "start":
        return window
    window.close()
    return None


def play(say, layout=None):
    image, settings = paths.image(), paths.config()
    if settings["layout"] not in tiling.LAYOUTS:
        raise Problem(f"layout in {paths.CONFIG} must be {' or '.join(tiling.LAYOUTS)}")
    settings["layout"] = layout or lobby.last_layout() or settings["layout"]
    clean_environ(os.environ)
    check_ready(image)
    notice = os.environ.pop(NOTICE_VARIABLE, None)
    with session_lock() as lock:
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(number, interrupt)
        try:
            screen = tiling.main_screen()
        except Problem as problem:
            screen = tiling.FALLBACK
            say(f"   ⚠️  {problem}. Using {screen.width}x{screen.height}")
        with contextlib.closing(BrokerClient()) as broker:
            broker.ask("start")
            window = None
            updater = update.Updater(lock, notice)
            try:
                window = choose(broker, image, settings, screen, updater, say)
                if updater.restart is not None:
                    say("   Starting again after the update")
                elif not window:
                    say("   Nobody started")
                    return 0
            except lobby.NoWindow as problem:  # we can do without
                say(f"   ⚠️  {problem}")
                join(broker, say)
            try:
                codes = {}
                if updater.restart is None:
                    codes = run_players(broker, image, settings, screen, say, window)
            finally:
                if window:
                    window.close()
        failed = [player for player, code in codes.items() if code]
        if failed:
            raise Problem(f"{' and '.join(failed)} ended with an error. "
                          f"See: splitsteam logs {failed[0]}")
    if updater.restart is not None:
        become_current(updater.restart, layout)
    return 0


def become_current(notice, layout):
    """Replace this process with the splitsteam that is installed now."""
    command = [str(paths.DATA / "current/bin/splitsteam"), "play"]
    os.environ[NOTICE_VARIABLE] = notice
    os.execv(command[0], command + (["--layout", layout] if layout else []))


def run_players(broker, image, settings, screen, say, window):
    say("🚀 Starting both players. The first start takes a few minutes.")
    extra = {player: [] for player in PLAYERS}
    if settings["share_games"] == "yes":
        for player in PLAYERS:
            games.share(paths.HOME / games.STEAM, paths.PLAYER_DATA / player, say)
        extra = share_pc_programs(say)
    tiler = tiling.Tiler(screen, settings["layout"])
    running = start_players(image, picture(settings, screen), extra)
    try:
        return watch(broker, running, tiler, say, window)
    finally:
        say("   Cleaning up")
        stop_players(running)
        tiler.close()
