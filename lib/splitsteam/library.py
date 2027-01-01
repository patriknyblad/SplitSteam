"""Adds SplitSteam to the PC's own Steam library.

Steam does it itself: steamos-add-to-steam, which Bazzite has too, passes it a .desktop
file. So we don't write to Steam's list, and only read it to avoid a second entry.
"""
import subprocess
import time
from pathlib import Path

from . import games, paths
from .paths import Problem

TOOL = "steamos-add-to-steam"
ENTRY = b".local/bin/splitsteam"  # in Steam's list of non-Steam games
FIRST_ACCOUNT = 76561197960265728  # a Steam ID minus this is its userdata folder
WAIT_SECONDS = 15
MENU_ENTRY = ".local/share/applications/splitsteam.desktop"  # install.sh removes it


def running(home):
    """Whether the PC's own Steam runs. The players' have homes of their own."""
    try:
        pid = int((home / ".steam/steam.pid").read_text())
        return Path(f"/proc/{pid}/comm").read_text().strip() == "steam"
    except (OSError, ValueError):
        return False


def account_folders(steam):
    """Return the folder of the account in use, or all if we can't tell."""
    users = games.read_vdf(steam / "config/loginusers.vdf", "users")
    for steam_id, user in users.items():
        if isinstance(user, dict) and user.get("mostrecent") == "1" and steam_id.isdigit():
            return [steam / "userdata" / str(int(steam_id) - FIRST_ACCOUNT)]
    return list(steam.glob("userdata/*"))


def added(steam):
    for folder in account_folders(steam):
        try:
            if ENTRY in (folder / "config/shortcuts.vdf").read_bytes():
                return True
        except OSError:
            pass  # no non-Steam games yet
    return False


def desktop_file(home):
    command = str(home / ".local/bin/splitsteam")
    if " " in command:
        command = f'"{command}"'
    return ("[Desktop Entry]\nType=Application\nName=SplitSteam\n"
            "Comment=Split screen anything.\n"
            f"Exec={command} play\n"
            f"Icon={paths.DATA}/current/art/steam/icon.png\n"
            "Terminal=false\nCategories=Game;\n")


def add_to_menu():
    """So that it also starts without Steam, and Steam can find it under "Add a Non-Steam Game"."""
    file = paths.HOME / MENU_ENTRY
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(desktop_file(paths.HOME))


def add(say):
    """Ask Steam to add SplitSteam, and wait until it has."""
    steam = games.pc_steam(paths.HOME)
    if added(steam):
        say("✅ SplitSteam is already in your Steam library.")
        return
    # Without this, the tool would start Steam and wait until you quit it.
    if not running(paths.HOME):
        raise Problem("Steam isn't running. Start it, log in, and run this again:\n"
                      "splitsteam add-to-steam")
    file = paths.DATA / "splitsteam.desktop"
    file.write_text(desktop_file(paths.HOME))
    try:
        done = subprocess.run([TOOL, str(file)], check=False, timeout=30,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace")
        if done.returncode:
            raise Problem(f"{TOOL} failed: {done.stdout.strip()[-300:]}")
        deadline = time.monotonic() + WAIT_SECONDS
        while not added(steam):
            if time.monotonic() > deadline:
                raise Problem("Steam was asked to add SplitSteam, but it isn't in its list "
                              "yet.\nLook in your library before you try again, or add this "
                              "as a non-Steam game:\n"
                              f"{paths.HOME}/.local/bin/splitsteam   with launch option: play")
            time.sleep(0.5)
    except FileNotFoundError:
        raise Problem("I can't do that on this system. In Steam, choose Games, Add a Non-Steam "
                      "Game to My Library, and select SplitSteam there") from None
    except subprocess.TimeoutExpired:
        raise Problem("Steam doesn't answer. Look in your library before you try "
                      "again") from None
    finally:
        file.unlink(missing_ok=True)
    say("✅ SplitSteam is in your Steam library.")
    say("   One thing to do yourself: open its Properties in Steam, and under Controller,")
    say("   disable Steam Input.")
