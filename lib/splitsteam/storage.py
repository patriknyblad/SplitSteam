"""What the players' files take on the disk, deleting them, and resetting apps.

The work is done by another process, worker(), because a player's layers have files
that only Podman's user namespace may read. It takes a player and the ID of something that
it finds there itself, and never a path. No player may be running.
"""
import array
import errno
import fcntl
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import unquote

from . import games, paths, shortcuts

TRASH = ".splitsteam-deleted"  # in the folder with the players
SHARED_GAMES = "shared-games"
# Steam and the graphics drivers make these again.
CACHES = (".cache", *(f"{games.STEAM}/{name}" for name in (
    "appcache/httpcache", "steamapps/shadercache", "steamapps/downloading", "steamapps/temp",
    "steamapps/workshop/downloads", "steamapps/workshop/temp", "steamapps/.splitsteam-copy")))
# In Steam's folder: games, saves and the login. The rest is the program.
NOT_CLIENT = {"steamapps", "userdata", "config", "local.vdf", "registry.vdf"}

# Where apps keep their own folders, below the home folder.
APPS = {"config": ".config", "unity3d": ".config/unity3d", "share": ".local/share",
        "flatpak": ".var/app", "proton": f"{games.STEAM}/steamapps/compatdata"}
# In those, what belongs to Steam, Linux, the desktop, sound or us, and is no app. In small letters.
NO_APPS = {
    "config": set("""autostart cef_user_data dconf environment.d evolution fcitx fcitx5 fontconfig gamescope
        goa-1.0 gtk-2.0 gtk-3.0 gtk-4.0 ibus kde kde.org kdedefaults kvantum mesa menus pipewire pulse qt5ct
        qt6ct session splitsteam steam systemd unity3d user-tmpfiles.d wireplumber xdg-desktop-portal
        xsettingsd""".split()),
    "share": set("""applications baloo containers dbus-1 desktop-directories evolution
        flatpak fonts gamescope gvfs-metadata icc icons kactivitymanagerd keyrings kwalletd kwin mime pipewire recentdocuments sounds splitsteam steam
        systemd themes trash vulkan wireplumber xdg-desktop-portal xorg""".split()),
    "flatpak": {"com.valvesoftware.steam"}}
BACKUPS = "backups"  # in the player's folder, next to their home, so no app sees it
BACKUP_NOTE, BACKUP_FILES = "backup.json", "files"

# From linux/fs.h and linux/fiemap.h
FIEMAP = 0xC020660B
FIEMAP_LAST, FIEMAP_SHARED = 0x1, 0x2000
HEADER, EXTENT, EXTENTS = struct.Struct("=QQLLLL"), struct.Struct("=QQQ16xL12x"), 128


class Gone(Exception):
    """It isn't there, or isn't what it should be."""


def shared_bytes(path):
    """How much of a file is also used by another file. None if the drive can't tell."""
    try:
        with open(path, "rb", opener=lambda name, flags: os.open(
                name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as file:
            total, start = 0, 0
            while True:
                buffer = array.array("B", HEADER.pack(start, (1 << 64) - 1 - start, 0, 0,
                                                      EXTENTS, 0) + bytes(EXTENT.size * EXTENTS))
                fcntl.ioctl(file, FIEMAP, buffer)
                found = HEADER.unpack_from(buffer)[3]
                flags = FIEMAP_LAST
                for number in range(found):
                    logical, _, length, flags = EXTENT.unpack_from(
                        buffer, HEADER.size + number * EXTENT.size)
                    total += length if flags & FIEMAP_SHARED else 0
                    start = logical + length
                if flags & FIEMAP_LAST:
                    return total
    except OSError as error:
        return None if error.errno in (errno.EOPNOTSUPP, errno.ENOTTY, errno.EINVAL) else 0


class Size:
    """Adds up files. A file with several names counts once."""

    def __init__(self):
        self.seen = set()
        self.tell_shared = True
        self.newest = 0  # when one of the files was last changed

    def of(self, *roots, look=False):
        """Return (all, shared). look: find out what is shared, which takes longer."""
        total = shared = 0
        waiting = list(roots)
        while waiting:
            path = waiting.pop()
            try:
                info = os.lstat(path)
                if stat.S_ISDIR(info.st_mode):
                    waiting += [entry.path for entry in os.scandir(path)]
            except OSError:
                continue
            if (info.st_dev, info.st_ino) in self.seen:
                continue
            self.seen.add((info.st_dev, info.st_ino))
            if stat.S_ISREG(info.st_mode):
                self.newest = max(self.newest, info.st_mtime)
            used = info.st_blocks * 512
            total += used
            if look and self.tell_shared and used and stat.S_ISREG(info.st_mode):
                found = shared_bytes(path)
                self.tell_shared = found is not None
                shared += min(used, found or 0)
        return total, shared


class Player:
    """One player's files. Everything here is checked, because the player could have
    replaced a folder with a link to the PC's own files."""

    def __init__(self, data, name):
        if name not in paths.PLAYERS:
            raise Gone(f"there is no player {name}")
        self.data, self.name = data, name
        self.folder = data / name
        self.home = self.folder / "home"
        self.layers = data / "layers" / name
        self.steamapps = self.home / games.STEAM / "steamapps"

    def ours(self, path):
        """The path, if it's really there and in this player's folders."""
        try:
            parent = path.parent.resolve(strict=True)
            path.lstat()
        except OSError:
            return None
        inside = (self.data.resolve() / part for part in (self.name, f"layers/{self.name}"))
        real = parent / path.name
        return path if any(real == top or top in real.parents for top in inside) else None

    def only(self, wanted):
        return [path for path in wanted if self.ours(path) and not path.is_symlink()]

    def children(self, folder):
        try:
            return sorted(folder.iterdir()) if self.only([folder]) else []
        except OSError:
            return []

    def games(self):
        """ID -> (name, its files). Also folders that Steam doesn't know about."""
        found, folders = {}, set()
        for manifest in self.children(self.steamapps):
            app = manifest.name.removeprefix("appmanifest_").removesuffix(".acf")
            if not app.isdigit() or manifest.name != f"appmanifest_{app}.acf":
                continue
            state = games.read_vdf(manifest, "appstate")
            folder = str(state.get("installdir", ""))
            if folder in ("", ".", "..") or "/" in folder:
                folder = ""
            folders.add(folder)
            workshop = self.steamapps / "workshop"
            # The manifest is first: without it, Steam doesn't expect the rest.
            found[app] = str(state.get("name") or folder or app), [
                manifest, *([self.steamapps / "common" / folder] if folder else []),
                workshop / f"appworkshop_{app}.acf", workshop / "content" / app]
        for folder in self.children(self.steamapps / "common"):
            if folder.name not in folders:
                found[f"folder {folder.name}"] = folder.name, [folder]
        return found

    def caches(self):
        return [self.home / name for name in CACHES]

    def client(self):
        """The Steam program. Without its links in .steam, it installs itself again."""
        return [path for path in self.children(self.home / games.STEAM)
                if path.name not in NOT_CLIENT and not path.name.startswith("ssfn")]

    def changes(self):
        """ID -> (name, detail, its files), for the layers over the PC's files."""
        found = {}
        for folder in self.children(self.layers / "games"):
            state = games.Library(self.folder, self.layers / "games").load(folder.name)
            if state.get("removed") or self.children(folder / "changes"):
                found[f"game {folder.name}"] = (
                    str(state.get("name") or folder.name),
                    "Uninstalled by this player" if state.get("removed") else "", [folder])
        for folder in self.children(self.layers / "changes"):
            if self.children(folder):
                found[f"folder {folder.name}"] = (
                    unquote(folder.name), "", [folder, self.layers / "work" / folder.name])
        return found

    def data_of_games(self):
        """ID -> (name, its files), for what Proton keeps for each Windows game."""
        names = {**self.shortcut_names(), **{app: name for app, (name, _) in self.games().items()}}
        library = games.Library(self.folder, self.layers / "games")
        return {folder.name: (names.get(folder.name) or library.load(folder.name).get("name")
                              or f"Game {folder.name}", [folder])
                for folder in self.children(self.steamapps / "compatdata")
                if folder.name.isdigit()}

    def shortcut_names(self):
        """ID -> name of the player's non-Steam games."""
        found = {}
        for folder in self.children(self.home / games.STEAM / "userdata"):
            try:
                for file in self.only([folder / shortcuts.FILE]):
                    found |= {str(shortcuts.app_id(each)): shortcuts.get(each, "appname")
                              for each in shortcuts.read(file)}
            except (OSError, ValueError):
                continue
        return {app: name.encode(errors="replace").decode() for app, name in found.items() if name}

    # --- Resetting an app or game

    def plain(self, path):
        """Whether this is a folder of the player, and no part of the way there is a link.

        ours() allows links that stay in the player's folder. But such a link could make
        Steam's folder look like one of an app.
        """
        try:
            parts = path.relative_to(self.folder).parts
        except ValueError:
            return False
        steps = [self.folder]
        for part in parts:
            steps.append(steps[-1] / part)
        try:
            return ".." not in parts and all(stat.S_ISDIR(step.lstat().st_mode) for step in steps)
        except OSError:
            return False

    def app_folder(self, number):
        """Where the folder with this ID is, there or not. None if it isn't one of an app."""
        kind, _, name = number.partition(" ")
        names = name.split("/")
        if (kind not in APPS or len(names) != (2 if kind == "unity3d" else 1)
                or any(each in ("", ".", "..") for each in names)
                or names[0].casefold() in NO_APPS.get(kind, ())
                or not name.isprintable()  # the screen couldn't show it
                or kind == "proton" and not name.isdigit()):
            return None
        return self.home / APPS[kind] / name

    def apps(self):
        """ID -> (name, where it is, its folder), for what an app or game keeps for itself."""
        names = []
        for kind in APPS:
            top = self.home / APPS[kind]
            for folder in self.children(top) if self.plain(top) else []:
                if kind != "unity3d":
                    names.append(f"{kind} {folder.name}")
                elif self.plain(folder):  # of a company, with one for each of its games
                    names += [f"{kind} {folder.name}/{game.name}" for game in self.children(folder)]
        proton = {app: name for app, (name, _) in self.data_of_games().items()}
        found = {}
        for number in names:
            folder = self.app_folder(number)
            if folder and self.plain(folder):
                name = proton[folder.name] if number.startswith("proton ") else folder.name
                found[number] = name, self.where(folder), folder
        return found

    def where(self, folder):
        above = str(folder.parent.relative_to(self.home))
        return "Windows folder, by Proton" if above == APPS["proton"] else above

    def backups(self):
        """ID -> (name, when it was reset, the app's ID, its folder)."""
        found, top = {}, self.folder / BACKUPS
        for folder in self.children(top) if self.plain(top) else []:
            if not self.plain(folder / BACKUP_FILES):
                continue  # we were stopped halfway, and it's empty
            try:
                note = json.loads((folder / BACKUP_NOTE).read_text())
                name, app, when = str(note["name"]), str(note["app"]), float(note["when"])
            except (OSError, ValueError, KeyError, TypeError):
                name, app, when = folder.name, "", 0
            found[folder.name] = name, when, app, folder
        return found

    def reset(self, app):
        """Move an app's folder to a backup, so that the app starts over."""
        found = self.apps()
        if app not in found:
            raise Gone(f"{self.name} doesn't have that: {app}")
        self.keep(app, found[app][0], found[app][-1])

    def keep(self, app, name, folder):
        backup = self.folder / BACKUPS / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
        if (self.folder / BACKUPS).is_symlink():
            raise Gone(f"{BACKUPS} is a link")
        backup.mkdir(parents=True)
        try:
            (backup / BACKUP_NOTE).write_text(
                json.dumps({"app": app, "name": name, "when": time.time()}))
            folder.rename(backup / BACKUP_FILES)  # all at once, or not at all
        except OSError:
            shutil.rmtree(backup)
            raise

    def put_back(self, number):
        """Give an app its folder back. What it has now becomes a backup."""
        found = self.backups()
        if number not in found:
            raise Gone(f"{self.name} doesn't have that: {number}")
        name, _, app, backup = found[number]
        folder = self.app_folder(app)
        if not folder:
            raise Gone(f"it isn't known where {name} was")
        for parent in reversed(folder.relative_to(self.home).parents):
            if not (self.home / parent).is_symlink():
                (self.home / parent).mkdir(exist_ok=True)
            if not self.plain(self.home / parent):
                raise Gone(f"{parent} is a link, or no folder")
        if os.path.lexists(folder):
            if not self.plain(folder):
                raise Gone(f"{folder.name} is a link, or no folder")
            self.keep(app, name, folder)
        (backup / BACKUP_FILES).rename(folder)
        shutil.rmtree(backup)

    # --- All of it

    def scan(self, pc_games=None):
        """What takes how much. "back" is what deleting it really frees.

        pc_games: what on_this_pc() says. Games get an "on_pc", unless that's None.
        """
        size = Size()
        listed = []
        for number, (name, files) in self.games().items():
            total, shared = size.of(*self.only(files), look=True)
            listed.append({"id": number, "name": name, "size": total, "back": total - shared})
            if pc_games is not None:
                listed[-1]["on_pc"] = number in pc_games
        data, apps = [], []
        for number, (name, files) in self.data_of_games().items():
            size.newest = 0
            data.append({"id": number, "name": name, "size": size.of(*self.only(files))[0]})
            data[-1]["changed"] = size.newest
        proton = {item["id"]: item for item in data}
        for number, (name, where, folder) in self.apps().items():
            kind, _, app = number.partition(" ")
            if kind == "proton":  # counted above
                item = proton[app]
            else:
                size.newest = 0
                item = {"size": size.of(folder)[0]}
                item["changed"] = size.newest
            apps.append({"id": number, "name": name, "detail": where, "size": item["size"],
                         "changed": item["changed"]})
        backups = []
        for number, (name, when, app, folder) in self.backups().items():
            place = self.app_folder(app)
            backups.append({"id": number, "name": name, "when": when, "size": size.of(folder)[0],
                            "detail": self.where(place) if place else "",
                            "there": bool(place and os.path.lexists(place))})
        changes = [{"id": number, "name": name, "detail": detail,
                    "size": size.of(*self.only(files))[0]}
                   for number, (name, detail, files) in self.changes().items()]
        for each in (listed, data, changes, apps, backups):
            each.sort(key=lambda item: (-item.get("back", item["size"]), item["name"]))
        parts = {
            "caches": size.of(*self.only(self.caches()))[0],
            "client": size.of(*self.client())[0],
            "data": sum(item["size"] for item in data),
            "apps": sum(item["size"] for item in apps if not item["id"].startswith("proton ")),
            "backups": sum(item["size"] for item in backups),
            "changes": sum(item["size"] for item in changes)
            + size.of(*self.only([self.layers]))[0],
            "rest": size.of(*self.only([self.folder]))[0]}
        together = sum(parts.values())
        return {"player": self.name, "games": listed, "data": data, "changes": changes,
                "apps": apps, "backups": backups, "parts": parts,
                "size": together + sum(game["size"] for game in listed),
                "back": together + sum(game["back"] for game in listed)}

    def delete(self, what):
        """what: "player", "caches", "steam", or "game", "data", "changes" or
        "backup" and an ID or "all"."""
        kind, _, number = what.partition(" ")
        lists = {"game": self.games, "data": self.data_of_games, "changes": self.changes,
                 "backup": lambda: {number: [[each[-1]]] for number, each in self.backups().items()}}
        found = lists[kind]() if kind in lists else {}
        chosen = list(found) if number == "all" else [number] if number in found else []
        if what == "player":
            targets = [self.folder, self.layers]
        elif what == "caches":
            targets = self.caches()
        elif what == "steam":
            targets = self.client() + [path for path in self.children(self.home / ".steam")
                                       if path.is_symlink()]
        elif chosen:
            targets = [path for each in chosen for path in found[each][-1]]
        else:
            raise Gone(f"{self.name} doesn't have that: {number or kind}")
        for each in chosen:
            if kind == "game":
                self.forget(each)
            elif kind == "changes" and each.startswith("game "):
                self.forget(each.removeprefix("game "))
        trash = self.data / TRASH
        trash.mkdir(exist_ok=True)
        for path in targets:
            if self.ours(path):
                # At once, so that nothing is ever left half deleted.
                try:
                    path.rename(trash / uuid.uuid4().hex)
                except OSError as error:
                    if error.errno not in (errno.EXDEV, errno.EBUSY):
                        raise
                    remove(path)
        empty_trash(self.data)

    def forget(self, app):
        """Let the player get the PC's copy of a game again."""
        record = self.folder / SHARED_GAMES
        if self.only([record]):
            given = record.read_text().split()
            if app in given:
                record.write_text("".join(f"{each}\n" for each in given if each != app))


def on_this_pc():
    """The IDs, as in Player.games(), of the games that the PC has too. None if we can't tell."""
    try:
        found = games.on_this_pc(games.pc_steam(paths.HOME))
    except (OSError, ValueError):
        return None
    return {*found, *(f"folder {game.folder.name}" for game in found.values())}


def remove(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def empty_trash(data):
    trash = data / TRASH
    if trash.is_dir() and not trash.is_symlink():
        shutil.rmtree(trash)


def worker(data, words):
    """The other process: scan [PLAYER], or delete, reset or put-back PLAYER WHAT.

    Prints lines of JSON.
    """
    command, *words = words
    try:
        if command in ("delete", "reset", "put-back"):
            player = Player(data, words[0])
            act = {"delete": player.delete, "reset": player.reset, "put-back": player.put_back}
            act[command](words[1])
            words = words[:1]
        else:
            empty_trash(data)  # left over if we were stopped
        pc_games = on_this_pc()
        for name in words or paths.PLAYERS:
            if (data / name).is_dir():
                print(json.dumps(Player(data, name).scan(pc_games)), flush=True)
        print(json.dumps({"done": True}), flush=True)
    except (Gone, OSError) as error:
        print(json.dumps({"error": str(error)}), flush=True)


def worker_command(*words):
    program = ("import sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); "
               "from splitsteam import storage; "
               "storage.worker(storage.Path(sys.argv[2]), sys.argv[3:])")
    return [*paths.podman_command(), "unshare", sys.executable, "-I", "-c", program,
            str(paths.RELEASE / "lib"), str(paths.PLAYER_DATA.resolve()), *words]


def still_runs(player):
    """A crash can leave a player's container running, which would write its files again."""
    try:
        done = subprocess.run([*paths.podman_command(), "container", "inspect", "--format",
                               "{{.State.Running}}", paths.container(player)], check=False, timeout=10,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)
    except (OSError, subprocess.TimeoutExpired):
        return True  # we can't tell
    return done.stdout.strip() == "true"


def read_answers(output):
    """Return ({player: what scan() found}, finished, error) from the worker's output."""
    players, finished, error = {}, False, None
    for line in output.decode(errors="replace").splitlines():
        try:
            answer = json.loads(line)
        except ValueError:
            continue
        if not isinstance(answer, dict):
            continue
        finished |= bool(answer.get("done"))
        error = answer.get("error", error)
        if "player" in answer:
            players[answer["player"]] = answer
    return players, finished, error


def text(number):
    """123400000 -> "123.4 MB", as the installer writes sizes."""
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if number < 1000 or unit == "TB":
            return f"{number:.0f} {unit}" if unit in ("B", "kB") else f"{number:.1f} {unit}"
        number /= 1000
    return ""


def date(when, clock=False):
    """As in "2 Jan 2027", or "2 Jan 2027, 14:05"."""
    return time.strftime("%-d %b %Y, %H:%M" if clock else "%-d %b %Y", time.localtime(when))


def image_size():
    """The player image, which is there once for everyone. None if we can't tell."""
    try:
        done = subprocess.run([*paths.podman_command(), "image", "inspect", "--format",
                               "{{.Size}}", paths.image()], check=False, timeout=10,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return int(done.stdout)
    except (OSError, ValueError, paths.Problem, subprocess.TimeoutExpired):
        return None


def free():
    """Bytes available where the players are, or None."""
    folder = paths.PLAYER_DATA
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return None
