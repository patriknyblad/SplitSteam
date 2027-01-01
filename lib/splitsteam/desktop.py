"""What we ask of the PC's desktop, in ways that every desktop knows: no KDE tools needed.

The size of its screens comes over Wayland, and keeping the screen saver away goes over D-Bus.
Both are a few small messages, so this speaks them itself instead of asking for a library.
"""
import contextlib
import os
import socket
import struct
from urllib.parse import unquote

from .paths import Problem
from .tiling import Screen

ANSWER_SECONDS = 5
SIDEWAYS = (1, 3, 5, 7)  # wl_output's transforms by 90 and 270 degrees
# What kde-inhibit asks too. GNOME and others only know the first one.
AWAKE = (("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver"),
         ("org.freedesktop.PowerManagement.Inhibit", "/org/freedesktop/PowerManagement/Inhibit"))


def connect(path):
    connection = socket.socket(socket.AF_UNIX)
    connection.settimeout(ANSWER_SECONDS)
    try:
        connection.connect(path)
    except OSError:
        connection.close()
        raise
    return connection


def receive(connection, size):
    data = b""
    while len(data) < size:
        more = connection.recv(size - len(data))
        if not more:
            raise OSError("the connection was closed")
        data += more
    return data


# --- Wayland: https://wayland.freedesktop.org/docs/html/ch04.html

def wayland_socket(environ):
    """Where the desktop listens. Raises KeyError without one."""
    return os.path.join(environ.get("XDG_RUNTIME_DIR", ""), environ["WAYLAND_DISPLAY"])


def screens(path):
    """Return the desktop's screens in real pixels, whatever the scale is. Raises Problem."""
    try:
        with contextlib.closing(connect(path)) as connection:
            found = list(read_outputs(connection))
    except (OSError, struct.error) as error:
        raise Problem(f"can't read the screen's resolution from the desktop ({error})") from None
    if not found:
        raise Problem("the desktop has no active screen")
    return found


def read_outputs(connection):
    display, registry, first = 1, 2, 3  # our numbers for these objects. None may be left out

    def send(thing, request, content):
        connection.sendall(struct.pack("=IHH", thing, request, 8 + len(content)) + content)

    def events(until):
        """Everything that comes before this callback."""
        while True:
            thing, event, size = struct.unpack("=IHH", receive(connection, 8))
            content = receive(connection, size - 8)
            if thing == until:
                return
            if (thing, event) == (display, 0):
                raise OSError("Wayland error")
            yield thing, event, content

    send(display, 1, struct.pack("=I", registry))  # get_registry
    send(display, 0, struct.pack("=I", first))     # sync: says when all have been listed
    outputs = {}
    for thing, event, content in events(first):
        if (thing, event) == (registry, 0):  # global: number, interface, version
            number, length = struct.unpack_from("=II", content)
            if content[8:8 + length] == b"wl_output\0":
                outputs[first + 1 + len(outputs)] = number
    for new, number in outputs.items():  # bind: number, interface, version, our number
        send(registry, 0, struct.pack("=II12sII", number, 10, b"wl_output", 1, new))
    second = first + 1 + len(outputs)
    send(display, 0, struct.pack("=I", second))
    sideways = {}
    for thing, event, content in events(second):
        if thing in outputs and event == 0:  # geometry. Its last number is the transform
            sideways[thing] = struct.unpack("=i", content[-4:])[0] in SIDEWAYS
        elif thing in outputs and event == 1:  # mode
            flags, width, height, refresh = struct.unpack("=Iiii", content)
            if flags & 1:  # the current one
                if sideways.get(thing):
                    width, height = height, width
                yield Screen(width, height, round(refresh / 1000) or 60)


# --- D-Bus: https://dbus.freedesktop.org/doc/dbus-specification.html

def bus_socket(environ):
    """The path of the session's bus. A leading \\0 means an abstract one."""
    address = environ.get("DBUS_SESSION_BUS_ADDRESS")
    if not address:
        return f"{environ.get('XDG_RUNTIME_DIR', '')}/bus"
    for part in address.split(";"):
        kind, _, options = part.partition(":")
        options = dict(option.partition("=")[::2] for option in options.split(","))
        if kind == "unix" and "path" in options:
            return unquote(options["path"])
        if kind == "unix" and "abstract" in options:
            return "\0" + unquote(options["abstract"])
    raise OSError("no bus that we can use")


def call_message(serial, service, path, interface, method, words):
    """A method call, with only strings."""
    def text(value):
        data = value.encode()
        return struct.pack("<I", len(data)) + data + b"\0"

    def pad(data, size):
        return data + bytes(-len(data) % size)

    body = b""
    for word in words:
        body = pad(body, 4) + text(word)
    fields = b""
    for code, kind, value in ((1, b"o", path), (2, b"s", interface), (3, b"s", method),
                              (6, b"s", service)):
        fields = pad(fields, 8) + bytes([code, 1]) + kind + b"\0" + text(value)
    if words:
        fields = pad(fields, 8) + b"\x08\x01g\0" + bytes([len(words)]) + b"s" * len(words) + b"\0"
    start = struct.pack("<cBBBII", b"l", 1, 0, 1, len(body), serial)
    return pad(start + struct.pack("<I", len(fields)) + fields, 8) + body


def call(connection, *message):
    """Call a method, and return if that worked."""
    connection.sendall(call_message(*message))
    while True:
        head = receive(connection, 16)
        order = "<" if head[:1] == b"l" else ">"
        body, _, fields = struct.unpack(order + "III", head[4:])
        receive(connection, fields + -fields % 8 + body)
        if head[1] in (2, 3):  # an answer or an error. We only wait for one at a time
            return head[1] == 2


def keep_awake(environ):
    """Keep the screen saver, lock screen and sleep away until the returned connection closes.

    That also happens if we crash. Returns None if the desktop can't do it.
    """
    connection = None
    try:
        connection = connect(bus_socket(environ))
        connection.sendall(b"\0AUTH EXTERNAL " + str(os.getuid()).encode().hex().encode() + b"\r\n")
        answer = b""
        while not answer.endswith(b"\r\n"):
            answer += receive(connection, 1)
        if not answer.startswith(b"OK "):
            raise OSError("the bus doesn't know us")
        connection.sendall(b"BEGIN\r\n")
        bus = "org.freedesktop.DBus"
        call(connection, 1, bus, "/org/freedesktop/DBus", bus, "Hello", [])
        worked = [call(connection, 2 + number, service, path, service, "Inhibit",
                       ["SplitSteam", "People are playing with controllers"])
                  for number, (service, path) in enumerate(AWAKE)]
        if any(worked):
            return connection
    except (OSError, struct.error):
        pass
    if connection:
        connection.close()
    return None
