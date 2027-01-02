"""The SplitSteam command."""
import argparse
import contextlib
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from . import (artwork, cleaner, drives, game_end, inputs, library, lobby, own_kwin, paths, session, shortcuts,
               storage, tiling, update)
from .client import BrokerClient
from .paths import PLAYERS, Problem


def say(text):
    try:
        print(text, flush=True)
    except OSError:
        pass  # the terminal is gone; cleaning up matters more


def cmd_play(args):
    """Everything is also logged, because nobody sees our output in Steam."""
    paths.STATE.mkdir(parents=True, exist_ok=True)
    # Another session may be writing to it. This one then only says that it's running already.
    with open(paths.STATE / "play.log", "a" if session.session_pid() else "w", buffering=1) as log:
        def tell(text):
            say(text)
            log.write(text + "\n")

        try:
            return session.play(tell, args.layout)
        except Problem as problem:
            tell(f"❌ {problem}")
            return 1
        except Exception:
            tell(traceback.format_exc())
            return 1
        finally:
            game_end.report(tell)


def cmd_stop(_args):
    pid = session.session_pid()
    if pid is None:
        session.stop_players()  # left over if a session was killed
        own_kwin.remove()
        say("No session is running.")
        return
    os.kill(pid, signal.SIGTERM)
    for _ in range(80):
        if session.session_pid() != pid:
            say("✅ Session ended.")
            return
        time.sleep(0.5)
    raise Problem("the session is still shutting down. Try again in a moment")


def checks():
    """Yield (what, passed, what to do about it)."""
    yield f"SplitSteam {paths.version()}", True, ""
    kind = paths.podman_kind()
    found = paths.pc_podman() if kind == "pc" else (paths.own_podman() or [None])[0]
    yield (f"Podman {found}, {'of this PC' if kind == 'pc' else 'SplitSteam’s own'}" if found
           else "Podman", bool(found), "run the installer again")
    if paths.STORAGE.is_symlink():
        yield (f"storage: {os.readlink(paths.STORAGE)}",
               (paths.STORAGE / paths.STORAGE_MARKER).exists(), "connect that drive")
    try:
        image = paths.image()
        present = subprocess.run([*paths.podman_command(), "image", "exists", image],
                                 check=False).returncode == 0
    except (Problem, OSError):
        present = False
    yield "player image", present, "run the installer again"
    try:
        broker = BrokerClient()
        broker.ask("status")
        broker.close()
        yield "controller service", True, ""
    except Problem:
        yield "controller service", False, "run the installer again"
    yield "Wayland session", bool(os.environ.get("WAYLAND_DISPLAY")), "use Desktop Mode"
    try:
        for screen in own_kwin.find_screens(os.environ):
            yield f"screen, {screen.width}x{screen.height} at {screen.refresh} Hz", True, ""
    except Problem as problem:
        yield "screen", False, str(problem)
    yield ("sound", Path(os.environ.get("XDG_RUNTIME_DIR", "/"), "pulse/native").exists(),
           "check that PipeWire is running")
    yield "/dev/dri", Path("/dev/dri").is_dir(), "no graphics driver is loaded"
    yield ("/dev/uinput is writable", os.access("/dev/uinput", os.W_OK),
           "restart the PC; if that doesn't help, run the installer again")


def cmd_doctor(args):
    if args.input:
        return inputs.watch(say)
    if args.gpu:
        command = [*paths.podman_command(), "run", "--rm", "--pull=never",
                   "--userns", "keep-id:uid=1000,gid=1000",
                   "--security-opt", "label=disable", "--device", "/dev/dri",
                   "-e", "XDG_RUNTIME_DIR=/tmp/xdg", paths.image(),
                   "vulkaninfo", "--summary"]
        if session.session_pid():  # it has opened the way to the drive, and closes it
            return subprocess.run(command, check=False).returncode
        with session.session_lock(), drives.opened(paths.podman_command(),
                                                   [paths.PLAYER_DATA.parent]):
            return subprocess.run(command, check=False).returncode
    failed = False
    for what, passed, advice in checks():
        say(f"  ✓ {what}" if passed else f"  ❌ {what}: {advice}")
        failed |= not passed
    return int(failed)


def cmd_logs(args):
    if args.which == "broker":
        return subprocess.run(["journalctl", "--no-pager", "-n", "100",
                               "-u", "splitsteam-broker.service"], check=False).returncode
    path = paths.STATE / f"{args.which}.log"
    if not path.exists():
        raise Problem(f"no log yet: {path}")
    say(path.read_text(errors="replace").rstrip())
    print(path, file=sys.stderr)


def cmd_add_to_steam(args):
    if args.check:  # for the installer
        if library.added(library.games.pc_steam(paths.HOME)):
            return 0
        if not shutil.which(library.TOOL):
            return 5
        return 3 if library.running(paths.HOME) else 4
    if not args.pictures:
        library.add(say)
    try:
        if artwork.add(library.games.pc_steam(paths.HOME)):
            say("🖼️  Added SplitSteam's pictures to Steam. You may have to restart Steam to "
                "see them.")
    except OSError as error:
        say(f"⚠️  The pictures couldn't be added to Steam: {error}")
    return 0


def cmd_add_to_menu(_args):
    """For the installer. Also the settings, for whoever wants to look."""
    library.add_to_menu()
    paths.write_settings()
    return 0


def cmd_settings(args):
    """Open the settings in the desktop's editor, or else in the terminal's. Or change one."""
    if args.change:
        name, equals, value = map(str.strip, args.change.partition("="))
        if not equals or name not in paths.DEFAULTS:
            raise Problem(f"say which setting, such as podman=auto. There are: {', '.join(paths.DEFAULTS)}")
        if name == "podman" and not args.write:  # it may need the player image too
            return subprocess.run(["bash", str(paths.RELEASE / "install.sh"), "--podman", value],
                                  check=False).returncode
        old = paths.CONFIG.read_text() if paths.CONFIG.exists() else None
        paths.change_setting(name, value)
        try:
            paths.config()
        except Problem:
            if old is None:
                paths.CONFIG.unlink()
            else:
                paths.CONFIG.write_text(old)
            raise
        say(f"{name}={value}. It counts from the next start.")
        return 0
    paths.write_settings()
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
        try:
            opener = subprocess.Popen(
                ["xdg-open", paths.CONFIG], start_new_session=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if opener.wait(timeout=5) == 0:
                say(f"Opened {paths.CONFIG}")
                return 0
        except subprocess.TimeoutExpired:  # some wait until the editor is closed
            return 0
        except OSError:
            pass
    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "nano"
    if sys.stdin.isatty():
        with contextlib.suppress(OSError, ValueError):
            if subprocess.run([*shlex.split(editor), paths.CONFIG], check=False).returncode == 0:
                return 0
    say(f"Open this file in a text editor: {paths.CONFIG}")
    return 0


def cmd_remove_from_steam(_args):
    """For the installer. 4 means that Steam has to be closed first."""
    artwork.remove()  # always fine, and the user may not want to close Steam
    if library.running(paths.HOME):
        say("Steam is running")
        return 4
    shortcuts.remove_ours(library.games.pc_steam(paths.HOME))
    return 0


def cmd_update(args):
    """The same as the one-liner in README.md: run the newest installer."""
    with tempfile.TemporaryFile() as script:
        try:
            done = subprocess.run(update.curl("install.sh"), check=False, stdout=script)
        except FileNotFoundError:
            raise Problem("curl is missing. Run: splitsteam doctor") from None
        if done.returncode:
            raise Problem("can't download the installer. Nothing was changed.\n"
                          "Check your connection, and try again")
        script.seek(0)
        os.dup2(script.fileno(), 0)
    # Become the installer: it may delete the release that we're running from, and
    # Ctrl+C must reach only it. Its questions use the terminal, not stdin.
    os.execvp("bash", ["bash", "-s", "--"] + ["--yes"] * args.yes)


def cmd_rollback(args):
    # The installer owns releases, so it also does this.
    command = ["bash", str(paths.RELEASE / "install.sh"), "--rollback"]
    return subprocess.run(command + ["--yes"] * args.yes, check=False).returncode


def ask_storage(*words):
    """Run storage.py's worker, and return what it found."""
    done = subprocess.run(storage.worker_command(*words), check=False, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE)
    scans, finished, error = storage.read_answers(done.stdout)
    if not finished:
        raise Problem(f"that didn't work: {error or 'see the message above'}")
    return scans


def show_player(name, scan):
    parts = scan["parts"]

    def line(size, what):
        say(f"  {size:>28}  {what}")

    say(f"{name}: {cleaner.amount(scan['size'], scan['back'])}")
    for title, items, option in (
            ("Games", scan["games"], "--remove-game"),
            ("Changes to the PC's files", scan["changes"], "--undo-changes"),
            ("Data of Windows games, by Proton", scan["data"], "--delete-data"),
            ("Apps and games that can start over", scan["apps"], "--reset"),
            ("Backups from before a reset", scan["backups"], "--put-back or --delete-backup")):
        if items:
            say(f"{title}, for {option}:")
        for item in items:
            detail = f"  ({cleaner.detail(item)})" if cleaner.detail(item) else ""
            line(cleaner.amount(item["size"], item.get("back", item["size"])),
                 f"{shlex.quote(item['id'])}  {item['name']}{detail}")
    say("The rest:")
    line(storage.text(parts["caches"]), "caches, for --clear-caches")
    line(storage.text(parts["client"]), "Steam itself, for --reinstall-steam")
    line(storage.text(parts["rest"]), "saves, settings and the login")


def cmd_storage(args):
    names = lobby.Lobby(names=lobby.steam_names()).player_name
    paths.check_storage()
    question = item = None
    if args.clear_caches:
        question = cleaner.clear_caches
    elif args.reinstall_steam:
        question = cleaner.reinstall_steam
    elif args.delete:
        question = cleaner.delete_player
    for kind, name, asks in (
            ("games", args.remove_game, cleaner.remove_game),
            ("changes", args.undo_changes, cleaner.undo_changes),
            ("data", args.delete_data, cleaner.delete_data),
            ("apps", args.reset, cleaner.reset_app),
            ("backups", args.put_back, cleaner.put_back),
            ("backups", args.delete_backup, cleaner.delete_backup)):
        if name:
            question, item = asks, (kind, name)
    if question and not args.player:
        raise Problem("say which player, such as: splitsteam storage p1 --clear-caches")
    if args.player and not (paths.PLAYER_DATA / args.player).is_dir():
        raise Problem(f"there is no player {args.player} yet")
    if not question:
        scans = ask_storage("scan", *([args.player] if args.player else []))
        for player, scan in scans.items():
            if args.player:
                show_player(f"{names(player)}, {player}", scan)
            else:
                say(f"{player}  {cleaner.amount(scan['size'], scan['back']):>28}  "
                    f"{names(player)}")
        if not scans:
            say("There are no players yet.")
        if not args.player and (size := storage.image_size()):
            say(f"    {storage.text(size):>28}  SplitSteam, once for all players")
        if (left := storage.free()) is not None:
            say(f"This drive has {storage.text(left)} free.")
        if scans and not args.player:
            say("More about one of them: splitsteam storage p1")
        return
    with session.session_lock():  # nobody plays meanwhile
        if storage.still_runs(args.player):
            raise Problem(f"{args.player} is still running. Try: splitsteam stop")
        if item:
            kind, name = item
            found = {each["id"]: each
                     for each in ask_storage("scan", args.player)[args.player][kind]}
            if name == "all" and kind not in cleaner.ASK:
                raise Problem("this works for one at a time")
            if name == "all" and len(found) > 1:
                question, item = cleaner.ASK[kind][2], list(found.values())
            elif name == "all" and found:
                item = next(iter(found.values()))
            elif name in found:
                item = found[name]
            else:
                raise Problem(f"{args.player} doesn't have {name}. See the list in: "
                              f"splitsteam storage {args.player}")
        question = question(item)
        say(f"{question.title}  Player: {names(args.player)} ({args.player})")
        say(question.text)
        if not args.yes:
            try:
                answer = input(f"Type yes to {question.button.lower()}: ")
            except EOFError:
                answer = ""
            if answer.strip().lower() != "yes":
                raise Problem("nothing was changed")
        ask_storage(question.command, args.player, question.what)
    say("✅ Done.")


def cmd_version(_args):
    say(paths.version())


def layout_name(text):
    tiling.parse_grid(text)  # argparse reports the ValueError
    return text


def parser():
    top = argparse.ArgumentParser(prog="splitsteam",
                                  description="Up to eight players. One screen.")
    commands = top.add_subparsers(dest="command", required=True, metavar="command")
    play = commands.add_parser("play", help="start a session")
    play.add_argument("--layout", type=layout_name, metavar="LAYOUT",
                      help="how to split the screen: side-by-side, top-bottom, or columns "
                           "and rows such as 3x2 (default: what you chose last)")
    # Until 0.9.2, this chose between ours and the PC's. It can still be in Steam's launch options.
    play.add_argument("--kwin", help=argparse.SUPPRESS)
    play.set_defaults(run=cmd_play)
    commands.add_parser("stop", help="end the session").set_defaults(run=cmd_stop)
    doctor = commands.add_parser("doctor", help="check that everything is ready")
    tests = doctor.add_mutually_exclusive_group()
    tests.add_argument("--gpu", action="store_true",
                       help="show the graphics driver the players get")
    tests.add_argument("--input", action="store_true",
                       help="show which player receives each button press")
    doctor.set_defaults(run=cmd_doctor)
    logs = commands.add_parser("logs", help="show a log")
    logs.add_argument("which", choices=["play", "join", *PLAYERS, "kwin", "broker", "install"])
    logs.set_defaults(run=cmd_logs)
    add = commands.add_parser("add-to-steam", help="add SplitSteam to your Steam library")
    add.add_argument("--check", action="store_true", help=argparse.SUPPRESS)
    add.add_argument("--pictures", action="store_true", help="only add the pictures")
    add.set_defaults(run=cmd_add_to_steam)
    commands.add_parser("add-to-menu", help="add SplitSteam to this PC's menu, and its settings file"
                        ).set_defaults(run=cmd_add_to_menu)
    changing = commands.add_parser("settings", help="open the settings in an editor, or change one")
    changing.add_argument("change", nargs="?", metavar="NAME=VALUE", help="such as podman=auto")
    changing.add_argument("--write", action="store_true", help=argparse.SUPPRESS)  # for the installer
    changing.set_defaults(run=cmd_settings)
    commands.add_parser("remove-from-steam", help="take it out again, while Steam is closed"
                        ).set_defaults(run=cmd_remove_from_steam)
    updating = commands.add_parser("update", help="install the newest version")
    updating.add_argument("--yes", action="store_true", help="don't ask")
    updating.set_defaults(run=cmd_update)
    rollback = commands.add_parser("rollback", help="go back to the previous version")
    rollback.add_argument("--yes", action="store_true", help="don't ask")
    rollback.set_defaults(run=cmd_rollback)
    space = commands.add_parser("storage", help="show what takes space, delete it, or reset an app")
    space.add_argument("player", nargs="?", choices=PLAYERS, metavar="PLAYER",
                       help="p1 to p8 (default: all)")
    actions = space.add_mutually_exclusive_group()
    actions.add_argument("--clear-caches", action="store_true",
                         help="delete what Steam makes again by itself")
    actions.add_argument("--remove-game", metavar="NUMBER",
                         help="delete a game from this player, or all")
    actions.add_argument("--undo-changes", metavar="ID",
                         help="undo what this player changed in the PC's files, for one or all")
    actions.add_argument("--delete-data", metavar="NUMBER",
                         help="delete what Proton keeps for a game or all, with its saves")
    actions.add_argument("--reset", metavar="ID",
                         help="let an app or game start over, and keep a backup of its settings and saves")
    actions.add_argument("--put-back", metavar="ID", help="give an app what is in a backup")
    actions.add_argument("--delete-backup", metavar="ID", help="delete a backup for good")
    actions.add_argument("--reinstall-steam", action="store_true",
                         help="delete the Steam program, but not games, saves and the login")
    actions.add_argument("--delete", action="store_true",
                         help="delete this player, with their login and saves")
    space.add_argument("--yes", action="store_true", help="don't ask")
    space.set_defaults(run=cmd_storage)
    commands.add_parser("version", help="show the version").set_defaults(run=cmd_version)
    return top


def main():
    args = parser().parse_args()
    if os.geteuid() == 0:
        sys.exit("error: run this as your normal user, not as root")
    try:
        sys.exit(args.run(args))
    except Problem as problem:
        sys.exit(f"❌ {problem}")
