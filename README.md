# splitsteam

Many players. One screen. Zero fighting over the controller.

splitsteam divides one Bazzite PC's screen in up to eight, each with its own Steam. Every
one has its own account, games and saves, and only reacts to its own controllers.

> **Early days.** It works, but it has only been [tested](docs/TESTING.md) on one
> PC. It works in Desktop Mode and in Game Mode.

## You need

- Bazzite with KDE, on an x86_64 PC with AMD graphics. SteamOS on a Steam Deck is
  experimental: it installs, but nobody has played on it yet
- One to sixteen controllers, ideally Xbox-type. Gyro, touchpads and the Steam Controller
  don't work yet.
- Normally a Steam account for each screen. To play the same game together on different
  screens, each account must own it. The same account can be on several screens, but
  Steam decides what it may play at the same time.
- Enough memory and graphics power: every screen runs its own Steam and its own game

## Install or update

    curl -fsSL https://github.com/patriknyblad/splitsteam/releases/latest/download/install.sh | bash

Run the same line again at any time. It asks what you want: update, repair, reinstall, go
back to the previous version, or uninstall. `splitsteam update` does the same.

Uninstalling removes everything that splitsteam added, and asks first. That includes all
players, with their Steam logins, downloaded games, and **saves that aren't in Steam
Cloud**. The PC's own Steam, games and files stay as they are. Podman is part of your
system, so it stays too.

### On another drive

The player image and the players' games can take a lot of space. To keep them on
another drive, such as the SD card of a Steam Deck, choose it when the installer asks. It
lists your drives, and you can type any other folder. To change it later, run:

    curl -fsSL https://github.com/patriknyblad/splitsteam/releases/latest/download/install.sh \
      | bash -s -- --yes --storage /run/media/deck/NAME

It makes a folder called `splitsteam` there, and remembers it for updates. The drive
needs a Linux file system, such as ext4, which Steam uses when it formats an SD card. It
must be connected when you play. Only splitsteam itself, less than 1 MB, stays in your
home folder. An SD card is slower, so starting and installing take longer.

To go back, use `--storage internal`. If the players already have saves or games, the
installer doesn't move them, but tells you how to do it.

## Play

1. Connect the controllers.
2. In Desktop Mode, run `splitsteam play`, or start it from Steam as described below.
3. Press any button on each controller to join. Each one gets a screen of its own, as
   long as there are free ones.
4. L1 and R1 take your controller to another screen, so several people can play a local
   multiplayer game on one. B leaves, or ○ on a PlayStation controller.
5. The first controller, marked ★, chooses the number of screens, their layout and who
   plays on each, and then Start. The D-pad, the left stick, a mouse and a keyboard all work.

To start it from Steam instead, let the installer add it to your library, or run
`splitsteam add-to-steam` while Steam is open. In its properties in Steam, disable
Steam Input. This also works in Game Mode.

"Check for updates" on the join screen looks for a new version, and can install it. If
the controller service changed, it asks for your PC password, like `sudo` does in a
terminal. The password goes only to `sudo`, and is never saved or logged. Use a real
keyboard if you can: on the on-screen one, others can see which keys you choose.

While you play, Steam on the PC can't use the players' controllers. It gets them
back when splitsteam exits.

### Screens and players

- Up to eight screens. splitsteam remembers how many, and the layout for each number.
- With 3, 5, 7 or 8 screens, some layouts have tiles left over. Screen 1 gets those, or
  choose "Same as the others" to leave them black.
- "Picture" sets the shape for everyone: 4:3, 16:9 or 21:9, with black around it, or Fill
  for the whole tile.
- A player is a Steam login with its saves and games. The join screen shows its name in
  Steam, with a number if several use the same account. Choose a screen and press A to put
  another player on it.
- You can start when every controller has a screen. A screen without a controller is
  fine, but nobody can control it.
- To add somebody later, stop and start again.

They all share your main screen. If you switch to another window, the players' windows go
behind it until you click one of them.

To stop, choose "Shut down" in your Steam menu. It only closes that player, never
the PC. The other screens stay as they are. When all have shut down, splitsteam exits.

| Command | |
|---|---|
| `splitsteam play` | start a session |
| `splitsteam stop` | end it |
| `splitsteam doctor` | check that everything is ready |
| `splitsteam doctor --input` | while playing, show which player receives each button press |
| `splitsteam logs p1` | show a log: `play`, `join`, `p1` to `p8`, `kwin`, `broker` or `install` |
| `splitsteam storage` | show what takes space, and delete it |
| `splitsteam add-to-steam` | add it to your Steam library |
| `splitsteam remove-from-steam` | take it out again, while Steam is closed |
| `splitsteam update` | install the newest version |
| `splitsteam rollback` | go back to the previous version |

## Storage

"Storage" on the join screen shows what each player takes, and what you can delete.
`splitsteam storage` does the same in a terminal.

| What | Once, or for each player? |
|---|---|
| splitsteam: Linux, Gamescope and graphics drivers | Once for everyone |
| The Steam program | For each player |
| Games that a player downloads | For each player, at full size |
| Games installed on the PC | Once for everyone, see below |
| What a player changes in those | For each player |
| Logins, saves, settings, and Proton's data for each game | For each player |

If deleting something frees less than its size, the rest is still used by the PC. Each of
these does one thing, for one player, and asks first:

- **Remove games** deletes one game from that player. If the PC has it too, the player
  gets it again the next time.
- **Clear caches** deletes what Steam makes again by itself. Nothing else is lost.
- **Undo changes to the PC's files** makes the player see a game or folder as it is on the
  PC. It also brings back a game of the PC that the player uninstalled.
- **Delete data of Windows games** deletes what Proton keeps for a game: its settings, and
  saves that aren't in Steam Cloud. The game stays.
- **Reinstall Steam** deletes the Steam program, which is downloaded again at the next
  start. Games, saves and the login stay.
- **Delete player** deletes everything of that player, with the login and all saves that
  aren't in Steam Cloud.

## Your installed games

Each time you start, the players get the games installed on the PC, without downloading or
copying them. Steam only lets a player play the games they own.

They all use the PC's files. Whatever a player changes, such as settings in the game's
folder, goes into a layer of their own. The PC's files never change, and a layer only takes
space for what is different. This works on any drive with a Linux file system, such as
Btrfs or ext4, also if the players are on another drive than the games.

| What happens | This player | The PC and the other players |
|---|---|---|
| **You update a game on the PC** | Gets the update the next time you start, without downloading it | The same |
| **You delete a game on the PC** | It's gone, but their changes are kept in case it returns | The same |
| **A player deletes one of the PC's games** | It's gone, and splitsteam won't add it again | Not affected |
| **A player updates one of the PC's games** | Steam downloads the update into their layer | Stay on their version until the PC updates it |
| **A player installs another game** | Steam downloads it into their own library, at full size | Don't get it |

Good to know:

- Install and update games on the PC first. Then everyone has them, and it's downloaded once.
- Don't update games on the PC while somebody plays them.
- If a player and the PC both updated a game to different versions, the terminal says so.
  Choose Install in that player's Steam. It then only checks the files, and downloads what
  is missing.
- When a player's Steam updates a large file on ext4, it takes that file's full size again.
  On Btrfs, only what is different takes space.
- A player must have logged in to Steam in splitsteam once before.
- If a drive can't have layers, its games aren't shared, and the terminal says so.
- Games that are being installed or updated are skipped until they are done.
- Workshop items and Proton's data, where most Windows games keep their saves, aren't
  shared.
- Until version 0.2, players got copies of the games. Those stay, and count as the player's
  own. To use the PC's files instead, remove them under Storage.
- To turn sharing off, set `share_games=no`.

## Your non-Steam games and emulators

This is new and experimental. Games that you added to Steam on the PC yourself also show
up for the players, such as those that EmuDeck adds. They can play the same one at once.

Nothing is copied. The players see the PC's files, and whatever they change, such as
saves and settings, goes into a layer of their own. The PC's files never change.

- A player gets them the second time they start, after logging in to Steam once.
- Your own saves and settings are what they begin with. Once a player has changed a
  file, they keep their version, even if you change yours later.
- An emulator that writes to a big file, such as an Xbox hard disk, gets a copy of that
  whole file for each player.
- Don't update or change an emulator on the PC while you play.
- Windows games need Proton: in the player's Steam, open the game's Properties, and
  choose it under Compatibility.
- The players can see most of your home folder and drives. Browsers, passwords, keys,
  documents, pictures and downloads are hidden, but that list can't be complete. To show
  them nothing, set `share_games=no`.

## If a game doesn't start

Half a screen has an unusual shape, and some older games can't go full-screen on
it. They may say something like "failed to create D3D device". Run the game in a
window without borders instead, as large as the player's half. For games on
Valve's Source engine, such as Left 4 Dead, set this in the game's launch options
in Steam. The size is for one half of a 4K screen, side by side:

    -windowed -noborder -w 1920 -h 2160

`splitsteam doctor` shows the size of your whole screen. Other games have other
options. If a game can't handle the shape at all, choose 16:9 or 4:3 as the Picture on
the join screen. Games then see a normal screen of that shape.

## Settings

Settings go in `~/.config/splitsteam/config`. All are optional:

    # Or top-bottom, or columns and rows such as 2x2. Only used until you choose one
    layout=side-by-side
    # What each player's games run at. Without these, their part of the screen
    # at its full resolution and refresh rate. Lower is faster. If you chose a shape
    # for the picture, only height and refresh count.
    width=1280
    height=1440
    refresh=60
    # Give the players the games installed on this PC
    share_games=yes

## Security

The containers keep the players apart. They are **not** a security boundary:
Steam's own sandbox needs protections turned off that would make them one. Only
run software you would also run directly on your PC.

## License

[GPL-3.0](LICENSE). Not affiliated with Valve. Steam is a trademark of Valve
Corporation.
