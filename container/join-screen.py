#!/usr/bin/python3
"""The join screen: shows what splitsteam tells it, and reports clicks and keys.

It decides nothing itself. lib/splitsteam/lobby.py on the PC reads the controllers,
and sends the whole state as one line of JSON each time something changes. We print
one word for each click or key. When our input closes, we quit.

GTK is in the image because Steam needs it, but its Python bindings aren't. So this
calls the C library directly.
"""
import ctypes
import json
import os
import sys
from ctypes import CFUNCTYPE, POINTER, c_bool, c_char_p, c_int, c_uint, c_void_p

PLAYERS = ("p1", "p2")
KEYS = {0xff52: "up", 0xff54: "down", 0xff51: "left", 0xff53: "right",
        0xff0d: "ok", 0xff8d: "ok", 0x20: "ok", 0xff1b: "back"}
# While a password is typed, every other key is a character.
TYPING = {0xff52: "up", 0xff54: "down", 0xff51: "left", 0xff53: "right",
          0xff0d: "enter", 0xff8d: "enter", 0xff1b: "escape", 0xff08: "erase"}
KEYBOARD = (10, 10, 10, 10, 4, 4)  # keys in each row, as lib/splitsteam/update.py sends them
BUTTONS = 2  # in a dialog
PR_SET_DUMPABLE = 4  # from linux/prctl.h
LINES_ON_SCREEN = 41  # the size of all text follows from this

INFO = {
    "What happens next": (
        "Each player gets their own Steam, in their own half of the screen.",
        "Your controller only controls your own half. Steam on this PC can't use it "
        "until you're done.",
        "The first time, log in with your own Steam account. "
        "Starting then takes a few minutes."),
    "How to stop": (
        "Open the Steam menu in your half, and choose “Shut down”.",
        "That only closes your half. The PC stays on, and the other player keeps playing.",
        "When both players have shut down, you are back on this PC, and so are the "
        "controllers."),
}

CSS = """
* { font-family: "Noto Sans", sans-serif; }
window { color: #f2f4f8; font-size: %(size)dpx; }
window.side-by-side { background: linear-gradient(to right, #10283c 50%%, #38211a 50%%); }
window.top-bottom { background: linear-gradient(to bottom, #10283c 50%%, #38211a 50%%); }
.page { margin: 1.5em 4em; }
.title { font-size: 2.6em; font-weight: 800; letter-spacing: -0.02em; }
.tagline { font-size: 1.15em; color: #c3cad6; }
.panel { background: rgba(8, 11, 17, 0.72); border-radius: 0.8em; padding: 1.1em 1.4em; }
.slot { border: 0.16em dashed #5b6473; }
.slot.waiting { border-color: #f2f4f8; }
.slot.p1.joined { border: 0.16em solid #4db5ff; }
.slot.p2.joined { border: 0.16em solid #ff9a52; }
.slot.lost { border: 0.16em solid #ffd34d; }
.number { font-size: 2.6em; font-weight: 800; }
.p1 .number { color: #4db5ff; }
.p2 .number { color: #ff9a52; }
.status { font-size: 1.35em; font-weight: 700; }
.detail, .info { color: #c3cad6; }
.heading { font-weight: 700; font-size: 1.1em; }
button { background: rgba(8, 11, 17, 0.72); color: #f2f4f8; border-radius: 0.6em;
         border: 0.16em solid transparent; padding: 0.55em 1.3em; box-shadow: none;
         text-shadow: none; outline: none; font-weight: 700; }
button:hover { background: rgba(40, 48, 62, 0.9); }
button.chosen { background: #f2f4f8; color: #10151d; }
button.focused { outline: 0.22em solid #ffffff; outline-offset: 0.2em; }
button.start { background: #35b558; color: #06210e; font-size: 1.25em; }
button.start.blocked { background: rgba(8, 11, 17, 0.72); color: #8b94a3; }
.half { background: currentColor; border-radius: 0.12em; opacity: 0.9; }
.half.second { opacity: 0.45; }
.wide .half { min-width: 0.85em; min-height: 1.1em; }
.tall .half { min-width: 1.85em; min-height: 0.47em; }
.dialog-text { font-size: 1.15em; color: #dfe4ec; }
.field { font-size: 1.8em; font-weight: 700; background: #05070b; border-radius: 0.4em;
         border: 0.08em solid #5b6473; padding: 0.2em 0.6em; }
button.key { font-size: 1.15em; padding: 0.35em 0; }
.hint { color: #dfe4ec; }
"""

gtk = gobject = glib = None


def load():
    """Load GTK, and declare every function we call."""
    global gtk, gobject, glib
    gtk = ctypes.CDLL("libgtk-4.so.1")
    gobject = ctypes.CDLL("libgobject-2.0.so.0")
    glib = ctypes.CDLL("libglib-2.0.so.0")
    p, s, i, b = c_void_p, c_char_p, c_int, c_bool
    for library, functions in {
        gtk: {
            "gtk_init_check": (c_int,), "gtk_builder_new_from_string": (p, s, ctypes.c_ssize_t),
            "gtk_builder_get_object": (p, p, s), "gtk_css_provider_new": (p,),
            "gtk_css_provider_load_from_data": (None, p, s, ctypes.c_ssize_t),
            "gtk_style_context_add_provider_for_display": (None, p, p, c_uint),
            "gtk_widget_add_css_class": (None, p, s), "gtk_widget_add_controller": (None, p, p),
            "gtk_widget_remove_css_class": (None, p, s), "gtk_label_set_text": (None, p, s),
            "gtk_widget_set_visible": (None, p, i),
            "gdk_keyval_to_unicode": (c_uint, c_uint),
            "gtk_event_controller_key_new": (p,), "gtk_window_fullscreen": (None, p),
            "gtk_window_fullscreen_on_monitor": (None, p, p), "gtk_window_present": (None, p),
            "gdk_display_get_default": (p,), "gdk_display_get_monitors": (p, p),
            "gdk_monitor_get_connector": (s, p),
            "gdk_monitor_get_geometry": (None, p, POINTER(c_int * 4)),
        },
        gobject: {"g_signal_connect_data": (ctypes.c_ulong, p, s, p, p, p, i)},
        glib: {
            "g_main_loop_new": (p, p, i), "g_main_loop_run": (None, p),
            "g_main_loop_quit": (None, p),
            "g_unix_fd_add": (c_uint, i, i, p, p),
        },
    }.items():
        for name, (result, *arguments) in functions.items():
            function = getattr(library, name)
            function.restype, function.argtypes = result, arguments
    # The model of monitors belongs to GIO.
    gio = ctypes.CDLL("libgio-2.0.so.0")
    gio.g_list_model_get_item.restype, gio.g_list_model_get_item.argtypes = p, (p, c_uint)
    gio.g_list_model_get_n_items.restype, gio.g_list_model_get_n_items.argtypes = c_uint, (p,)
    return gio


# --- What it looks like -----------------------------------------------------

def label(classes, name="", text="", more=""):
    text = text.replace("&", "&amp;").replace("<", "&lt;")
    return (f'<child><object class="GtkLabel"{f" id={chr(34)}{name}{chr(34)}" if name else ""}>'
            f'<property name="label">{text}</property><property name="xalign">0</property>'
            f'<property name="wrap">1</property>{more}{style(classes)}</object></child>')


def style(classes):
    names = "".join(f'<class name="{name}"/>' for name in classes.split())
    return f"<style>{names}</style>"


def box(children, vertical=False, spacing=0, classes="", more=""):
    direction = "vertical" if vertical else "horizontal"
    return (f'<child><object class="GtkBox"><property name="orientation">{direction}</property>'
            f'<property name="spacing">{spacing}</property>{more}{style(classes)}'
            f'{"".join(children)}</object></child>')


def button(name, classes, children, size, more=""):
    return (f'<child><object class="GtkButton" id="{name}">{more}'
            '<property name="focusable">0</property>'
            f'{style(classes)}<child><object class="GtkBox"><property name="halign">center'
            f'</property><property name="spacing">{size // 2}</property>{"".join(children)}'
            '</object></child></object></child>')


def picture(vertical, size):
    halves = [f'<child><object class="GtkBox">{style(names)}</object></child>'
              for names in ("half", "half second")]
    return box(halves, vertical, max(1, size // 8), "tall" if vertical else "wide",
               '<property name="valign">center</property>')


def interface(size):
    """The whole window as GtkBuilder XML."""
    equal = '<property name="homogeneous">1</property>'
    slots = []
    for player in PLAYERS:
        words = box([label("status", f"{player}-status"), label("detail", f"{player}-detail")],
                    vertical=True, more='<property name="valign">center</property>')
        slot = box([label("number", text=player.upper()), words], spacing=size,
                   classes=f"panel slot {player}")
        slots.append(slot.replace('class="GtkBox"', f'class="GtkBox" id="{player}"', 1))
    info = [box([label("heading", text=title), *(
        box([label("info", text="•", more='<property name="yalign">0</property>'),
             label("info", text=line, more='<property name="hexpand">1</property>')],
            spacing=size // 2) for line in lines)],
                vertical=True, spacing=size // 4, classes="panel")
            for title, lines in INFO.items()]
    layouts = box([
        label("heading", text="Split the screen"),
        button("side-by-side", "", [picture(False, size), label("", text="Side by side")], size),
        button("top-bottom", "", [picture(True, size), label("", text="Top and bottom")], size),
    ], spacing=size, more='<property name="halign">center</property>')
    actions = box([
        button("start", "start", [label("", "start-text", "Start")], size),
        button("exit", "", [label("", text="Exit")], size),
    ], spacing=size, more='<property name="halign">center</property>')
    page = box([
        box([box([label("title", text="splitsteam", more='<property name="hexpand">1</property>'),
                  button("update", "", [label("", "update-text")], size,
                         '<property name="valign">center</property>')]),
             label("tagline", text="Two players, one PC, one screen. Each with their own Steam, "
                   "their own games and their own controller.")], vertical=True),
        box(slots, spacing=size, more=equal),
        layouts,
        box(info, spacing=size, more=equal),
        actions,
        label("hint", "hint", more='<property name="halign">center</property>'),
    ], vertical=True, spacing=round(size * 1.1), classes="page",
        more='<property name="valign">center</property><property name="vexpand">1</property>')
    page = page.replace('class="GtkBox"', 'class="GtkBox" id="page"', 1)
    return ('<interface><object class="GtkWindow" id="window">'
            '<property name="title">splitsteam</property>'
            f'<property name="decorated">0</property>{box([page, dialog(size)], vertical=True)}'
            '</object></interface>')


def dialog(size):
    """The page that replaces the join screen for updates. It has a keyboard."""
    equal = '<property name="homogeneous">1</property>'
    rows = [box([button(f"key-{row}-{column}", "key",
                        [label("", f"key-{row}-{column}-text")], size)
                 for column in range(count)], spacing=size // 3, more=equal)
            for row, count in enumerate(KEYBOARD)]
    keys = box([label("field", "field"), *rows], vertical=True, spacing=size // 3)
    buttons = box([button(f"button-{number}", "", [label("", f"button-{number}-text")], size)
                   for number in range(BUTTONS)], spacing=size,
                  more='<property name="halign">center</property>')
    page = box([
        label("title", "dialog-title"), label("dialog-text", "dialog-text"),
        keys.replace('class="GtkBox"', 'class="GtkBox" id="keyboard"', 1),
        buttons, label("hint", "dialog-hint", more='<property name="halign">center</property>'),
    ], vertical=True, spacing=size, classes="page",
        more='<property name="valign">center</property><property name="vexpand">1</property>'
             '<property name="visible">0</property>')
    return page.replace('class="GtkBox"', 'class="GtkBox" id="dialog"', 1)


def describe(slot):
    """The two lines of text in a player's slot."""
    state = slot["state"]
    if state == "waiting":
        return "Press any button to join", "On the controller you want to use"
    if state == "joined":
        return "Ready", f"{slot['name']}   ·   {slot['back']} to leave"
    if state == "lost":
        return "Controller disconnected", "Turn it on again to continue"
    return "Waiting for player 1", "Then it's your turn"


def hint(state):
    if state["dialog"] and state["dialog"]["keys"]:
        return "D-pad or left stick: choose   ·   A / ✕: type   ·   B / ○: delete"
    if state["starting"]:
        return "The first start takes a few minutes. This screen closes by itself."
    if not state["joined"]:
        return "Mouse and keyboard work too: arrow keys, Enter, and Escape to exit"
    return f"D-pad or left stick: choose   ·   {state['confirm']}: confirm"


# --- The window -------------------------------------------------------------

def tell(word):
    try:
        print(word, flush=True)
    except OSError:
        os._exit(0)  # splitsteam is gone


class Window:
    def __init__(self, gio, wanted):
        self.callbacks = []  # ctypes must not free them
        display = gtk.gdk_display_get_default()
        monitors = gtk.gdk_display_get_monitors(display)
        found = [gio.g_list_model_get_item(monitors, number)
                 for number in range(gio.g_list_model_get_n_items(monitors))]
        monitor = next((each for each in found
                        if (gtk.gdk_monitor_get_connector(each) or b"").decode() == wanted),
                       found[0] if found else None)
        area = (c_int * 4)(0, 0, 1920, 1080)
        if monitor:
            gtk.gdk_monitor_get_geometry(monitor, ctypes.byref(area))
        size = max(8, min(area[3], area[2] * 9 // 16) // LINES_ON_SCREEN)

        css = (CSS % {"size": size}).encode()
        provider = gtk.gtk_css_provider_new()
        gtk.gtk_css_provider_load_from_data(provider, css, len(css))
        gtk.gtk_style_context_add_provider_for_display(display, provider, 900)
        xml = interface(size).encode()
        self.builder = gtk.gtk_builder_new_from_string(xml, len(xml))
        self.window = self.get("window")
        self.classes = {}  # widget -> the changing classes it has now

        self.typing = False
        words = {name: name for name in ("side-by-side", "top-bottom", "start", "exit", "update")}
        words |= {f"button-{number}": f"button {number}" for number in range(BUTTONS)}
        words |= {f"key-{row}-{column}": f"click {row} {column}"
                  for row, count in enumerate(KEYBOARD) for column in range(count)}
        for name, word in words.items():
            self.connect(self.get(name), "clicked", CFUNCTYPE(None, c_void_p, c_void_p),
                         lambda _button, _data, word=word: tell(word))
        keys = gtk.gtk_event_controller_key_new()
        gtk.gtk_widget_add_controller(self.window, keys)
        self.connect(keys, "key-pressed",
                     CFUNCTYPE(c_int, c_void_p, c_uint, c_uint, c_uint, c_void_p), self.key)
        self.connect(self.window, "close-request", CFUNCTYPE(c_int, c_void_p, c_void_p),
                     lambda _window, _data: tell("exit") or 1)
        if monitor:
            gtk.gtk_window_fullscreen_on_monitor(self.window, monitor)
        else:
            gtk.gtk_window_fullscreen(self.window)

    def get(self, name):
        return gtk.gtk_builder_get_object(self.builder, name.encode())

    def connect(self, thing, event, kind, action):
        callback = kind(action)
        self.callbacks.append(callback)
        gobject.g_signal_connect_data(thing, event.encode(), callback, None, None, 0)

    def key(self, _controller, value, _code, _modifiers, _data):
        character = gtk.gdk_keyval_to_unicode(value)
        if self.typing and value not in TYPING and character >= 32:
            tell(f"type {character}")
            return 1
        word = (TYPING if self.typing else KEYS).get(value)
        if word:
            tell(word)
        return word is not None

    def text(self, name, text):
        gtk.gtk_label_set_text(self.get(name), text.encode())

    def style(self, name, *classes):
        widget = self.get(name)
        for old in self.classes.get(name, ()):
            gtk.gtk_widget_remove_css_class(widget, old.encode())
        self.classes[name] = [each for each in classes if each]
        for new in self.classes[name]:
            gtk.gtk_widget_add_css_class(widget, new.encode())

    def visible(self, name, shown):
        gtk.gtk_widget_set_visible(self.get(name), bool(shown))

    def show_dialog(self, dialog):
        """Show what lib/splitsteam/update.py describes."""
        self.text("dialog-title", dialog["title"])
        self.text("dialog-text", dialog["text"])
        self.text("field", dialog["field"] or " ")
        self.visible("keyboard", dialog["keys"])
        for row, keys in enumerate(dialog["keys"]):
            for column, key in enumerate(keys):
                self.text(f"key-{row}-{column}-text", key)
                self.style(f"key-{row}-{column}", dialog["at"] == [row, column] and "chosen")
        for number in range(BUTTONS):
            shown = number < len(dialog["buttons"])
            self.visible(f"button-{number}", shown)
            self.text(f"button-{number}-text", dialog["buttons"][number] if shown else "")
            self.style(f"button-{number}", number == dialog["focus"] and "focused")

    def show(self, state):
        self.visible("dialog", state["dialog"])
        self.visible("page", not state["dialog"])
        self.typing = bool(state["dialog"] and state["dialog"]["keys"])
        if state["dialog"]:
            self.show_dialog(state["dialog"])
        self.text("dialog-hint", hint(state))
        self.text("update-text", state["update"])
        for player in PLAYERS:
            slot = state["slots"][player]
            status, detail = describe(slot)
            self.text(f"{player}-status", "Starting…" if state["starting"] else status)
            self.text(f"{player}-detail", slot["name"] if state["starting"] else detail)
            self.style(player, slot["state"])
        self.style("window", state["layout"])
        focus = None if state["starting"] else state["focus"]
        for name in ("side-by-side", "top-bottom"):
            chosen = name == state["layout"]
            self.style(name, chosen and "chosen", chosen and focus == "layout" and "focused")
        self.style("start", not state["ready"] and "blocked", focus == "start" and "focused")
        self.style("exit", focus == "exit" and "focused")
        self.style("update", focus == "update" and "focused")
        self.visible("exit", not state["starting"])
        self.visible("update", not state["starting"])
        self.text("start-text", "Starting…" if state["starting"] else
                  "Start" if state["ready"] else "Start (both players join first)")
        self.text("hint", hint(state))


def main():
    # A password can be typed here. Crash dumps are saved to disk, so don't make any.
    if ctypes.CDLL(None).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0):
        sys.exit("can't turn off crash dumps")
    gio = load()
    if "--check" in sys.argv:  # for our tests: is everything here?
        print("ok")
        return
    if not gtk.gtk_init_check():
        sys.exit("can't open the join screen: no display")
    window = Window(gio, os.environ.get("SCREEN", ""))
    loop = glib.g_main_loop_new(None, 0)
    waiting = b""

    def receive(_fd, _condition, _data):
        nonlocal waiting
        data = os.read(0, 65536)
        if not data:
            glib.g_main_loop_quit(loop)
            return 0
        *lines, waiting = (waiting + data).split(b"\n")
        if lines:
            window.show(json.loads(lines[-1]))
            gtk.gtk_window_present(window.window)
        return 1

    callback = CFUNCTYPE(c_int, c_int, c_int, c_void_p)(receive)
    glib.g_unix_fd_add(0, 1 | 16, callback, None)  # G_IO_IN | G_IO_HUP
    tell("ready")
    glib.g_main_loop_run(loop)


if __name__ == "__main__":
    main()
