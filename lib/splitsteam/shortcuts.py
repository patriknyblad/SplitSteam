"""Gives the players the PC's non-Steam games: the shortcuts, not the files.

The files come from layers.py. Steam keeps its shortcuts in a binary format.
"""
import json
import os
import re
import shutil
import struct
import zlib

from . import games, library

RUNNER = "/usr/local/bin/pc-program"  # in the container
WINDOWS = re.compile(r'^\s*("[^"]+\.(exe|bat|msi)"|\S+\.(exe|bat|msi)(\s|$))', re.I)
FILE = "config/shortcuts.vdf"
OURS = re.compile(r'/\.local/bin/splitsteam(["\s]|$)')
RECORD = "shared-shortcuts.json"
MAP, TEXT, NUMBER, BIG_NUMBER, END = 0, 1, 2, 7, 8
SIZES = {NUMBER: "<i", BIG_NUMBER: "<Q"}


def parse(data):
    """Binary VDF as a dict. Values are dicts, bytes, or (type, number)."""
    position = 0

    def text():
        nonlocal position
        end = data.index(0, position)
        position, start = end + 1, position
        return data[start:end]

    def block(depth=0):
        nonlocal position
        found = {}
        while True:
            if position >= len(data) or depth > 20:
                raise ValueError("damaged")
            kind = data[position]
            position += 1
            if kind == END:
                return found
            key = text()
            if kind == MAP:
                found[key] = block(depth + 1)
            elif kind == TEXT:
                found[key] = text()
            elif kind in SIZES:
                size = struct.calcsize(SIZES[kind])
                if position + size > len(data):
                    raise ValueError("damaged")
                found[key] = (kind, *struct.unpack_from(SIZES[kind], data, position))
                position += size
            else:
                raise ValueError(f"unknown type {kind}")

    return block()


def build(block):
    result = b""
    for key, value in block.items():
        if isinstance(value, dict):
            result += bytes([MAP]) + key + b"\0" + build(value)
        elif isinstance(value, bytes):
            result += bytes([TEXT]) + key + b"\0" + value + b"\0"
        else:
            result += bytes([value[0]]) + key + b"\0" + struct.pack(SIZES[value[0]], value[1])
    return result + bytes([END])


def read(file):
    """The shortcuts in a file, in order. Raises ValueError if we don't understand it."""
    try:
        data = file.read_bytes()
    except FileNotFoundError:
        return []
    entries = parse(data).get(b"shortcuts", {})
    if not isinstance(entries, dict) or not all(isinstance(e, dict) for e in entries.values()):
        raise ValueError("damaged")
    return list(entries.values())


def field(entry, name):
    """Steam has changed between upper and lower case."""
    for key in entry:
        if key.lower() == name.encode():
            return key
    return None


def get(entry, name):
    value = entry.get(field(entry, name), b"")
    return value.decode(errors="surrogateescape") if isinstance(value, bytes) else ""


def put(entry, name, usual, value):
    entry[field(entry, name) or usual] = value.encode(errors="surrogateescape")


def app_id(entry):
    value = entry.get(field(entry, "appid"))
    if isinstance(value, tuple) and value[1]:
        return value[1] & 0xffffffff
    text = get(entry, "exe") + get(entry, "appname")
    return zlib.crc32(text.encode(errors="surrogateescape")) | 0x80000000


def on_this_pc(home):
    """The PC's non-Steam games, without SplitSteam. Returns them and the folder they're in."""
    for folder in library.account_folders(games.pc_steam(home)):
        found = [entry for entry in read(folder / FILE)
                 if get(entry, "exe") and library.ENTRY.decode() not in get(entry, "exe")]
        if found:
            return found, folder
    return [], None


def commands(entries):
    return "\n".join(get(entry, name) for entry in entries
                     for name in ("exe", "startdir", "launchoptions"))


def for_player(entry):
    """The same shortcut, but with the PC's home folder.

    Proton has to see a Windows program itself, and has its own home folder anyway.
    """
    entry = dict(entry)
    number = app_id(entry)
    entry[field(entry, "appid") or b"appid"] = (
        NUMBER, number - (1 << 32) if number >> 31 else number)
    program, options = get(entry, "exe"), get(entry, "launchoptions")
    if not WINDOWS.match(program):
        if "%command%" in options:
            options = options.replace("%command%", f"%command% {program}", 1)
        else:
            options = f"{program} {options}".strip()
        put(entry, "exe", b"Exe", f'"{RUNNER}"')
        put(entry, "launchoptions", b"LaunchOptions", options)
    return entry


def merge(theirs, ours, given):
    """Return the player's new list, and the IDs that we have given.

    given: the IDs from before. One that the player removed stays removed, and one that
    is gone from the PC goes away. The player's own are never touched.
    """
    ours = {app_id(entry): entry for entry in ours}
    result, present = [], set()
    for entry in theirs:
        number = app_id(entry)
        present.add(number)
        if number not in given:
            result.append(entry)
        elif number in ours:
            updated = dict(entry)  # with what the player has set, such as "hidden"
            for name, usual in (("appname", b"AppName"), ("exe", b"Exe"),
                                ("startdir", b"StartDir"), ("launchoptions", b"LaunchOptions")):
                put(updated, name, usual, get(ours[number], name))
            result.append(updated)
    new = [number for number in ours if number not in present and number not in given]
    result += [ours[number] for number in new]
    return result, sorted(given & ours.keys() | set(new))


def backup(file):
    return file.with_name(file.name + ".splitsteam-backup")


def write(file, entries):
    """Replace the file at once, and keep the one from before next to it."""
    file.parent.mkdir(parents=True, exist_ok=True)
    if file.exists():
        shutil.copy2(file, backup(file))
    data = build({b"shortcuts": {str(number).encode(): entry
                                 for number, entry in enumerate(entries)}})
    temporary = file.with_name(file.name + ".splitsteam-new")
    temporary.write_bytes(data)
    os.replace(temporary, file)


def remove_ours(steam):
    """Take SplitSteam out of the PC's own list. Steam must not be running."""
    for file in steam.glob(f"userdata/*/{FILE}"):
        entries = read(file)
        keep = [entry for entry in entries if not OURS.search(get(entry, "exe"))]
        if len(keep) == len(entries):
            continue
        if build(parse(file.read_bytes())) != file.read_bytes():
            raise ValueError("Steam's list has something that we don't know")
        write(file, keep)
        if read(file) != keep:
            os.replace(backup(file), file)
            raise ValueError("Steam's list could not be written")
        backup(file).unlink()


def copy_artwork(source, target, entries):
    """Pictures are named after the ID: 123.jpg, 123p.png, 123_hero.png."""
    ids = {str(app_id(entry)) for entry in entries}
    if not source.is_dir():
        return
    for picture in source.iterdir():
        number = re.match(r"\d+", picture.name)
        if number and number[0] in ids and picture.is_file():
            target.mkdir(parents=True, exist_ok=True)
            if not (target / picture.name).exists():
                shutil.copyfile(picture, target / picture.name)


def accounts(player_folder):
    """Where Steam keeps a player's list, one folder per account. Empty before they log in."""
    return [folder for folder in (player_folder / "home" / games.STEAM).glob("userdata/*")
            if folder.name.isdigit() and folder.name != "0"]


def share(entries, source, player_folder, say):
    """Give a player the shortcuts. Their Steam must not be running."""
    record = player_folder / RECORD
    try:
        given = json.loads(record.read_text())
    except (OSError, ValueError):
        given = {}
    ours = [for_player(entry) for entry in entries]
    added = 0
    for account in accounts(player_folder):
        file = account / FILE
        try:
            theirs = read(file)
        except ValueError:
            say(f"   ⚠️  {player_folder.name}'s list of non-Steam games can't be read, so I "
                "leave it alone")
            continue
        before = set(given.get(account.name, []))
        merged, numbers = merge(theirs, ours, before)
        if source:
            copy_artwork(source / "config/grid", account / "config/grid", ours)
        # Before the shortcuts: a stop in between must not make ours look like theirs.
        if set(numbers) != before:
            given[account.name] = sorted(before | set(numbers))
            record.write_text(json.dumps(given))
        if merged != theirs:
            write(file, merged)
        if set(numbers) != before:
            given[account.name] = numbers
            record.write_text(json.dumps(given))
        added += len(set(numbers) - before)
    if added:
        say(f"🕹️  Giving {player_folder.name} this PC's non-Steam games: {added} new")
