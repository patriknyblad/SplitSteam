"""Gives the players the games that are already installed on the PC.

Every player gets their own copy, because two Steam clients must never write to
one library. The copies are Btrfs reflinks: they share the data on the disk
until one side changes it, so they need no download and almost no space.
"""
import re
import shutil
import subprocess
from pathlib import Path
from typing import NamedTuple

STEAM = ".local/share/Steam"  # below a home folder, on Bazzite and in the image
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


def libraries(steam):
    """Return the steamapps folders of all Steam libraries, on all drives."""
    folders = [steam]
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


def reflink(source, target):
    """Copy without using space. Fails rather than making a real copy."""
    done = subprocess.run(["cp", "--archive", "--reflink=always", "--", source, target],
                          check=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, text=True, errors="replace")
    if done.returncode:
        raise OSError((done.stderr.strip() or "cp failed").splitlines()[0])


def add_game(game, steamapps):
    """Copy a game into a player's library. Never replaces anything."""
    work = steamapps / ".splitsteam-copy"
    shutil.rmtree(work, ignore_errors=True)  # left over if we were killed
    work.mkdir()
    try:
        # First, because it's small: it fails at once on another drive.
        reflink(game.manifest, work / "manifest")
        reflink(game.folder, work / "game")
        (steamapps / "common").mkdir(exist_ok=True)
        (work / "game").rename(steamapps / "common" / game.folder.name)
        # Last, because this is what makes Steam see the game.
        (work / "manifest").rename(steamapps / game.manifest.name)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def share(host_steam, player_folder, say):
    """Add the PC's games that a player hasn't been given before."""
    steamapps = player_folder / "home" / STEAM / "steamapps"
    record = player_folder / "shared-games"
    if not steamapps.is_dir():
        say(f"   {player_folder.name} gets this PC's games the next time, "
            "after logging in to Steam")
        return
    # Remember what was given, so that a game the player removes stays removed.
    given = set(record.read_text().split()) if record.exists() else set()
    games = [game for library in libraries(host_steam) for game in installed(library)
             if game.app not in given
             and not (steamapps / game.manifest.name).exists()
             and not (steamapps / "common" / game.folder.name).exists()]
    if not games:
        return
    say(f"📦 Giving {player_folder.name} the games on this PC: {len(games)} new")
    failed = {}
    for game in games:
        try:
            add_game(game, steamapps)
        except OSError as error:
            failed.setdefault(game.folder.parents[1], []).append((game.name, error))
            continue
        with open(record, "a") as file:
            file.write(game.app + "\n")
    for library, problems in failed.items():
        name, error = problems[0]
        say(f"   ⚠️  {len(problems)} from {library} can't be shared without a full copy")
        say(f"      {name}: {error}")
