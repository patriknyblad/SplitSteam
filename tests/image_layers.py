#!/usr/bin/env python3
"""Runs the PC's programs in the player image, in layers. Needs Podman, so it isn't part
of "make check". Usage: tests/image_layers.py IMAGE   With --flatpak, also tries
that. With --sudo, also tries a drive that only its user may open.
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


def try_games(image, games, layers):
    """Two players with one game of the PC."""
    common = HOME / ".local/share/Steam/steamapps/common"
    write(common / "War 40,000/data", "from the PC\n")
    write(common / "War 40,000/old", "old\n")
    write(common.parent / "appmanifest_1.acf", '"AppState" { "appid" "1" "name" "War" '
          '"buildid" "1" "StateFlags" "4" "installdir" "War 40,000" }')
    store = TOP / "game-layers"
    usable = layers.usable([common], store)
    assert usable == [common], "games can't have layers here"
    place = f"{games.PLAYER_HOME}/{games.STEAM}/steamapps"
    for session in (1, 2):
        for player in ("p1", "p2"):
            home = TOP / player / "home"
            (home / games.STEAM / "steamapps").mkdir(parents=True, exist_ok=True)
            library = games.Library(TOP / player, store / player / "games")
            args = games.share(games.on_this_pc(HOME / games.STEAM), library, usable, print)
            done = run("podman", "run", "--rm", "--pull=never", "--network", "none",
                       "--userns", "keep-id:uid=1000,gid=1000", "--security-opt", "label=disable",
                       "-v", f"{home}:{games.PLAYER_HOME}", *args, "--entrypoint", "sh",
                       image, "-c", f"cd '{place}'; ls; cd 'common/War 40,000'; cat data; ls; "
                       f"echo {player} >> data; rm -f old; echo > new-{player}", stdout=subprocess.PIPE)
            library.collect()
            expected = ["appmanifest_1.acf", "common", "from the PC"]
            expected += ["data", "old"] if session == 1 else [player, "data", f"new-{player}"]
            assert done.stdout.split("\n")[:-1] == expected, done.stdout
            assert not (home / games.STEAM / "steamapps/appmanifest_1.acf").exists()
    assert (common / "War 40,000/data").read_text() == "from the PC\n"
    assert sorted(path.name for path in (common / "War 40,000").iterdir()) == ["data", "old"]
    print("Each player has their own changes to the PC's game")


def try_private_drive(image, drives):
    """A game on a drive below a folder that only its user may enter, such as /run/media/USER."""
    media = TOP / "media"
    game = media / "card/game"
    write(game / "data", "from the PC\n")
    for name in ("changes", "work"):
        (TOP / "private" / name).mkdir(parents=True)
    media.chmod(0o750)
    # As udisks does it. Not through a group of ours, because crun would keep that.
    run("sudo", "chown", "root:root", media)
    run("sudo", "setfacl", "-m", f"u:{os.getuid()}:rx", media)

    def play():
        return subprocess.run(
            ["podman", "run", "--rm", "--pull=never", "--network", "none",
             "--userns", "keep-id:uid=1000,gid=1000", "--security-opt", "label=disable",
             "-v", f"{game}:/game:O,upperdir={TOP}/private/changes,workdir={TOP}/private/work",
             "--entrypoint", "cat", image, "/game/data"],
            check=False, text=True, stdout=subprocess.PIPE).stdout
    assert play() == "", "containers can go there now, so we don't need drives.py"
    with drives.opened(["podman"], [game]) as worked:
        assert worked and play() == "from the PC\n"
    assert play() == "", "it's still open"
    run("sudo", "chown", f"{os.getuid()}:{os.getgid()}", media)  # so that we can remove it
    print("The players can have games from a private drive")


def main():
    image, flatpak = sys.argv[1], "--flatpak" in sys.argv
    write(HOME / "Emulation/saves/disk", "original\n")
    write(HOME / ".config/emulator/settings", "from the PC\n")
    write(HOME / ".config/chromium/Cookies", "private\n")
    write(HOME / ".ssh/id", "private\n")
    write(HOME / "My Games/game.sh", GAME, 0o755)
    chosen = TOP / "data/roms"  # in the setting "folders"
    write(chosen / "snes/game", "a rom\n")
    (HOME / ".cache").mkdir()
    (HOME / "roms").symlink_to("Emulation/saves")
    if flatpak:
        make_flatpak()

    # Before the import, which looks for the home folder.
    real_home, os.environ["HOME"] = os.environ["HOME"], str(HOME)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
    from splitsteam import drives, games, layers, paths
    os.environ["HOME"] = real_home  # for Podman, which has the image there
    try_games(image, games, layers)
    if "--sudo" in sys.argv:
        try_private_drive(image, drives)
    store = paths.PLAYER_DATA / "layers"
    plan = layers.make_plan(HOME, store, "", [HOME, chosen])
    found = layers.usable([*plan.layers, Path("/proc")], store)
    print("layers:", *(folder.relative_to(TOP) for folder in found))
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
        assert play(player, "sh", "-c", f"cd {chosen}/snes; cat game; echo {player} > save; ls"
                    ) == "a rom\ngame\nsave"
        if flatpak:
            # Flatpak asks the system bus about parental controls.
            assert play(player, "sh", "-c", "system-bus.sh && exec dbus-run-session -- "
                        f"pc-program flatpak run --env=PLAYER={player} org.test.Game flat"
                        ) == f"flat {player}"
    assert (HOME / "Emulation/saves/disk").read_text() == "original\n"
    assert [p.name for p in (HOME / ".config/emulator").iterdir()] == ["settings"]
    assert [p.name for p in (chosen / "snes").iterdir()] == ["game"]
    assert not (HOME / "new").exists() and not list((HOME / ".cache").iterdir())
    print("The PC's files are unchanged")
    run("podman", "unshare", "rm", "-rf", TOP)


if __name__ == "__main__":
    main()
