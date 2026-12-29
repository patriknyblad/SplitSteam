"""The pictures of SplitSteam in the PC's Steam library.

Steam looks for its users' own pictures in a folder, named after the ID of the game. We only
add files there, which is fine while Steam runs, and never replace one that isn't ours.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path

from . import paths, shortcuts

SOURCE = paths.RELEASE / "art/steam"
RECORD = paths.DATA / "steam-artwork.json"  # file -> hash of what we wrote there
PICTURES = {"": "header.jpg", "p": "capsule.jpg", "_hero": "hero.jpg", "_logo": "logo.png",
            "_icon": "icon.png"}
KINDS = (".png", ".jpg", ".jpeg", ".webp")
# Without this, Steam may not show the logo on the background.
LOGO_PLACE = json.dumps({"nVersion": 1, "logoPosition": {
    "pinnedPosition": "BottomLeft", "nWidthPct": 36, "nHeightPct": 50}}).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load():
    try:
        record = json.loads(RECORD.read_text())
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def save(record):
    new = RECORD.with_suffix(".new")
    new.write_text(json.dumps(record))
    os.replace(new, RECORD)


def wanted(steam):
    """(folder, name without ending, ending, content) of each picture."""
    for file in steam.glob(f"userdata/*/{shortcuts.FILE}"):
        try:
            entries = shortcuts.read(file)
        except ValueError:
            continue
        for entry in entries:
            if shortcuts.OURS.search(shortcuts.get(entry, "exe")):
                folder, number = file.parent / "grid", shortcuts.app_id(entry)
                for suffix, name in PICTURES.items():
                    picture = SOURCE / name
                    yield folder, f"{number}{suffix}", picture.suffix, picture.read_bytes()
                yield folder, str(number), ".json", LOGO_PLACE


def add(steam):
    """Returns how many were new or changed."""
    record, count = load(), 0
    for folder, stem, ending, content in wanted(steam):
        file = folder / (stem + ending)
        known = record.get(str(file))
        if known == digest(content):
            continue  # also if the user deleted it since then
        if file.exists():
            if digest(file.read_bytes()) != known:
                continue  # the user's own
        elif known or ending != ".json" and any((folder / (stem + kind)).exists()
                                                for kind in KINDS):
            continue
        folder.mkdir(exist_ok=True)
        record[str(file)] = digest(content)  # first, so that uninstalling finds it
        save(record)
        file.write_bytes(content)
        count += 1
    return count


def remove():
    """Only what is still as we wrote it."""
    for name, known in load().items():
        file = Path(name)
        if file.is_file() and digest(file.read_bytes()) == known:
            file.unlink()
        with contextlib.suppress(OSError):  # not empty, or gone
            file.parent.rmdir()
    RECORD.unlink(missing_ok=True)
