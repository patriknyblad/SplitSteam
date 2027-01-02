# Guide

Everything that SplitSteam can do, in detail. The [README](../README.md) has the short version.

- [Screens and players](#screens-and-players)
- [Commands](#commands)
- [Your installed games](#your-installed-games)
- [Your non-Steam games and emulators](#your-non-steam-games-and-emulators)
- [Storage](#storage)
- [On another drive](#on-another-drive)
- [If a game doesn't start](#if-a-game-doesnt-start)
- [Settings](#settings)

## Screens and players

- Up to eight screens. SplitSteam remembers how many, and the layout for each number.
- With 3, 5, 7 or 8 screens, some layouts have tiles left over. Screen 1 gets those, or
  choose "Same as the others" to leave them black.
- "Picture" sets the shape for everyone: 4:3, 16:9 or 21:9, with black around it, or Fill
  for the whole tile.
- A player is a Steam login with its saves and games. The join screen shows its name in
  Steam, with a number if several use the same account. Choose a screen and press A for a list of who
  can play there. If they are already on another screen, the two swap places.
- Every controller can change everything. P1, P2 and so on, each with its own colour, show who
  has selected what. If one opens a list or a question, only that one can answer it.
- You can start when every controller has a screen. A screen without a controller is
  fine, but nobody can control it.
- To add somebody later, open the menu.

They all share your main screen. If you switch to another window, the players' windows go
behind it until you click one of them.

To stop, choose "Shut down" in your Steam menu. It only closes that player, never
the PC. The other screens stay as they are. When all have shut down, SplitSteam exits. Until then,
the empty screen says who has closed Steam, and how to play again.

"Restart" in the same menu starts only your screen again, while the others keep playing. It
also gives you what was installed on the PC in the meantime.

### Without a controller

You can start without any, and play with the mouse and keyboard of the PC. They work on one screen at a
time: click the one that you want. To add controllers later, press Guide or Select three times on
one, hold the last press, and join.

### The menu while you play

On any controller, press the Guide, PS or Home button three times quickly, and hold it the last
time for a second. Select does the same, which is also called View, Share, Create or −. Use it if
your controller has no Guide button. If there is more than a second between two presses, the count starts again. The
join screen appears over the games. Then:

- A new controller joins with any button, also one that nobody used before.
- L1 and R1 take your controller to another screen. B removes only your controller: your game
  keeps running, and any button brings the controller back.
- Every controller can change the number of screens, their layout, and who plays on each.
  Choose a screen to swap two players, start another one, or remove it.
- Nothing happens to the players before you choose **Resume**. A line above the tips says what will.
  Those who stay continue where they were, and new ones start.
- If a player has no screen any more, their Steam and games close. It asks first, because what
  isn't saved is lost. Cancel takes you back to the menu.
- **End for everyone** closes all games and SplitSteam. It asks first too.

The games don't stop while the menu is open, so pause them first if you need to. Their controllers stay
connected, but what you press only reaches the menu. Steam's own menu may be open afterwards, because it also saw the Guide button. B closes it.
The game sees Select, and may open its map or a menu.
If a screen gets another size or shape, Steam gets that resolution at once, and so do many games.
Others keep their old one and are scaled, until you choose the new resolution in their settings or
start them again. What you chose for Picture stays: 16:9 is still 16:9 on the new screen. Picture,
Storage and updates can only be changed before you start.

### If something is stuck

If something is stuck, any controller can close everything: press the Guide, PS, Home or Select button
five times quickly, and hold it the last time for two seconds. All games close without saving,
which takes up to half a minute. Other buttons in between, or more than a second
between two presses, start the count again. So pressing Select a few times in a game does nothing.

## Commands

If your terminal says that it doesn't know `splitsteam`, which is normal on SteamOS, type
`~/.local/bin/splitsteam` instead.

| Command | |
|---|---|
| `splitsteam play` | start a session |
| `splitsteam stop` | end it |
| `splitsteam doctor` | check that everything is ready |
| `splitsteam doctor --input` | while playing, show which player receives each button press |
| `splitsteam logs p1` | show a log: `play`, `join`, `p1` to `p8`, `kwin`, `broker` or `install` |
| `splitsteam storage` | show what takes space, delete it, or reset an app |
| `splitsteam settings` | open the [settings](SETTINGS.md) in an editor |
| `splitsteam settings podman=auto` | change one setting. Some are also on the join screen, under "Settings" |
| `splitsteam add-to-steam` | add it to your Steam library |
| `splitsteam remove-from-steam` | take it out again, while Steam is closed |
| `splitsteam update` | install the newest version |
| `splitsteam rollback` | go back to the previous version |

## Your installed games

Each time you start, the players get the games installed on the PC, without downloading or
copying them. Steam only lets a player play the games they own.

A new player has them from the first start, once they have logged in to Steam.

They all use the PC's files. Whatever a player changes, such as settings in the game's
folder, goes into a layer of their own. The PC's files never change, and a layer only takes
space for what is different. This works on any drive with a Linux file system, such as
Btrfs or ext4, also if the players are on another drive than the games.

| What happens | This player | The PC and the other players |
|---|---|---|
| **You update a game on the PC** | Gets the update the next time you start, without downloading it | The same |
| **You delete a game on the PC** | It's gone, but their changes are kept in case it returns | The same |
| **A player deletes one of the PC's games** | It's gone, and SplitSteam won't add it again | Not affected |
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
- If a drive can't have layers, its games aren't shared, and the terminal says so.
- Games that are being installed or updated are skipped until they are done.
- Workshop items and Proton's data, where most Windows games keep their saves, aren't
  shared.
- Until version 0.2, players got copies of the games. Those stay, and count as the player's
  own. To use the PC's files instead, remove them under Storage.
- Your games are in another folder? Add it to [`folders`](SETTINGS.md#folders).
- To turn sharing off, set [`share_games=no`](SETTINGS.md#share_games).

## Your non-Steam games and emulators

This is new and experimental. Games that you added to Steam on the PC yourself also show
up for the players, such as those that EmuDeck adds. They can play the same one at once.

Nothing is copied. The players see the PC's files, and whatever they change, such as
saves and settings, goes into a layer of their own. The PC's files never change.

- A new player has to log in to Steam first, because Steam keeps this list per account. Then
  they choose "Restart" in their Steam menu. The join screen tells you who that is.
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

## Storage

![The storage page, with example players](images/storage.png)

"Storage" on the join screen shows what each player takes, and what you can delete.
`splitsteam storage` does the same in a terminal.

| What | Once, or for each player? |
|---|---|
| SplitSteam: Linux, Gamescope and graphics drivers | Once for everyone |
| The Steam program | For each player |
| Games that a player downloads | For each player, at full size |
| Games installed on the PC | Once for everyone, see below |
| What a player changes in those | For each player |
| Logins, saves, settings, and Proton's data for each game | For each player |

The first number is what you get back by deleting something, and lists start with what frees the most. "Shared" is what
the PC or another player still uses, so deleting doesn't free that.

Each game says if it's also on the PC:

- **Also on this PC:** if you remove it, the player gets the PC's the next time, without downloading it. That's the
  easiest way to get space back. It doesn't if you set `share_games=no`.
- **Not on this PC:** only a player has it. To play it again, they have to download it.

Games that a player only uses from the PC aren't in the list, because they take no space. What the player changed in
them is under "Undo changes to the PC's files". Each of these does one thing, for one player, and asks first:

- **Remove games** deletes one game from that player. If the PC has it too, the player
  gets it again the next time.
- **Clear caches** deletes what Steam makes again by itself. Nothing else is lost.
- **Undo changes to the PC's files** makes the player see a game or folder as it is on the
  PC. It also brings back a game of the PC that the player uninstalled.
- **Reset an app or game** lets it start over, see below.
- **Delete data of Windows games** deletes what Proton keeps for a game: its settings, and
  saves that aren't in Steam Cloud. The game stays.
- **Reinstall Steam** deletes the Steam program, which is downloaded again at the next
  start. Games, saves and the login stay.
- At the top of a list of games, changes or data, you can choose all of them at once, and sort
  the list by size or by name.
- **Delete player** deletes everything of that player, with the login and all saves that
  aren't in Steam Cloud.

### If a game kept a wrong setting

Some games remember the size of the screen, and then don't fit when you change the layout. Choose "Reset an app or
game" for that player, and then the game. Its folder is moved to a backup, and the game makes a new one the next time.

- Settings are often in the same folder as saves, so the saves are gone too until you put them back.
- "Backups of apps and games" puts a folder back, or deletes the backup. Nothing else deletes it, except
  deleting the player or uninstalling. What the game made meanwhile becomes a backup too.
- Steam Cloud can bring old files back when the game starts, also the wrong setting. You can turn it off for that game in the
  player's Steam, under Properties, before you start the game.
- Games that save in their own installation folder aren't in the list. For a game of the PC, use "Undo changes
  to the PC's files". For one that the player downloaded, remove it and install it again.
- A game can have more than one folder in the list, such as one of its own and one by Proton.

In a terminal, `splitsteam storage p1` lists them, and `splitsteam storage p1 --reset 'config NAME'` resets one.

## On another drive

The player image and the players' games can take a lot of space. To keep them on
another drive, such as the SD card of a Steam Deck, choose it when the installer asks. It
lists your drives, and you can type any other folder. To change it later, run:

    curl -fsSL https://github.com/patriknyblad/splitsteam/releases/latest/download/install.sh \
      | bash -s -- --yes --storage /run/media/deck/NAME

It makes a folder called `splitsteam` there, and remembers it for updates. The drive
needs a Linux file system, such as ext4, which Steam uses when it formats an SD card. It
must be connected when you play. Only SplitSteam itself, less than 1 MB, stays in your
home folder. An SD card is slower, so starting and installing take longer.

While you play, SplitSteam keeps its drives in use, so end the session before you take one out.

To go back, use `--storage internal`. If the players already have saves or games, the
installer doesn't move them, but tells you how to do it.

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

You don't need any. To change something, such as which folders the players can see, or how large the picture is:

    splitsteam settings

It opens `~/.config/splitsteam/config`, which explains itself. [Settings](SETTINGS.md) has everything about
each one, with examples.
