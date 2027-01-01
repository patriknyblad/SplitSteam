# In your Steam library

**Goal:** SplitSteam is a game like any other, so that you can start it with a controller.

## Behaviour

- The installer offers to add it, and `splitsteam add-to-steam` does it later. It's never there twice.
- It has an icon, a cover, a background and a logo of its own.
- It starts from Desktop Mode, Big Picture and Game Mode, and "Exit game" in Steam ends it.
- After a session the PC's Steam has its controllers back.
- It's also in the PC's menu. Where Steam has no tool to add it, choose it in Steam under "Add a Non-Steam Game".
- Updates don't touch the entry, because it points to a command that stays.
- The user has to turn off Steam Input for the entry. We show where.

## When it goes wrong

- Steam is closed: asks to open it, or says how to do it later.
- Steam didn't add it: says so, and how to add it by hand.

## Out of scope

- Changing how the PC's own Steam works

## Decisions

- **Steam adds the entry itself,** with the tool that Bazzite and SteamOS have for that
  (`steamos-add-to-steam`). We only edit Steam's files to remove our entry, while Steam is closed and
  after a backup.
- **A picture that the user chose is never replaced.** We remember which ones are ours.
- **All players are in one window,** that of our own KWin, because Game Mode shows only one for each game.
- **Never Valve's logo, or something like it.**
