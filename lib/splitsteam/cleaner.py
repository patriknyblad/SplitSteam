"""The Storage pages of the join screen. storage.py does the measuring and deleting."""
import subprocess
from typing import NamedTuple

from . import paths, storage
from .update import Task

ROWS_SHOWN = 8
LISTS = ("games", "data", "changes", "apps", "backups")
BUSY = {"delete": "Deleting…", "reset": "Resetting…", "put-back": "Putting it back…"}


class Row(NamedTuple):
    text: str
    detail: str = ""
    size: str = ""
    action: object = None  # what to call, or None if it's only information


def amount(size, back):
    """What you'd really get back, and what something else, such as the PC, still uses."""
    if size - back < 1_000_000:
        return storage.text(size)
    return f"{storage.text(back)} + {storage.text(size - back)} shared"


def detail(item):
    """What a list says about one entry."""
    if "on_pc" in item:
        return "Also on this PC" if item["on_pc"] else "Not on this PC"
    if "when" in item:
        return ", ".join(filter(None, (
            item["detail"], item["when"] and f"reset on {storage.date(item['when'], clock=True)}")))
    if item.get("changed") and item.get("detail"):
        return f"{item['detail']}, changed {storage.date(item['changed'])}"
    return item.get("detail", "")


class Question(NamedTuple):
    title: str
    text: str
    button: str
    what: str  # for the worker
    command: str = "delete"


def clear_caches(_scan):
    return Question("Clear the caches?", "Steam makes them again. Games can stutter a little "
                    "until then, and unfinished downloads start over. Nothing else is lost.",
                    "Clear", "caches")


def remove_game(game):
    folder = game["id"].startswith("folder ")
    text = ("The files of this game are deleted from this player. ")
    if not folder:
        text += {True: "The PC has it too, so the player gets that one the next time. ",
                 False: "The PC doesn't have it, so to play it again, they have to download it. ",
                 None: "If the PC has it too, the player gets it back the next time. Otherwise "
                       "they can download it again. "}[game.get("on_pc")]
    return Question(f"Remove {game['name']}?", text + "Saves that the game keeps in its own "
                    "folder, and not in Steam Cloud, are lost.\nThe PC and the other players "
                    "keep theirs.", "Remove", f"game {game['id']}")


def remove_games(games):
    return Question(f"Remove all {len(games)} games?", "The files of all games in this list are "
                    "deleted from this player, also Proton and other tools of Steam. What the PC "
                    "has too, the player gets back the next time. The rest can be downloaded "
                    "again. Saves that a game keeps in its own folder, and not in Steam Cloud, "
                    "are lost.\nThe PC and the other players keep theirs.", "Remove all",
                    "game all")


def undo_changes(item):
    kind = item["id"].partition(" ")[0]
    text = ("This player sees the PC's files again, as they are on the PC. What the player "
            "changed there is lost, such as settings and saves that are kept in ")
    text += "the game's own folder." if kind == "game" else "this folder, for all emulators."
    if item["detail"]:
        text = "The player uninstalled this game. After this, they have the PC's again."
    return Question(f"Undo changes to {item['name']}?", text, "Undo", f"changes {item['id']}")


def undo_all_changes(items):
    text = ("This player sees all of the PC's files again, as they are on the PC. Whatever the "
            "player changed there is lost, such as settings and saves of games and emulators.")
    if any(item["detail"] for item in items):
        text += " The PC's games that the player uninstalled come back."
    return Question(f"Undo all {len(items)} changes?", text, "Undo all", "changes all")


def delete_data(item):
    return Question(f"Delete the data of {item['name']}?", "This is the Windows folder that "
                    "Proton keeps for the game, with its settings. Saves that aren't in Steam "
                    "Cloud are lost. The game itself stays.", "Delete", f"data {item['id']}")


def delete_all_data(items):
    return Question(f"Delete the data of all {len(items)} games?", "These are the Windows folders "
                    "that Proton keeps for the games, with their settings. All saves in them that "
                    "aren't in Steam Cloud are lost. The games themselves stay.", "Delete all",
                    "data all")


def reset_app(item):
    if item["id"].startswith("proton "):
        text = ("This is the Windows folder that Proton keeps for the game. It gets a new one at the "
                "next start. ")
    else:
        text = (f"This is the folder {item['name']} in {item['detail']}. The app makes a new one at the "
                "next start. ")
    return Question(f"Reset {item['name']}?", text + "Its settings are gone then, and also saves that "
                    "are in the same folder. Steam Cloud can bring some of it back.\nIt's moved to a "
                    "backup, so you can put it back. That doesn't free any space.", "Reset",
                    item["id"], "reset")


def put_back(item):
    text = "The app gets this folder back, with the settings and saves that were in it. "
    if item["there"]:
        text += "What the app has now is moved to a backup of its own, so nothing is lost."
    return Question(f"Put {item['name']} back?", text, "Put back", item["id"], "put-back")


def delete_backup(item):
    return Question(f"Delete the backup of {item['name']}?", "The settings in it are lost for good, and "
                    "also saves that aren't in Steam Cloud. What the app has now stays as it is.",
                    "Delete the backup", f"backup {item['id']}")


def reinstall_steam(_scan):
    return Question("Reinstall Steam for this player?", "The Steam program is deleted, and "
                    "downloaded again at the next start. That takes a few minutes. Games, "
                    "saves and the login stay.", "Reinstall", "steam")


def delete_player(_scan):
    return Question("Delete this player?", "Everything of this player is deleted: the Steam "
                    "login, downloaded games, settings, and all saves that aren't in Steam "
                    "Cloud. This can't be undone.\nThe PC's own Steam and the other players "
                    "stay as they are.", "Delete", "player")


# For each list where deleting is the only choice: what its first row says, and the questions about one entry and about all.
ASK = {"games": ("Remove all games", remove_game, remove_games),
       "data": ("Delete all data", delete_data, delete_all_data),
       "changes": ("Undo all changes", undo_changes, undo_all_changes)}


class Cleaner:
    """What it shows is in a dialog, like update.Updater."""

    def __init__(self, name=str, players=None):
        self.name = name  # player -> what to call them
        self.exists = players or (lambda: [player for player in paths.PLAYERS
                                           if (paths.PLAYER_DATA / player).is_dir()])
        self.page = None  # or players, player, one of LISTS, backup, question, deleting, notice
        self.item = None  # the chosen backup
        self.scans, self.player = {}, None
        self.image = None    # its size
        self.task = self.question = None
        self.back_to, self.notice = "player", ""
        self.focus = 0       # of the rows, or of the buttons
        self.places = {}     # page -> the row to go back to
        self.by_name = False  # how the lists are sorted
        self.changed = False  # a player was deleted, so names can be different

    # --- What the screen shows

    def rows(self):
        if self.page == "players":
            rows = []
            for player in self.exists():
                scan = self.scans.get(player)
                rows.append(Row(self.name(player), player,
                                amount(scan["size"], scan["back"]) if scan else "Measuring…",
                                (lambda player=player: self.open_player(player)) if scan
                                else None))
            if self.image:
                rows.append(Row("SplitSteam", "Once for all players: Linux, Gamescope and "
                                "graphics drivers", storage.text(self.image)))
            return rows
        scan = self.scans.get(self.player)
        if self.page == "backup":
            return [Row("Put back", "The app gets these settings and saves again", "",
                        lambda: self.ask(put_back(self.item))),
                    Row("Delete the backup", "For good", storage.text(self.item["size"]),
                        lambda: self.ask(delete_backup(self.item)))]
        if self.page in LISTS:
            items = scan[self.page]  # what frees the most first
            if self.by_name:
                items = sorted(items, key=lambda item: item["name"].casefold())
            everything = []
            if self.page in ASK:
                title, choose, about_all = ASK[self.page]
                everything = [Row(title, f"{len(items)} in this list",
                                  amount(sum(item["size"] for item in items),
                                         sum(item.get("back", item["size"]) for item in items)),
                                  lambda: self.ask(about_all(items)))]
                def act(item):
                    self.ask(choose(item))
            elif self.page == "backups":
                act = self.open_backup
            else:
                def act(item):
                    self.ask(reset_app(item))
            return [*([
                *everything,
                Row(f"Sorted by {'name' if self.by_name else 'size'}",
                    f"Choose this to sort by {'size' if self.by_name else 'name'}", "", self.sort)
            ] if len(items) > 1 else []),
                *(Row(item["name"], detail(item),
                      amount(item["size"], item.get("back", item["size"])),
                      lambda item=item: act(item)) for item in items)]
        if self.page == "player":
            parts, listed = scan["parts"], scan["games"]
            size = amount(sum(game["size"] for game in listed),
                          sum(game["back"] for game in listed))
            def go(page):
                return (lambda: self.go(page)) if scan[page] else None

            return [
                Row("Remove games", f"{len(listed)} installed", size, go("games")),
                Row("Clear caches", "Steam makes them again", storage.text(parts["caches"]),
                    lambda: self.ask(clear_caches(scan))),
                Row("Undo changes to the PC's files", "In games and by emulators",
                    storage.text(parts["changes"]), go("changes")),
                Row("Reset an app or game", "It starts over, and you can put it back",
                    f"{len(scan['apps'])} in the list", go("apps")),
                *([Row("Backups of apps and games", "From before a reset",
                       storage.text(parts["backups"]), go("backups"))] if scan["backups"] else []),
                Row("Delete data of Windows games", "Settings and saves, by Proton",
                    storage.text(parts["data"]), go("data")),
                Row("Reinstall Steam", "The program itself", storage.text(parts["client"]),
                    lambda: self.ask(reinstall_steam(scan))),
                Row("Delete player", "With the login and all saves",
                    amount(scan["size"], scan["back"]), lambda: self.ask(delete_player(scan))),
                Row("Everything else", "Saves, settings and the login",
                    storage.text(parts["rest"]))]
        return []

    def buttons(self):
        return {"question": ["Cancel", self.question.button] if self.question else [],
                "notice": ["OK"], "deleting": []}.get(self.page, ["Back"])

    def heading(self):
        if self.page == "players":
            left = storage.free()
            text = "Every player has their own Steam, saves and downloaded games. "
            if left is not None:
                text += f"This drive has {storage.text(left)} free."
            if not self.exists():
                text = "There are no players yet, so nothing takes space."
            return "Storage", text
        name = self.name(self.player) if self.player else ""
        if self.page == "player":
            return name, ("Deleting frees the first number. What is shared is still used by the PC "
                          "or another player.")
        if self.page == "games":
            return f"{name}: games", ("Choose a game to remove it from this player only. Removing "
                                      "frees the first number. What is shared stays on the PC.")
        if self.page == "data":
            return f"{name}: data of Windows games", "Choose a game to delete its data."
        if self.page == "changes":
            return f"{name}: changes to the PC's files", ("Choose one to undo it. The PC's own "
                                                          "files never change.")
        if self.page == "apps":
            return f"{name}: reset an app or game", (
                "Choose one to let it start over, for example if it kept a wrong screen size. What it has "
                "now is moved to a backup. This list has every folder that an app made in this player's home.")
        if self.page == "backups":
            return f"{name}: backups", "Choose one to put it back, or to delete it."
        if self.page == "backup":
            return f"{name}: {self.item['name']}", detail(self.item)
        if self.page == "question":
            return self.question.title, f"Player: {name}\n{self.question.text}"
        if self.page == "deleting":
            return BUSY[self.question.command], "Don't turn off the PC."
        return "Storage", self.notice

    def dialog(self):
        if not self.page:
            return None
        title, text = self.heading()
        rows = self.rows()
        first = max(0, min(self.focus - ROWS_SHOWN // 2, len(rows) - ROWS_SHOWN))
        shown = rows[first:first + ROWS_SHOWN]
        return {"title": title, "text": text, "buttons": self.buttons(),
                "focus": self.focus if not rows else -1 if self.focus < len(rows) else 0,
                "field": "", "keys": [], "at": None,
                "rows": [{"text": row.text, "detail": row.detail, "size": row.size,
                          "focused": first + number == self.focus,
                          "active": bool(row.action)} for number, row in enumerate(shown)],
                "above": first, "below": max(0, len(rows) - first - ROWS_SHOWN)}

    # --- What the player does

    def open(self):
        if self.page:
            return
        self.scans, self.places, self.image = {}, {}, storage.image_size()
        self.go("players")
        self.start("scan")

    def open_player(self, player):
        self.player = player
        self.places.pop("player", None)
        for page in LISTS:
            self.places.pop(page, None)
        self.go("player")

    def open_backup(self, item):
        self.item = item
        self.places.pop("backup", None)
        self.go("backup")

    def go(self, page):
        if self.page in ("players", "player", "backup", *LISTS):
            self.places[self.page] = self.focus
        self.page = page
        # Behind the rows comes the button. A list begins at its first entry.
        begin = 2 if page in ASK else 1 if page in LISTS else 0
        self.focus = min(self.places.get(page, begin), max(0, len(self.rows()) - 1))
        self.settle(1)

    def sort(self):
        self.by_name = not self.by_name

    def settle(self, step):
        """Skip rows that are only information. Stops at the button."""
        rows = self.rows()
        while 0 <= self.focus < len(rows) and not rows[self.focus].action:
            self.focus += step
        return self.focus >= 0

    def ask(self, question):
        self.back_to = self.page
        self.question = question
        self.go("question")
        self.focus = 0  # Cancel

    def back(self):
        if self.page == "players":
            self.page = None
            self.stop()
        elif self.page in ("question", "notice"):
            self.go(self.back_to)
        elif self.page != "deleting":
            self.go("player" if self.page in LISTS else
                    "backups" if self.page == "backup" else "players")

    def press(self, word):
        """Take a button, key or click while the dialog is open."""
        rows, buttons = self.rows(), self.buttons()
        kind, _, number = word.partition(" ")
        if word in ("back", "escape"):
            self.back()
        elif rows and word in ("up", "down"):
            old, step = self.focus, 1 if word == "down" else -1
            self.focus = max(0, min(self.focus + step, len(rows)))
            if not self.settle(step):
                self.focus = old
        elif not rows and word in ("left", "right") and buttons:
            self.focus = (self.focus + 1) % len(buttons)
        elif word in ("ok", "enter"):
            if self.focus < len(rows):
                rows[self.focus].action()
            elif buttons:
                self.choose(buttons[self.focus - len(rows)])
        elif kind == "button" and int(number) < len(buttons):
            self.choose(buttons[int(number)])
        elif kind == "row" and rows:
            first = self.dialog()["above"]
            place = first + int(number)
            if place < len(rows) and rows[place].action:
                self.focus = place
                rows[place].action()

    def choose(self, button):
        if self.page == "question" and button == self.question.button:
            if storage.still_runs(self.player):
                self.tell("This player's Steam is still running, maybe after a crash. Start a session and "
                          "end it, or restart the PC. Then try again.", "player")
                return
            self.page = "deleting"
            self.start(self.question.command, self.player, self.question.what)
        else:
            self.back()

    # --- The work

    def start(self, *words):
        self.stop()
        try:
            self.task = Task(storage.worker_command(*words), stdin=subprocess.DEVNULL,
                             stderr=subprocess.STDOUT)
        except OSError as error:
            self.tell(f"This doesn't work: {error}", "players")

    def tell(self, notice, back_to):
        self.page, self.notice, self.back_to, self.focus = "notice", notice, back_to, 0

    def files(self):
        return [self.task] if self.task else []

    def step(self):
        """Handle whatever happened since the last time. Never waits."""
        if not self.task:
            return
        ended = self.task.finished()
        scans, finished, error = storage.read_answers(self.task.output)
        if self.page == "deleting" and not ended:
            return
        first = not self.scans
        self.scans.update(scans)
        if self.page == "players" and first and self.scans:
            self.focus = 0
            self.settle(1)
        if not ended:
            return
        lines = [line for line in self.task.lines() if line and not line.startswith("{")]
        self.stop()
        failed = None if finished else error or (lines or ["Podman stopped"])[-1]
        if self.page == "deleting":
            self.deleted(scans, failed)
        elif failed:
            self.tell(f"The storage can't be measured: {failed}", "players")

    def deleted(self, scans, failed):
        whole = self.question.what == "player"
        if failed:
            self.tell(f"Not everything could be deleted: {failed}" if self.question.command == "delete"
                      else f"That didn't work, and nothing is lost: {failed}", "players")
            return
        self.page = "backups" if self.back_to == "backup" else self.back_to
        if whole:
            self.changed = True
        if self.player not in scans:
            self.scans.pop(self.player, None)
            self.page = "players"
        elif self.page in LISTS and not scans[self.player][self.page]:
            self.page = "player"
        place, self.page = self.page, None
        self.go(place)

    def stop(self):
        if self.task:
            self.task.close()
            self.task = None

    close = stop
