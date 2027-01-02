# Android, with DroidDeck

**Goal:** several players on one Android handheld that's connected to a TV, without root. Each has their own
Steam, as on a PC.

[DroidDeck](https://github.com/Droid-Deck/DroidDeck) is a free Android app that runs Valve's Steam for ARM in Big
Picture. It already solves the hard parts of Android: graphics, sound, controllers, and games made for x86.
SplitSteam would run inside it, and add what DroidDeck doesn't have: more than one Steam at once.

This is an exploration. Each step decides if the next one is worth it.

**How sure is this?** It comes from DroidDeck's release notes, pull requests and articles, as of January 2027
and version 0.9.0. We have not read its code or run it. The project changes every week. What we
concluded ourselves is marked with *we think*.

## How DroidDeck works

| | |
|---|---|
| **Needs** | Android 9 or newer and a Snapdragon with Adreno 730 or better. Others are experimental, or don't work |
| **Linux** | Ubuntu 26.04 in the app's own folder, with [apt and an optional KDE desktop](https://droiddeck.org/install/). No systemd |
| **No container** | Since 0.7.11, a [library that's loaded into each program](https://github.com/Droid-Deck/DroidDeck/pull/2300) translates file names, so that Android's folders look like a Linux PC. It has [no namespaces](https://github.com/droidc-dev/droidc/pull/346) |
| **Steam and games** | Steam for ARM. Valve's Proton and FEX run games made for Windows and x86 |
| **Picture** | Steam → Gamescope → DroidDeck's [own Wayland server](https://github.com/Droid-Deck/DroidDeck/pull/2394) in the app → Android |
| **Controllers** | The app reads them from Android, and writes each one into a piece of shared memory. Another loaded library shows these to programs as [Xbox 360 controllers](https://github.com/Droid-Deck/DroidDeck/pull/1207). The variable `FAKE_EVDEV_MEMFD_PATHS` lists which ones |
| **How many controllers** | Four. There is a [change for ten](https://github.com/Droid-Deck/DroidDeck/pull/5151). We don't know if it's released |
| **Sound** | PulseAudio and PipeWire in its Linux, and from there to Android |
| **A TV** | [Works](https://github.com/Droid-Deck/DroidDeck/pull/2350), and goes on while [the handheld's own screen is off](https://github.com/Droid-Deck/DroidDeck/pull/1211) |
| **Licence** | GPL-3.0, as ours |

## Behaviour

- You start SplitSteam in DroidDeck. The join screen, the tiles and the menu are the same as on a PC.
- It's for a TV. On the handheld's own screen it works too, but the tiles are tiny.
- **Two players at first.** More only if the measurements allow it.
- Before the start, it checks the memory and how many controllers there can be, and says what that is enough for.
- Each player has their own account, saves and games, in DroidDeck's storage.
- The handheld's own buttons count as a controller, so one person can play with the handheld in their hands.
- DroidDeck's own Steam isn't running at the same time. SplitSteam asks to close it first.
- It never touches that Steam, its games or its login.
- **Uninstalling DroidDeck deletes all players** too, because Android removes everything that an app has. SplitSteam
  says that when it's installed, and the guide does too.

## What is different from a PC

| On a PC | In DroidDeck | |
|---|---|---|
| Podman containers | Ordinary programs, each player with folders of their own | The largest change |
| The broker, as root | Not needed. We choose which controllers each player's programs can see | Simpler |
| Hiding controllers from the PC's Steam | Not needed while DroidDeck's Steam is closed | Simpler |
| Our KWin in a container | The same KWin and script as a program | Small |
| The player image | DroidDeck's Linux, with its Steam, Proton, FEX and drivers | We download almost nothing |
| systemd, and root for installing | Neither | Simpler |
| The virtual LAN | None. All players have the same network address | Something is lost |
| The PC's games in layers | Not possible without namespaces | Something is lost |

## Keeping players apart

Here it's only separate folders and variables, so a program that looks for another player finds them. That fits [our
principle](../product.md#what-it-wont-do): players are roommates, not strangers. But it must never happen by accident.

Each player needs their own:

- **Home,** with their Steam, login and saves.
- **`/tmp`, `/dev/shm` and `XDG_RUNTIME_DIR`.** Steam uses files there to find out if it's already running.
- **`/dev/input`.** DroidDeck [puts a file there](https://github.com/Droid-Deck/DroidDeck/pull/1207) for each controller.
- **D-Bus,** for the session and the system.
- **Numbers for the X servers.** Each player needs two.
- **Network ports.** Steam uses some fixed ones, also for its own user interface. On a PC each container
  has its own network. Here it's the biggest unknown, and Steam may not start twice because of it.

The library that translates file names would have to show each player other folders. *We think* it can, because it
does the same for DroidDeck's own folders, but we don't know how to tell it.

## Controllers

- **Each player's programs get a `FAKE_EVDEV_MEMFD_PATHS` with only that player's controllers.** *We think* that's
  enough, because DroidDeck hides the handheld's own buttons in the same way.
- **The join screen gets all of them.** So every controller can join and choose, as now.
- **A controller that connects later** is the hard part. The list is a variable, so it can't change while a program
  runs. So each player gets the places for their controllers at the start, and a controller that comes
  back must get its old place.
- **The menu:** only the menu should hear a controller in there. On a PC we ask Linux for that (`EVIOCGRAB`). We have to find
  out if DroidDeck's controllers can do the same.
- **The Steam Deck controller:** DroidDeck also shows the first controller [as a Steam
  Deck's](https://github.com/Droid-Deck/DroidDeck/pull/86). All players would see that one, so it has to be off.
- **Steam Input** makes its own virtual controllers for the games. Those must stay with their player too.
- **[Button combinations](button-combinations.md)** work as on a PC, if DroidDeck or Android don't take the Guide button. Select works anyway.

## Picture

    Android's screen, or the TV
      └─ DroidDeck's Wayland server, in the app
           └─ KWin, which fills the screen
                ├─ the join screen and menu
                └─ each player: Gamescope, as a program

- DroidDeck's optional desktop already has KWin. *We think* it shows that KWin runs there. We use the
  program, not the desktop.
- DroidDeck's server puts a [new window on top](https://github.com/Droid-Deck/DroidDeck/pull/2923) of the others. We found
  nothing there that puts windows next to each other, so KWin does it.
- DroidDeck hands over pictures without copying them, where it can. With KWin in between, that may be lost, which costs
  speed and battery.

## Limits of Android

- **Processes.** Since Android 12, the system stops programs when all apps together have more than 32 in the background.
  Steam alone has about 30. DroidDeck works around that for one
  Steam, and not for two. So the switch "Disable child process restrictions" in Android's developer options is
  required. It exists since Android 14. Before that, it takes a computer and a command.
- **Memory.** Steam needs about 2 GB
  before any game runs. *We think* two players need 16 GB, and that 12 GB is enough for light games. With 8 GB, Android
  sometimes ends even one demanding game.
- **Heat.** Two games at once heat up a handheld more than one, and then it gets slower. So we measure for half an hour, not
  for one minute.
- **Leaving the app.** Android may pause or end DroidDeck then, with all players in it.

## Storage

- Every player downloads their own games, so the same game for two players takes twice the space. That breaks our
  principle "light on the drive".
- We can't lend games in layers without namespaces. And two Steams must never write into one library.
- Later, maybe: one folder with games that players can only read. Only if the library that translates file names
  can do that safely.
- The [storage pages](storage.md) work as now. There are no games of a PC, so nothing says "Also on this PC".

## What has to change in SplitSteam

- **One place that starts and stops a player.** Now `podman` is called in many places. They move behind a few functions:
  prepare, start, is it running, run something in there, stop, remove. Podman is one way to do them, and DroidDeck
  another.
- **Stopping without a container.** We have to find all programs of a player ourselves, because Steam starts some
  that outlive it. Each has `SPLITSTEAM_PLAYER` in its environment, and that tells us whose it is.
- **Controllers in two ways:** the broker on a PC, and the list of shared memory in DroidDeck.
- **The join screen as a program,** with GTK from Ubuntu's packages. It doesn't need Podman for anything.
- **Power menu:** DroidDeck has its own answers for "Shut down" and "Switch to Desktop". For a player, all of them must only end
  that player's Steam.
- **The installer** recognises DroidDeck by what is there, and not by its name. It needs no root, and adds
  nothing outside of its own folder except packages, which it asks for first.
- **No player image for ARM.** That's why this doesn't have to wait for [ARM](arm.md).

*We think* that DroidDeck needs no changes for the first steps. If it does, we suggest them there, and keep no version of our own.

## Steps

Two controllers, a TV and a handheld with 16 GB are best. Steps 1 and 2 need only a computer and the handheld.

1. **Read DroidDeck's code,** and answer the questions below that it can answer. No handheld needed.
2. **Two Steams at once,** by hand, with folders of their own. Both are logged in, each with their own account.
3. **Measure:** memory, processes, speed and heat, with the same light game in both for half an hour.
4. **Two controllers,** each in only one Steam. Nothing may reach the other one, also not after one reconnects.
5. **Side by side,** with KWin and our script.
6. Only then: the change in how we start players, the installer, and a guide.

**Stop if**

- two Steams can't run at once without changing Steam,
- two light games stay below 30 pictures per second, or Android ends one within half an hour,
- or controllers can't be kept apart without changing DroidDeck, and its developers don't want that change.

## Out of scope

- Android without DroidDeck. We'd have to build the same again
- Phones and tablets that DroidDeck doesn't support
- Android games in a tile
- The handheld's second screen for one of the players, as on the AYN Thor. A nice idea for later

## Decisions

- **Inside DroidDeck, and not next to it.** It solves Android for us, and gets better every week.
- **Without root.** With root there are [real containers on Android](https://www.droidspaces.org/), and a
  [version of DroidDeck](https://github.com/fkun1754/DroidDeckSpace) that uses them. That's closer to how we work on
  a PC. But it needs a rooted handheld, and often another kernel, and hardly anybody has that.
- **No virtual machine.** Podman [works in one](https://github.com/ExTV/Podroid) without root, but we found none that
  gives games the real graphics chip.
- **Not two copies of the app side by side.** Android gives controllers to the window that's in front, so only one person
  could play.
- **Our own KWin, and not DroidDeck's server,** for the tiles. It needs nothing from others, and is tested.
- **DroidDeck's Steam is closed while we run.** It would react to all controllers.

## Open questions

DroidDeck's code can answer these:

- Can each program get other folders for `/tmp`, `/dev/shm` and `/dev/input`?
- Does the list of controllers reach the games too, through Steam's own sandbox and Proton?
- How does a controller get its place, and does it get the same one when it comes back?
- Can something like SplitSteam get an entry in DroidDeck's library, or only on its desktop?
- Does it start sound and D-Bus once for everything, and may a second Steam use the same?

Only a handheld can answer these:

- Does Steam start twice on one network address?
- Can two players join the same game, when both have the same address?
- Is the speed enough for two, and with KWin in between?

For its developers: would they want several players in DroidDeck itself? Then our join screen and rules could
be a part of it, and that may be the better way for everyone.
