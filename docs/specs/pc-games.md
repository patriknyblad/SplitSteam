# The PC's games

**Goal:** what is installed on the PC is there for every player at once, without downloads or copies,
and nobody can break it.

## Steam games

- Each player has the PC's installed games in their library, ready to play. Steam still only lets
  them play what their account owns.
- What a player changes in a game's folder goes in a layer of their own. It only takes space for what
  is different.

| What happens | This player | The PC and the others |
|---|---|---|
| The PC updates a game | Has the update the next time | The same |
| The PC deletes a game | It's gone. Their changes are kept in case it returns | The same |
| The player deletes it | It's gone, and stays gone until they undo that under Storage | Not affected |
| The player updates it | Gets the update in their layer | Stay on their version |
| The player installs another game | In their own library, at full size | Don't get it |

## Non-Steam games and emulators

- What the PC's user added to Steam shows up for every player, also what EmuDeck adds.
- They see the PC's files at the usual places. Saves and settings go in their own layer, so several
  can play the same one at once.
- A player begins with the PC's saves and settings. Once they change a file, they keep theirs.
- Browsers, passwords, keys, documents and pictures are covered.

`share_games=no` turns all of this off. SplitSteam works as well then. The players only have to download
their games.

## Which folders

The setting `folders` lists what the players may see, so that it works however somebody arranges their PC:

    folders=~:/mnt:/data/roms

- They are at the same place for the players, each in a layer. So paths in games and emulators still fit.
- A folder that is a Steam library, or Steam's own folder, is recognised. Its games go to everyone's library.
- The default has the home folder, the places for drives on all systems that we know, and Flatpak. What a PC
  doesn't have is skipped. Without non-Steam games on the PC, the default shows nothing.
- What is normally covered can be chosen by naming it, such as `~/Documents/ROMs`. The rest stays covered.
- The system's own folders and the players' are never shared.

## When it goes wrong

- A drive can't have layers, or isn't there: its games aren't shared, and the terminal says so. The
  players can still play everything else.
- A game is being installed or updated: it's skipped until that is done.
- The player and the PC have different updates: the terminal says what to do.

## Out of scope

- Handling single games or emulators. If one doesn't work, the solution has to help all
- Sharing what one player downloaded with another
- Saves in the cloud for non-Steam games
- A complete list of what is private

## Decisions

- **One default list for all systems,** and not one for each. Otherwise it would be wrong on all that we don't know.
- **Layers, not copies.** They work on any Linux file system and between drives, and take no space.
- **Two Steams never write to one library.** That would damage it. So we lend each player the game's
  manifest for one session, and take it back.
- **A player's own games are never touched,** also if the PC has the same one.
- **New players log in and restart once** for the non-Steam games, because Steam keeps that list for
  each account.
