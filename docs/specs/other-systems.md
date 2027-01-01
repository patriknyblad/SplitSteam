# Other systems, such as Batocera

**Goal:** SplitSteam asks so little of the system that it can run on more than Bazzite and SteamOS.
Batocera is the first one to explore.

## What SplitSteam needs from a system

| | Now | Could become |
|---|---|---|
| **Containers** | Podman, without root | The same. This can't be left out |
| **Windows** | KDE's KWin on the desktop. In Game Mode, a KWin that we start ourselves | Always one of our own, from the player image |
| **The screen's size** | From KDE | From that KWin, or from the system's own display |
| **The broker** | A systemd service | The same file, started in the way that the system has |
| **No screen saver** | From KDE | The system's way, or none if it has no screen saver |
| **Graphics** | Mesa in the image, or [Nvidia's driver](graphics-cards.md) from the PC | The same |
| **Sound** | PipeWire | The same |

**A KWin of our own, from the image, is the key.** Then a system needs no KDE, and we have one way to
place windows and not two. Everything moves inside one window or fills the screen.

## Batocera

Batocera turns a PC into a console for emulators, and starts from a USB drive on almost any PC. Its people
already sit on a couch with several controllers.

It can [already run Steam](https://wiki.batocera.org/systems:steam?do=export_pdf&rev=1721959284) on a normal PC,
as one Steam on one screen. So SplitSteam doesn't bring Steam there. It brings **several at once**, each with
its own controllers.

### Behaviour

- SplitSteam is an entry in Batocera's menu, next to the other systems. Start it with a controller.
- The join screen and everything after it are the same as everywhere.
- When all have closed Steam, you're back in Batocera's menu, and it has its controllers again.
- It's installed with our one-liner, and everything stays in Batocera's own folder for user data, so that an
  update of Batocera doesn't remove it.
- Uninstalling removes everything, as always.

### What's different there

- **No Podman.** There is a [collection by others](https://github.com/uureel/batocera-cli) that adds it. We
  can't depend on that without knowing how it's maintained. Otherwise we'd have to bring Podman ourselves.
- **No KDE.** It has another window manager, or the older X11. So a KWin of our own is needed first.
- **No systemd, as far as we know,** and it's normal there that everything runs as root. Our rule that only
  the broker is root needs a user of our own, and Steam refuses to run as root anyway.
- **Its menu reads the controllers too.** The broker takes them away from Steam on the PC. Here it has to be
  Batocera's menu.
- **The drive** needs a file system that can have layers and Linux permissions.

### The other way around

Most of what people like about Batocera also works without it: on Bazzite, every player can already start
[the PC's emulators](pc-games.md), each with their own saves. A nice menu for emulators, added to Steam once,
shows up for everybody. That's far less work than porting SplitSteam, so try it first.

## Steps

1. Try an emulator menu such as ES-DE as a non-Steam game on Bazzite, with two players.
2. Use a KWin from the player image, on Bazzite. It's useful by itself, and hardware tests show if
   it costs speed.
3. On Batocera, by hand: does Podman run without root, with our image and a game?
4. Only then: the installer and the entry in its menu.

**Stop if** we'd have to maintain Podman for Batocera ourselves, or if its updates keep breaking it.

## Out of scope

- Changing Batocera, or making a version of it
- Batocera's own emulators on several screens. They belong to its menu, not to Steam
- Systems where nobody of us or the users tests

## Decisions

- **One SplitSteam for all systems.** What differs is in one place for each system: how to start the broker,
  where files go, and who else reads the controllers.
- **Need less, and don't add special cases.** Each step above makes it simpler on Bazzite too.

## Open questions

- Is a KWin of our own as fast and as smooth on the desktop as the one that's already there?
- Would people with Batocera use this, or is what they want already in Bazzite?
