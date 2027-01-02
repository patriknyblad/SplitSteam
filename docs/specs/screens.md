# Screens

**Goal:** everyone has as much of the TV as possible, and a sharp picture on it.

## Behaviour

- One to eight screens, on the PC's main screen, without borders or gaps.
- Each number of screens has some layouts, such as side by side, stacked or a grid. The last one
  that you chose for that number is remembered.
- If a grid has places left, screen 1 gets them, or all screens stay the same size and the rest is
  black. That's your choice.
- **Picture** sets the shape for all: Fill, 4:3, 16:9 or 21:9, as large as it fits, centred, with
  black around it. For games that can't handle an unusual shape.
- Games run at the real resolution and refresh rate of their tile. The settings can lower that.
- If a screen gets another size while you play, Steam and games that can do it change their
  resolution. Others are scaled.
- Another window on the desktop can go in front. Click a player, and all players are back.
- When a player's window closes, another player gets the focus, and never a window behind them.

### When Steam shows nothing

Behind the players is a black backdrop. An empty screen says what is going on: that Steam
starts, restarts or closes, or that the player has closed it and how to play again.

The PC's screen saver, lock screen and sleep stay away during a session, on the desktop and in Game Mode.

## Out of scope

- Several monitors, with a player on each
- Screens of any size that you draw yourself
- HDR, for now. See the [roadmap](../roadmap.md)

## Decisions

- **KWin places the windows,** and Gamescope draws in them. We don't draw or copy any picture, so
  that costs no speed.
- **The shape is made inside the window.** The window stays as large as the tile, and Gamescope
  leaves the rest black.
- **One place decides where the tiles are,** for the windows, the games and the preview.
