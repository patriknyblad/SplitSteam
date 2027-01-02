# SplitSteam

Split screen anything. SplitSteam divides the screen of one gaming PC among one to eight
players, and gives each of them a Steam of their own.

## Who it's for

Friends and families with one good PC, one big TV and a couch. They want to play together, but
most PC games have no split screen, and Steam lets only one person play at a time.

They hold controllers. Nobody should need a keyboard or a terminal once it's installed, and
somebody who has never seen it must be able to join.

## What it's like

1. Start SplitSteam from Steam, like any other game.
2. Everyone presses a button to join, and picks a screen.
3. Each screen is a complete Steam in Big Picture: that player's account, games and saves.
4. Play the same game over a virtual LAN, different games, or share one screen in a local
   multiplayer game.
5. Shut down Steam on each screen, and the PC is a normal PC again.

## Principles

When two goals conflict, these decide:

- **A controller is enough.** Everything that you need while playing works from the couch.
- **Your controller only does your things.** It never reaches another player's game or the
  PC's own Steam.
- **The PC stays as it was.** Players can't change its games and files. Uninstalling removes
  everything that we added.
- **Nothing is lost by surprise.** Before something is deleted or closed, we say what, whose, and
  what can't be undone. The safe answer is the one that's already chosen.
- **Generic, never per game.** No handlers or exceptions for single games or emulators. If a
  solution needs a list of them, it's the wrong solution.
- **Ask little of the PC.** What we need comes in our containers. The PC needs no Steam, KDE or certain
  Linux, or only until we have replaced that. Only what must be root is root.
- **Light on the drive.** What can be shared is there once. What a player adds or changes is theirs.
- **Say what is going on.** No unexplained black screens, and no words that only we understand.

## Where it runs

- Built for Bazzite and SteamOS, on an x86_64 PC with AMD graphics, in Desktop Mode and in Game Mode.
- Should run on other Linux systems with systemd too.
- Wanted: [Nvidia and Intel graphics](specs/graphics-cards.md), an
  [image for a drive that you take to a friend](specs/portable-drive.md), and, if it's fast enough,
  [Macs](specs/apple-silicon.md), [other ARM computers](specs/arm.md) and
  [Android handhelds](specs/droiddeck.md).
- The goal: [any Linux PC](specs/run-anywhere.md), also without Steam or KDE on it.

## What it won't do

- Get around Steam's licences. Everyone uses their own account, and to play the same game on
  several screens, each account needs it.
- Get around anti-cheat.
- Be a security boundary. Containers keep players apart, as roommates and not as strangers.
- Run on Windows. Everything that makes it work is Linux: containers, Gamescope, KWin, and how controllers
  are kept apart. Linux inside Windows (WSL2) has no graphics that Steam and Proton can use, and a
  version made for Windows would need several Steams at once, a driver to hide controllers, and fixes for
  single games. [Nucleus Co-op](https://nucleus-coop.github.io/) does that already. Our answer for a Windows
  PC is the [portable drive](specs/portable-drive.md), which doesn't change Windows.
- Change games, or add split screen to them.
- Stream to other devices. Others do that well.

Each system and each kind of hardware needs somebody who can test it.

## Features

[roadmap.md](roadmap.md) says what is built. A spec describes what we want, built or not.
[glossary.md](glossary.md) explains the words.

**Getting it**

- [Installer](specs/installer.md): one line to install, update, repair and remove
- [Terminal output](specs/terminal-output.md): how everything in a terminal looks
- [Updates](specs/updates.md): from the join screen, and back to the previous version
- [In your Steam library](specs/steam-library.md): start it like a game, also in Game Mode

**Playing**

- [Join screen](specs/join-screen.md): who plays where, before the start and as the menu while you play
- [Screens](specs/screens.md): layouts and the shape of the picture
- [Controllers](specs/controllers.md): each one reaches only its own player
- [Players](specs/players.md): a Steam of their own, and a virtual LAN
- [Button combinations](specs/button-combinations.md): open the menu while you play, or close everything

**Games and files**

- [The PC's games](specs/pc-games.md): shared without copies, also emulators
- [Storage](specs/storage.md): what takes space, and how to delete it

**More places**

- [Graphics cards](specs/graphics-cards.md): AMD, Intel and Nvidia
- [Portable drive](specs/portable-drive.md): an image that starts on a friend's PC, with SplitSteam in it
- [ARM](specs/arm.md): one installer for both kinds of processors
- [Macs with Apple Silicon](specs/apple-silicon.md): in Valve's SteamOS for ARM
- [Android, with DroidDeck](specs/droiddeck.md): several Steams in an app that runs one
- [Run anywhere](specs/run-anywhere.md): need less from the PC, until any Linux will do

**More devices**

- [Sound](specs/sound.md): headphones for each player
- [Microphones](specs/microphones.md): voice chat for each player
- [Keyboard and mouse](specs/keyboard-and-mouse.md): a player doesn't need a controller
