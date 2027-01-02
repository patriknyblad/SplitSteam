"""The Settings page of the join screen: what SplitSteam is, what it uses, and what to change.

Everything else stays in the settings file. Changes count from the next start.
"""
import os
import platform
import subprocess

from . import paths, storage
from .lobby import CONTAINER, Page
from .update import RELEASES_URL

PACKAGES = (("Gamescope", "gamescope"), ("KWin", "kwin"), ("Mesa", "mesa"))
# What we use each thing for. One line on the page has room for about 60 characters.
USES = {
    "SplitSteam": "Starts all of this, and brings each controller to its player",
    "Podman": "Keeps the players apart, each in a container of their own",
    "Gamescope": "Gives each player a screen of their own for Steam and games",
    "KWin": "Puts the players’ pictures in their places on your screen",
    "Mesa": "Lets the games use your graphics card",
    "Steam": "Each player’s own, with their login, friends and games",
    "System": "What this PC runs, and all of this runs on it",
    "Kernel": "The core of the system. It talks to screen and controllers",
}
ASK_SECONDS = 20
RESCUE = "splitsteam settings podman=auto"
ABOUT = ("SplitSteam divides the screen of this PC among up to eight players. Each of them has their "
         "own Steam, with their own games, saves and controllers. It’s free, and anyone can read and "
         "improve its code.")
# On or off: (name in the file, title, description). The next start reads them.
SWITCHES = (
    ("share_games", "This PC’s games and files", "Players can use the games, emulators and files "
     "that are on this PC, and can’t change them. If it’s off, they download their own."),
    ("gyro", "Gyro and touchpads", "For PS4 and PS5 controllers. This is still being tested, so turn "
     "it off if a controller misbehaves."),
)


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


def facts():
    """What is used now: (name, version, what for)."""
    found = dict(line.split()[:2] for line in ask(
        *paths.podman_command(), "exec", CONTAINER, "pacman", "-Q",
        *(package for _, package in PACKAGES)).splitlines() if len(line.split()) > 1)
    try:
        system = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        system = "Linux"
    used = [("SplitSteam", paths.version()), ("Podman", podman_name(paths.podman_kind())),
            *((name, found.get(package, "unknown")) for name, package in PACKAGES),
            ("Steam", "Updates itself, for each player"),
            ("System", system), ("Kernel", os.uname().release)]
    return [(name, version, USES[name]) for name, version in used]


def others(now):
    """The settings that can only be changed in the file: (name, value)."""
    size = " × ".join(now[key] or "automatic" for key in ("width", "height"))
    return [("The PC’s folders for the players", now["folders"] or "The usual places"),
            ("Size of each player’s picture",
             size if now["width"] or now["height"] else "As large as their part of the screen"),
            ("Most frames per second", now["refresh"] or "What your screen does"),
            ("Layout the first time", now["layout"]),
            ("Options for Gamescope", now["gamescope_args"] or "None")]


class Item:
    """Something to set. options: (text, value) for each, or nothing if there is no choice.

    change: gets the new value. Without one it's only a button.
    """

    def __init__(self, title, text, options, active, wanted, change):
        self.title, self.text, self.options = title, text, options
        self.active, self.wanted, self.change = active, wanted, change

    def name(self, value):
        return next((text for text, each in self.options if each == value), value)

    def state(self):
        later = self.active != self.wanted
        now = f"Now: {self.name(self.active)}" if self.active is not None else ""
        values = [value for _, value in self.options]
        return {"title": self.title, "text": self.text, "later": later,
                "now": f"{now}. After a restart: {self.name(self.wanted)}" if later else now,
                "options": [text for text, _ in self.options],
                "chosen": values.index(self.wanted) if self.wanted in values else None}


class Settings:
    """Shows its pages as lobby.page, and lets updater run the installer.

    It's the first page itself, in the way of lobby.Page.
    """

    def __init__(self, lobby, updater):
        self.lobby, self.updater = lobby, updater
        self.before = chosen()  # what this SplitSteam started with
        self.facts = None       # they can't change before a restart
        self.focus, self.items = 0, []

    def ask(self, title, text, buttons):
        """The first button goes back, and B does the same."""
        self.lobby.page = Page(self.lobby, title, text, (), buttons, 0, buttons[0][1])

    def open(self):
        self.focus = 0
        self.show()

    def show(self):
        """The page again, where they were."""
        self.facts = self.facts or facts()
        self.items = [self.podman(), *self.switches()]
        unused = "pc" if self.kind() == "own" else "own"
        if self.kind() == paths.podman_kind() and has_image(unused):
            self.items.append(Item(
                "Unused player image", f"For the Podman that you don’t use: {podman_name(unused)}",
                [("Remove…", "remove")], None, None, lambda _: self.ask_remove()))
        self.focus = min(self.focus, len(self.items))
        self.lobby.page = self

    def podman(self):
        text, options = "Runs each player in a container of their own.", []
        if paths.pc_podman() and paths.own_podman():
            text += (" This PC’s is updated with your system, and SplitSteam’s own with "
                     "SplitSteam.")
            options = [("This PC’s", "pc"), ("SplitSteam’s own", "own")]
        elif paths.own_podman():
            text += (" This PC has none that is new enough, so SplitSteam uses the one that it "
                     "brings.")
        else:
            text += " This copy of SplitSteam doesn’t bring its own, so it uses the one of this PC."
        item = Item("Podman", text, options, paths.podman_kind(), self.kind(), self.ask_podman)
        item.name = podman_name  # with the version
        return item

    def switches(self):
        now = chosen()
        return [Item(title, text, [("Off", "no"), ("On", "yes")],
                     *("yes" if each[key] == "yes" else "no" for each in (self.before, now)),
                     lambda value, key=key: self.set(key, value))
                for key, title, text in SWITCHES]

    @property
    def changed(self):
        return any(item.active != item.wanted for item in self.items)

    def dialog(self):
        return {"about": ABOUT, "link": f"Read more: {RELEASES_URL.removeprefix('https://')}",
                "facts": self.facts, "settings": [item.state() for item in self.items],
                "note": "Your changes count after a restart of SplitSteam. Everyone joins again then."
                        if self.changed else "Settings",
                "file": others(chosen()), "how": "To change these, run “splitsteam settings” on "
                f"the desktop. It opens {paths.CONFIG}, which explains them.",
                "buttons": ["Back", *(["Restart SplitSteam"] if self.changed else [])],
                "focus": self.focus, "keys": [], "title": "", "text": ""}

    def press(self, word):
        """Take a button, key or click."""
        count = len(self.items)
        kind, *numbers = word.split()
        if word in ("back", "escape"):
            self.lobby.page = None
        elif word == "up":
            self.focus = max(0, min(self.focus, count) - 1)
        elif word == "down" and self.focus < count:
            self.focus += 1
            if self.focus == count:
                self.focus += self.changed  # the restart is what they need now
        elif word in ("left", "right"):
            step = 1 if word == "right" else -1
            if self.focus >= count:
                self.focus = max(count, min(self.focus + step, count + self.changed))
            else:
                self.step(self.items[self.focus], step)
        elif word in ("ok", "enter"):
            if self.focus >= count:
                self.push(self.focus - count)
            else:
                self.step(self.items[self.focus])
        elif kind == "button":
            self.push(int(numbers[0]))
        elif kind == "option" and int(numbers[0]) < count:
            self.choose(self.items[int(numbers[0])], int(numbers[1]))

    def step(self, item, step=None):
        """To the option beside it. None: to the next one, and around."""
        values = [value for _, value in item.options]
        if item.wanted not in values:  # a button
            if step is None:
                self.choose(item, 0)
            return
        place = values.index(item.wanted)
        self.choose(item, (place + 1) % len(values) if step is None else place + step)

    def choose(self, item, place):
        if 0 <= place < len(item.options) and item.options[place][1] != item.wanted:
            item.change(item.options[place][1])

    def push(self, number):
        if number == 0:
            self.lobby.page = None
        elif number == 1 and self.changed:
            self.lobby.page = None
            self.updater.restart = ""  # without a notice

    @staticmethod
    def kind():
        """The Podman that the next start uses."""
        return "own" if chosen()["podman"] == "own" or not paths.pc_podman() else "pc"

    def set(self, name, value):
        try:
            paths.change_setting(name, value)
        except OSError as error:
            self.ask("The setting couldn’t be changed", str(error), [("Back", self.show)])
            return
        self.show()

    def ask_podman(self, kind):
        text = "The players, their games and their saves stay as they are."
        if not has_image(kind):
            size = paths.read_pairs(paths.RELEASE / "release.txt").get("image_size", "")
            text += (" This Podman needs the player image too"
                     + (f", {storage.text(int(size))} to download" if size.isdigit() else "")
                     + ". That can take several minutes.")
        text += f"\nIf SplitSteam doesn’t start after this, run in a terminal: {RESCUE}"
        value = "own" if kind == "own" else "auto"
        self.ask(f"Use {'SplitSteam’s own' if kind == 'own' else 'this PC’s'} Podman?", text,
                 [("Cancel", self.show), ("Change", lambda: self.updater.change(
                     "Changing Podman", ["--podman", value], self.show))])

    def ask_remove(self):
        self.ask("Remove the unused player image?", "It’s only for the Podman that you don’t use "
                 "now. If you change to that one again, it’s downloaded again. The players, their "
                 "games and their saves stay as they are.",
                 [("Cancel", self.show), ("Remove", lambda: self.updater.change(
                     "Removing the unused player image", ["--remove-unused-image"], self.show))])
