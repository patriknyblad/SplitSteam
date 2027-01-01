# Run anywhere

**Goal:** SplitSteam runs on any Linux PC with a good enough graphics card. The PC needs no Steam, no KDE and
no particular Linux. What SplitSteam needs, it brings along in its containers.

## Behaviour

- The same one-liner installs it everywhere. It checks what the PC *can do*, and not what it's called.
- **Without Steam on the PC,** everything works. Each player's Steam is in their container anyway. The
  installer doesn't talk about a Steam library, and adds SplitSteam to the PC's menu of programs.
- **With Steam on the PC,** it's as now: an entry in the library, and the PC's games for all players
  without copies. That's an extra, and never needed.
- **On any desktop,** SplitSteam is one window that fills the screen, with all players in it.
- **Without a desktop,** as on a small system that only starts one program, it uses the screen itself.
- If something is missing, it says what, and what that would be good for.

## What the PC must have

This is all that we want to ask for in the end:

| | Why it can't be in a container |
|---|---|
| **A recent Linux kernel,** with user namespaces, overlayfs and uinput | Containers use the PC's kernel |
| **The graphics driver's kernel part** | It belongs to the kernel. Nvidia's [other half](graphics-cards.md) must fit it exactly |
| **Podman** | Something has to start the containers |
| **A small service as root:** the broker | Only root may hand out controllers. Something has to start it with the PC |
| **Permission once,** to install the above | |

## What we still take from the PC

| | Now | Then |
|---|---|---|
| **Windows** | KDE's KWin on the desktop, and in Game Mode the PC's `kwin_wayland` inside Game Mode | One KWin in our image, everywhere |
| **The screen's size** | `kscreen-doctor`, from KDE | That KWin knows it |
| **Placing windows** | `busctl`, from systemd | Inside the container |
| **No screen saver** | `kde-inhibit`, from KDE | The window asks for it, in the way that all desktops know |
| **Starting the broker** | systemd | systemd, or what the system has instead |
| **Logs** | journalctl | Our own files, if there is no systemd |
| **Python and Bash** | The PC's | Stay, as long as nearly every system has them. In a container later, if not |
| **Steam** | Only for extras | The same |
| **Sound** | PipeWire | PipeWire. Others when somebody needs them |
| **The check for "Bazzite" or "SteamOS"** | In the installer | A check for each thing above |

SplitSteam's own code already copes with a PC without Steam: it finds no games and no shortcuts, and goes on.
What's left is the installer's wording, the entry in the menu, and trying it.

## A KWin of our own

    the PC's desktop, Game Mode, or the bare screen
      └─ one window: KWin, in a container
           ├─ the join screen and menu
           └─ each player: Gamescope, in a container of their own

It's one way to show the players instead of two, and the same version of KWin for everyone. It's the
default. The PC's KWin stays as a way back for now, and goes away when nobody needs it for a release.

- For one entry in Steam, the way back is `--kwin pc` after `play`, in the launch options.
- The join screen says at the top right which one is used, until the PC's is gone.
- If ours doesn't start, SplitSteam says so, and uses the PC's.
- It closes when SplitSteam ends, also after a crash, so no empty window stays in front.
- On the desktop it fills the screen, and takes the size and the scale from there.

- **Which window is whose:** we go by process numbers. KWin's container shares the PC's list of processes, so
  it sees the same numbers as the PC's KWin. The players' containers don't.
- **Game Mode only shows the window of the game that runs.** It looks for the program that Steam started, and
  that isn't Podman's container. So we put the game's number on the window.
- **Priority:** the PC's KWin may ask for a higher priority than other programs. In a container it can't.
- **Speed:** every picture goes through one more program. In Game Mode that was fine before. With
  ours, nobody noticed a difference on a Steam Deck. We have no measurements yet.
- **The mouse:** if a game captures the mouse, KWin keeps it in that player's window, but doesn't tell the desktop.
  The cursor that you see then goes on without it, and clicks go to the wrong player. That has to be fixed before we
  rely on mice. Controllers don't go through KWin.
- **Size:** KWin and what it needs make the download about 150 MB larger, once. A smaller window manager
  would be about 1 MB, but we'd have to write the placing of windows again, and maintain it.
- **The bare screen:** KWin normally asks the system's login service for the screen. We don't know yet if
  that works from a container. Otherwise, a small helper on the PC, or Gamescope, has to open it.

## Podman

Systems like Batocera don't have it. There are [builds without any
dependencies](https://github.com/mgoltzsche/podman-static), for x86 and ARM. Running it without root still needs two
small programs of the system, `newuidmap` and `newgidmap`, which have to be owned by root.

- If the PC has Podman, we use that.
- On normal Linux systems, the installer asks to install the system's own package, as on Bazzite.
- Only where there is no package, we bring it. Then we also have to update it, so that's the last step.

## The broker

It stays outside the containers that users control. Root must never run a file that the user can write, and the
user can write to all our images. A broker in a container would need an image that belongs to root.

## Systems, and what they teach us

| | Why |
|---|---|
| **Bazzite and SteamOS** | Work now. All steps are tried here first |
| **Fedora, Arch and CachyOS with KDE** | Only the installer's check is in the way |
| **Any of them with GNOME** | Shows if our own KWin really replaces the PC's |
| **Ubuntu or Mint** | Other packages, and stricter rules about containers |
| **Batocera** | No desktop, no Podman, and as far as we know no systemd, with everything run as root. If it works there, it works anywhere |
| **[ARM](arm.md)** | The same again with another player image |

### Batocera

It can [already run Steam](https://wiki.batocera.org/systems:steam?do=export_pdf&rev=1721959284) on a PC, one at a time.
SplitSteam would bring several at once. It's an entry in Batocera's menu, and everything is in the folder
that its updates keep. Its menu must let go of the controllers, as the PC's Steam does now. And because Steam
doesn't run as root, we need a user of our own there.

## Steps

Each one is useful by itself, also on Bazzite.

1. **A KWin of our own,** in the image, first in Game Mode and then on the desktop.
2. **No Steam needed:** the installer, and an entry in the menu of programs.
3. **Check for abilities, not names.** Systems that nobody has tried are allowed after a clear warning.
4. **The bare screen,** and a broker without systemd.
5. **Podman brought along,** and Batocera.

## Out of scope

- Windows and macOS. See [what it won't do](../product.md#what-it-wont-do) and [Macs](apple-silicon.md)
- Anything but Steam in the players' containers. Other programs start from there, as non-Steam games

## Decisions

- **Need less, instead of special cases.** What differs between systems is in one place: how to start the
  broker, where files go, and who else reads the controllers.
- **KWin is next to the players' containers, and they aren't inside of it.** One container around everything would
  need a second Podman in there, and Steam has its own sandbox too. Layers, drives and controllers would all have to
  get through one more level, for nothing that we need now.
- **KWin, and not a smaller window manager.** We know it, it works, and our script for it is tested.
- **The PC's Steam is an extra.** Nothing may depend on it.
- **Supported means tried.** It may run anywhere, but we only promise what somebody has tested.

## Open questions

- Does a busy PC make our KWin stutter, because it has no higher priority?

- Is our own KWin as fast and smooth on a desktop?
- Do we pay with more delay between the controller and the picture?
- How do we find out about problems on systems that none of us has?
