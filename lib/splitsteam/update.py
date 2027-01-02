"""Updates from the join screen: looks for one, and runs the normal installer.

The installer does the work, as it does for `splitsteam update`. It borrows our lock,
and gets a password from us through askpass.py. It only needs one if the controller
service changed.
"""
import contextlib
import ctypes
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
from pathlib import Path

from . import paths

RELEASES_URL = "https://github.com/patriknyblad/splitsteam"
VERSION = re.compile(r"([0-9]+)\.([0-9]+)\.([0-9]+)(?:-test\.([0-9]+))?")
NOTES_SHOWN = 5
STOP_SECONDS = 20  # installing the controller service must not be cut off
PR_SET_DUMPABLE = 4  # from linux/prctl.h
UPDATED = "updated"
DIRECTIONS = {"up": (-1, 0), "down": (1, 0), "left": (0, -1), "right": (0, 1)}


def curl(name):
    """The command that prints a file of the newest release."""
    # Another address is for the tests only, as in install.sh.
    base = os.environ.get("SPLITSTEAM_BASE_URL", RELEASES_URL)
    protocol = "=https" if base == RELEASES_URL else "=https,http,file"
    return ["curl", "-fsSL", "--proto", protocol, "--retry", "3", "--connect-timeout", "20",
            f"{base}/releases/latest/download/{name}"]


def read_release(text):
    """Return a release.txt as a dictionary, with its notes. None if it's damaged."""
    pairs = [line.partition("=")[::2] for line in text.splitlines() if "=" in line]
    release = {**dict(pairs), "notes": [value for key, value in pairs if key == "note"]}
    return release if VERSION.fullmatch(release.get("version", "")) else None


def newer(version, than):
    """0.14.0-test.1 comes before 0.14.0. Any version is newer than what was never released."""
    def order(text):
        found = VERSION.fullmatch(text)
        return [float(part or "inf") for part in found.groups()] if found else []
    return order(version) > order(than)


class Task:
    """A program whose output we collect while the join screen keeps working."""

    def __init__(self, args, **options):
        self.process = subprocess.Popen(args, stdout=subprocess.PIPE, start_new_session=True,
                                        **options)
        os.set_blocking(self.process.stdout.fileno(), False)
        self.output = b""

    def fileno(self):
        return self.process.stdout.fileno()

    def finished(self):
        """Collect new output. True when the program has ended."""
        ended = self.process.poll() is not None  # before reading, to miss nothing
        with contextlib.suppress(BlockingIOError):
            while data := os.read(self.fileno(), 65536):
                self.output += data
            self.process.wait()  # it closed its output
            ended = True
        return ended

    def lines(self):
        return [line.strip() for line in self.output.decode(errors="replace").splitlines()]

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.process.wait(STOP_SECONDS)
        self.process.stdout.close()


class Askpass:
    """The other side of askpass.py."""

    def __init__(self):
        self.folder = Path(tempfile.mkdtemp(prefix="splitsteam-", dir=os.environ.get(
            "XDG_RUNTIME_DIR")))  # only we can open it
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.bind(str(self.folder / "askpass"))
        self.sock.listen()
        self.sock.setblocking(False)
        self.waiting = None

    def fileno(self):
        return self.sock.fileno()

    def environ(self):
        return {"SUDO_ASKPASS": str(paths.RELEASE / "lib/splitsteam/askpass.py"),
                "SPLITSTEAM_ASKPASS": str(self.folder / "askpass")}

    def asked(self):
        """True if sudo has just asked for a password."""
        try:
            self.waiting, _ = self.sock.accept()
        except BlockingIOError:
            return False
        return True

    def answer(self, password=None):
        if self.waiting:
            with contextlib.suppress(OSError):  # it stopped waiting
                if password is not None:
                    self.waiting.sendall(password.encode() + b"\n")
            self.waiting.close()
            self.waiting = None

    def close(self):
        self.answer()
        self.sock.close()
        shutil.rmtree(self.folder, ignore_errors=True)


def no_dumps():
    """Keep this process out of crash dumps, which Bazzite saves to disk."""
    if ctypes.CDLL(None).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0):
        raise OSError("can't turn off crash dumps")


class Keyboard:
    """An on-screen keyboard for a password.

    The password is only in here, and only until it's sent. It never goes to the
    window, a log, a file, the environment or a command line.
    """

    PAGES = {
        "abc": ("1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm,._"),
        "ABC": ("1234567890", "QWERTYUIOP", "ASDFGHJKL-", "ZXCVBNM,._"),
        "#+=": ("!@#$%^&*()", "-_=+[]{}\\|", ";:'\",.<>/?", "`~€£¥§¤°´¨"),
        "åäö": ("åäöæøüßéèê", "àáâãçñíìîï", "óòôõúùûýëœ", "ÅÄÖÆØÜÉÈÇÑ"),
    }
    ACTIONS = ("Space", "Delete", "Cancel", "OK")

    def __init__(self):
        self.page, self.text = "abc", ""
        self.row, self.column = 1, 0

    def keys(self):
        return [*(list(row) for row in self.PAGES[self.page]), list(self.PAGES),
                list(self.ACTIONS)]

    def field(self):
        return "•" * len(self.text)

    def move(self, direction):
        keys = self.keys()
        down, right = DIRECTIONS[direction]
        old = len(keys[self.row])
        self.row = (self.row + down) % len(keys)
        new = len(keys[self.row])
        # Rows are equally wide, so a shorter row has wider keys.
        self.column = ((2 * self.column + 1) * new // (2 * old) + right) % new

    def press(self, word):
        """Take a word from a controller, a click or a key. Return "ok" or "cancel"."""
        kind, _, value = word.partition(" ")
        if word in DIRECTIONS:
            self.move(word)
        elif word == "ok":
            return self.choose()
        elif kind == "click":
            self.row, self.column = map(int, value.split())
            return self.choose()
        elif kind == "type":
            self.text += chr(int(value))
        elif word == "erase" or (word == "back" and self.text):
            self.text = self.text[:-1]
        elif word in ("back", "escape"):
            return "cancel"
        elif word == "enter":
            return "ok"
        return None

    def choose(self):
        if self.row < 4:
            self.text += self.PAGES[self.page][self.row][self.column]
        elif self.row == 4:
            self.page = list(self.PAGES)[self.column]
        else:
            action = self.ACTIONS[self.column]
            if action == "Space":
                self.text += " "
            elif action == "Delete":
                self.text = self.text[:-1]
            else:
                return action.lower()
        return None


class Updater:
    """Everything about updates. What it shows is either on a button or in a dialog.

    Afterwards, `restart` is the notice for the SplitSteam that must replace us.
    """

    def __init__(self, lock=None, notice=None):
        self.lock = lock  # the session's, for the installer to borrow
        self.version = paths.version()
        self.label = "Check for updates"
        self.phase = "idle"  # or checking, offer, fetching, installing, password, notice
        self.release = self.task = self.askpass = self.script = self.restart = None
        self.text, self.focus = "", 0
        self.answered = self.cancelled = False
        self.keyboard = Keyboard()
        self.job = self.then = None  # instead of an update: its title, and what comes after it
        if notice == UPDATED:
            self.label = f"Updated to {self.version}"
        elif notice:
            self.tell(notice)

    # --- What the screen shows

    @property
    def working(self):
        return self.phase in ("fetching", "installing", "password")

    def buttons(self):
        return {"offer": ["Update now", "Later"], "notice": [] if self.restart else ["OK"],
                "fetching": ["Cancel"],
                "installing": [] if self.answered else ["Cancel"]}.get(self.phase, [])

    def dialog(self):
        """What to show over the join screen, or None."""
        if self.phase in ("idle", "checking"):
            return None
        shown = {"title": "SplitSteam", "text": self.text, "buttons": self.buttons(),
                 "focus": self.focus, "field": "", "keys": [], "at": None}
        if self.phase == "offer":
            shown["title"] = f"Update available: {self.version} → {self.release['version']}"
        elif self.phase == "password":
            shown.update(title="Your PC password", field=self.keyboard.field(),
                         keys=self.keyboard.keys(),
                         at=[self.keyboard.row, self.keyboard.column])
        elif self.working:
            shown["title"] = self.job or f"Updating to {self.release['version']}"
        return shown

    def tell(self, text):
        self.phase, self.text, self.focus = "notice", text, 0

    # --- What the players do

    def check(self):
        if self.phase != "idle":
            return
        try:
            self.task = Task([*curl("release.txt"), "--max-time", "30"],
                             stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            self.tell(f"Can't look for updates: {error}")
            return
        self.phase, self.label = "checking", "Checking…"

    def press(self, word):
        """Take a button, key or click while there is a dialog."""
        if self.phase == "password":
            try:
                self.type(word)
            except Exception:  # its message could contain what was typed, and gets logged
                raise paths.Problem("the password could not be read") from None
            return
        buttons = self.buttons()
        if word in ("left", "right") and buttons:
            self.focus = (self.focus + 1) % len(buttons)
        elif word.startswith("button "):
            if (number := int(word.split()[1])) < len(buttons):
                self.choose(buttons[number])
        elif word in ("ok", "enter") and buttons:
            self.choose(buttons[self.focus])
        elif word in ("back", "escape") and not self.working:
            self.leave()

    def type(self, word):
        done = self.keyboard.press(word)
        if done:
            password, self.keyboard = self.keyboard.text, Keyboard()
            self.askpass.answer(password if done == "ok" else None)
            self.answered = done == "ok"
            self.cancelled = done == "cancel"
            self.phase, self.text = "installing", "Installing the controller service"

    def choose(self, button):
        if button == "Update now":
            self.install()
        elif button == "Cancel":
            self.cancelled = True
            self.text = "Stopping"
            self.task.process.send_signal(signal.SIGTERM)
        else:
            self.leave()

    def leave(self):
        """Close the dialog."""
        self.phase, self.job = "idle", None
        then, self.then = self.then, None
        if then:
            then()

    # --- The work

    def files(self):
        """What to wait for with select."""
        return [each for each in (self.task, self.askpass) if each]

    def step(self):
        """Handle whatever happened since the last time. Never waits."""
        if self.askpass and self.askpass.asked():
            no_dumps()
            again = self.answered
            self.phase = "password"
            self.text = ("That wasn't right. Try again.\n" if again else
                         "This adds a rule for AppArmor, which belongs to root.\n" if self.job else
                         "This update changes the controller service, which runs as root.\n"
                         ) + ("Use a real keyboard if you can. The keys you choose here can be "
                              "seen by others, and in recordings and streams.")
        if not self.task or not self.task.finished():
            if self.phase == "installing":
                self.progress()
            return
        task, self.task = self.task, None
        task.close()
        if self.phase == "checking":
            self.checked(task)
        elif self.phase == "fetching" and not task.process.returncode and not self.cancelled:
            self.run_installer(task.output, "--yes", "--no-steam")
        else:
            self.done(task)

    def checked(self, task):
        self.phase, self.label = "idle", "Check for updates"
        release = read_release(task.output.decode(errors="replace"))
        if task.process.returncode or not release:
            self.tell("Can't look for updates. Is this PC online?")
        elif not newer(release["version"], self.version):
            self.label = f"{self.version} is the newest version"
        else:
            self.release = release
            lines = [f"•  {note}" for note in release["notes"][:NOTES_SHOWN]]
            lines += ["", "Your players, saves and games stay as they are. "
                      "Everyone joins again afterwards."]
            old = paths.read_pairs(paths.RELEASE / "release.txt").get("broker_id")
            if not old or old != release.get("broker_id"):
                lines.append("This update asks for your PC password.")
            self.phase, self.text, self.focus = "offer", "\n".join(lines), 0

    def install(self):
        self.phase, self.text, self.focus = "fetching", "Downloading the installer", 0
        self.answered = self.cancelled = False
        self.task = Task(curl("install.sh"), stdin=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)

    def change(self, title, flags, then):
        """Let the installer that we have do something else. then: what to call afterwards."""
        self.job, self.then, self.focus = title, then, 0
        self.answered = self.cancelled = False
        self.run_installer((paths.RELEASE / "install.sh").read_bytes(), *flags, "--yes")

    def run_installer(self, script, *flags):
        self.phase, self.text = "installing", "Checking your system"
        self.askpass = Askpass()
        environ = {**os.environ, **self.askpass.environ()}
        inherit = []
        if self.lock:
            environ["SPLITSTEAM_LOCK_FD"] = str(self.lock.fileno())
            inherit = [self.lock.fileno()]
        with tempfile.TemporaryFile() as file:
            file.write(script)
            file.seek(0)
            self.task = Task(["bash", "-s", "--", *flags], stdin=file,
                             stderr=subprocess.STDOUT, env=environ, pass_fds=inherit)

    def progress(self):
        for line in reversed(self.task.lines()):
            if line.startswith(("✓", "Downloading", "Preparing")):
                self.text = line.lstrip("✓ ")
                return

    def done(self, task):
        if self.askpass:
            self.askpass.close()
            self.askpass = None
        if self.job and task.process.returncode == 0:
            self.leave()
        elif self.phase != "fetching" and task.process.returncode == 0:
            self.restart = UPDATED
            self.tell("Updated. Starting again…")
        elif self.cancelled:
            self.tell(f"{'This' if self.job else 'The update'} was cancelled. Nothing was changed.")
        else:
            self.tell(f"{'This' if self.job else 'The update'} didn't work.\n" + failure(task.lines()))

    def close(self):
        if self.askpass:  # first, so that sudo stops waiting
            self.askpass.close()
        if self.task:
            self.task.close()


def failure(lines):
    """What the installer says went wrong."""
    start = next((number for number, line in enumerate(lines) if line.startswith("❌")), None)
    if start is None:
        return "Nothing was changed. Is this PC online?"
    found = [line for line in lines[start:start + 3] if not line.startswith(("Try:", "Log:"))]
    return "\n".join(found).lstrip("❌ ")
