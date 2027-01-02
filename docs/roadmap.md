# Roadmap

What is done and what is next. The specs in [specs/](specs/) say how each feature should behave,
[TESTING.md](TESTING.md) has the results on real hardware, and the
[releases](https://github.com/patriknyblad/splitsteam/releases) what changed in each version.

## Done

| Milestone | Version |
|---|---|
| Install, update, repair and go back with one line | 0.1.0 |
| Each controller reaches only its own player, with virtual pads and a LAN between players | 0.1.3 |
| Game Mode, from start to end with only controllers | 0.1.4 |
| The entry in the Steam library | 0.1.6 |
| The join screen, and updates from it | 0.1.7, 0.1.8 |
| SteamOS on a Steam Deck, experimental | 0.1.9 |
| The big files on another drive, and the PC's non-Steam games and emulators | 0.1.10 |
| Up to eight screens and sixteen controllers, and the shape of the picture | 0.2.0 |
| The PC's games without copies, and Storage | 0.3.0 |
| Uninstalling leaves nothing behind | 0.4.0 |
| An icon, and pictures in the Steam library | 0.5.0 |
| Force quit with a controller, and restarting one player | 0.6.0 |
| The menu while you play, and a live resolution | 0.7.0, 0.7.1 |
| Every controller uses the join screen, and deleting whole lists under Storage | 0.8.0 |

## Next

Now it's about running on as many PCs as possible, so whatever keeps somebody from using SplitSteam
comes first. The graphics card does that for more people than their Linux.

### 1. Any Linux PC

Steps 1 to 3 of [run anywhere](specs/run-anywhere.md): a KWin of our own, no Steam needed on the PC, and an
installer that checks what a PC can do instead of its name. All of that is built. What is left is trying it on
other systems, which the portable drive makes easy.

**Done when** two screens run on a PC with GNOME, without Steam and without KDE, and on Ubuntu, Fedora and Arch.

Step 5, **our own Podman,** is built too, for PCs that have none. What is left of it is one file with everything in it.

### 2. A portable drive, by hand

Step 1 of [portable drive](specs/portable-drive.md): both versions of Bazzite on an external drive, with
a shared home folder. The [guide](PORTABLE.md) for it is written, and has to be tried. It starts with only the AMD version. Then we can also test
other PCs and graphics cards without touching what is on them.

**Done when** the same players went on where they left off on a PC with AMD and on one with Nvidia, and both
PCs started as before afterwards.

### 3. Nvidia graphics

The driver comes from the PC, and not from the player image. See
[graphics cards](specs/graphics-cards.md). First on our RTX 3080, and then on a GTX 1080 or 1080 Ti.

**Done when** two screens run on the RTX 3080, in Desktop Mode, and still do after an update of Bazzite, and
we know whether the older cards work too.

### 4. Intel graphics

Two packages in the player image, and a check in the installer. See
[graphics cards](specs/graphics-cards.md).

**Done when** somebody with an Intel Arc card has played with two screens.

### 5. The image for a portable drive

One [image](specs/portable-drive.md) with both systems and SplitSteam in it, for as much hardware as
possible.

**Done when** somebody else has written it to a drive, and it has started on PCs with AMD, Intel and
Nvidia graphics.

### 6. Without a desktop

Step 4 of [run anywhere](specs/run-anywhere.md): SplitSteam opens the screen itself, and the controller service
starts without systemd. Then small systems can run it too.

**Done when** two screens run on a PC that starts only SplitSteam.

### 7. ARM

[ARM computers](specs/arm.md): another player image, with what Steam needs to run games made for x86.

**Done when** two screens run on a Linux PC or handheld with an ARM processor.

### 8. A test for keyboard and mouse

A small test, before we build the rest: does a mouse that we pass to a player's Gamescope feel
right in a fast game? See [keyboard and mouse](specs/keyboard-and-mouse.md).

**Done when** we know whether aiming is as good as without SplitSteam, and whether two mice can
be used at once. If not, we stop here and write down why.

### 9. Keyboards and mice

**Done when** one player with a keyboard and mouse and another with a controller play at the same
time, and neither the PC nor the other player reacts to the wrong one. The
[button combinations](specs/button-combinations.md) work on the keyboard.

### 10. Headphones and microphones

[Sound](specs/sound.md) and [microphones](specs/microphones.md).

**Done when** two players each hear only their own game in their own headset, one of them
Bluetooth, and can change that from the menu while they play. Voice chat hears only the right person.

### To explore: Batocera

Step 6 of [run anywhere](specs/run-anywhere.md): no desktop, no systemd, and our own Podman.

### To explore: a Mac

The first two steps in [Macs with Apple Silicon](specs/apple-silicon.md). We have a Mac to try it on.
They tell if it's worth building. Nothing else waits for it.

### To explore: Android, with DroidDeck

The steps in [Android, with DroidDeck](specs/droiddeck.md). We have an AYN Thor to try it on. The first two show if two
Steams can run at once there. Nothing else waits for it.

## Before version 1.0

- No open tests in [TESTING.md](TESTING.md) for deleting, uninstalling and emulator saves, because
  mistakes there can't be undone.
- Sleep and wake during a session works, or we prevent it.
- A controller that loses its connection comes back, also on the Steam Deck, where one didn't.
- Three or more screens with as many controllers, tried on real hardware.
- Somebody else has installed it on their own PC.

## Later, maybe

- **HDR.** Nobody has looked into it.
- **Remember controllers.** The player on each screen is remembered, but not who holds which
  controller. Joining takes one press, so this only helps if people always use the same one.
- **Turn off Steam Input by ourselves** for the entry in the PC's Steam. Now the user has to.
- **[Gyro, touchpads and the Steam Controller](specs/gyro-and-touchpads.md).** A first test with PlayStation controllers is
  built, and off. What we learn from it decides the rest.
- **The Steam Deck's own controls** as one of the controllers.

- **A friend's installed games** on the portable drive, only to read.

## Open questions

- How much delay do the extra layers of windows add? Never measured.
- Can Steam Input be turned off for one entry from a script?
- Does a Steam Deck in Game Mode go to sleep while people play with external controllers?
