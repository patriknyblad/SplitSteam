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
- While the menu is open, nothing that you do on the controller reaches a game. For Steam and the game, the controller
  stays connected, and nobody touches it. Many games never notice that a controller came back.
- A finger on a touchpad doesn't move the PC's pointer.
- Several Steam Controllers on one puck can go to different players.

## Steps

1. **A test with PlayStation controllers.** Built, and off. `gyro=yes`, or "Gyro and touchpads" in Settings on the join screen,
   turns it on. It answers whether Steam in a container finds and uses a raw file.
2. **The full version for PlayStation controllers:** the menu, and the PC's pointer. Built. Once it was tried, it's always on.
3. **The Steam Controller.** Built, and always on. Nobody has tried it with a real one.

## How it works

- **The broker** already knows the raw file of a controller, to hide it from the PC's Steam. It puts a file for it into the
  player's folder, next to the normal ones. When the controller moves, programs that have it open lose it. Linux can do that
  since 6.12.
- **When the menu opens,** each controller rests. A program can keep a normal file for itself, as the menu does, but not
  a raw one. So a small library of ours (`container/quiet-controllers.c`) is loaded into Steam and all that it starts. While the
  menu is open, it changes what they read from a raw file: no button, no finger, sticks in the middle, no motion. The
  clock and the battery in there go on, or Steam would think that the controller is gone.
- **If that isn't possible, the raw file goes away.** The broker looks at each program that has it open. If our library isn't
  in there, or doesn't know the controller, it takes the file away until the menu closes. The normal file stays, and Steam
  changes to that one within a second. A game may lose the controller then.
- **When the menu closes after that,** the normal file goes away, and the raw one comes back. The normal one follows 1.5 seconds later. Steam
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

This is Valve's controller of 2026, with the puck, a cable or Bluetooth. Everything that we know about it is from the code of Linux
and SDL, and the device list of one PC.

- **It only has its raw file.** Linux has a normal one for it since 7.3, but only while no program has the raw one open,
  and Steam always has. That one also doesn't know all the formats that the controller can send. So the broker, the join screen, the
  menu and the button combinations read the raw file themselves, and older Linux versions work too.
- **So the setting `gyro` doesn't count for it.** Its player always gets the raw file.
- **The menu reads the same raw file as Steam.** If the library can't do its work, and before the start, the file is called
  `silent-hidrawN`. Steam doesn't look for that, and has no controller then.
- **It's no mouse or keyboard during a session.** Without Steam, its touchpads move the PC's pointer. The broker takes that from
  the desktop as soon as it joins.
- **Each controller on a puck has a raw file of its own,** up to four. So they can go to different players. The
  files are there without a controller too. So we can't tell if one is off, and never show it as gone. When it's turned
  on again, it just works.
- **Only one over Bluetooth.** With more, Linux doesn't say which raw file belongs to which, and we don't guess.

## Out of scope

- Choosing what gyro and touchpads do. Steam Input does that, for each player and game
- The Steam Deck's own controls, and the Steam Controller of 2015
- The controller's speaker, microphone and headphone jack. See [sound](sound.md)

## Decisions

- **Steam gets the whole raw file,** and we don't translate gyro or touchpads ourselves. So all features work, also of
  controllers that we don't know.
- **The PC's Steam still loses the controller.** Two Steams that write to one controller would disturb each other.
- **We change what Steam reads, and don't make a copy of the controller.** A copy that we could silence would mean that the
  broker passes on everything that is pressed, which costs time, and also all that Steam sends. At first, the raw file was taken away in
  the menu. But then Megabonk lost the controller, and never took it back.
- **Off until it was tried on real hardware.** Then the setting goes away, or stays as a way out.

## Open questions

- Does Steam use the raw file in a container? A test with SDL runs in CI, but that isn't Steam.
- Does Steam keep our library loaded in all its parts, and in games through Proton?
- Games with their own support for the PS5 controller read the raw file directly. Does that work through Proton here?
