#!/usr/bin/env python3
"""Installs SplitSteam on this PC as people do, updates it, plays, goes back, and uninstalls it.

Usage: tests/real_pc.py DIST LOGS, where DIST has the files of a release, from `make package`.
For GitHub's computers only: it changes system files, needs sudo without a password, and ends by
removing SplitSteam with all players. Needs Podman.

Everything is real but for three things: the graphics card, Steam and Gamescope. See
tests/real_session.py for what happens in between.
"""
import contextlib
import functools
import http.server
import os
import pty
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.dont_write_bytecode = True

import real_session  # noqa: E402  pylint: disable=wrong-import-position
from real_session import DATA, HOME, Broken, ok  # noqa: E402  pylint: disable=wrong-import-position

RUNTIME = Path(f"/run/user/{os.getuid()}")
PUBLISHED = "https://github.com/patriknyblad/splitsteam"
SAVE = DATA / "players/p1/home/save"
# Where we could leave something. Podman's own files are not ours.
PLACES = (HOME, Path("/etc"), Path("/usr/local"), RUNTIME, Path("/dev/splitsteam"), Path("/run/splitsteam"))
NOT_OURS = re.compile(
    rf"{HOME}/(\.cache|\.local/share/containers|\.config/containers|\.docker|work|actions-runner|runners)(/|$)"
    rf"|{RUNTIME}/(containers|libpod|crun|netns|systemd|dbus|gnupg|bus|pulse)(/|$)|/etc/(mtab|ld\.so\.cache)$")


def sudo(*command, **options):
    return subprocess.run(["sudo", *command], check=True, **options)


def title(text):
    print(f"\n━━ {text}", flush=True)


# --- What GitHub's computers don't have

def prepare():
    """Before anything is installed."""
    user = os.environ.get("USER") or subprocess.run(["id", "-un"], check=True, capture_output=True,
                                                    text=True).stdout.strip()
    sudo("loginctl", "enable-linger", user)  # a real user has a session
    real_session.until("the user's systemd runs", (RUNTIME / "bus").exists)
    os.environ.update(XDG_RUNTIME_DIR=str(RUNTIME), DBUS_SESSION_BUS_ADDRESS=f"unix:path={RUNTIME}/bus")
    (RUNTIME / "pulse").mkdir(exist_ok=True)
    (RUNTIME / "pulse/native").touch()
    for module in ("uhid", "uinput", "udmabuf"):
        subprocess.run(["sudo", "modprobe", module], check=False)
    # KWin can draw without a graphics card, but only through this.
    if not Path("/dev/udmabuf").exists():
        raise Broken("this computer has no /dev/udmabuf")
    sudo("chmod", "666", "/dev/udmabuf")
    settings = HOME / ".config/containers/containers.conf.d/test.conf"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text('[containers]\ndevices = ["/dev/udmabuf"]\n')
    # The installer only looks for the number of AMD there.
    card = Path(tempfile.mkdtemp())
    card.chmod(0o755)
    (card / "card0/device").mkdir(parents=True)
    (card / "card0/device/vendor").write_text("0x1002\n")
    if not Path("/sys/class/drm").is_dir():
        sudo("modprobe", "drm")
    sudo("mount", "--bind", card, "/sys/class/drm")
    if not Path("/dev/dri").is_dir():
        sudo("mkdir", "/dev/dri")
        sudo("mknod", "-m", "666", "/dev/dri/card0", "c", "1", "3")  # nobody opens it


@contextlib.contextmanager
def server(dist):
    """The same addresses as on GitHub, for the files that nobody has released yet."""
    version = re.search("^version=(.*)$", (dist / "release.txt").read_text(), re.MULTILINE)[1]
    top = Path(tempfile.mkdtemp())
    for place in (f"releases/download/v{version}", "releases/latest/download"):
        (top / place).parent.mkdir(parents=True, exist_ok=True)
        (top / place).symlink_to(dist.resolve())

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):  # pylint: disable=arguments-differ
            pass
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=top)) as web:
        threading.Thread(target=web.serve_forever, daemon=True).start()
        try:
            yield version, f"http://127.0.0.1:{web.server_port}"
        finally:
            web.shutdown()
            shutil.rmtree(top)


# --- The installer

def install(url, *flags, status=0):
    """As in README.md. Returns what it says."""
    command = (f"set -o pipefail; curl -fsSL {url}/releases/latest/download/install.sh | "
               f"bash -s -- {' '.join(flags)}")
    environ = dict(os.environ)
    if url != PUBLISHED:
        environ["SPLITSTEAM_BASE_URL"] = url
    started = time.monotonic()
    done = subprocess.run(["bash", "-c", command], check=False, env=environ, start_new_session=True,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True)
    print(done.stdout, f"   ({time.monotonic() - started:.0f} seconds)", flush=True)
    if done.returncode != status:
        raise Broken(f"the installer ended with {done.returncode}")
    return done.stdout


def uninstall():
    """In a terminal, because it asks."""
    pid, terminal = pty.fork()
    if pid == 0:
        os.execvp("bash", ["bash", str(DATA / "current/install.sh"), "--uninstall"])
    output, answered = b"", False
    with contextlib.suppress(OSError):  # it's closed
        while data := os.read(terminal, 4096):
            output += data
            if not answered and b"or press Enter to stop:" in output:
                os.write(terminal, b"uninstall\n")
                answered = True
    os.close(terminal)
    print(re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]|\r", "", output.decode(errors="replace")), flush=True)
    if code := os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]):
        raise Broken(f"uninstalling ended with {code}")


def reset_an_app():
    """With our real Podman, whose user namespace owns the files. Leaves a backup for uninstalling."""
    command = [HOME / ".local/bin/splitsteam", "storage", "p1"]
    folder = SAVE.parent / ".config/unity3d/Company/Game"
    folder.mkdir(parents=True)
    (folder / "prefs").write_text("a wrong size")
    backups = SAVE.parent.parent / "backups"
    subprocess.run([*command, "--reset", "unity3d Company/Game", "--yes"], check=True)
    if folder.exists() or len(list(backups.iterdir())) != 1:
        raise Broken("the app wasn't reset")
    subprocess.run([*command, "--put-back", next(backups.iterdir()).name, "--yes"], check=True)
    if (folder / "prefs").read_text() != "a wrong size" or list(backups.iterdir()):
        raise Broken("the app didn't get its folder back")
    subprocess.run([*command, "--reset", "unity3d Company/Game", "--yes"], check=True)
    ok("an app starts over, and gets its folder back")


def check_installed(version):
    """Does the PC have all parts of this version, and do they work?"""
    command = HOME / ".local/bin/splitsteam"
    found = subprocess.run([command, "version"], check=True, capture_output=True, text=True).stdout.strip()
    if found != version:
        raise Broken(f"{found} is installed, and not {version}")
    doctor = subprocess.run([command, "doctor"], check=False, capture_output=True, text=True).stdout
    for part in (f"SplitSteam {version}", "player image", "controller service", "/dev/dri"):
        if f"✓ {part}" not in doctor:
            raise Broken(f"splitsteam doctor isn't happy with: {part}\n{doctor}")
    service = Path("/usr/local/lib/splitsteam/broker.py")
    if service.read_bytes() != (DATA / "current/broker/broker.py").read_bytes():
        raise Broken("the controller service is of another version")
    ok(f"{version} is installed, and its parts answer")


def snapshot():
    """All files where we could leave something, and the rest that the PC would remember."""
    found = set()
    for place in PLACES:
        listed = subprocess.run(["sudo", "find", place, "-xdev", "-printf", "%y %p\n"], check=False,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout
        for line in listed.splitlines():
            kind, path = line.split(" ", 1)
            # Ordinary folders, such as ~/.local/bin, can be of others by now.
            if not NOT_OURS.match(path) and (kind != "d" or "splitsteam" in path):
                found.add(path)
    for what in (("images", "--format", "image {{.Repository}}@{{.Digest}}"),
                 ("ps", "--all", "--format", "container {{.Names}}"),
                 ("network", "ls", "--format", "network {{.Name}}"),
                 ("volume", "ls", "--format", "volume {{.Name}}")):
        found |= set(subprocess.run(["podman", *what], check=True, capture_output=True,
                                    text=True).stdout.splitlines())
    units = subprocess.run(["systemctl", "list-units", "--all", "--plain", "--no-legend", "splitsteam*"],
                           check=True, capture_output=True, text=True).stdout
    return found | {f"unit {line.split()[0]}" for line in units.splitlines()}


@contextlib.contextmanager
def keep_logs(folder):
    """Copies our logs there, and shows the end of each if something failed."""
    try:
        yield
    except BaseException:
        copy_logs(folder)
        for file in sorted(folder.glob("**/*.log")):
            lines = file.read_text(errors="replace").splitlines()
            print(f"\n── {file.name}", *lines[-40:], sep="\n")
        print("\n── What the kernel refused, and the graphics devices", flush=True)
        subprocess.run("sudo dmesg | grep -iE 'denied|segfault|general protection|oom' | tail -n 20 | cut -c 1-400; "
                       "ls -l /dev/dri", shell=True, check=False)
        raise
    copy_logs(folder)


def copy_logs(folder):
    state = HOME / ".local/state/splitsteam"
    if state.is_dir():
        shutil.copytree(state, folder / "state", dirs_exist_ok=True)
    with open(folder / "broker.log", "w") as file:
        subprocess.run(["sudo", "journalctl", "--no-pager", "-u", "splitsteam-broker*"], check=False, stdout=file)


def main(dist, logs):
    dist, logs = Path(dist), Path(logs).resolve()
    logs.mkdir(parents=True, exist_ok=True)
    with server(dist) as (version, url), keep_logs(logs):
        prepare()
        before = snapshot()

        title("Install what people have now")
        install(PUBLISHED, "--yes", "--no-steam")
        old = (DATA / "current/VERSION").read_text().strip()
        check_installed(old)
        SAVE.parent.mkdir(parents=True)
        SAVE.write_text("a saved game")

        title(f"Update it to {version}")
        install(url, "--yes", "--no-steam")
        check_installed(version)
        if "needs your password" in install(url, "--yes", "--no-steam"):
            raise Broken("installing it again isn't free")
        ok("once more changes nothing")

        title("Repair it")
        program = DATA / "current/lib/splitsteam/paths.py"
        program.write_text("broken")
        sudo("sh", "-c", "echo broken > /usr/local/lib/splitsteam/broker.py")
        install(url, "--yes", "--no-steam")
        check_installed(version)

        title("Play")
        sudo("setfacl", "-m", f"u:{os.getuid()}:rw", "/dev/uinput")  # as for who sits at the PC
        real_session.run(logs)

        title("Reset an app")
        reset_an_app()

        title(f"Go back to {old}, and forward again")
        install(url, "--rollback", "--yes")
        check_installed(old)
        install(url, "--yes", "--no-steam")
        check_installed(version)
        if SAVE.read_text() != "a saved game":
            raise Broken("the player's saved game has changed")
        ok("the saved game is still there")

        title("Uninstall it")
        install(url, "--uninstall", "--yes", status=1)
        if not SAVE.exists():
            raise Broken("it removed the players without asking")
        ok("it refuses when it can't ask")
        uninstall()
        if left := sorted(snapshot() - before):
            raise Broken("these are still there:\n" + "\n".join(left[:50]))
        ok("nothing is left")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Broken as problem:
        sys.exit(f"\n❌ {problem}")
    print("\n✅ All of it works")
