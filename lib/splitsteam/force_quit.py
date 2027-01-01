"""What any controller can do at any time: open the menu, or end the session if it's stuck.

Press Guide or Select three times quickly for the menu, or five times to end, and hold it the
last time. Select too, because some controllers have no Guide button, or keep it to themselves.
Only one button alone: L + R + Start + Select is a soft reset in many games and a hotkey in
RetroArch, and L + R + A + Start leaves a match in Smash Bros. The hold, because players also
press these a few times in a game, and five times ends the session for everyone.
It has to be shorter than the 6 to 10 seconds that turn a controller off. A pause starts the
count again, so that a hold some time after those presses does nothing.

This reads the controllers itself, so it doesn't matter what the containers do.
"""
import os
import select
import signal
import threading
import time

from . import inputs

GUIDE = 0x13c  # Guide, PS and Home are all BTN_MODE
SELECT = 0x13a  # Select, View, Share, Create and Minus are all BTN_SELECT
BUTTONS = (GUIDE, SELECT)
PRESSES = 5
MENU_PRESSES = 3  # four is fine too
APART_SECONDS = 1  # at most, from one press to the next
HOLD_SECONDS = 2
MENU_HOLD_SECONDS = 1


class Pattern:
    """Follows the buttons of one controller. The times are in seconds, from any clock."""

    def __init__(self):
        self.presses = []
        self.button = None  # the one of BUTTONS that they were
        self.held = False

    def feed(self, now, code, value):
        """value: 1 down, 0 up, 2 repeated."""
        if code in BUTTONS and value == 1:
            if code != self.button or self.presses and now - self.presses[-1] > APART_SECONDS:
                self.presses = []
            self.button = code
            self.presses.append(now)
            self.held = True
        elif code == self.button and value == 0:
            self.held = False
        elif value == 1:  # Steam and emulators have shortcuts with these and another button
            self.presses = []

    def wish(self, now):
        """Return "quit", "menu" or None."""
        held = now - self.presses[-1] if self.held and self.presses else 0
        if len(self.presses) >= PRESSES:
            return "quit" if held >= HOLD_SECONDS else None
        if len(self.presses) >= MENU_PRESSES and held >= MENU_HOLD_SECONDS:
            self.presses = []  # once is enough
            return "menu"
        return None


class Watcher:
    """Listens in the background to all controllers, and calls quit(name) once.

    Also to those that no player has: maybe the player's own didn't come back, or someone
    wants to join. menu is set when a controller asked for that.
    """

    def __init__(self, quit_all):
        self.quit = quit_all
        self.menu = threading.Event()
        self.pads = {}  # Device -> (fd, Pattern)
        self.lock = threading.Lock()
        self.closed = False
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def scan(self):
        joined = [inputs.describe(path.parent.name, path)  # they're in the menu
                  for path in inputs.PLAYER_INPUT.glob("c*/event*")]
        devices = {device for device in [*inputs.find_devices(), *joined]
                   if device and device.kind == "physical"}
        for device in self.pads.keys() - devices:
            os.close(self.pads.pop(device)[0])
        for device in devices - self.pads.keys():
            try:
                self.pads[device] = os.open(device.path, os.O_RDONLY | os.O_NONBLOCK), Pattern()
            except OSError:
                pass  # gone, or still being handed over

    def read(self, timeout):
        devices = {fd: device for device, (fd, _) in self.pads.items()}
        for fd in select.select(list(devices), [], [], timeout)[0]:
            device = devices[fd]
            try:
                data = os.read(fd, inputs.EVENT.size * 256)
            except BlockingIOError:
                continue
            except OSError:  # unplugged
                os.close(self.pads.pop(device)[0])
                continue
            self.follow(self.pads[device][1], data)

    def hear(self, device, data):
        """For a controller that the menu has for itself. Then we don't get anything from it."""
        _, pattern = self.pads.get(device, (None, None))
        if pattern:
            self.follow(pattern, data)

    @staticmethod
    def follow(pattern, data):
        for _, _, kind, code, value in inputs.EVENT.iter_unpack(data):
            if kind == inputs.EV_KEY:
                pattern.feed(time.monotonic(), code, value)

    def run(self):
        next_scan = 0
        try:
            while not self.closed:
                now = time.monotonic()
                if now >= next_scan:
                    self.scan()
                    next_scan = now + inputs.SCAN_SECONDS
                self.read(0.1)
                now = time.monotonic()
                wishes = {pattern.wish(now): device.name
                          for device, (_, pattern) in self.pads.items()}
                if "menu" in wishes:
                    self.menu.set()
                if "quit" in wishes:
                    with self.lock:
                        if not self.closed:
                            self.quit(wishes["quit"])
                    return
        finally:
            for fd, _ in self.pads.values():
                os.close(fd)

    def close(self):
        """After this, it calls nothing any more."""
        with self.lock:
            self.closed = True
        self.thread.join()


def watch(say):
    """To end the session, do the same as "splitsteam stop"."""
    def quit_all(name):
        say(f"🛑 {name}: Guide or Select was pressed {PRESSES} times and held, so everything stops")
        os.kill(os.getpid(), signal.SIGTERM)
    return Watcher(quit_all)
