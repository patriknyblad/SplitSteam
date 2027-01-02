"""The Settings pages of the join screen: a few things to change, and what is used now.

Everything else stays in the settings file. Changes count from the next start.
"""
import os
import platform
import subprocess

from . import paths, storage
from .lobby import CONTAINER, Page

PACKAGES = (("Gamescope", "gamescope"), ("KWin", "kwin"), ("Mesa", "mesa"))
ASK_SECONDS = 20
RESCUE = "splitsteam settings podman=auto"


def chosen():
    """The settings file as it is now. What we don't understand counts as not set."""
    return {**paths.DEFAULTS, **paths.read_pairs(paths.CONFIG)}


def ask(*command):
    """What a command prints, or an empty text if it fails."""
    try:
        done = subprocess.run(command, check=False, timeout=ASK_SECONDS, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return "" if done.returncode else done.stdout


def podman_name(kind):
    version = paths.pc_podman() if kind == "pc" else (paths.own_podman() or ("",))[0]
    return f"{'This PC’s' if kind == 'pc' else 'SplitSteam’s own'}, {version or 'missing'}"


def has_image(kind):
    """Whether that Podman has the player image. Never makes it write something new."""
    folder = paths.image_folder(kind)
    if kind == "own" and not paths.own_podman() or kind == "pc" and not paths.pc_podman() or \
            folder and not folder.is_dir():
        return False
    try:
        done = subprocess.run([*paths.podman_command(kind), "image", "exists", paths.image()],
                              check=False, timeout=ASK_SECONDS, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired, paths.Problem):
        return False
    return not done.returncode


def versions():
    """In words, one line for each."""
    lines = [f"SplitSteam {paths.version()}", f"Podman: {podman_name(paths.podman_kind())}"]
    found = dict(line.split()[:2] for line in ask(
        *paths.podman_command(), "exec", CONTAINER, "pacman", "-Q",
        *(package for _, package in PACKAGES)).splitlines() if len(line.split()) > 1)
    lines += [f"{name} {found.get(package, 'unknown')}, in the player image"
              for name, package in PACKAGES]
    try:
        system = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        system = "Linux"
    return [*lines, f"{system}, kernel {os.uname().release}",
            "Steam updates itself, for each player"]


def others(now):
    """The settings that can only be changed in the file."""
    size = " × ".join(now[key] or "automatic" for key in ("width", "height"))
    return [f"The PC's folders for the players: {now['folders'] or 'the usual places'}",
            f"Size of each player's picture: "
            f"{size if now['width'] or now['height'] else 'as large as their part of the screen'}",
            f"Pictures per second: {now['refresh'] or 'what your screen does'}",
            f"Layout the first time: {now['layout']}",
            f"Options for Gamescope: {now['gamescope_args'] or 'none'}"]


class Settings:
    """Shows its pages as lobby.page, and lets updater run the installer."""

    def __init__(self, lobby, updater):
        self.lobby, self.updater = lobby, updater
        self.before = chosen()  # what this SplitSteam started with

    def show(self, title, text, rows=(), buttons=(), focus=0):
        """The first button goes back, and B does the same."""
        self.lobby.page = Page(self.lobby, title, text, rows, buttons, focus, buttons[0][1])

    def open(self, focus=0):
        now, kind = chosen(), self.kind()
        changed = any(now[key] != self.before[key] for key in ("podman", "share_games", "gyro"))
        shared = now["share_games"] != "no"
        rows = [("Podman", podman_name(kind), self.choose_podman),
                ("This PC’s games and files", "Shared with the players" if shared else
                 "Not shared. The players download their own", lambda: self.toggle("share_games", 1)),
                ("Gyro and touchpads", "On. This is still being tested" if now["gyro"] == "yes" else
                 "Off. For PS4 and PS5 controllers, and still being tested",
                 lambda: self.toggle("gyro", 2)),
                ("Other settings", "", self.show_others),
                ("Versions", f"SplitSteam {paths.version()}", self.show_versions)]
        unused = "pc" if kind == "own" else "own"
        if kind == paths.podman_kind() and has_image(unused):
            rows.append(("Remove the unused player image", f"Podman: {podman_name(unused)}",
                         self.ask_remove))
        buttons = [("Back", lambda: None)]
        if changed:
            buttons.append(("Restart SplitSteam", self.restart))
            focus = len(rows) + 1
        self.show("Settings", "Your changes count after SplitSteam starts again. Everyone joins "
                  "again then." if changed else "What you change here counts from the next start.",
                  rows, buttons, focus)

    @staticmethod
    def kind():
        """The Podman that the next start uses."""
        return "own" if chosen()["podman"] == "own" or not paths.pc_podman() else "pc"

    def restart(self):
        self.updater.restart = ""  # without a notice

    def toggle(self, name, focus):
        try:
            paths.change_setting(name, "no" if chosen()[name] == "yes" else "yes")
        except OSError as error:
            self.show("The setting couldn’t be changed", str(error), (), [("Back", self.open)])
            return
        self.open(focus)

    def show_others(self):
        text = "\n".join([*others(chosen()), "", "To change them, run “splitsteam settings” on "
                          "the desktop. It opens this file, which explains them:",
                          str(paths.CONFIG)])
        self.show("Other settings", text, (), [("Back", lambda: self.open(3))])

    def show_versions(self):
        self.show("Versions", "\n".join(versions()), (), [("Back", lambda: self.open(4))])

    def choose_podman(self):
        text = "SplitSteam runs each player in a container, and Podman does that."
        if not paths.pc_podman() or not paths.own_podman():
            text += (" This PC has no Podman of its own that is new enough, so SplitSteam uses the "
                     "one that it brings." if paths.own_podman() else
                     " This copy of SplitSteam doesn’t bring its own, so it uses the one of this PC.")
            self.show("Podman", text, (), [("Back", self.open)])
            return
        now = self.kind()
        rows = [(podman_name("pc"), "Updated with your system",
                 lambda: self.ask_podman("pc", now)),
                (podman_name("own"), "Updated with SplitSteam. Doesn’t touch your PC’s",
                 lambda: self.ask_podman("own", now))]
        self.show("Which Podman?", f"{text} Now: {podman_name(now)}.", rows,
                  [("Cancel", self.open)], ("pc", "own").index(now))

    def ask_podman(self, kind, now):
        if kind == now:
            self.open()
            return
        text = "The players, their games and their saves stay as they are."
        if not has_image(kind):
            size = paths.read_pairs(paths.RELEASE / "release.txt").get("image_size", "")
            text += (" This Podman needs the player image too"
                     + (f", {storage.text(int(size))} to download" if size.isdigit() else "")
                     + ". That can take several minutes.")
        text += f"\nIf SplitSteam doesn’t start after this, run in a terminal: {RESCUE}"
        value = "own" if kind == "own" else "auto"
        self.show(f"Use {'SplitSteam’s own' if kind == 'own' else 'this PC’s'} Podman?", text, (),
                  [("Cancel", self.choose_podman), ("Change", lambda: self.updater.change(
                      "Changing Podman", ["--podman", value], self.open))])

    def ask_remove(self):
        self.show("Remove the unused player image?", "It’s only for the Podman that you don’t use "
                  "now. If you change to that one again, it’s downloaded again. The players, their "
                  "games and their saves stay as they are.", (),
                  [("Cancel", self.open), ("Remove", lambda: self.updater.change(
                      "Removing the unused player image", ["--remove-unused-image"], self.open))])
