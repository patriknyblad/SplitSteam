"""Gives the players the games that are already installed on the PC.

Two Steam clients must never write to one library. So a player sees a game of the PC at its
usual place in their own library, with a layer over it for whatever they change.

Steam's record of a game, the manifest, has to fit the files that it sees. We lend a player
the PC's manifest for one session, and take it back afterwards. Without SplitSteam, their
library only has their own games.
"""
import contextlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import NamedTuple

from . import paths

PLAYER_HOME = "/home/player"
STEAM = ".local/share/Steam"  # below a home folder, in the image and on most PCs
# Where the PC's own Steam can be too: from Debian's package, Flatpak, and Snap.
OTHER_STEAMS = (".steam/debian-installation", ".var/app/com.valvesoftware.Steam/" + STEAM,
                "snap/steam/common/" + STEAM)
FULLY_INSTALLED = "4"
TOKEN = re.compile(r'"((?:\\.|[^"\\])*)"|([{}])|//[^\n]*', re.DOTALL)


class Game(NamedTuple):
    app: str
    name: str
    folder: Path
    manifest: Path


def parse_vdf(text):
    """Parse Valve's text format into nested dictionaries with lowercase keys."""
    top = {}
    stack, key = [top], None
    for match in TOKEN.finditer(text):
        value, brace = match.groups()
        if brace == "{":
            if key is None:
                raise ValueError("a block without a name")
            stack.append(stack[-1].setdefault(key, {}))
            key = None
        elif brace == "}":
            if len(stack) == 1:
                raise ValueError("a block closed twice")
            stack.pop()
        elif value is not None:
            value = re.sub(r"\\(.)", r"\1", value)
            if key is None:
                key = value.lower()
            else:
                stack[-1][key] = value
                key = None
    if len(stack) != 1:
        raise ValueError("a block that never closes")
    return top


def read_vdf(path, name):
    """Return the block called name, or {} if the file is missing or damaged."""
    try:
        block = parse_vdf(path.read_text(errors="replace")).get(name)
    except (OSError, ValueError, AttributeError):
        return {}
    return block if isinstance(block, dict) else {}


def pc_steam(home):
    """The folder of the PC's own Steam. It doesn't have to exist."""
    for folder in paths.folders():
        if (folder / "userdata").is_dir() and (folder / "steamapps").is_dir():
            return folder
    for name in (STEAM, *OTHER_STEAMS):
        if (home / name / "steamapps").is_dir():
            return home / name
    return home / STEAM


def libraries(steam):
    """Return the steamapps folders of all the PC's Steam libraries, on all drives."""
    folders = [steam, *paths.folders()]
    for entry in read_vdf(steam / "steamapps/libraryfolders.vdf", "libraryfolders").values():
        if isinstance(entry, dict) and entry.get("path"):
            folders.append(Path(entry["path"]))
    found = {}
    for folder in folders:
        steamapps = folder / "steamapps"
        if steamapps.is_dir():
            found.setdefault(steamapps.resolve(), None)
    return list(found)


def installed(steamapps):
    """Return the completely installed games of one library."""
    games = []
    for manifest in sorted(steamapps.glob("appmanifest_*.acf")):
        state = read_vdf(manifest, "appstate")
        app, folder = state.get("appid", ""), state.get("installdir", "")
        if (app.isdigit() and manifest.name == f"appmanifest_{app}.acf"
                and state.get("stateflags") == FULLY_INSTALLED
                and folder not in ("", ".", "..") and "/" not in folder
                and (steamapps / "common" / folder).is_dir()):
            games.append(Game(app, state.get("name", folder),
                              steamapps / "common" / folder, manifest))
    return games


def build(manifest):
    """(version, state) from a manifest."""
    state = read_vdf(manifest, "appstate")
    return state.get("buildid", ""), state.get("stateflags", "")


def on_this_pc(host_steam):
    """The PC's games by number. Only the first, if several drives have the same one."""
    found = {}
    for library in libraries(host_steam):
        for game in installed(library):
            found.setdefault(game.app, game)
    return found


class Library:
    """What one player has from the PC. Their Steam must not be running.

    For each game there is a folder in store: "changes" and "work" are the layer, "pc" is a
    link to the PC's folder, "manifest" is Steam's record between sessions, and "state.json"
    has what we need to remember.
    """

    def __init__(self, player_folder, store):
        self.name, self.store = player_folder.name, store
        self.steamapps = player_folder / "home" / STEAM / "steamapps"
        self.record = player_folder / "shared-games"  # until 0.2: copies that we made

    @property
    def ready(self):
        """If Steam has made the library, and it isn't a link to somewhere else."""
        return (self.steamapps.is_dir()
                and self.steamapps.resolve() == self.steamapps.parents[4].resolve()
                / "home" / STEAM / "steamapps")

    def make(self):
        """Make an empty library for a new player, so that their first start has the games too.

        Steam's launcher looks for its own steam.sh, and installs around what is there. Steam
        does the same itself when it is reset. Never goes through a link.
        """
        folder = self.steamapps.parents[4]
        for name in ("home", *STEAM.split("/"), "steamapps"):
            folder = folder / name
            if folder.is_symlink():
                return
            folder.mkdir(mode=0o700, exist_ok=True)

    def load(self, app):
        try:
            state = json.loads((self.store / app / "state.json").read_text())
        except (OSError, ValueError):
            return {}
        return state if isinstance(state, dict) else {}

    def save(self, app, state):
        file = self.store / app / "state.json"
        file.with_suffix(".new").write_text(json.dumps(state))
        os.replace(file.with_suffix(".new"), file)

    def lent(self, app):
        return self.steamapps / f"appmanifest_{app}.acf"

    def collect(self):
        """Take back what we lent, after a session. Or before the next, after a crash."""
        if not self.ready or not self.store.is_dir():
            return
        for folder in self.store.iterdir():
            app, state = folder.name, self.load(folder.name)
            if not state.get("lent"):
                continue
            if self.lent(app).is_file():
                shutil.copyfile(self.lent(app), folder / "manifest")
                state["check"] = False
            elif not state.get("check"):
                state["removed"] = True  # in Steam, by the player
            state["lent"] = False
            self.save(app, state)
            self.lent(app).unlink(missing_ok=True)
            with contextlib.suppress(OSError):  # not empty: then it's their own
                (self.steamapps / "common" / state["folder"]).rmdir()

    def offer(self, game):
        """Make a game of the PC appear for a session.

        Returns "new", "again" or "check", or None if the player has their own or removed it.
        """
        app, folder = game.app, self.store / game.app
        state = self.load(app)
        place = self.steamapps / "common" / game.folder.name
        given = self.record.read_text().split() if self.record.is_file() else []
        if (state.get("removed") or app in given or self.lent(app).exists()
                or place.is_symlink() or place.is_dir() and any(place.iterdir())):
            return None
        for name in ("changes", "work"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        link = folder / "pc"  # its name has nothing that Podman can't handle
        link.unlink(missing_ok=True)
        link.symlink_to(game.folder)
        manifest, last = self.choose(game, folder / "manifest", state.get("build"))
        answer = "new" if not state else "again"
        if state.get("check") or not manifest:
            answer = "check"
        self.save(app, {"build": last, "folder": game.folder.name, "name": game.name,
                        "check": answer == "check", "lent": True})
        place.mkdir(parents=True, exist_ok=True)
        if answer != "check":
            shutil.copyfile(manifest, self.lent(app))
        return answer

    @staticmethod
    def choose(game, theirs, last):
        """Which manifest fits the files that the player will see.

        last: the PC's version when they saw it the last time. Returns the manifest and the
        PC's version now. No manifest: both sides changed, so Steam has to check the files.
        It does that when you install a game that is partly there.
        """
        now, _ = build(game.manifest)
        if not theirs.exists():
            return game.manifest, now
        version, state = build(theirs)
        if state == FULLY_INSTALLED and version == now:
            return theirs, now
        if state == FULLY_INSTALLED and version == last:
            return game.manifest, now  # updated on the PC, so for them as well
        if now == last:
            return theirs, now  # they updated it themselves, or are busy with it
        theirs.unlink()
        return None, now

    def podman_args(self, app, name):
        folder = self.store / app
        return ["-v", f"{folder}/pc:{PLAYER_HOME}/{STEAM}/steamapps/common/{name}"
                f":O,upperdir={folder}/changes,workdir={folder}/work"]


def share(pc_games, player, usable, say):
    """Give a player the PC's games. Returns Podman's options for them.

    usable: the folders with games that can have layers.
    """
    player.collect()
    if pc_games:
        player.make()
    if not player.ready:
        if pc_games:
            say(f"   ⚠️  {player.name} can't get this PC's games: their Steam library is a link")
        return []
    args, new = [], 0
    for game in pc_games.values():
        if game.folder.parent not in usable or ":" in game.folder.name:
            continue
        answer = player.offer(game)
        if answer:
            new += answer == "new"
            args += player.podman_args(game.app, game.folder.name)
        if answer == "check":
            say(f"   ⚠️  {game.name} was updated on the PC and by {player.name}. Choose Install "
                f"in {player.name}'s Steam. It then only checks the files")
    if new:
        say(f"📦 Giving {player.name} the games on this PC: {new} new")
    return args
