# Controllers

**Goal:** what you press reaches your game and nothing else.

This is what SplitSteam depends on most.

## Behaviour

- One to sixteen controllers. A player can have any number of them, or none.
- A controller reaches only its player's container. Other players and the PC's own Steam don't see it.
- The same goes for the virtual pads that Steam Input makes for a player.
- A controller that reconnects goes back to the same player, also if it's plugged in elsewhere.
- Controllers can change player in the [menu](join-screen.md#during-a-session-the-menu). A game that still has the old one open
  loses it.
- Opening the menu doesn't disconnect anything for the games. They only see that nobody presses a button. A
  controller that changes player is disconnected for the old one.
- After the session, the PC's Steam gets all controllers back within a few seconds.
- `splitsteam doctor --input` shows live which player gets each press.

## When it goes wrong

- If SplitSteam crashes, the broker gives everything back by itself.
- If two controllers can't be told apart, and both lose their connection, we don't guess. They have
  to join again in the menu.

## Out of scope

- Gyro, touchpads and the Steam Controller. They have [their own spec](gyro-and-touchpads.md)
- Mapping buttons. Steam Input does that, for each player

## Decisions

- **A small service runs as root,** the broker, because only root can make device files. It takes no
  paths or commands from others, serves only the user who installed it, and checks each field.
- **Each container has its own folder of devices,** and the broker adds and removes files there while
  the games run.
- **The owner of a virtual pad comes from the program that made it.** The kernel doesn't say, so
  the broker asks with a copy of that program's file.
- **The PC's Steam loses the controllers during a session.** Otherwise the Guide button would open
  its menu over everybody.

`CLAUDE.md` has the technical rules for this, under "Input isolation".
