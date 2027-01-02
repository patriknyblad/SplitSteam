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
| **Starting the broker** | systemd | systemd, or what the system has instead |
| **Logs** | journalctl | Our own files, if there is no systemd |
| **Python and Bash** | The PC's | Stay, as long as nearly every system has them. In a container later, if not |
| **Steam** | Only for extras | The same |
| **Sound** | PipeWire | PipeWire. Others when somebody needs them |

Without Steam on the PC, SplitSteam finds no games and no shortcuts, and goes on.

## What Bazzite does for us

Other systems may not, so the installer takes care of it:

- **`/dev/uinput`:** the players' Steam makes its controllers there. The PC's user may only write to it because
  of a rule in Steam's package. If it's missing, we add the same rule in `/etc/udev/rules.d`.
- **User IDs for containers:** nearly every system gives them to a new user. If not, the installer shows the command.
- **Sandboxes in containers:** Steam needs them for each game, and systems such as Ubuntu limit them. The
  installer tries it, and warns.
- **Where games are:** Steam's folder is different with Debian's package, Flatpak and Snap, and drives are in other
  places. We look in all of these. For anything else there is the setting [`folders`](pc-games.md#which-folders).

## A KWin of our own

    the PC's desktop, Game Mode, or the bare screen
      └─ one window: KWin, in a container
           ├─ the join screen and menu
           └─ each player: Gamescope, in a container of their own

It's the only way to show the players, with the same version of KWin for everyone. Nothing of the PC's
KDE is used.

- **The screen's size** comes from the desktop, over Wayland. With more than one screen, the desktop chooses
  where our KWin goes.
- **No screen saver:** we ask the desktop for that over D-Bus, in the way that KDE and GNOME both know. It ends
  with our connection, also after a crash. In Game Mode, that is up to Steam.
- If it doesn't start, SplitSteam says so and ends. `splitsteam logs kwin` has the details.
- It closes when SplitSteam ends, also after a crash, so no empty window stays in front.
- **Steam sees when it ends.** It waits for everything that a game started. Podman keeps one process for as long as
  the PC is on, so systemd starts that one. What is left anyway is named in `splitsteam logs play`.
- On the desktop it fills the screen, and takes the size and the scale from there.

- **Which window is whose:** we go by process numbers. KWin's container shares the PC's list of processes, so
  it sees the same numbers as SplitSteam. The players' containers don't.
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

If the PC has Podman 4.3 or newer, we use that. Our options were tried with 4.9, which Ubuntu 24.04 has, and with 6.1.

**Now,** the installer asks to install the system's own package if it's missing. It knows rpm-ostree, dnf, apt,
pacman and zypper.

**Then,** we bring our own, and need no package manager at all. There are [builds without any
dependencies](https://github.com/mgoltzsche/podman-static), for x86 and ARM. We tried one, version 6.1.2, without the system's
Podman and as an ordinary user. Everything that we use works: our user IDs, sandboxes in the container, layers,
the players' network, and a second storage folder. It's 72 MB, and 29 MB to download.

- It's in our own folder, and only SplitSteam uses it. It has its own storage for images, so it never mixes with a
  Podman that comes later. Uninstalling removes all of it.
- The user runs it, never root. So it can be where the user can write.
- **What the PC still needs:** cgroups v2, which Podman 6 insists on and all current systems have. `newuidmap` and `newgidmap`,
  which must belong to root. `nft` for the players' network. Nearly every system has these. If not, we say what is
  missing.
- **Ubuntu** only allows sandboxes to programs that it knows. Ours needs a rule in `/etc/apparmor.d`, which root adds
  with the broker.
- **Updates:** it comes with our releases, with a fixed version and checksum. When Podman fixes a security problem, we have to
  release too.
- On [Android](droiddeck.md#why-not-podman-on-android) it doesn't help, because the kernel there has no user namespaces.

### The setting `podman`

| | |
|---|---|
| `podman=auto` | The default. The PC's Podman if it's 4.3 or newer, and ours otherwise |
| `podman=own` | Always ours, also if the PC has one |

It's for trying ours on a PC that has both, and a way out if a system update breaks the PC's. So
it must work without the PC's Podman.

- The installer reads it, and downloads our Podman if it's needed. After changing it, run the installer
  again. Until then, SplitSteam says so and doesn't start.
- Ours has its own storage, so the player image is downloaded again. The installer says how large that is, and asks.
- The players, with their games and saves, stay where they are. Both can use them.
- After changing it, the installer offers to remove the image from the storage that isn't used any more. It
  never removes the PC's Podman.
- `splitsteam doctor` says which one is used, and its version.

If ours turns out to be more reliable, it can become the default, as our own KWin did.

### One file with everything

For a PC without internet, or to keep: one file with the installer, SplitSteam, Podman and the player image. It behaves
as the normal installer, and downloads nothing. Steam itself still needs the internet to log in and to update.

- It's an extra download in each release. The one-liner stays the normal way, because its updates are much
  smaller.
- GitHub allows at most 2 GB for each file. If the image is larger, it comes in parts.
- Root is asked for the same things as now: the broker, its service and its rules.

## The broker

It stays outside the containers that users control. Root must never run a file that the user can write, and the
user can write to all our images. A broker in a container would need an image that belongs to root.

## Systems, and what they teach us

| | Why |
|---|---|
| **Bazzite and SteamOS** | Work now. All steps are tried here first |
| **Fedora, Arch and CachyOS** | Close to Bazzite |
| **Any of them with GNOME** | Shows if we really need nothing of KDE. |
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

1. **A KWin of our own,** in the image, in Game Mode and on the desktop. Built, and works.
2. **No Steam needed:** the installer, and an entry in the menu of programs. Built.
3. **Check for abilities, not names.** Built.
4. **The bare screen,** and a broker without systemd.
5. **Podman brought along,** and then one file with everything.
6. **Batocera.**

## Out of scope

- Windows and macOS. See [what it won't do](../product.md#what-it-wont-do) and [Macs](apple-silicon.md)
- Anything but Steam in the players' containers. Other programs start from there, as non-Steam games

## Decisions

- **Need less, instead of special cases.** What differs between systems is in one place: how to start the
  broker, where files go, and who else reads the controllers.
- **KWin is next to the players' containers, and they aren't inside of it.** One container around everything would
  need a second Podman in there, and Steam has its own sandbox too. Layers, drives and controllers would all have to
  get through one more level, for nothing that we need now.
- **The PC's Podman if it has one, and ours otherwise.** So nobody has to install a package, and nobody has two without a
  reason.
- **KWin, and not a smaller window manager.** We know it, it works, and our script for it is tested.
- **The PC's Steam is an extra.** Nothing may depend on it.
- **Built for Bazzite and SteamOS, and should run on others.** We say that once, and the installer doesn't keep
  track of who has tested what.

## Open questions

- How does SELinux on Bazzite and Fedora treat a Podman that isn't the system's? `podman=own` on our Bazzite PC will tell.

- Does a busy PC make our KWin stutter, because it has no higher priority?

- Is our own KWin as fast and smooth on a desktop?
- Do we pay with more delay between the controller and the picture?
- How do we find out about problems on systems that none of us has?
