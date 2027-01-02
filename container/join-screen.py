#!/usr/bin/python3
"""The join screen: shows what SplitSteam tells it, and reports clicks and keys.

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

SCREENS = 8
GRIDS = 5  # the most layouts to choose from
WIDEST = 1.9  # the preview's width / height, on a wide screen
SHAPES = ("Fill", "4:3", "16:9", "21:9")
# One for each controller, and again from the ninth. Yellow is for one that is gone.
COLORS = ("#4db5ff", "#ff9a52", "#5fd68a", "#e47bff", "#ff6f7d", "#5fe0dc", "#b3a4ff", "#c5d94a")
CHOICES = ("screens", "grid", "size", "shape", "start", "exit", "storage", "update", "settings")
KEYS = {0xff52: "up", 0xff54: "down", 0xff51: "left", 0xff53: "right",
        0xff0d: "ok", 0xff8d: "ok", 0x20: "ok", 0xff1b: "back"}
# While a password is typed, every other key is a character.
TYPING = {0xff52: "up", 0xff54: "down", 0xff51: "left", 0xff53: "right",
          0xff0d: "enter", 0xff8d: "enter", 0xff1b: "escape", 0xff08: "erase"}
KEYBOARD = (10, 10, 10, 10, 4, 4)  # keys in each row, as lib/splitsteam/update.py sends them
BUTTONS = 2  # in a dialog
ROWS = 8  # in a list, as lib/splitsteam/cleaner.py sends them
# On the Settings page, as lib/splitsteam/settings.py sends them.
ITEMS, OPTIONS, FACTS, IN_FILE = 5, 4, 8, 5
PR_SET_DUMPABLE = 4  # from linux/prctl.h
LINES_ON_SCREEN = 42  # the size of all text follows from this

INFO = (
    "Each screen has its own Steam. Controllers only work on their own screen, and Steam "
    "on this PC can't use them while you play.",
    "To stop, open the Steam menu and choose “Shut down”. That closes only your screen, "
    "never the PC.",
    "While you play: press Guide, PS or Select three times quickly, and hold the last one, to "
    "change screens or players. Five times ends all.",
)
INFO_MENU = (  # as many
    "The games keep running behind this menu, also if you remove your controller. They don't see "
    "what you press here.",
    "Changes to screens and players only happen when you choose Resume. Then everyone "
    "continues where they were.",
    "Is Steam's own menu open after that? B / ○ closes it.",
)
FIRST_TIME = "The first time on a new screen, log in to Steam. That takes a few minutes."

def color(number):
    return COLORS[(number - 1) % len(COLORS)] if number else "#ffffff"


CSS = """
* { font-family: "Noto Sans", sans-serif; }
window { color: #f2f4f8; font-size: %(size)dpx; }
window { background: #10151d; }
window.backdrop { background: #000000; }
window.over { background: rgba(16, 21, 29, 0.8); }
.waiting-screen { padding: 1.5em; }
.waiting-title { font-size: 1.5em; font-weight: 700; }
.waiting-text { color: #a9b2c0; margin-top: 0.6em; }
.page { margin: 1.4em 3.5em; }
.title { font-size: 2.4em; font-weight: 800; letter-spacing: -0.02em; }
.panel { background: #1b222d; border-radius: 0.8em; padding: 0.8em 1.2em; }
.preview { background: #05070b; border-radius: 0.8em; padding: 0.5em; }
.tile { background: #1b222d; border-radius: 0.5em; margin: 0.2em; padding: 0.2em 0.5em;
        border: 0.16em dashed #5b6473; }
.tile.taken { border: 0.16em solid #a9b2c0; }
.tile.lost { border: 0.16em solid #ffd34d; }
.tile.focused { outline: 0.22em solid #ffffff; outline-offset: 0.05em; }
.number { font-size: 1.7em; font-weight: 800; }
.dense .number { font-size: 1.15em; margin-top: -0.2em; }
.pads { font-size: 1.15em; }
.dense .pads { font-size: 1em; }
.waiting { font-size: 1.15em; font-weight: 700; color: #ffd34d; }
.count { font-size: 1.7em; font-weight: 800; }
.choice { border-radius: 0.7em; padding: 0.35em; }
.choice.focused { outline: 0.22em solid #ffffff; }
.info { color: #c3cad6; }
.heading { font-weight: 700; font-size: 1.1em; }
button { background: #29323f; color: #f2f4f8; border-radius: 0.6em;
         border: 0.16em solid transparent; padding: 0.55em 1.3em; box-shadow: none;
         text-shadow: none; outline: none; font-weight: 700; }
button:hover { background: #3a4657; }
button.chosen { background: #f2f4f8; color: #10151d; }
button.focused { outline: 0.22em solid #ffffff; outline-offset: 0.2em; }
button.player { background: none; border: none; padding: 0; font-weight: 400; min-height: 0; }
button.start { background: #35b558; color: #06210e; font-size: 1.25em; }
button.start.blocked { background: #29323f; color: #8b94a3; }
.dialog-text { font-size: 1.15em; color: #dfe4ec; }
.field { font-size: 1.8em; font-weight: 700; background: #05070b; border-radius: 0.4em;
         border: 0.08em solid #5b6473; padding: 0.2em 0.6em; }
button.row { padding: 0.4em 1em; }
button.row.focused { outline-offset: 0; }  /* the next row would cover it */
button.row.plain { background: none; border: 0.08em solid #29323f; }
button.key { font-size: 1.15em; padding: 0.35em 0; }
.hint { color: #dfe4ec; }
scrolledwindow, viewport { background: none; border: none; }
scrollbar { background: none; border: none; padding: 0; margin-left: 1em; }
scrollbar slider { background: #5b6473; border: none; border-radius: 0.3em; margin: 0;
                   min-width: 0.4em; min-height: 3em; }
.list { padding: 0.3em; }  /* or the outlines are cut off */
.fact { color: #a9b2c0; }
.use { color: #a9b2c0; font-size: 0.9em; }
.setting { background: #1b222d; border-radius: 0.8em; padding: 0.7em 1.2em; }
.setting.focused { outline: 0.22em solid #ffffff; }
.now { font-weight: 700; }
.now.later { color: #ffd34d; }
.segments { background: #05070b; border-radius: 0.8em; padding: 0.25em; }
.segments button { background: none; padding: 0.4em 1.1em; }
.segments button:hover { background: #29323f; }
.segments button.chosen { background: #f2f4f8; }
.segments button.alone { background: #29323f; }
.cursor { font-size: 0.85em; font-weight: 800; margin: -0.75em -0.5em 0 0; }
.tile .cursor { margin: 0; }
.new { background: #22364a; border-radius: 0.6em; padding: 0.5em 1.2em; }
"""

CSS += "".join(f".focused.by-{number} {{ outline-color: {color(number)}; }}\n"
               for number in range(1, len(COLORS) + 1))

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
            "gtk_widget_set_visible": (None, p, i), "gtk_label_set_markup": (None, p, s),
            "gtk_widget_set_margin_start": (None, p, i),
            "gtk_widget_set_margin_end": (None, p, i),
            "gtk_widget_set_margin_top": (None, p, i),
            "gtk_widget_set_margin_bottom": (None, p, i),
            "gtk_grid_attach": (None, p, p, i, i, i, i), "gtk_grid_remove": (None, p, p),
            "gdk_keyval_to_unicode": (c_uint, c_uint),
            "gtk_widget_add_tick_callback": (c_uint, p, p, p, p),
            "gtk_widget_compute_bounds": (b, p, p, POINTER(ctypes.c_float * 4)),
            "gtk_scrolled_window_get_vadjustment": (p, p),
            "gtk_adjustment_get_value": (ctypes.c_double, p),
            "gtk_adjustment_get_page_size": (ctypes.c_double, p),
            "gtk_adjustment_get_upper": (ctypes.c_double, p),
            "gtk_adjustment_set_value": (None, p, ctypes.c_double),
            "gtk_event_controller_key_new": (p,), "gtk_window_fullscreen": (None, p),
            "gtk_window_fullscreen_on_monitor": (None, p, p), "gtk_window_present": (None, p),
            "gdk_display_get_default": (p,), "gdk_display_get_monitors": (p, p),
            "gdk_monitor_get_geometry": (None, p, POINTER(c_int * 4)),
        },
        gobject: {"g_object_ref": (p, p), "g_signal_connect_data": (ctypes.c_ulong, p, s, p, p, p, i)},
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


def spot(name, child):
    """Something to choose, with room for the names of those who are there."""
    return (f'<child><object class="GtkOverlay" id="spot-{name}">{child}<child type="overlay">'
            f'<object class="GtkLabel" id="cursor-{name}"><property name="halign">end</property>'
            '<property name="valign">start</property><property name="can-target">0</property>'
            f'{style("cursor")}</object></child></object></child>')


def tile(number, size):
    """One screen in the preview."""
    # One line, as wide as the tile, and cut off with dots.
    short = ('<property name="ellipsize">end</property><property name="max-width-chars">1'
             '</property><property name="hexpand">1</property>')

    def line(classes, name="", text=""):
        return label(classes, name, text, short).replace(
            '<property name="xalign">0</property><property name="wrap">1</property>', "")

    player = button(f"player-{number}", "player", [line("", f"player-{number}-text")], size)
    words = box([line("number", text=f"Screen {number + 1}"),
                 player.replace('<property name="halign">center</property>', ""),
                 line("pads", f"pads-{number}")],
                vertical=True, more='<property name="valign">center</property>'
                                    '<property name="vexpand">1</property>')
    whole = box([spot(f"tile-{number}", words)], vertical=True, classes="tile")
    return whole.replace('class="GtkBox"', f'class="GtkBox" id="tile-{number}"', 1)


def interface(size, shape):
    """The whole window as GtkBuilder XML. shape is the screen's width / height."""
    height = 20 * size
    preview = ('<child><object class="GtkGrid" id="preview">'
               '<property name="row-homogeneous">1</property>'
               '<property name="column-homogeneous">1</property>'
               f'<property name="width-request">{round(height * min(shape, WIDEST))}</property>'
               f'<property name="height-request">{height}</property>'
               '<property name="hexpand">0</property><property name="valign">center</property>'
               f'{style("preview")}{"".join(tile(number, size) for number in range(SCREENS))}'
               '</object></child>')

    def choice(name, title, children):
        row = box([label("heading", text=title,
                         more=f'<property name="width-request">{5 * size}</property>'),
                   *children], spacing=size // 2, classes="choice")
        return spot(name, row.replace('class="GtkBox"', f'class="GtkBox" id="{name}"', 1))

    middle = '<property name="valign">center</property>'
    controls = box([
        choice("screens", "Screens", [
            button("fewer", "", [label("", text="−")], size),
            label("count", "count", more=middle),
            button("more", "", [label("", text="+")], size)]),
        choice("grid", "Layout", [
            button(f"grid-{number}", "", [label("", f"grid-{number}-text")], size)
            for number in range(GRIDS)]),
        choice("size", "Screen 1", [
            button("larger", "", [label("", text="Larger")], size),
            button("same", "", [label("", text="Same as the others")], size)]),
        choice("shape", "Picture", [
            button(f"shape-{name}", "", [label("", text=name)], size) for name in SHAPES]),
        box([spot("start", button("start", "start", [label("", "start-text", "Start")], size)),
             spot("exit", button("exit", "", [label("", "exit-text", "Exit")], size))],
            spacing=size),
        label("waiting", "note"),
    ], vertical=True, spacing=round(size * 0.6), more=middle + '<property name="hexpand">1</property>')
    page = box([
        box([label("title", text="SplitSteam", more='<property name="hexpand">1</property>'),
             spot("storage", button("storage", "", [label("", text="Storage")], size, middle)),
             spot("update", button("update", "", [label("", "update-text")], size, middle)),
             spot("settings", button("settings", "", [label("", text="Settings")], size, middle))],
            spacing=size),
        box([preview, controls], spacing=2 * size),
        label("waiting", "waiting"),
        label("new", "pending"),
        label("new", "new"),
        box([box([label("info", text="•", more='<property name="yalign">0</property>'),
                  label("info", f"info-{number}-text", line, more='<property name="hexpand">1</property>')],
                 spacing=size // 2).replace(
                     'class="GtkBox"', f'class="GtkBox" id="info-{number}"', 1)
             for number, line in enumerate((*INFO, FIRST_TIME))],
            vertical=True, spacing=size // 5, classes="panel"),
        label("hint", "hint", more='<property name="halign">center</property>'),
    ], vertical=True, spacing=round(size * 0.7), classes="page",
        more='<property name="valign">center</property><property name="vexpand">1</property>')
    page = page.replace('class="GtkBox"', 'class="GtkBox" id="page"', 1)
    return ('<interface><object class="GtkWindow" id="window">'
            '<property name="title">SplitSteam</property>'
            f'<property name="decorated">0</property>'
            f'{box([page, dialog(size), settings(size), waits()], vertical=True)}'
            '</object></interface>')


def waits():
    """What is behind the players: a text on each screen that is still empty."""
    fill = '<property name="hexpand">1</property><property name="vexpand">1</property>'
    middle = ('<property name="justify">center</property>'
              '<property name="max-width-chars">44</property>')

    def line(kind, number):
        return label(f"waiting-{kind}", f"wait-{number}-{kind}", more=middle).replace(
            '<property name="xalign">0</property>', "")

    texts = "".join(
        box([box([line("title", number), line("text", number)], vertical=True,
                 more=f'{fill}<property name="valign">center</property>')],
            classes="waiting-screen", more=fill).replace(
                'class="GtkBox"', f'class="GtkBox" id="wait-{number}"', 1)
        for number in range(SCREENS))
    return ('<child><object class="GtkGrid" id="waits"><property name="visible">0</property>'
            '<property name="row-homogeneous">1</property>'
            f'<property name="column-homogeneous">1</property>{fill}{texts}</object></child>')


def dialog(size):
    """The page that replaces the join screen, for updates and storage.

    It has a keyboard, and a list to choose from.
    """
    equal = '<property name="homogeneous">1</property>'
    rows = [box([button(f"key-{row}-{column}", "key",
                        [label("", f"key-{row}-{column}-text")], size)
                 for column in range(count)], spacing=size // 3, more=equal)
            for row, count in enumerate(KEYBOARD)]
    keys = box([label("field", "field"), *rows], vertical=True, spacing=size // 3)
    end = '<property name="halign">end</property>'
    entries = [button(f"row-{number}", "row", [
        label("heading", f"row-{number}-text"),
        label("info", f"row-{number}-detail", more='<property name="hexpand">1</property>'),
        label("", f"row-{number}-size", more=end)], size).replace(
            '<property name="halign">center</property>', "") for number in range(ROWS)]
    entries = box([label("info", "above"), *entries, label("info", "below")],
                  vertical=True, spacing=size // 3)
    buttons = box([button(f"button-{number}", "", [label("", f"button-{number}-text")], size)
                   for number in range(BUTTONS)], spacing=size,
                  more='<property name="halign">center</property>')
    page = box([
        label("title", "dialog-title"), label("dialog-text", "dialog-text"),
        keys.replace('class="GtkBox"', 'class="GtkBox" id="keyboard"', 1),
        entries.replace('class="GtkBox"', 'class="GtkBox" id="list"', 1),
        buttons, label("hint", "dialog-hint", more='<property name="halign">center</property>'),
    ], vertical=True, spacing=size, classes="page",
        more='<property name="valign">center</property><property name="vexpand">1</property>'
             '<property name="visible">0</property>')
    return page.replace('class="GtkBox"', 'class="GtkBox" id="dialog"', 1)


def named(name, widget):
    """Give a box a name, to find it later."""
    return widget.replace('class="GtkBox"', f'class="GtkBox" id="{name}"', 1)


def settings(size):
    """The Settings page: what SplitSteam is, what it uses, and what can be changed.

    Only the middle scrolls, so that the buttons are always there.
    """
    wide = '<property name="hexpand">1</property>'
    middle = '<property name="valign">center</property>'

    def fact(name, width, more=()):
        line = box([
            label("fact", f"{name}-name", more=f'<property name="width-request">{width * size}</property>'
                                               '<property name="yalign">0</property>'),
            label("", f"{name}-text", more=wide)], spacing=size // 2)
        return named(name, box([line, *more], vertical=True))

    def setting(number):
        segments = box([button(f"option-{number}-{option}", "",
                               [label("", f"option-{number}-{option}-text").replace(
                                   '<property name="wrap">1</property>', "")], size)
                        for option in range(OPTIONS)], classes="segments", more=middle)
        return named(f"setting-{number}", box([
            box([label("heading", f"setting-{number}-title"),
                 label("info", f"setting-{number}-text"),
                 label("now", f"setting-{number}-now")],
                vertical=True, spacing=size // 6, more=middle + wide),
            named(f"segments-{number}", segments)], spacing=2 * size, classes="setting"))

    half = FACTS // 2
    facts = box([box([fact(f"fact-{number}", 7, [label("use", f"fact-{number}-use")])
                      for number in numbers], vertical=True, spacing=size // 3) for numbers in (range(half), range(half, FACTS))],
                spacing=2 * size, more='<property name="homogeneous">1</property>')
    content = named("settings-list", box([
        box([label("dialog-text", "about"), label("now", "link")],
            vertical=True, spacing=size // 4),
        box([label("heading", text="What it uses on this PC"), facts],
            vertical=True, spacing=size // 3, classes="panel"),
        label("heading", "settings-note"),
        *(setting(number) for number in range(ITEMS)),
        box([label("heading", text="Only in the settings file"),
             *(fact(f"file-{number}", 15) for number in range(IN_FILE)),
             label("info", "file-how")],
            vertical=True, spacing=size // 5, classes="panel"),
    ], vertical=True, spacing=round(size * 0.6), classes="list"))
    page = box([
        label("title", text="SplitSteam"),
        '<child><object class="GtkScrolledWindow" id="scroller">'
        '<property name="hscrollbar-policy">never</property>'
        '<property name="overlay-scrolling">0</property>'  # so that you see that there is more
        '<property name="propagate-natural-height">1</property>'
        f'{content}</object></child>',
        box([button(f"settings-button-{number}", "",
                    [label("", f"settings-button-{number}-text")], size)
             for number in range(BUTTONS)], spacing=size,
            more='<property name="halign">center</property>'),
        label("hint", "settings-hint", more='<property name="halign">center</property>'),
    ], vertical=True, spacing=round(size * 0.7), classes="page",
        more='<property name="valign">center</property><property name="vexpand">1</property>'
             '<property name="visible">0</property>')
    return named("settings-page", page)


def chip(number):
    return f'<span background="{color(number)}" foreground="#10151d"> P{number} </span>'


def cursor_text(numbers):
    """Who has selected this. The keyboard has no name."""
    numbers = [number for number in numbers if number]
    more = f" +{len(numbers) - 4}" if len(numbers) > 4 else ""
    return " ".join(map(chip, numbers[:4])) + more


def markup(pads):
    """The controllers of a screen. One that was just pressed lights up."""
    parts = []
    for pad in pads:
        text = f" P{pad['number']} "
        if pad["lost"]:
            text = f'<span foreground="#ffd34d" strikethrough="true">{text}</span>'
        elif pad["flash"]:
            text = f'<span background="#f2f4f8" foreground="#10151d">{text}</span>'
        else:
            text = chip(pad["number"])
        parts.append(text)
    if len(pads) == 1:
        name = "disconnected" if pads[0]["lost"] else pads[0]["name"]
        parts.append(name.replace("&", "&amp;").replace("<", "&lt;"))
    return "  ".join(parts)


def grid_text(grid):
    columns, rows = grid
    if rows == 1:
        return "Side by side"
    return "Stacked" if columns == 1 else f"{columns} × {rows}"


def waiting_text(state):
    numbers = [f"P{pad['number']}" for pad in state["waiting"]]
    if not numbers:
        if state["running"]:
            return "Does someone want to join? Press any button on another controller"
        return "" if state["joined"] else ("Press any button on a controller to join, or start and "
                                            "play with mouse and keyboard")
    return f"{', '.join(numbers)}: press L1 or R1 to choose a screen"


def note(state):
    if any(pad["lost"] for screen in state["screens"] for pad in screen["pads"]):
        if state["running"]:
            return ("A controller is disconnected. You can resume without it. It gets its "
                    "screen back when it connects again.")
        return "A controller is disconnected. Turn it on again to continue."
    empty = [str(number + 1) for number, screen in enumerate(state["screens"])
             if not screen["pads"]]
    if state["ready"] and empty and (state["joined"] or state["running"]):
        return (f"Screen{'s' * (len(empty) > 1)} {', '.join(empty)} "
                f"{'have' if len(empty) > 1 else 'has'} no controller, so only mouse "
                "and keyboard work there")
    if state["tight"]:
        return "This PC may not have enough free memory for so many screens."
    return ""


def new_text(state):
    """state["new"]: the screens whose players never logged in to Steam."""
    numbers = [str(number) for number in state["new"]]
    if not numbers:
        return ""
    who = " and ".join([", ".join(numbers[:-1]), numbers[-1]] if numbers[1:] else numbers)
    return (f"New on screen{'s' * (len(numbers) > 1)} {who}: log in to Steam. To also "
            "see this PC's non-Steam games, then choose “Restart” in the Steam menu.")


def hint(state):
    text = keys(state)
    if text and state["dialog"] and state["chooser"]:
        return f"P{state['chooser']} chooses here   ·   {text}"
    return text


def keys(state):
    if state["dialog"] and state["dialog"]["keys"]:
        return "D-pad or left stick: choose   ·   A / ✕: type   ·   B / ○: delete"
    if state["dialog"] and state["dialog"].get("settings"):
        return ("Up and down: choose   ·   Left and right: change   ·   A / ✕: select   ·   "
                "B / ○: back")
    if state["dialog"]:
        buttons = state["dialog"]["buttons"]
        back = next((word for word in ("Cancel", "Later") if word in buttons), "Back").lower()
        if state["dialog"].get("rows"):
            return f"Up and down: choose   ·   A / ✕: select   ·   B / ○: {back}"
        return (f"Left and right: choose   ·   A / ✕: confirm   ·   B / ○: {back}"
                if len(buttons) > 1 else "")
    if state["starting"]:
        return "The first start takes a few minutes. This screen closes by itself."
    if not state["joined"]:
        return ("Mouse and keyboard work too: arrow keys, Enter, and Escape to "
                f"{'resume' if state['running'] else 'exit'}")
    return (f"D-pad or left stick: choose   ·   {state['confirm']}: select   ·   "
            f"L1 / R1: change your screen   ·   {state['back']}: remove your controller")


# --- The window -------------------------------------------------------------

def tell(word):
    try:
        print(word, flush=True)
    except OSError:
        os._exit(0)  # SplitSteam is gone


class Window:
    def __init__(self, gio):
        self.callbacks = []  # ctypes must not free them
        display = gtk.gdk_display_get_default()
        monitors = gtk.gdk_display_get_monitors(display)
        monitor = gio.g_list_model_get_item(monitors, 0)  # our KWin has only one
        area = (c_int * 4)(0, 0, 1920, 1080)
        if monitor:
            gtk.gdk_monitor_get_geometry(monitor, ctypes.byref(area))
        size = max(8, min(area[3], area[2] * 9 // 16) // LINES_ON_SCREEN)

        css = (CSS % {"size": size}).encode()
        provider = gtk.gtk_css_provider_new()
        gtk.gtk_css_provider_load_from_data(provider, css, len(css))
        gtk.gtk_style_context_add_provider_for_display(display, provider, 900)
        xml = interface(size, area[2] / area[3]).encode()
        self.builder = gtk.gtk_builder_new_from_string(xml, len(xml))
        self.window = self.get("window")
        self.shape = area[2] / area[3]
        self.preview = 20 * size * min(self.shape, WIDEST), 20 * size
        self.size, self.words = size, 0  # words: the height that a tile needs
        self.places = None  # where the tiles are now
        self.waits = None   # the same, for the texts behind the players
        for number in range(SCREENS):  # taking one out must not destroy it
            gobject.g_object_ref(self.get(f"tile-{number}"))
            gobject.g_object_ref(self.get(f"wait-{number}"))
        self.classes = {}  # widget -> the changing classes it has now

        self.typing = False
        words = {name: name for name in ("fewer", "more", "larger", "same", "start", "exit",
                                           "update", "storage", "settings")}
        words |= {f"grid-{number}": f"grid {number}" for number in range(GRIDS)}
        words |= {f"shape-{name}": f"shape {name}" for name in SHAPES}
        words |= {f"player-{number}": f"player {number}" for number in range(SCREENS)}
        words |= {f"row-{number}": f"row {number}" for number in range(ROWS)}
        words |= {f"button-{number}": f"button {number}" for number in range(BUTTONS)}
        words |= {f"settings-button-{number}": f"button {number}" for number in range(BUTTONS)}
        words |= {f"option-{number}-{option}": f"option {number} {option}"
                  for number in range(ITEMS) for option in range(OPTIONS)}
        words |= {f"key-{row}-{column}": f"click {row} {column}"
                  for row, count in enumerate(KEYBOARD) for column in range(count)}
        for name, word in words.items():
            self.connect(self.get(name), "clicked", CFUNCTYPE(None, c_void_p, c_void_p),
                         lambda _button, _data, word=word: tell(word))
        self.shown_at, self.ticks = None, 0  # where the Settings page is scrolled to
        self.tick = CFUNCTYPE(c_int, c_void_p, c_void_p, c_void_p)(self.scroll)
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

    def show_dialog(self, dialog, chooser):
        """Show what lib/splitsteam/update.py describes. chooser: whose colour it gets."""
        focused = ("focused", self.by(chooser))
        self.text("dialog-title", dialog["title"])
        self.text("dialog-text", dialog["text"])
        self.text("field", dialog["field"] or " ")
        self.visible("keyboard", dialog["keys"])
        for row, keys in enumerate(dialog["keys"]):
            for column, key in enumerate(keys):
                self.text(f"key-{row}-{column}-text", key)
                self.style(f"key-{row}-{column}", dialog["at"] == [row, column] and "chosen")
        rows = dialog.get("rows", [])
        self.visible("list", rows)
        for name in ("above", "below"):
            count = dialog.get(name)
            self.visible(name, count)
            self.text(name, f"{count} more {name}" if count else "")
        for number in range(ROWS):
            self.visible(f"row-{number}", number < len(rows))
            if number < len(rows):
                row = rows[number]
                for name in ("text", "detail", "size"):
                    self.text(f"row-{number}-{name}", row[name])
                self.style(f"row-{number}", not row["active"] and "plain",
                           *(focused if row["focused"] else ()))
        for number in range(BUTTONS):
            shown = number < len(dialog["buttons"])
            self.visible(f"button-{number}", shown)
            self.text(f"button-{number}-text", dialog["buttons"][number] if shown else "")
            self.style(f"button-{number}", *(focused if number == dialog["focus"] else ()))

    def show_settings(self, dialog, chooser):
        """Show what lib/splitsteam/settings.py describes."""
        focused = ("focused", self.by(chooser))
        self.text("about", dialog["about"])
        self.text("link", dialog["link"])
        self.text("settings-note", dialog["note"])
        self.text("file-how", dialog["how"])
        for kind, count, facts in (("fact", FACTS, dialog["facts"]),
                                   ("file", IN_FILE, dialog["file"])):
            for number in range(count):
                self.visible(f"{kind}-{number}", number < len(facts))
                if number < len(facts):
                    self.text(f"{kind}-{number}-name", facts[number][0])
                    self.text(f"{kind}-{number}-text", facts[number][1])
                    if kind == "fact":
                        self.text(f"fact-{number}-use", facts[number][2])
        items = dialog["settings"]
        for number in range(ITEMS):
            self.visible(f"setting-{number}", number < len(items))
            if number >= len(items):
                continue
            item = items[number]
            self.style(f"setting-{number}", *(focused if number == dialog["focus"] else ()))
            self.text(f"setting-{number}-title", item["title"])
            self.text(f"setting-{number}-text", item["text"])
            self.text(f"setting-{number}-now", item["now"])
            self.visible(f"setting-{number}-now", item["now"])
            self.style(f"setting-{number}-now", item["later"] and "later")
            self.visible(f"segments-{number}", item["options"])
            for option in range(OPTIONS):
                shown = option < len(item["options"])
                self.visible(f"option-{number}-{option}", shown)
                self.text(f"option-{number}-{option}-text", item["options"][option] if shown else "")
                self.style(f"option-{number}-{option}", option == item["chosen"] and "chosen",
                           item["chosen"] is None and "alone")
        for number in range(BUTTONS):
            shown = number < len(dialog["buttons"])
            self.visible(f"settings-button-{number}", shown)
            self.text(f"settings-button-{number}-text", dialog["buttons"][number] if shown else "")
            self.style(f"settings-button-{number}",
                       *(focused if number == dialog["focus"] - len(items) else ()))
        place = dialog["focus"], len(items)
        if place != self.shown_at:  # not otherwise, or it would undo a mouse wheel
            self.shown_at = place
            if not self.ticks:
                gtk.gtk_widget_add_tick_callback(self.window, self.tick, None, None)
            self.ticks = 2  # only then everything has its new place

    def scroll(self, *_):
        """Called for each picture. Bring what is chosen into view."""
        self.ticks -= 1
        if self.ticks > 0:
            return 1
        self.ticks = 0
        if not self.shown_at:
            return 0
        focus, items = self.shown_at
        bar = gtk.gtk_scrolled_window_get_vadjustment(self.get("scroller"))
        value, page = gtk.gtk_adjustment_get_value(bar), gtk.gtk_adjustment_get_page_size(bar)
        bounds = (ctypes.c_float * 4)()
        if focus >= items:  # the buttons: the end of the page
            value = gtk.gtk_adjustment_get_upper(bar)
        elif gtk.gtk_widget_compute_bounds(self.get(f"setting-{focus}"), self.get("settings-list"),
                                           ctypes.byref(bounds)):
            top, bottom = bounds[1] - self.size / 2, bounds[1] + bounds[3] + self.size / 2
            value = max(min(value if focus else 0, top), bottom - page)
        gtk.gtk_adjustment_set_value(bar, value)  # GTK keeps it inside the page
        return 0

    @staticmethod
    def by(number):
        return number and f"by-{(number - 1) % len(COLORS) + 1}"

    def show_cursors(self, state):
        """Return the classes for each thing that somebody has selected."""
        found = {}
        for cursor in [] if state["starting"] else state["cursors"]:
            found.setdefault(cursor["at"], []).append(cursor["number"])
        for name in (*CHOICES, *(f"tile-{number}" for number in range(SCREENS))):
            text = cursor_text(found.get(name, ()))
            self.visible(f"cursor-{name}", text)
            gtk.gtk_label_set_markup(self.get(f"cursor-{name}"), text.encode())
        # White if several are there.
        return {name: ("focused", len(numbers) == 1 and self.by(numbers[0]))
                for name, numbers in found.items()}

    def arrange(self, state):
        """Put the tiles where the screens will be."""
        places = [screen["place"] for screen in state["screens"]]
        if places == self.places:
            self.shape_tiles(places, state["units"], state["ratio"])
            return
        grid = self.get("preview")
        for number in range(SCREENS):
            tile = self.get(f"tile-{number}")
            if self.places is None or number < len(self.places):
                gtk.gtk_grid_remove(grid, tile)
            if number < len(places):
                gtk.gtk_grid_attach(grid, tile, *places[number])
        self.places = places
        dense = state["units"][0] > 6 or state["units"][1] > 2
        self.style("preview", dense and "dense")
        self.words = (5 if dense else 6) * self.size
        self.shape_tiles(places, state["units"], state["ratio"])

    def shape_tiles(self, places, units, ratio):
        """Show the black bars that the players will have."""
        across, down = self.preview
        for number, (_, _, width, height) in enumerate(places):
            bars = [0, 0]
            if ratio:
                tile = self.shape * width / units[0] * units[1] / height
                wanted = ratio[0] / ratio[1]
                bars = [round(across * width / units[0] * (1 - min(1, wanted / tile)) / 2),
                        round(down * height / units[1] * (1 - min(1, tile / wanted)) / 2)]
                # Leave room for the words.
                bars[0] = max(0, min(bars[0], round(across * width / units[0] - 9 * self.size) // 2))
                bars[1] = max(0, min(bars[1], round(down * height / units[1] - self.words) // 2))
            for side, space in zip(("start", "end", "top", "bottom"),
                                   (bars[0], bars[0], bars[1], bars[1])):
                getattr(gtk, f"gtk_widget_set_margin_{side}")(self.get(f"tile-{number}"), space)

    def show_backdrop(self, state):
        self.visible("page", False)
        self.visible("dialog", False)
        self.visible("settings-page", False)
        self.shown_at = None
        self.visible("waits", True)
        self.style("window", "backdrop")
        grid, places = self.get("waits"), state["places"]
        if places != self.waits:
            for number in range(SCREENS):
                if self.waits is None or number < len(self.waits):
                    gtk.gtk_grid_remove(grid, self.get(f"wait-{number}"))
                if number < len(places):
                    gtk.gtk_grid_attach(grid, self.get(f"wait-{number}"), *places[number])
            self.waits = places
        for number, (title, text) in enumerate(state["texts"]):
            self.text(f"wait-{number}-title", title)
            self.text(f"wait-{number}-text", text)
            self.visible(f"wait-{number}-text", text)

    def show(self, state):
        if state.get("backdrop"):
            self.show_backdrop(state)
            return
        self.visible("waits", False)
        self.style("window", state["running"] and "over")
        settings = bool(state["dialog"] and state["dialog"].get("settings"))
        self.visible("settings-page", settings)
        self.visible("dialog", state["dialog"] and not settings)
        self.visible("page", not state["dialog"])
        self.typing = bool(state["dialog"] and state["dialog"]["keys"])
        if settings:
            self.show_settings(state["dialog"], state["chooser"])
        else:
            self.shown_at = None
        if state["dialog"] and not settings:
            self.show_dialog(state["dialog"], state["chooser"])
        self.text("dialog-hint", hint(state))
        self.text("settings-hint", hint(state))
        self.text("update-text", state["update"])
        self.arrange(state)
        cursors = self.show_cursors(state)
        for number, screen in enumerate(state["screens"]):
            self.text(f"player-{number}-text", screen["player"])
            gtk.gtk_label_set_markup(self.get(f"pads-{number}"),
                                     (markup(screen["pads"]) or " ").encode())
            lost = any(pad["lost"] for pad in screen["pads"])
            self.style(f"tile-{number}", screen["pads"] and "taken", lost and "lost",
                       *cursors.get(f"tile-{number}", ()))
        for name in CHOICES:
            self.style(name, *cursors.get(name, ()),
                       name == "start" and not state["ready"] and "blocked")
        self.text("count", str(len(state["screens"])))
        self.visible("spot-grid", len(state["grids"]) > 1)
        for number in range(GRIDS):
            shown = number < len(state["grids"])
            self.visible(f"grid-{number}", shown)
            self.text(f"grid-{number}-text", grid_text(state["grids"][number]) if shown else "")
            self.style(f"grid-{number}", number == state["grid"] and "chosen")
        self.visible("spot-size", state["spare"])
        self.style("larger", state["larger"] and "chosen")
        self.style("same", not state["larger"] and "chosen")
        for name in SHAPES:
            self.style(f"shape-{name}", name == state["shape"] and "chosen")
        self.visible("spot-exit", not state["starting"])
        self.visible("spot-shape", not state["running"])
        self.visible("spot-update", not (state["starting"] or state["running"]))
        self.visible("spot-settings", not (state["starting"] or state["running"]))
        self.visible("spot-storage", not (state["starting"] or state["running"]))
        self.text("start-text", "Starting…" if state["starting"]
                  else "Resume" if state["running"] else "Start")
        self.text("exit-text", "End for everyone" if state["running"] else "Exit")
        self.text("note", "" if state["starting"] else note(state))
        self.text("waiting", "" if state["starting"] else waiting_text(state))
        self.text("pending", state["pending"])
        self.visible("pending", state["pending"])
        self.text("new", new_text(state))
        self.visible("new", state["new"])
        for number, line in enumerate(INFO_MENU if state["running"] else INFO):
            self.text(f"info-{number}-text", line)
        # The other texts say the same.
        self.visible(f"info-{len(INFO)}", not state["new"] and not state["running"])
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
    window = Window(gio)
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
