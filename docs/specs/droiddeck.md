# Android, with DroidDeck

**Goal:** several players on one Android handheld that's connected to a TV, without root. Each has their own
Steam, as on a PC.

[DroidDeck](https://gitlab.com/droiddeck/DroidDeck) is a free Android app that runs Valve's Steam for ARM in Big
Picture. It already solves the hard parts of Android: graphics, sound, controllers, and games made for x86.
SplitSteam runs inside it, and adds what DroidDeck doesn't have: more than one Steam at once.

This is an exploration. Each step decides if the next one is worth it. What is said here about DroidDeck comes from the source code
and documents of version 0.9.2 (31 December 2026). None of it has been run by us. The project changes every
day. What we concluded ourselves is marked with *we think*.

## How DroidDeck works

| | |
|---|---|
| **Linux** | A folder with Ubuntu for ARM, in the app's own storage. It isn't a container, and has no systemd |
| **How programs see it** | A library is loaded into each program (`tools/nativeguest`). It turns `/usr/bin` into the real place in Android, and can show any other folder there too. It also answers the system calls that Android forbids |
| **Steam** | Valve's Steam for ARM, downloaded from Valve. FEX translates only the games from x86 to ARM, and Proton does the Windows part. The whole x86 Steam in FEX is an option |
| **Picture** | Steam → Gamescope → a Wayland server in the app → Android |
| **Graphics driver** | Mesa's driver for Adreno, in DroidDeck's Linux |
| **Controllers** | The app writes each one into a file of shared memory. Another library shows them to programs as Xbox 360 controllers. Up to ten |
| **Steam's virtual controllers** | `/dev/uinput` is imitated by the same library. They are files too, next to the real ones |
| **Sound** | PulseAudio, started by the app |
| **Licence** | GPL-3.0, as ours |

## Why not Podman on Android

Podman without root needs *user namespaces*. Android's kernel doesn't have them, and DroidDeck's developers
[measured that](https://gitlab.com/droiddeck/DroidDeck/-/blob/0.9.2/docs/phantom-processes.md) on an AYN Thor. Podman in a
package of our own doesn't change that, because it's the kernel that says no. What else there is:

| | What it takes | |
|---|---|---|
| **DroidDeck's own sandbox** | Nothing | **We start with this** |
| **Real containers, as root** | A rooted handheld, and a kernel with PID and IPC namespaces, which many lack. | Maybe later |
| **Podman in a virtual machine** | Nothing, or a newer Android | No. We found none that gives games the graphics chip |

## A container without Podman

DroidDeck has a replacement for the sandbox that Flatpak normally uses (`droiddeck-bwrap`). You tell it which folders
a program should see and where, and the app starts it with exactly these. That's most of what we use Podman for:

| A player needs | Podman | DroidDeck's sandbox |
|---|---|---|
| Their own home, `/tmp`, `/run` and `/dev/shm` | Yes | Yes |
| Their own controllers in `/dev/input` | Yes | Yes |
| Their own system bus | Yes | Yes, as a folder |
| Everything stops when the container stops | Yes | No. Only the first program is stopped |
| Their own network | Yes | **No.** All players share one |
| Not seeing the other players' programs | Yes | No |
| The PC's games in layers, and files that can't be changed | Yes | No |

So SplitSteam keeps working with "a container for each player", and a small part decides who makes it: Podman
on a PC, or DroidDeck here. Join screen, menu, tiles and storage don't notice the difference.

It keeps players apart as roommates, which is [what we promise](../product.md#what-it-wont-do). A program that looks for
the others finds them, but nothing gets there by accident.

### What the sandbox doesn't do

- **Network.** Steam on Linux listens for its games on a fixed port, 57343. With two Steams, the second one may not start,
  or its games talk to the first player's Steam. A small library of ours gives each player an address of their own
  inside the handheld: what goes to `127.0.0.1` goes to `127.0.0.2` for p2, and so on. DroidDeck loads libraries in the same way, also for x86
  games. This is the riskiest part, so it comes first.
- **Stopping.** Each program of a player has `SPLITSTEAM_PLAYER` in its environment. That's how we find and stop all
  of them, the same way as the broker finds the owner of a controller.
- **A LAN between players.** Players on one address may not find each other. To be tried, with a game that lets you enter an address.

## Controllers

On a PC, the broker moves device files between folders. Here we need no root for that, and it gets simpler:

1. The app writes each controller to its own file, with a number from 0 to 9.
2. Each player has a folder of their own for controllers (`FAKE_EVDEV_DIR`). Steam's virtual controllers land in there too, so
   they never reach somebody else.
3. A small program of ours, the **relay**, reads all controllers, and writes each one only into the folder of the player
   who has it. It's what the broker is on a PC.

- **Choosing and moving** works at any time, also in the middle of a game, because only the relay has to know.
- **The menu:** the relay stops passing on a controller while it's in the menu. We need that, because DroidDeck's
  controllers can't be reserved for one program (`EVIOCGRAB` does nothing there).
- **Vibration:** programs tell the app the controller's number. So a controller keeps its number in the player's folder.
- **Lost and back again:** the app gives a returning controller the first free number. If two were lost, they can come back
  swapped. Then the menu helps.
- **The Steam Deck controller** that DroidDeck also imitates is off for players, because it belongs to only one Steam.
- **The handheld's own buttons** are one of the controllers.

## Picture

    the TV, or the handheld's screen
      └─ DroidDeck's Wayland server, in the app
           └─ KWin, which fills the screen
                ├─ the join screen and menu
                └─ each player: Gamescope, in their sandbox

- KWin comes with DroidDeck's optional desktop, as a download, with their changes for Android. It draws with the graphics chip. We use
  the program and our script, not the desktop.
- DroidDeck normally passes on a game's picture without copying it. With KWin in between, it's drawn once more.
  How much that costs has to be measured.

## Limits of Android

- **Processes.** Android stops programs when there are more than 32 in the background. DroidDeck has a way around it that works on
  the AYN Thor: 26 count with Steam idle, and 29 with a game. A second Steam would
  go over that. Either its start goes the same way, or the limit must be turned off: since Android 14 in the developer options, and on
  Android 13, as on the Thor, with a command from a computer.
- **Memory.** One demanding game can already be too much for a handheld with 12 GB. *We think* that 12 GB is enough for two
  light games, and that 16 GB is better. 8 GB isn't enough.
- **Heat.** Two games heat up a handheld more than one, and then it slows down. So we measure for half an hour.
- **Another app in front.** Android may pause or end DroidDeck then, with all players in it.

## Behaviour

- You start SplitSteam in DroidDeck's desktop at first. An entry in its library would be nicer.
- The join screen, the tiles and the menu are the same as on a PC.
- It's for a TV. On the handheld's own screen it works too, but the tiles are tiny.
- **Two players at first.** More only if the measurements allow it.
- Before the start, it checks the memory and the process limit, and says what that is enough for.
- DroidDeck's own Steam can't run at the same time. SplitSteam asks before it closes that, and never touches its games or its login.
- **Uninstalling DroidDeck deletes all players,** because Android removes everything that an app has. SplitSteam
  says that when it's installed, and the guide does too.

## Storage

- Every player downloads their own games, so the same game for two players takes twice the space. Android has neither layers
  nor links that could prevent it. That breaks our principle "light on the drive", and for two players it's acceptable.
- Two Steams must never write into one library. So we don't simply show both the same folder.
- The [storage pages](storage.md) work as now. There are no games of a PC, so nothing says "Also on this PC".

## What has to change in SplitSteam

- **One place that makes containers:** start, is it running, run something in there, stop, remove. Now `podman` is called in many places.
  This is also useful [on a PC](run-anywhere.md#podman).
- **The relay,** and the join screen reading controllers from there.
- **The library for network addresses.**
- **A player's start,** with DroidDeck's Steam, FEX and Proton instead of those in our image. *We think* their own start script can do it
  in each sandbox, because it takes its folders from the environment.
- **Power menu:** "Shut down" and "Switch to Desktop" only end that player's Steam.
- **The installer** recognises DroidDeck by what is there. It needs no root, and asks before it adds a package.
- **No player image for ARM.** That's why this doesn't have to wait for [ARM](arm.md).

*We think* that DroidDeck needs no changes for this. If it does, we suggest them there, and keep no version of our own.

## Steps

On our AYN Thor, with a TV, two controllers and two Steam accounts. Steps 1 to 4 need no finished SplitSteam, only
commands.

1. **What the Thor can do:** its memory, and what its kernel has. Five minutes with a USB cable. It also says if real
   containers would be possible with root.
2. **Two Steams at once,** each in a sandbox, logged in to different accounts, without our library for the network. Then we know
   what goes wrong. After that, with it.
3. **Measure** for half an hour with the same light game in both: memory, processes, speed and heat.
4. **Two controllers** through the relay. Nothing may reach the other player, also after one reconnects.
5. **Side by side,** with KWin and our script.
6. Only then: one place for containers, the installer, and a guide.

**Stop if**

- two Steams can't run at once without changing Steam,
- two light games stay below 30 pictures per second, or Android ends one within half an hour,
- or the process limit can only be solved with a computer each time the handheld starts.

## Out of scope

- Android without DroidDeck. We'd have to build the same again
- Phones and tablets that DroidDeck doesn't support well. That means a Snapdragon with Adreno 725 or newer
- Android games in a tile
- One player on each of the Thor's two screens. A nice idea for later

## Decisions

- **Inside DroidDeck.** It solves Android for us, and gets better every day.
- **As close to our containers as Android allows.** Each player has a sandbox with the same folders as on a PC, and only the part that makes it differs.
- **Without root.** Hardly anybody has a rooted handheld. If step 1 shows that the Thor's kernel could do it, real containers can become a
  third way to make one.
- **Our own relay, and not a fixed list of controllers.** DroidDeck reads that list only when a program starts, so nobody
  could change screens or join later.
- **Not two copies of the app side by side.** Android gives controllers to the window that's in front, so only one person could
  play.

## Open questions

- Does Steam use other fixed ports or names that two of them would fight over?
- Does every program of a game load our library, also Proton's?
- Can the second Steam's programs get around the process limit in the same way as the first's?
- Is the relay fast enough in Python?
- How much does KWin cost on this chip?
- Would DroidDeck's developers want several players in the app itself? Then our join screen and rules could be a part of
  it, which may be better for everyone.
