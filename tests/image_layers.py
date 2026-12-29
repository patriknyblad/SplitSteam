#!/usr/bin/env python3
"""Runs the PC's programs in the player image, in layers. Needs Podman, so it isn't part
of "make check". Usage: tests/image_layers.py IMAGE   With --flatpak, also tries that.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
TOP = Path(tempfile.mkdtemp(prefix="splitsteam-", dir="/var/tmp"))
HOME = TOP / "me"
RUNTIME = """[Runtime]
name=org.test.Platform
runtime=org.test.Platform/x86_64/1
sdk=org.test.Platform/x86_64/1
"""
APP = """[Application]
name=org.test.Game
runtime=org.test.Platform/x86_64/1
sdk=org.test.Platform/x86_64/1
command=game
[Context]
shared=ipc;network;
sockets=x11;wayland;pulseaudio;
devices=all;
filesystems=home;
"""
GAME = """#!/bin/sh
echo "$PLAYER" > "$HOME/Emulation/saves/disk"
echo "$PLAYER" > "$HOME/.config/emulator/$PLAYER"
echo "$PLAYER" > "$HOME/.cache/new"
echo "$PLAYER" > "$HOME/new"
echo "$1 $(cat "$HOME/roms/disk")"
"""


def write(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)


def run(*command, **options):
    return subprocess.run(command, check=True, text=True, **options)


def make_flatpak():
    """A runtime with only busybox, and an app that is a script."""
    environ = {**os.environ, "HOME": str(HOME)}
    for name, metadata in (("runtime", RUNTIME), ("app", APP)):
        folder = TOP / name
        write(folder / "metadata", metadata)
        programs = folder / ("usr/bin" if name == "runtime" else "files/bin")
        programs.mkdir(parents=True)
        for part in ("files", "export", "var"):  # or Flatpak doesn't recognize it
            (folder / part).mkdir(exist_ok=True)
        if name == "runtime":
            run("cp", "/bin/busybox", programs / "busybox")
            for tool in ("sh", "cat", "echo"):
                (programs / tool).symlink_to("busybox")
        else:
            write(programs / "game", GAME.replace("#!/bin/sh", "#!/usr/bin/sh"), 0o755)
        run("flatpak", "build-export", "--disable-sandbox", *(["--runtime"] * (name == "runtime")),
            TOP / "repo", folder, "1", env=environ, stdout=subprocess.DEVNULL)
    run("flatpak", "remote-add", "--user", "--no-gpg-verify", "test", TOP / "repo", env=environ)
    run("dbus-run-session", "--", "flatpak", "install", "--user", "--noninteractive", "test",
        "org.test.Game", env=environ)


def main():
    image, flatpak = sys.argv[1], "--flatpak" in sys.argv
    write(HOME / "Emulation/saves/disk", "original\n")
    write(HOME / ".config/emulator/settings", "from the PC\n")
    write(HOME / ".config/chromium/Cookies", "private\n")
    write(HOME / ".ssh/id", "private\n")
    write(HOME / "My Games/game.sh", GAME, 0o755)
    (HOME / ".cache").mkdir()
    (HOME / "roms").symlink_to("Emulation/saves")
    if flatpak:
        make_flatpak()

    # Before the import, which looks for the home folder.
    real_home, os.environ["HOME"] = os.environ["HOME"], str(HOME)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
    from splitsteam import layers, paths
    os.environ["HOME"] = real_home  # for Podman, which has the image there
    store = paths.PLAYER_DATA / "layers"
    plan = layers.make_plan(HOME, store, "", drives=())
    found = layers.usable([*plan.layers, Path("/proc")], store)
    print("layers:", *(folder.relative_to(HOME) for folder in found))
    assert found == plan.layers, "some layers don't work here"
    # As on Bazzite, whose home folders are in /var/home.
    home = "/home/me"
    target, layers.target = layers.target, lambda path: target(path).replace(str(HOME), home)

    def play(player, *command):
        done = subprocess.run(
            ["podman", "run", "--rm", "--pull=never", "--userns", "keep-id:uid=1000,gid=1000",
             "--security-opt", "seccomp=unconfined", "--security-opt", "unmask=ALL",
             "--security-opt", "label=disable", "-e", "XDG_RUNTIME_DIR=/tmp/xdg",
             "-e", f"PLAYER={player}", *layers.podman_args(plan, found, store / player),
             image, *command], check=False, text=True, capture_output=True)
        print(f"{player}: {done.stdout.strip()}  {done.stderr.strip()[-1500:]}")
        return done.stdout.strip()

    game = ("pc-program", "/var/home/me/My Games/game.sh", "a b")
    for player in ("p1", "p2"):
        assert play(player, *game) == f"a b {player}"
        # Starting again: what they did is still there, and private things are not.
        seen = play(player, "sh", "-c", f"cd {home}; cat new roms/disk .config/emulator/settings; "
                    "ls .config/emulator; ls -A .ssh .config/chromium .local/share; "
                    "cat .ssh/* .config/chromium/*")
        assert seen.split("\n")[:5] == [player, player, "from the PC", player, "settings"], seen
        assert "private" not in seen and "Cookies" not in seen and "id\n" not in seen, seen
        if flatpak:
            # Flatpak asks the system bus about parental controls.
            assert play(player, "sh", "-c", "system-bus.sh && exec dbus-run-session -- "
                        f"pc-program flatpak run --env=PLAYER={player} org.test.Game flat"
                        ) == f"flat {player}"
    assert (HOME / "Emulation/saves/disk").read_text() == "original\n"
    assert [p.name for p in (HOME / ".config/emulator").iterdir()] == ["settings"]
    assert not (HOME / "new").exists() and not list((HOME / ".cache").iterdir())
    print("The PC's files are unchanged")
    run("podman", "unshare", "rm", "-rf", TOP)


if __name__ == "__main__":
    main()
