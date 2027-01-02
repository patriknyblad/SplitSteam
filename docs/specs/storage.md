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
  - delete the data of Windows games
  - reinstall Steam
  - delete the player
- Games, changes and data are lists. Delete one entry, or all of them with the first row. Sort by
  what deleting frees, the most first, or by name.
- A list opens on its first entry, so that "all" is never chosen by accident.
- It always asks: what is deleted, for which player, what is lost, and what comes back by itself.
- Only before a session starts.

### On another drive

The players and the image can be on another drive, such as an SD card. The
[installer](installer.md) asks for it.

## When something is special

- **Measuring takes a while:** you can already leave. Players show up as they're ready.
- **A list is empty:** it can't be opened.
- **Deleting is interrupted:** nothing is half deleted. The rest is cleaned up the next time.
- **The drive isn't there:** says so, and never makes a folder in its place.

## Out of scope

- Deleting anything of the PC
- Cleaning up by ourselves, or advice about what to delete
- Moving players to another drive

## Decisions

- **Each choice does one thing.** No "clean up everything" that mixes caches with saves.
- **By name, never by path.** The program that deletes looks things up itself, and never follows a
  link out of a player's folder.
- **Undoing is separate from removing,** because a change to the PC's game can be somebody's save.
