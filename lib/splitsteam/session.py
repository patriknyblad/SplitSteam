"""One session, from joining to cleaning up."""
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

from . import cleaner, drives, force_quit, games, layers, lobby, paths, shortcuts, tiling, update
from .client import BrokerClient
from .paths import PLAYERS, Problem, container

NETWORK = "splitsteam"
REVEAL_SECONDS = 2  # from a player's process to a picture
JOIN_SECONDS = 10  # only without the join screen
RESTART_NOTE = ".splitsteam-restart"  # in the home folder, from container/power-menu.sh
STOP_SECONDS = 15  # Steam needs a moment to save its state
NOTICE_VARIABLE = "SPLITSTEAM_NOTICE"  # for the join screen, after an update
HOST_STEAM_VARIABLES = ("LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT")


def clean_environ(environ):
    """Drop what the host's Steam adds; it breaks other programs."""
    for name in HOST_STEAM_VARIABLES:
        environ.pop(name, None)


def host_socket(name, runtime):
    return name if name.startswith("/") else f"{runtime}/{name}"


def picture(settings, screen, tiles, index, shape=None):
    """The sizes for one screen's Gamescope, as environment variables.

    OUTPUT is the window. WIDTH and HEIGHT are what games see; Gamescope scales
    that to the window if the user chose something else, and leaves the rest black.
    """
    width, height = tiles.rectangle(index, screen.width, screen.height)[2:]
    seen = settings["width"] or width, settings["height"] or height
    if shape:  # the settings can make it smaller, but it keeps its shape
        seen = tiling.fit(width, height, shape)
        if settings["height"].isdigit() and 0 < int(settings["height"]) < seen[1]:
            seen = tiling.fit(width, int(settings["height"]), shape)
    return {
        "OUTPUT_WIDTH": width, "OUTPUT_HEIGHT": height,
        "WIDTH": seen[0], "HEIGHT": seen[1],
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
            raise Problem("SplitSteam is already running, or being updated.\n"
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


def join(broker, choices, say):
    """Without the join screen: each controller gets a screen of its own."""
    broker.ask("listen", on=True)
    pads = []
    say("🎮 Press a button on each controller")
    while len(pads) < len(PLAYERS):
        event = broker.event(JOIN_SECONDS if pads else None)
        if event is None:
            break
        if event["event"] == "joined":
            pads.append(event["pad"])
            say(f"   ✓ {event['name']}. Starting in {JOIN_SECONDS} seconds, "
                "unless another one joins")
    broker.ask("listen", on=False)
    choices.screens = len(pads)
    for pad, player in zip(pads, choices.playing):
        broker.ask("assign", pad=pad, player=player)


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


def library(player):
    """What this player has from the PC's Steam."""
    return games.Library(paths.PLAYER_DATA / player,
                         paths.PLAYER_DATA.resolve() / "layers" / player / "games")


def collect_pc_games(players, say):
    for player in players:
        try:
            library(player).collect()
        except OSError as error:
            say(f"   ⚠️  {player}'s list of games couldn't be put back in order: {error}")


def has_pc_programs(settings):
    """If there are non-Steam games, which a new player won't see before a restart."""
    if settings["share_games"] != "yes":
        return False
    try:
        return bool(shortcuts.on_this_pc(paths.HOME)[0])
    except (OSError, ValueError):
        return False


def share_pc_games(players, say):
    """Give the players the PC's Steam games. Returns Podman's options per player."""
    try:
        found = games.on_this_pc(paths.HOME / games.STEAM)
        folders = sorted({game.folder.parent for game in found.values()})
        usable = layers.usable(folders, paths.PLAYER_DATA.resolve() / "layers") if folders else []
        for folder in folders:
            if folder not in usable:
                say(f"   ⚠️  The games in {folder} aren't shared: that drive, or the one with "
                    "the players, can't have layers")
        return {player: games.share(found, library(player), usable, say) for player in players}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        say(f"   ⚠️  The PC's games can't be shared this time: {error}")
        return {player: [] for player in players}


def places_on_drives(settings):
    """What the containers need that can be on another drive."""
    places = [paths.PLAYER_DATA.parent]
    if settings["share_games"] == "yes":
        with contextlib.suppress(OSError, ValueError):
            places += games.libraries(paths.HOME / games.STEAM)
        places += [point for point in layers.mount_points()
                   if any(Path(drive) in point.parents for drive in layers.DRIVES)
                   and os.access(point, os.R_OK | os.X_OK)]
    return places


@contextlib.contextmanager
def open_drives(settings, say):
    """Gives the settings, without the PC's games if their drive can't be reached."""
    with drives.opened(paths.podman_command(), places_on_drives(settings)) as worked:
        if not worked:
            if drives.private_folders([paths.PLAYER_DATA.parent]):
                raise Problem("the drive with the players' games can't be opened for them")
            say("   ⚠️  The PC's games aren't shared: their drive can't be opened for the players")
            settings = {**settings, "share_games": "no"}
        yield settings


def share_pc_programs(players, say):
    """Give the players the PC's non-Steam games. Returns Podman's options per player.

    Without such games, the containers see nothing of the PC's files. Whatever goes
    wrong here, the players can still play their Steam games.
    """
    none = {player: [] for player in players}
    try:
        entries, source = shortcuts.on_this_pc(paths.HOME)
        for player in players:
            shortcuts.share(entries, source, paths.PLAYER_DATA / player, say)
        if not entries:
            return none
        home = paths.HOME.resolve()
        if layers.target(home) == games.PLAYER_HOME:
            say("   ⚠️  Non-Steam games don't work if your user is called \"player\"")
            return none
        store = paths.PLAYER_DATA.resolve() / "layers"
        plan = layers.make_plan(home, store, shortcuts.commands(entries))
        found = layers.usable(plan.layers, store)
        for folder in plan.layers:
            if folder not in found:
                say(f"   ⚠️  The players can't see {folder}: its drive can't have layers")
        return {player: layers.podman_args(plan, found, store / player) for player in players}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        say(f"   ⚠️  The PC's non-Steam games don't work this time: {error}")
        return none


def share_pc(settings, players, say):
    """Give the players all that the PC has. Returns Podman's options per player."""
    if settings["share_games"] != "yes":
        return {player: [] for player in players}
    for player in players:
        prepare_player(paths.PLAYER_DATA / player)
    steam, other = share_pc_games(players, say), share_pc_programs(players, say)
    return {player: steam[player] + other[player] for player in players}


def start_player(player, image, sizes, extra):
    """sizes is what picture() returns, and extra has Podman's options."""
    runtime = os.environ["XDG_RUNTIME_DIR"]
    wayland = host_socket(os.environ["WAYLAND_DISPLAY"], runtime)
    folder = paths.PLAYER_DATA / player
    prepare_player(folder)
    (folder / "home" / RESTART_NOTE).unlink(missing_ok=True)
    args = podman_args(player, image, sizes, paths.PLAYER_DATA, wayland, runtime,
                       ntsync=Path("/dev/ntsync").exists(), extra=extra)
    log = paths.STATE / f"{player}.log"
    if log.exists():
        log.replace(log.with_suffix(".old.log"))
    return start_logged(args, log)


def start_players(image, sizes, extra):
    """The same for several players. sizes and extra are per player."""
    if subprocess.run([*paths.podman_command(), "network", "exists", NETWORK], check=False).returncode:
        subprocess.run([*paths.podman_command(), "network", "create", NETWORK], check=True,
                       stdout=subprocess.DEVNULL)
    running = {}
    try:
        for player in sizes:
            running[player] = start_player(player, image, sizes[player], extra[player])
    except BaseException:
        stop_players(running)
        raise
    return running


def wants_restart(player):
    """If they chose "Restart" in Steam's menu, and not "Shut down"."""
    return (paths.PLAYER_DATA / player / "home" / RESTART_NOTE).exists()


def restart_player(player, image, settings, sizes, say):
    """Start a player again, whose container has ended. The others keep playing.

    This is also how a new player gets the PC's non-Steam games: Steam keeps that list per
    account, so they have to log in first.
    """
    # Podman can still be busy with it, and its layers must be gone before the next ones.
    subprocess.run([*paths.podman_command(), "rm", "--force", "--ignore", container(player)],
                   check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    collect_pc_games([player], say)
    return start_player(player, image, sizes, share_pc(settings, [player], say)[player])


def watch(broker, running, tiler, say, window=None, restart=None):
    """Return when all players have quit. Return the exit codes.

    restart(player) returns the new process of a player who wants to start again.

    The join screen stays until all players have a window to show. After that it's only
    needed as a black background, if the tiles don't fill the screen.
    """
    codes = {}
    close_at = None
    while len(codes) < len(running):
        try:
            tiler.update({player: container(player)
                          for player in running if player not in codes})
        except Problem as problem:  # playable without it
            say(f"   ⚠️  {problem}")
        if window and close_at is None and tiler.have_windows() >= len(running):
            close_at = time.monotonic() + REVEAL_SECONDS
        if window and (codes or close_at and time.monotonic() > close_at):
            if tiler.tiles.full:
                window.close()
            else:
                window.show({"backdrop": True})
                with contextlib.suppress(Problem):
                    tiler.reveal()
            window = None  # whoever opened it closes it
        event = broker.event(timeout=0.5)
        if event and event["event"] in ("connected", "disconnected"):
            say(f"   {event['player']} {event['event']}: {event['name']} ({event['kind']})")
        for player, process in running.items():
            if player in codes or process.poll() is None:
                continue
            if restart and wants_restart(player):
                say(f"🔄 {player} restarts")
                try:
                    running[player] = restart(player)
                    tiler.forget(player)
                    continue
                except (OSError, subprocess.SubprocessError) as error:
                    say(f"   ⚠️  {player} can't start again: {error}")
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


def choose(broker, image, settings, choices, screen, updater, say):
    """Let everyone join and choose. Return the join screen, or None.

    None means that they left it, or updated. Changes choices.
    """
    wayland = host_socket(os.environ["WAYLAND_DISPLAY"], os.environ["XDG_RUNTIME_DIR"])
    window = lobby.Window(lobby.podman_args(image, wayland, screen), paths.STATE / "join.log")
    try:
        window.wait_until_ready()
        room = lobby.Lobby(choices, lobby.steam_names(), lobby.memory_available(),
                           programs=has_pc_programs(settings))
        action = lobby.run(broker, window, room, updater,
                           cleaner.Cleaner(room.player_name), say)
    except BaseException:
        window.close()
        raise
    if action != "exit":
        choices.save()
    if action == "start":
        return window
    window.close()
    return None


@contextlib.contextmanager
def stay_awake(say):
    """Keep the desktop's screen saver, lock screen and sleep away.

    The desktop doesn't see the players' controllers, so it thinks that nobody is there, and
    they couldn't make the screen saver go away either.
    """
    try:
        # It lasts as long as its command: until we are gone, even if we crash.
        process = subprocess.Popen(
            ["kde-inhibit", "--power", "--screenSaver",
             "tail", f"--pid={os.getpid()}", "-f", "/dev/null"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
    except OSError:
        say("   ⚠️  kde-inhibit is missing, so the screen saver can start while you play")
        yield
        return
    try:
        yield
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)
        process.wait()


def play(say, layout=None):
    image, settings = paths.image(), paths.config()
    try:
        grid = tiling.parse_grid(settings["layout"])
    except ValueError as error:
        raise Problem(f"layout in {paths.CONFIG} is wrong: {error}") from None
    choices = lobby.Choices.load(grid)
    if layout:  # from the command line, so it comes before the last choice
        choices.prefer(tiling.parse_grid(layout))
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
        with (stay_awake(say), open_drives(settings, say) as settings,
              contextlib.closing(BrokerClient()) as broker):
            broker.ask("start")
            window = None
            updater = update.Updater(lock, notice)
            try:
                window = choose(broker, image, settings, choices, screen, updater, say)
                if updater.restart is not None:
                    say("   Starting again after the update")
                elif not window:
                    say("   Nobody started")
                    return 0
            except lobby.NoWindow as problem:  # we can do without
                say(f"   ⚠️  {problem}")
                join(broker, choices, say)
            try:
                codes = {}
                if updater.restart is None:
                    codes = run_players(broker, image, settings, choices, screen, say, window)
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
    """Replace this process with the SplitSteam that is installed now."""
    command = [str(paths.DATA / "current/bin/splitsteam"), "play"]
    os.environ[NOTICE_VARIABLE] = notice
    os.execv(command[0], command + (["--layout", layout] if layout else []))


def run_players(broker, image, settings, choices, screen, say, window):
    players, tiles = choices.playing, choices.tiles
    running = {}
    tiler = None
    way_out = force_quit.watch(say)
    try:
        say(f"🚀 Starting {len(players)} screen{'s' * (len(players) > 1)}. "
            "The first start takes a few minutes.")
        collect_pc_games(players, say)  # if the last session crashed
        extra = share_pc(settings, players, say)
        tiler = tiling.Tiler(screen, tiles, players)
        shape = tiling.SHAPES[choices.shape]
        sizes = {player: picture(settings, screen, tiles, index, shape)
                 for index, player in enumerate(players)}
        running = start_players(image, sizes, extra)
        return watch(broker, running, tiler, say, window,
                     lambda player: restart_player(player, image, settings, sizes[player], say))
    finally:
        try:  # first, because it must not interrupt the cleanup
            way_out.close()
        finally:
            say("   Cleaning up")
            stop_players(running)
            collect_pc_games(players, say)
            if tiler:
                tiler.close()
