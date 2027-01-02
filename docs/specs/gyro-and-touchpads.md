# Gyro and touchpads

**Goal:** everything on a PS4, PS5 or Steam Controller works for its player, as it does without SplitSteam: gyro, touchpads,
haptics, lights, back buttons and the PS5's triggers.

Steam gets all of this from the controller's raw file, `hidraw`. The normal files for games only have buttons, sticks
and simple vibration. So each player gets the raw file of their own controllers too.

## Behaviour

- Steam in a container shows the controller as what it is, with its gyro and touchpads in the controller settings.
- A raw file reaches only the player who has the controller, exactly as the [normal files](controllers.md#behaviour). Neither
  other players nor the PC's own Steam can read it.
- Joining, the menu, changing player and reconnecting work as for any other controller.
- While the menu is open, nothing that you do on the controller reaches a game.
- A finger on a touchpad doesn't move the PC's pointer.
- Several Steam Controllers on one puck can go to different players.

## Steps

1. **A test with PlayStation controllers.** Built, and off. `gyro=yes`, or "Gyro and touchpads" in Settings on the join screen,
   turns it on. It answers whether Steam in a container finds and uses a raw file.
2. **The full version for PlayStation controllers:** the menu, and the PC's pointer. Built. Once it was tried, it's always on.
3. **The Steam Controller.**

## How it works

- **The broker** already knows the raw file of a controller, to hide it from the PC's Steam. It puts a file for it into the
  player's folder, next to the normal ones. When the controller moves, programs that have it open lose it. Linux can do that
  since 6.12.
- **When the menu opens,** the broker takes the raw files away from all players, and gives them back after it has closed. A
  program can keep a normal file for itself, as the menu does, but not a raw one. The normal file stays, and Steam
  changes to that one within a second. So it still has a controller, only without gyro and touchpads, and nobody presses anything on it.
- **When the menu closes,** the normal file goes away, and the raw one comes back. The normal one follows 1.5 seconds later. Steam
  ignores it then, because it already has the controller. The other way around, it would see two.
- **The PC's pointer:** a PlayStation controller's touchpad is a device of its own for Linux, and the desktop uses it as a
  mouse. The broker takes that from the desktop for the whole session.
- **Steam looks for raw files in `/dev`,** but our folder is the container's `/dev/input`. Only root in the container may
  write to `/dev`. So `raw-controllers.sh` runs there as that root, which is nobody special on the PC, and keeps links up
  to date.
- **No messages from udev reach a container.** Steam's library for controllers, SDL, can watch `/dev` instead.
  `SDL_HIDAPI_UDEV=0` tells it to.
- **SDL's list of raw files comes from `/sys/class/hidraw`,** and that would be the PC's, with every controller. If SDL can't
  open one of them, it never tries again, and ignores the normal file too. So that folder is empty in a container, and
  `raw-controllers.sh` puts in only what is there.

## The Steam Controller

What we found in the code of Linux and SDL. Nothing of it has been tried.

- Linux sees it as a gamepad since 7.3. Before that, it's only a mouse and a keyboard, so nobody can join with it.
- Linux takes its normal files away as long as a program has the raw file open. Steam always has. So the join screen, the
  menu and the button combinations have to read the raw file themselves. SDL's code shows what is in it.
- Its raw file belongs to a second device next to the first one. The broker looks only at the first, so it doesn't hide
  it from the PC's Steam yet.
- Each controller on a puck has a raw file of its own, up to four.
- Without Steam, its touchpads are the PC's mouse. That has to stop as soon as it joins.

## Out of scope

- Choosing what gyro and touchpads do. Steam Input does that, for each player and game
- The Steam Deck's own controls
- The controller's speaker, microphone and headphone jack. See [sound](sound.md)

## Decisions

- **Steam gets the whole raw file,** and we don't translate gyro or touchpads ourselves. So all features work, also of
  controllers that we don't know.
- **The PC's Steam still loses the controller.** Two Steams that write to one controller would disturb each other.
- **The raw file is taken away in the menu, and not replaced.** A copy of the controller that we could silence would mean that the
  broker passes on everything that is pressed, and knows what each kind of controller sends. If games lose the controller after the menu, we
  have to think again.
- **Off until it was tried on real hardware.** Then the setting goes away, or stays as a way out.

## Open questions

- Does Steam use the raw file in a container? A test with SDL runs in CI, but that isn't Steam.
- What does a game notice when Steam changes between the two files? For Steam, the controller goes away and comes back, both
  when the menu opens and when it closes. Steam may make a new virtual pad, and some games
  never notice that a controller came back.
- Games with their own support for the PS5 controller read the raw file directly. Does that work through Proton here?
