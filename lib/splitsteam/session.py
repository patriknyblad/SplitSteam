"""One session, from joining to cleaning up."""
import contextlib
import copy
import fcntl
import os
import shutil
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import (cleaner, desktop, drives, force_quit, game_end, game_mode, games, layers, lobby, own_kwin, paths,
               shortcuts, tiling, update)
from . import settings as settings_page
from .client import BrokerClient
from .paths import PLAYERS, Problem, container

NETWORK = "splitsteam"
REVEAL_SECONDS = 2  # from a player's process to a picture
JOIN_SECONDS = 10  # only without the join screen
RESTART_NOTE = ".splitsteam-restart"  # in the home folder, from container/power-menu.sh
CLOSING_NOTE = ".splitsteam-closing"
RAW_LIST = Path("/sys/class/hidraw")
RAW_TRIES = 60  # twice a second, for a container to start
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
    The window can get another size later. Then container/picture-size.py follows it, with
    the PICTURE variables.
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
        "PICTURE_SHAPE": f"{shape[0]}:{shape[1]}" if shape else "",
        "PICTURE_WIDTH": settings["width"], "PICTURE_HEIGHT": settings["height"],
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
    if not (os.environ.get("WAYLAND_DISPLAY") or game_mode.needed(os.environ)) or not os.environ.get("XDG_RUNTIME_DIR"):
        raise Problem("no Wayland session here. Run this from Desktop Mode")
    if not os.access("/dev/uinput", os.W_OK):
        raise Problem("/dev/uinput is not writable, so Steam Input can't work.\n"
                      "Restart the PC. If that doesn't help, run the installer again")
    game_end.start_podman()
    paths.check_storage()
    if subprocess.run([*paths.podman_command(), "image", "exists", image], check=False).returncode:
        raise Problem("the player image is missing. Run the installer again to repair it")


def stop_other_podman(say):
    """End what a crash left running in the Podman that we don't use now.

    Or an old player would share their Steam folder and controllers with the new one.
    """
    other = "pc" if paths.podman_kind() == "own" else "own"
    if not paths.has_used(other):
        return
    try:
        subprocess.run([*paths.podman_command(other), "rm", "--force", "--ignore", "--time", "5",
                        own_kwin.CONTAINER, lobby.CONTAINER, *map(container, PLAYERS)],
                       check=False, timeout=60, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        say("   ⚠️  The other Podman doesn't answer. Restart the PC if something doesn't work")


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
        found = games.on_this_pc(games.pc_steam(paths.HOME))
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
            places += games.libraries(games.pc_steam(paths.HOME))
        folders = paths.folders(settings)
        places += [place for place in sorted({*folders, *layers.mount_points()})
                   if any(layers.inside(place, folder) for folder in folders)
                   and os.access(place, os.R_OK | os.X_OK)]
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


def share_pc_programs(settings, players, say):
    """Give the players the PC's non-Steam games and folders. Returns Podman's options per player.

    Without such games, and if nobody chose folders, the containers see nothing of the PC's
    files. Whatever goes wrong here, the players can still play their Steam games.
    """
    none = {player: [] for player in players}
    try:
        entries, source = shortcuts.on_this_pc(paths.HOME)
        for player in players:
            shortcuts.share(entries, source, paths.PLAYER_DATA / player, say)
        if not entries and not settings["folders"]:
            return none
        home = paths.HOME.resolve()
        if layers.target(home) == games.PLAYER_HOME:
            say("   ⚠️  Non-Steam games don't work if your user is called \"player\"")
            return none
        store = paths.PLAYER_DATA.resolve() / "layers"
        folders = paths.folders(settings)
        if settings["folders"]:
            for folder in folders:
                if not folder.is_dir():
                    say(f"   ⚠️  The players can't see {folder}: it isn't there")
        plan = layers.make_plan(home, store, shortcuts.commands(entries), folders)
        flatpak = layers.FLATPAK if Path(layers.FLATPAK) in folders else None
        found = layers.usable(plan.layers, store)
        for folder in plan.layers:
            if folder not in found:
                say(f"   ⚠️  The players can't see {folder}: its drive can't have layers")
        return {player: layers.podman_args(plan, found, store / player, flatpak)
                for player in players}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        say(f"   ⚠️  The PC's non-Steam games and folders don't work this time: {error}")
        return none


def share_pc(settings, players, say):
    """Give the players all that the PC has. Returns Podman's options per player."""
    if settings["share_games"] != "yes":
        return {player: [] for player in players}
    for player in players:
        prepare_player(paths.PLAYER_DATA / player)
    steam, other = share_pc_games(players, say), share_pc_programs(settings, players, say)
    return {player: steam[player] + other[player] for player in players}


def options(settings, players, say):
    """Podman's options for each player: the PC's games and files, and raw controllers."""
    raw = []
    if settings["gyro"] == "yes":
        raw = ["-e", "SDL_HIDAPI_UDEV=0"]  # as for joysticks above
        if RAW_LIST.is_dir():  # an empty list of raw controllers, for raw-controllers.sh
            raw += ["--mount", f"type=tmpfs,tmpfs-mode=755,notmpcopyup,destination={RAW_LIST}"]
    return {player: [*found, *raw] for player, found in share_pc(settings, players, say).items()}


def link_raw_controllers(player, process, say):
    """Let Steam find the controllers' raw files. process is the player's container.

    Runs as the container's root, and ends with the container.
    """
    command = [*paths.podman_command(), "exec", "--detach", "--user", "0", container(player),
               "raw-controllers.sh"]
    for _ in range(RAW_TRIES):  # the container isn't there at once
        if process.poll() is not None:
            return
        done = subprocess.run(command, check=False, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True)
        if not done.returncode:
            return
        time.sleep(0.5)
    say(f"   ⚠️  {player} has no gyro or touchpads: {done.stderr.strip()}")


def start_player(player, image, sizes, extra):
    """sizes is what picture() returns, and extra has Podman's options."""
    runtime = os.environ["XDG_RUNTIME_DIR"]
    wayland = host_socket(os.environ["WAYLAND_DISPLAY"], runtime)
    folder = paths.PLAYER_DATA / player
    prepare_player(folder)
    for note in (RESTART_NOTE, CLOSING_NOTE):
        (folder / "home" / note).unlink(missing_ok=True)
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
    return start_player(player, image, sizes, options(settings, [player], say)[player])


class Table:
    """The players' containers and windows, from the start until all have quit."""

    def __init__(self, broker, image, settings, choices, screen, say, window=None, room=None,
                 way_out=None):
        self.broker, self.image, self.settings, self.say = broker, image, settings, say
        self.screen, self.window, self.room = screen, window, room
        self.way_out = way_out  # force_quit.Watcher
        self.choices = choices
        self.shape = tiling.SHAPES[choices.shape]
        self.players, self.tiles = list(choices.playing), choices.tiles
        self.tiler = tiling.Tiler(screen, self.tiles, self.players)
        self.running = {}   # player -> process. Those who quit stay here
        self.codes = {}     # player -> exit code, for those who quit
        self.leaving = {}   # player -> process, for those who had to go
        self.opened = False  # the menu
        self.revealed = not window
        self.close_at = None
        self.names = lobby.steam_names()

    @property
    def active(self):
        return [player for player in self.players
                if player in self.running and player not in self.codes]

    def sizes(self, player):
        return picture(self.settings, self.screen, self.tiles, self.players.index(player),
                       self.shape)

    def start(self):
        sizes = {player: self.sizes(player) for player in self.players}
        self.running |= start_players(self.image, sizes,
                                      options(self.settings, self.players, self.say))
        for player in self.players:
            self.link_raw(player)

    def start_again(self, player):
        """For one who restarts or comes in later. The others keep playing."""
        try:
            self.running[player] = restart_player(player, self.image, self.settings,
                                                  self.sizes(player), self.say)
        except (OSError, subprocess.SubprocessError) as error:
            self.say(f"   ⚠️  {player} can't start: {error}")
            return False
        self.codes.pop(player, None)
        self.link_raw(player)
        return True

    def link_raw(self, player):
        if self.settings["gyro"] == "yes":
            threading.Thread(target=link_raw_controllers, daemon=True,
                             args=(player, self.running[player], self.say)).start()

    # --- The join screen, behind and in front of the players

    def what_happens(self, player):
        """What an empty screen says: a title, and what to do."""
        home = paths.PLAYER_DATA / player / "home"
        if player not in self.codes:
            if (home / RESTART_NOTE).exists():
                return "Restarting Steam…", ""
            if (home / CLOSING_NOTE).exists():
                return "Closing Steam…", ""
            return "Starting Steam…", ("" if player in self.names else
                                       "The first time takes a few minutes. Then you can log in.")
        name = lobby.Lobby(names=self.names).player_name(player)
        title = (f"The Steam of {name} stopped unexpectedly" if self.codes[player]
                 else f"{name} has closed Steam")
        text = "SplitSteam exits when all players have closed Steam."
        if self.room and self.way_out:
            text += ("\nTo play again or change screens, press Guide, PS or Select three times "
                     "quickly, and hold the last press.")
        return title, text

    def backdrop(self):
        """Behind the players. Gamescope has no window while Steam shows nothing."""
        if self.window and self.revealed and not self.opened:
            self.window.show({"backdrop": True, "places": self.tiles.places,
                              "texts": [self.what_happens(player) for player in self.players]})

    def reveal(self):
        """At first, the join screen stays until all players have a window to show."""
        if self.revealed or self.opened:
            return
        if self.close_at is None and self.tiler.have_windows() >= len(self.running):
            self.close_at = time.monotonic() + REVEAL_SECONDS
        if self.codes or self.close_at and time.monotonic() > self.close_at:
            self.revealed = True
            self.backdrop()
            with contextlib.suppress(Problem):
                self.tiler.reveal()

    def open_window(self):
        """The join screen from the start, or a new one if that's gone. Raises NoWindow."""
        try:
            if self.window:
                self.window.words()  # clicks on it while it was behind the players
                return
        except lobby.NoWindow:
            self.window.close()
        wayland = host_socket(os.environ["WAYLAND_DISPLAY"], os.environ["XDG_RUNTIME_DIR"])
        self.window = lobby.Window(lobby.podman_args(self.image, wayland, self.screen),
                                   paths.STATE / "join.log")
        self.window.wait_until_ready()

    def menu(self):
        """Let them change who plays where. Returns False if all want to stop."""
        room = self.room
        before = copy.deepcopy((vars(self.choices), {number: pad.screen
                                                     for number, pad in room.pads.items()}))
        self.say("⏸️  The menu is open")
        self.names = room.names = lobby.steam_names()  # someone may have logged in
        room.open(self.active, lobby.memory_available())
        self.raw(False)
        self.opened = True
        try:
            self.open_window()
            self.window.show({**room.state(time.monotonic()), "update": "", "dialog": None})
            with contextlib.suppress(Problem):
                self.tiler.show_menu()
            # Until this returns, the games don't get what they press.
            nothing = lobby.Nothing()
            action = lobby.run(self.broker, self.window, room, nothing, nothing, self.say,
                               self.step, self.way_out.hear)
        except lobby.NoWindow as problem:
            self.say(f"   ⚠️  {problem}")
            vars(self.choices).update(before[0])
            for number, pad in room.pads.items():
                pad.screen = before[1].get(number)
            lobby.hand_over(self.broker, room)
            action = "start"
        finally:
            self.opened = False
            self.way_out.menu.clear()
        if action == "exit":
            return False
        self.raw(True)  # only now: what closed the menu has been let go
        self.resume()
        return True

    def raw(self, on):
        """Whether the games get gyro, touchpads and all else from the controllers' raw files.

        Nobody can silence a raw file as inputs.grab does, so the broker takes it away. The
        normal one stays, so that Steam still has a controller.
        """
        if self.settings["gyro"] == "yes":
            self.broker.ask("raw", on=on)

    def resume(self):
        """Do what they chose in the menu. Those who stay only get another place."""
        active = self.active
        self.choices.save()
        self.players, self.tiles = list(self.choices.playing), self.choices.tiles
        for player in active:
            if player not in self.players:
                self.dismiss(player)
        for player in self.running.keys() - set(self.players):
            del self.running[player]  # quit before
            self.codes.pop(player, None)
        self.revealed = True
        with contextlib.suppress(Problem):
            self.tiler.rearrange(self.tiles, self.players)
        self.say("▶️  Everyone continues")
        fresh = [player for player in self.players if player not in active]
        for player in fresh:
            self.codes.pop(player, None)
            self.tiler.forget(player)
            if player in self.leaving:
                self.leaving[player].wait()
                self.left(player)
            self.say(f"🚀 {player} starts")
            if not self.start_again(player):
                self.running.pop(player, None)
        self.backdrop()

    def dismiss(self, player):
        """Stop one player, while the others go on."""
        self.say(f"   {player} closes")
        self.leaving[player] = self.running.pop(player)
        subprocess.Popen([*paths.podman_command(), "stop", "--ignore", "--time",
                          str(STOP_SECONDS), container(player)], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)

    def left(self, player):
        del self.leaving[player]
        collect_pc_games([player], self.say)

    # --- All the time

    def step(self):
        """Look after the containers and windows. Called about twice a second."""
        try:
            self.tiler.update({player: container(player) for player in self.active})
        except Problem as problem:  # playable without it
            self.say(f"   ⚠️  {problem}")
        self.reveal()
        for player in [each for each, process in self.leaving.items()
                       if process.poll() is not None]:
            self.left(player)
        for player in self.active:
            process = self.running[player]
            if process.poll() is None:
                continue
            if wants_restart(player):
                self.say(f"🔄 {player} restarts")
                if self.start_again(player):
                    self.tiler.forget(player)
                    continue
            self.codes[player] = process.returncode
            self.say(f"   {player} has quit")
            self.names = lobby.steam_names()  # they may be new
            if self.opened:
                self.room.gone(player)
        self.backdrop()

    def watch(self):
        """Return when all players have quit. Return the exit codes."""
        while True:
            self.step()
            if not self.active:
                return self.codes
            if self.room and self.way_out and self.way_out.menu.is_set() and not self.menu():
                return self.codes
            event = self.broker.event(timeout=0.5)
            if event and event["event"] in ("connected", "disconnected"):
                self.say(f"   {event['player']} {event['event']}: {event['name']} ({event['kind']})")
                if self.room and event["kind"] == "physical":
                    self.room.connection(event["pad"], event["event"] == "connected")

    def close(self):
        stop_players({**self.running, **self.leaving})
        collect_pc_games(PLAYERS, self.say)
        if self.window:
            self.window.close()
        self.tiler.close()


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


def choose(broker, image, settings, choices, updater, say):
    """Let everyone join and choose. Return the join screen and its lobby.Lobby.

    No join screen means that they left it, or updated. Changes choices.
    """
    wayland = host_socket(os.environ["WAYLAND_DISPLAY"], os.environ["XDG_RUNTIME_DIR"])
    window = lobby.Window(lobby.podman_args(image, wayland), paths.STATE / "join.log")
    try:
        window.wait_until_ready()
        room = lobby.Lobby(choices, lobby.steam_names(), lobby.memory_available(),
                           programs=has_pc_programs(settings))
        action = lobby.run(broker, window, room, updater,
                           cleaner.Cleaner(room.player_name), say,
                           settings=settings_page.Settings(room, updater))
    except BaseException:
        window.close()
        raise
    if action != "exit":
        choices.save()
    if action == "start":
        return window, room
    window.close()
    return None, None


@contextlib.contextmanager
def stay_awake(say):
    """Keep the screen saver of the desktop, or of Steam in Game Mode, lock screen and sleep away.

    The desktop doesn't see the players' controllers, so it thinks that nobody is there, and
    they couldn't make the screen saver go away either.
    """
    if game_mode.needed(os.environ):
        connection = game_mode.Awake(lambda: say(
            "   ⚠️  Steam's screen saver can start while you play. To stop that, turn it off in "
            "Steam's settings, under Power"))
    else:
        connection = desktop.keep_awake(os.environ)
        if not connection:
            say("   ⚠️  The screen saver can start while you play: this desktop can't prevent that")
    try:
        yield
    finally:
        if connection:
            connection.close()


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
        stop_other_podman(say)
        with (stay_awake(say), open_drives(settings, say) as settings,
              own_kwin.opened(image, start_logged, say) as screen,
              contextlib.closing(BrokerClient()) as broker):
            broker.ask("start")
            if settings["gyro"] == "yes":
                broker.ask("raw", on=True)
            window = room = None
            updater = update.Updater(lock, notice)
            try:
                window, room = choose(broker, image, settings, choices, updater, say)
                if updater.restart is not None:
                    say("   Starting again")
                elif not window:
                    say("   Nobody started")
                    return 0
            except lobby.NoWindow as problem:  # we can do without
                say(f"   ⚠️  {problem}")
                join(broker, choices, say)
            try:
                codes = {}
                if updater.restart is None:
                    codes = run_players(broker, image, settings, choices, screen, say, window, room)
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


def run_players(broker, image, settings, choices, screen, say, window=None, room=None):
    way_out = force_quit.watch(say)
    table = None
    try:
        count = choices.screens
        say(f"🚀 Starting {count} screen{'s' * (count > 1)}. The first start takes a few minutes.")
        collect_pc_games(PLAYERS, say)  # if the last session crashed
        table = Table(broker, image, settings, choices, screen, say, window, room, way_out)
        table.start()
        return table.watch()
    finally:
        try:  # first, because it must not interrupt the cleanup
            way_out.close()
        finally:
            say("   Cleaning up")
            if table:
                table.close()
