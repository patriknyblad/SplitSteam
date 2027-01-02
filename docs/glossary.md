# Glossary

How SplitSteam uses these words. Use the same ones on the screen, in the docs and in the code.

## People and places

- **Player**: a Steam login with its saves, settings and games. In the code `p1` to `p8`. A player
  stays the same, whoever holds the controller. On the screen we use the name from Steam.
- **Screen**: one part of the TV, with one player's Steam. Numbered from 1.
- **Tile**: the rectangle on the TV that a screen takes.
- **Controller**: a real gamepad. P1, P2 and so on are controllers, in capitals, and not players.
- **Virtual pad**: a gamepad that Steam Input makes up from a real one. Games see this one.
- **Raw file**: the file of a controller with everything that it sends, such as gyro. Linux calls it `hidraw`.
- **Session**: from the start of SplitSteam until everything is cleaned up.
- **The PC**: the computer itself, its user, and that user's own Steam. Also called the host.

## What you see

- **Join screen**: where controllers join, and everyone chooses who plays where.
- **Menu**: the same screen, opened over the games during a session. Steam has menus of its own, so
  call those "Steam's menu".
- **Button combination**: presses that we react to during a session, whatever the game does.
- **Backdrop**: the join screen behind the players. It says what is going on when Steam shows nothing.
- **Layout**: how the screens are arranged, such as side by side.
- **Picture**: the shape of what games draw, such as 16:9. It can be smaller than the tile.
- **Desktop Mode and Game Mode**: the two ways to use Bazzite and SteamOS. Game Mode shows only
  Steam, as on a Steam Deck.

## Inside

- **Container**: a player's own small Linux system, run by Podman. It shares the PC's graphics
  card, but not its programs or controllers.
- **Player image**: what every container starts from: Arch Linux, Gamescope, Steam and graphics
  drivers. It's there once.
- **Gamescope**: Valve's program that gives a game a screen of its own, in a window.
- **KWin**: KDE's window manager. It puts the windows in their tiles. We have one of
  our own, in a container. All players are in its window.
- **Broker**: our small service that runs as root. It decides which controller each container sees.
- **PipeWire**: the PC's sound system. It mixes all sound, and sends it to speakers or headphones.
- **Layer**: where a player's changes to the PC's files go. The files below it never change.
- **Cover**: an empty folder that hides something private in a layer.
- **Manifest**: Steam's note about an installed game. Steam only believes that a game is there
  if this fits the files.
- **Non-Steam game**: a program that somebody added to their Steam library, such as an emulator.
  Steam also calls it a shortcut.
- **Proton**: what Steam uses to run Windows games on Linux. It keeps a Windows folder for each game.
- **Steamac**: a program by others that runs SteamOS in a virtual machine on a Mac.
- **Batocera**: a system that turns a PC into a console for emulators.
- **FEX**: what Valve uses to run x86 programs on ARM processors.
- **Mesa**: the free graphics drivers for AMD and Intel. They are in the player image.
- **Portable drive**: an external drive with our image: Bazzite for AMD and Intel, Bazzite for Nvidia, and a
  *shared part* with the players and games that both use.
- **Lock**: a file that makes sure that there is one session, or one installer, and never both.
