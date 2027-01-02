# Storage

**Goal:** see what takes space, get it back, and always know what you lose.

## Behaviour

- A page on the join screen, and `splitsteam storage` in a terminal. Both can do the same.
- First a list of players with their sizes, and what SplitSteam itself takes, once for all.
- The first number is always what deleting frees. If the PC or another player uses the same files, those come after it:
  "0.3 GB + 80.0 GB shared".
- Each game says "Also on this PC" or "Not on this PC". After removing one of the first, the
  player gets the PC's the next time, without downloading. The question says which it is.
- For each player:
  - remove games
  - clear caches
  - undo changes to the PC's files
  - reset an app or game, and put it back
  - delete the data of Windows games
  - reinstall Steam
  - delete the player
- Games, changes and data are lists. Delete one entry, or all of them with the first row. Sort by
  what deleting frees, the most first, or by name.
- A list opens on its first entry, so that "all" is never chosen by accident.
- It always asks: what is deleted, for which player, what is lost, and what comes back by itself.
- Only before a session starts, and for a player whose container isn't running.

### Resetting an app or game

A game can keep something that no longer fits, such as the size of a screen from before the
layout changed. Resetting lets it start over, for one player, without knowing anything about that game.

- The list has every folder that an app or game made for itself in the player's home, with its name,
  where it is, its size, and when a file in it last changed:

  | Where | One entry for each |
  |---|---|
  | `.config`, `.local/share`, `.var/app` | folder |
  | `.config/unity3d` | game, in the folder of its company |
  | Steam's `compatdata` | Windows game, with the name of the game |

- **Reset** moves that folder to a backup, and the app makes a new one at its next start. This frees no space.
- **Put back** gives the app its folder again. If it has made a new one, that becomes a backup too, so
  nothing is lost.
- **Delete the backup** is a choice of its own, and the only one that deletes something.
- The backups of a player are a list, with where each was and when it was reset. It's only shown if there are any. They are outside the
  player's home, where no app sees them. Deleting the player or uninstalling removes them.
- The question says that saves in the same folder go too, and that Steam Cloud can bring old files back.
- Never in the list: Steam's own folder, folders of Linux, the desktop and sound, links, and anything of the PC.

### On another drive

The players and the image can be on another drive, such as an SD card. The
[installer](installer.md) asks for it.

## When something is special

- **Measuring takes a while:** you can already leave. Players show up as they're ready.
- **A list is empty:** it can't be opened.
- **Putting back fails:** the backup is still there, and so is what the app had.
- **Deleting is interrupted:** nothing is half deleted. The rest is cleaned up the next time.
- **The drive isn't there:** says so, and never makes a folder in its place.

## Out of scope

- Deleting anything of the PC
- Cleaning up by ourselves, or advice about what to delete
- Moving players to another drive
- Resetting a game that saves in its own installation folder, or a single file in `.config`
- Resetting what an emulator of the PC keeps. That's in the PC's home folder, so "undo changes" does it

## Decisions

- **Each choice does one thing.** No "clean up everything" that mixes caches with saves.
- **By name, never by path.** The program that deletes looks things up itself, and never follows a
  link out of a player's folder.
- **A reset keeps a backup.** One folder often has both settings and saves, and we can't tell which is which.
- **No list of known games.** We only leave out what isn't an app, so an unknown folder is shown.
- **Undoing is separate from removing,** because a change to the PC's game can be somebody's save.
