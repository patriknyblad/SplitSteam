"""Lets Steam notice that SplitSteam has ended.

Steam starts a game through its "reaper", which waits for everything that the game started,
also for what that left running. Until then, Game Mode shows a black screen and offers to
abort the game.
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import tiling

LEFT_SECONDS = 2


def start_podman():
    """Before we use Podman for the first time.

    The first time after the PC starts, it leaves a process that keeps the user IDs for all
    containers. It stays until the PC is turned off, so it must not belong to Steam's game.
    systemd starts it instead. If that fails, everything else still works.
    """
    podman = shutil.which("podman")
    if podman:
        try:
            # KillMode: or systemd could end that process along with the command.
            subprocess.run(["systemd-run", "--user", "--quiet", "--wait", "--collect",
                            "--property=KillMode=process", podman, "unshare", "true"],
                           check=False, timeout=20, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            pass


def reaper(pid="self"):
    """What Steam started us with, and the processes from there to us. None without Steam."""
    way = []
    while pid not in ("0", "1"):
        try:
            words = Path("/proc", pid, "cmdline").read_text(errors="replace").split("\0")
            stat = Path("/proc", pid, "stat").read_text(errors="replace")
        except OSError:
            return None
        way.append(int(stat.split()[0]))
        if "SteamLaunch" in words:
            return way[-1], set(way)
        pid = stat[stat.rindex(")") + 1:].split()[1]
    return None


def left_over(root, way, tree):
    """Names of the processes that Steam would still wait for after we have ended."""
    found, queue = [], [root]
    while queue:
        for pid, name in tree.get(queue.pop(), ()):
            queue.append(pid)
            if pid not in way:
                found.append(f"{name} ({pid})")
    return found


def report(say):
    """Say what is still running, after giving it a moment. Normally that's nothing."""
    started = reaper()
    if not started:
        return
    deadline = time.monotonic() + LEFT_SECONDS
    while found := left_over(*started, tiling.children()):
        if time.monotonic() > deadline:
            say(f"   ⚠️  Steam still waits for: {', '.join(found)}")
            return
        time.sleep(0.1)
