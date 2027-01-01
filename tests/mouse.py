#!/usr/bin/python3
"""Shows where KWin and each player think the mouse is. For tests on real hardware.

Run it while players are on the screen:   python3 mouse.py [SECONDS]
It only reads, and it needs SplitSteam to be installed.

kwin: where the mouse is for our own KWin, which window is below it, and which is active.
p1, p2: where it is for the Steam of that player. Everything is in percent of the player's tile.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HOME = Path.home()
NAME = "splitsteam-mouse"

# Runs in our KWin. print() ends up in kwin.log.
WATCH = """
const players = %s;
const box = r => [r.x, r.y, r.width, r.height].map(v => Math.round(v * 100) / 100);
const timer = new QTimer();
timer.interval = 250;
timer.timeout.connect(() => {
    const {x, y} = workspace.cursorPos;
    const active = workspace.activeWindow;
    print("MOUSE " + JSON.stringify({
        at: [x, y], active: active ? active.pid : 0,
        screens: workspace.screens.map(s => [...box(s.geometry), s.devicePixelRatio]),
        windows: workspace.stackingOrder.map(w => ({pid: w.pid, name: w.caption,
            player: players[w.pid] || "", frame: box(w.frameGeometry),
            client: box(w.clientGeometry), buffer: box(w.bufferGeometry)}))}));
});
timer.start();
"""

# Runs in a player's container, and asks each X server of its Gamescope.
POINTER = """
import ctypes, glob, time
x = ctypes.CDLL("libX11.so.6")
p, n, i = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int
x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = p, [ctypes.c_char_p]
x.XDefaultRootWindow.restype, x.XDefaultRootWindow.argtypes = n, [p]
x.XQueryPointer.argtypes = [p, n] + [p] * 7
x.XGetGeometry.argtypes = [p, n] + [p] * 7
shown = sorted(glob.glob("/tmp/.X11-unix/X*"))
shown = [(name[len("/tmp/.X11-unix/X"):], None) for name in shown]
shown = [(name, x.XOpenDisplay((":" + name).encode())) for name, _ in shown]
end = time.monotonic() + %d
while time.monotonic() < end:
    words = []
    for name, display in shown:
        if display:
            root, child, a, b = n(), n(), i(), i()
            px, py, mask, w, h = i(), i(), i(), i(), i()
            r = ctypes.byref
            window = x.XDefaultRootWindow(display)
            x.XGetGeometry(display, window, r(root), r(a), r(b), r(w), r(h), r(mask), r(mask))
            x.XQueryPointer(display, window, r(root), r(child), r(px), r(py), r(a), r(b), r(mask))
            words.append(f":{name} {px.value},{py.value} of {w.value}x{h.value} "
                         f"({100 * px.value // max(1, w.value)}%%,"
                         f"{100 * py.value // max(1, h.value)}%%)")
    print("  ".join(words), flush=True)
    time.sleep(0.25)
"""


def below(pid):
    """This process, and everything that it started."""
    from splitsteam import tiling
    everyone, found = tiling.children(), [pid]
    for each in found:
        found += [child for child, _ in everyone.get(each, ())]
    return found


def describe(state):
    """One line about what KWin says."""
    x, y = state["at"]
    under = next((window for window in reversed(state["windows"])
                  if 0 <= x - window["frame"][0] < window["frame"][2]
                  and 0 <= y - window["frame"][1] < window["frame"][3]), None)
    where = "nothing"
    if under:
        left, top, width, height = under["frame"]
        where = (f"{under['player'] or under['name']} "
                 f"({100 * (x - left) / width:.0f}%,{100 * (y - top) / height:.0f}%)")
    active = next((window["player"] or window["name"] for window in state["windows"]
                   if window["pid"] == state["active"]), "nothing")
    return f"{x:.0f},{y:.0f} over {where}, active: {active}"


def main():
    sys.path.insert(0, str(HOME / ".local/share/splitsteam/current/lib"))
    from splitsteam import own_kwin, paths
    seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    podman = paths.podman_command()

    def run(*words, **more):
        return subprocess.run([*podman, *words], check=False, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **more)

    names = run("ps", "--format", "{{.Names}}").stdout.split()
    players = [name for name in names if re.fullmatch(r"splitsteam-p[1-8]", name)]
    print("containers:", *names)
    print(subprocess.run("kscreen-doctor -o | sed 's/\\x1b\\[[0-9;]*m//g' | "
                         "grep -E 'Output|Geometry|Scale|Rotation|enabled'", shell=True,
                         check=False, stdout=subprocess.PIPE, text=True).stdout.strip())
    watchers = {name[len("splitsteam-"):]: subprocess.Popen(
        [*podman, "exec", name, "python3", "-c", POINTER % (seconds + 5)], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) for name in players}
    for each in watchers.values():
        os.set_blocking(each.stdout.fileno(), False)
    log = script = None
    if own_kwin.CONTAINER in names:
        pids = {window: name[len("splitsteam-"):] for name in players
                for window in below(int(run("inspect", "--format", "{{.State.Pid}}", name).stdout))}
        script = own_kwin.folder() / "mouse.js"
        script.write_text(WATCH % json.dumps(pids))
        log = open(paths.STATE / "kwin.log", errors="replace")
        log.seek(0, 2)
        print(run("exec", own_kwin.CONTAINER, "tile-windows.sh", NAME, NAME,
                  str(script)).stdout, end="")
    else:
        print("kwin=pc: only the players are shown")
    print(f"Move the mouse for {seconds} seconds, as the steps say.")
    last, first = {}, True
    try:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(0.5)
            now = {}
            if log:
                lines = [line for line in log.read().splitlines() if "MOUSE {" in line]
                if lines:
                    state = json.loads(lines[-1][lines[-1].index("{"):])
                    now["kwin"] = describe(state)
                    if first:
                        first = False
                        print(json.dumps({**state, "windows": [
                            {**window, "name": window["name"][:20]}
                            for window in state["windows"]]}))
            for name, each in watchers.items():
                lines = (each.stdout.read() or "").splitlines()
                if lines:
                    now[name] = lines[-1]
            changed = {name: text for name, text in now.items() if last.get(name) != text}
            if changed:
                print(f"{time.strftime('%M:%S')}", " | ".join(
                    f"{'*' if name in changed else ' '}{name}: {text}"
                    for name, text in {**last, **now}.items()), flush=True)
            last.update(now)
    finally:
        for each in watchers.values():
            each.kill()
        if script:
            run("exec", own_kwin.CONTAINER, "tile-windows.sh", NAME)
            script.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
