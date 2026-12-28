# splitsteam

Two players. One screen. Zero fighting over the controller.

splitsteam runs two Steam clients side by side on one Bazzite PC. Each player
has their own Steam account, their own games and saves, and their own controller.

> **Early days.** This is Phase 1 of [the plan](docs/PLAN.md). It runs in Desktop
> Mode only, and has not been proven on real hardware yet.

## You need

- Bazzite with KDE, on an x86_64 PC with AMD graphics
- Two controllers, ideally Xbox-type. Gyro, touchpads and the Steam Controller
  don't work yet.
- Two Steam accounts. To play the same game together, both must own it.

## Install or update

    curl -fsSL https://github.com/patriknyblad/splitsteam/releases/latest/download/install.sh | bash

The same line updates and repairs. To uninstall, end it with
`| bash -s -- --uninstall`. Your saves are kept unless you say otherwise.

## Play

1. Quit Steam on the PC. Otherwise it reacts to the controllers too.
2. Connect both controllers.
3. In Desktop Mode, run `splitsteam play`, and press a button on each controller
   when asked.

The players share your main screen, player 1 on the left. To put player 1 on top
instead, run `splitsteam play --layout top-bottom`. If you switch to another
window, the players' windows go behind it until you click one of them.

| Command | |
|---|---|
| `splitsteam play` | start a session |
| `splitsteam stop` | end it |
| `splitsteam doctor` | check that everything is ready |
| `splitsteam logs p1` | show a log: `p1`, `p2`, `broker` or `install` |
| `splitsteam rollback` | go back to the previous version |

Settings go in `~/.config/splitsteam/config`. All are optional:

    # or top-bottom
    layout=side-by-side
    # What each player's games run at. Without these, their half of the screen
    # at its full resolution and refresh rate. Lower is faster.
    width=1280
    height=1440
    refresh=60

## Security

The containers keep the players apart. They are **not** a security boundary:
Steam's own sandbox needs protections turned off that would make them one. Only
run software you would also run directly on your PC.

## License

[GPL-3.0](LICENSE). Not affiliated with Valve. Steam is a trademark of Valve
Corporation.
