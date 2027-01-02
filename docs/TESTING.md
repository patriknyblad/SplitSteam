# Hardware tests

Fill in the result, the date and the version. Each pull request is also installed, updated, played
and uninstalled on a computer of GitHub, with two virtual controllers on a desktop
([real_pc.py](../tests/real_pc.py)). That one has no graphics card, and stand-ins for Steam and
Gamescope, so it says nothing about games, Steam itself, speed, Game Mode or real controllers.

Numbers never change, and those of removed tests aren't used again. Some tests that have a result
describe an older version.

## Phase 1: install, update, first start

| # | Do this | Expect | Result |
|---|---|---|---|
| 1 | Run the one-liner | All system checks pass. It shows the plan, asks once, and asks for your password once. It ends with "Done!" | Pass, 2026-12-28, 0.1.0 |
| 2 | `splitsteam doctor` | Only ticks | Pass, 2026-12-28, 0.1.0 |
| 3 | `splitsteam doctor --gpu` | Your AMD card, with driver name `radv` | Pass, 2026-12-28, 0.1.0 |
| 4 | After playing: `sudo ausearch -m avc -ts today -i`, which lists what SELinux blocked | `<no matches>`, or only lines about other programs, such as `tuned-ppd` and `logrotate` | Pass, 2026-12-28, 0.1.0 |
| 5 | Run the one-liner again, choose `r` | No password prompt. Nothing is downloaded except SplitSteam itself | Pass, 2026-12-28, 0.1.0 |
| 6 | Quit Steam. `splitsteam play`, press a button on each controller | Two Steam windows, each showing a login screen | Pass, 2026-12-28, 0.1.0 |
| 7 | Run the one-liner while playing | It refuses, because a session is running | Pass, 2026-12-28, 0.1.0 |
| 8 | Quit Steam in one window | The other keeps running | Pass, 2026-12-28, 0.1.0 |
| 9 | Ctrl+C in the terminal | Both windows close. `ls /dev/splitsteam` says it doesn't exist | Pass, 2026-12-28, 0.1.0 |
| 10 | After the next release, run the one-liner | It shows the notes and updates. Both players are still logged in | Pass, 2026-12-28, 0.1.1 |
| 11 | `splitsteam rollback` | `splitsteam version` shows the old version | Pass, 2026-12-28, 0.1.3 |
| 12 | `splitsteam doctor` | It names your main screen, with the right resolution and refresh rate | Pass, 2026-12-28, 0.1.2 |
| 13 | `splitsteam play` | Player 1 fills the left half and player 2 the right, over the panel, without gaps or borders. The picture is sharp | Pass, 2026-12-28, 0.1.1, but with banding on gradients (HDR OLED TV). Only in the intro video of Steam, so it's probably the video |
| 14 | Open another window with Meta or Alt+Tab, then click a player | The players go behind it, and both come back | Pass, 2026-12-28, 0.1.2 |
| 15 | `splitsteam play --layout top-bottom` | Player 1 fills the top half and player 2 the bottom | Pass, 2026-12-28, 0.1.2 |
| 16 | Install a game in normal Steam, quit it, and run `splitsteam play` | It says how many games each player gets. The game is in the library of a player who owns it, and starts without a download | Pass, 2026-12-28, 0.1.2 |
| 17 | Quit Steam from its own menu in both windows | After the second, `splitsteam play` ends by itself, and `podman ps` is empty | Fail, 2026-12-28, 0.1.2. The menu only has "Shut down", which leaves a black screen. `podman exec splitsteam-p1 steam -shutdown`, and the same for p2, does end everything properly |
| 26 | From 0.1.3: choose "Shut down" in player 1's Steam menu | Player 1's window closes within 30 seconds. Player 2 keeps playing, and the PC stays on | Pass, 2026-12-28, 0.1.3 |
| 27 | Then the same for player 2 | `splitsteam play` ends by itself, and `podman ps` is empty | Pass, 2026-12-28, 0.1.3 |
| 28 | The same as 26, with "Restart" | Player 1's window closes, and the PC doesn't restart | Pass, 2026-12-28, 0.1.3 |
| 29 | From 0.1.3: open Big Picture for both players | Neither says that there is no internet connection | Pass, 2026-12-28, 0.1.3 |
| 30 | Set player 1 to offline mode, then back to online | Player 1 is online again | Pass, 2026-12-28, 0.1.3 |

Test 4 in 0.1.0 showed `nft`, a helper of Podman's network, being denied writing
to `p1.log` and `p2.log`. Harmless, but its error messages were lost. 0.1.1
changes how the logs are written, so repeat test 4: `nft` should be gone.

## Phase 2: each controller only reaches its own player

Quit Steam on the PC first. In Big Picture, for both players, check in the
controller settings that Steam Input is on. Run `splitsteam play` in one terminal
and `splitsteam doctor --input` in a second one. The players' windows go behind the
terminal; click one to bring them back. All presses are counted meanwhile. Press
Ctrl+C in the second terminal to see the result.

| # | Do this | Expect | Result |
|---|---|---|---|
| 18 | Start `splitsteam doctor --input` | A tick for each container: it sees only its own device files | Pass, 2026-12-28, 0.1.2 |
| 19 | Both players start a game. Put controller 2 down. Press A, B, X, Y and the D-pad on controller 1 | Only `p1` lines: one physical and one virtual for each press. Only player 1's game reacts | Pass, 2026-12-28, 0.1.2 |
| 20 | The same with controller 2, with controller 1 down | Only `p2` lines, and only player 2's game reacts | Pass, 2026-12-28, 0.1.2 |
| 21 | Ctrl+C in the second terminal | "Every press reached only the player who made it" | Pass, 2026-12-28, 0.1.2, with two DualSense controllers |
| 22 | Start it again. Turn controller 1 off and on, then press A on it. The same for controller 2 | `lost`, then `has`, for the same player. Presses still reach only that player | Pass, 2026-12-28, 0.1.2 |
| 23 | Turn both controllers off, then on in the opposite order, and press A on each | Each controller still belongs to the same player | Pass, 2026-12-28, 0.1.2 |
| 24 | Both players play at the same time, with sound | Both games are heard, and run well | Pass, 2026-12-28, 0.1.2 |
| 25 | Player 1 hosts a LAN game, in a game that both own. Player 2 looks for it | Player 2 sees the game and can join | Pass, 2026-12-28, 0.1.3, Left 4 Dead. Player 2 can join by address, and from the LAN list in the game's server browser |

## Phase 3: Game Mode

Add SplitSteam to Steam with the launch option `play`, and turn Steam Input off for it.

| # | Do this | Expect | Result |
|---|---|---|---|
| 31 | Start it from Steam on the desktop | Both players can join. The Guide button only opens the player's own menu | Pass, 2026-12-28, 0.1.3 |
| 32 | Start it in Game Mode, and press a button on controller 1, then on 2 | A black screen, then both players side by side, filling the screen | Fail, 2026-12-28, 0.1.3: it quits at once, because it needed the desktop. Pass, 2026-12-28, 0.1.4 |
| 33 | Move around as each player in Game Mode, and press the Guide button | Only that player's half reacts, and nothing behind it | Pass, 2026-12-29 |
| 34 | Choose "Shut down" for both players | Back in Game Mode, and it reacts to the controllers | Pass, 2026-12-29 |
| 35 | Start it again, and choose "Exit game" in Game Mode, with a keyboard or a controller that no player uses | Both players close, and `podman ps` is empty | Pass, 2026-12-29 |
| 36 | Start it from Big Picture on the desktop | Both players side by side, on top of Big Picture | Pass, 2026-12-28, 0.1.3 |
| 37 | There, press the Guide button on each controller | Only that player's menu opens | Fail, 2026-12-28, 0.1.3: the PC's Steam menu covers the players, and only Alt+Tab brings them back. Repeat with 0.1.4. Pass, 2026-12-28, 0.1.4 |
| 38 | There, choose "Shut down" for the player who pressed something last | The other player keeps the screen | Fail, 2026-12-28, 0.1.3: Big Picture gets the focus. Repeat with 0.1.4. Pass, 2026-12-28, 0.1.4 |
| 39 | From 0.1.4: then "Shut down" for the other player | Big Picture is back, and reacts to both controllers within a few seconds | Fail, 2026-12-28, 0.1.4: the PC's Steam ignores the controllers until they reconnect. Letting go of them in the driver and picking them up again helped, and 0.1.5 does that. Repeat with 0.1.5 |
| 40 | From 0.1.4: turn a controller off and on while playing | It still only controls its own player, and the PC's Steam ignores it | Pass, 2026-12-28, 0.1.4 |

### Adding it to Steam

| # | Do this | Expected | Result |
|---|---|---|---|
| 41 | From 0.1.6: remove SplitSteam from Steam, and run `splitsteam add-to-steam` with Steam open | It's in the library within 15 seconds, with the launch option `play`. It starts from there | Pass, 2026-12-30 |

### The join screen

| # | Do this | Expected | Result |
|---|---|---|---|
| 43 | From 0.1.7: start SplitSteam on the desktop, and press a button on each controller | The join screen fills the main screen. Each press fills a place, and says which controller it is | Pass, 2026-12-30 |
| 44 | Use only a controller: D-pad and left stick to change the layout, then go to Start | The preview shows the layout. Both players can do this, and Steam on the PC doesn't react | Pass, 2026-12-30. The preview shows the layout now, and the background stays the same |
| 45 | Press B (○) on one controller, then any button | They leave, and join again after about a second | Pass, 2026-12-30 |
| 46 | Choose Start | "Starting", until both players' Steam appears in the chosen layout | Pass, 2026-12-30 |
| 47 | Start it again, join with one controller, and choose Exit | Back in Steam within a few seconds, and it reacts to the controllers | Pass, 2026-12-30 |
| 48 | The same as 43 to 47 in Game Mode | The same | Pass, 2026-12-30 |

### Updating from the join screen

| # | Do this | Expected | Result |
|---|---|---|---|
| 49 | From 0.1.8: go up to "Check for updates", and choose it | The button says that this is the newest version | Pass, 2026-12-30 |
| 50 | The same without a network connection | It says that it can't look for updates, and OK goes back | Pass, 2026-12-30 |
| 51 | When a newer version exists: choose "Update now" | It shows what it does, and comes back with "Updated to …". Both players join again | Pass, 2026-12-30 |
| 52 | When an update says that it asks for your PC password: type a wrong one, then the right one, with a keyboard | Only dots appear. It asks again after the wrong one, and then updates | Pass, 2027-01-01. Also with a controller on the on-screen keyboard: the wrong one and the right one |
| 53 | The same with only a controller, in Game Mode | The same | Pass, 2026-12-30 |

## SteamOS on a Steam Deck

SteamOS with KWin 6.7.3, Podman 6.0.2 and a 1280x800 screen, on 2026-12-29. Its own
controls only show up as a virtual "Microsoft X-Box 360 pad 0", so they can't join yet.

| # | Do this | Expect | Result |
|---|---|---|---|
| 54 | Run the installer in Desktop Mode | It says SteamOS, and ends with "Done!" | Pass, 0.1.8 with the installer from the branch |
| 55 | `splitsteam doctor` | Only ticks | Pass, 0.1.8 |
| 56 | `splitsteam play` right after installing | The join screen opens within a few seconds | Fail, 0.1.8: it didn't open in 20 seconds. 0.1.9 prepares the image while installing. Not tested, because the disk was full |
| 56a | With the installer that asks for a place, after uninstalling: install, and choose the SD card when asked | The card is in the list, with its free space. At the end, "Big files are now in …" and `splitsteam doctor` shows the storage. `df -h ~` hardly changes | Pass, 2026-12-30 |
| 56b | Shut down, take the card out, start, and run `splitsteam doctor` | It says that the drive isn't there. Nothing is written in its place | |
| 57 | Join with two external controllers, and choose Start | Two Steam logins, each in half of the screen. Steam on the Deck doesn't react to the controllers | Pass, 2026-12-30 |
| 58 | Shut down both players | Back on the desktop, and the controllers work there | Pass, 2026-12-30 |
| 59 | 56 to 58 in Game Mode | The same | Pass, 2026-12-30 |
| 60 | After an update of SteamOS: `splitsteam doctor` | Only ticks. The controller service is still there | |

If something fails: `splitsteam logs join`, `splitsteam logs play` and `splitsteam logs kwin`.

## Games with problems

| Game | Problem | What helped |
|---|---|---|
| Left 4 Dead (32-bit, DirectX 9), 0.1.3 | "No D3D device" at the start, on a 1920x2160 half of a 4K screen. Works on the PC itself. For the players it had chosen full-screen by itself, with an unknown aspect ratio (`aspectratiomode` -1) | `-windowed -noborder -w 1920 -h 2160` in the launch options. It then fills the whole half |

## Non-Steam games

On the machine with EmuDeck, after both players have logged in to Steam once. Test 61 also
works with any other non-Steam game.

| # | Do this | Expected | Result |
|---|---|---|---|
| 61 | Start a session | The terminal says "Giving p1 this PC's non-Steam games", and the same for p2. Both libraries show them, with their pictures | Pass, 2026-12-30 |
| 62 | Start the same emulator game for both players | Both run, and each controller only controls its own | Pass, 2026-12-30 |
| 63 | Save in the game as both players, quit, and start again | Each player has their own save | |
| 64 | Start that game on the PC itself, without SplitSteam | Your own save, as before | |
| 65 | In a player's emulator, open a file dialog and look in `.ssh` and `Documents` | Both are empty | |
| 66 | Link two copies of xemu: Settings, Network, UDP Tunnel | They find each other. Write down which addresses worked | |

## More screens and controllers

From 0.2.0. Three or more controllers are best, but 67 to 70 need only two.

| # | Do this | Expected | Result |
|---|---|---|---|
| 67 | Update from 0.1.10. Look at the join screen | It asks for the PC password once. The join screen shows both players by their names in Steam, and their saves are still there | Pass, 2026-12-29 |
| 68 | Join with one controller, set Screens to 1 and choose Start | One Steam that fills the whole screen | Pass, 2026-12-29 |
| 69 | Join with two controllers. Press R1 on the second one, and start a local multiplayer game on screen 1 | Both controllers work in that game. Screen 2 reacts to neither | |
| 70 | Go to the screens, and press A on the second one | It changes to "New player (p3)". After Start, that screen asks for a Steam login | Pass, 2026-12-29 |
| 71 | Set Screens to 4 and start, with as many controllers as you have | Four tiles. Each one reacts only to its own controllers | |
| 72 | Set Screens to 5 | Five tiles that fill the screen. The first is twice as wide as the others | Pass, 2026-12-29 |
| 72a | Set Screens to 5, choose "Same as the others" for Screen 1, and start | Three tiles above two, and black next to them | |
| 72c | Choose 16:9 for Picture, and start Left 4 Dead without any launch options | It starts, without "No D3D device" | |
| 73 | Set Screens to 2, and join with three controllers | The third waits, and Start is grey until it presses L1 or R1 | |
| 75 | While two controllers share a screen: turn one of them off and on. On the Deck too | It works on the same screen again. If not: `splitsteam logs broker` | |

## Storage

| # | Do this | Expected | Result |
|---|---|---|---|
| 77 | Open Storage on the join screen, with a controller | Each player appears with a size within a minute. Choosing one shows what it's made of | Pass, 2026-12-29, 0.3.0 |
| 78 | Under Storage, note how much the drive has free, and choose "Clear caches" for one player | The free space grows by about the size that was shown. The player still starts, and is logged in | |
| 79 | Remove a game that a player downloaded, then start that player | Steam shows it as not installed. The PC and the other players still have theirs | |

## The PC's games in layers

The player should own these games too. Use a small one that is installed on the PC, and that
the player doesn't have a copy of. If they do, remove it under Storage first.

| # | Do this | Expected | Result |
|---|---|---|---|
| 81 | Start a session | The game shows up as installed, with "Play". It starts, and nothing is downloaded | Pass, 2026-12-30 |
| 82 | Play it as two players, on two screens | Both run | Pass, 2026-12-30 |
| 83 | End the session. Look at Storage for that player | "Undo changes to the PC's files" is small. "Remove games" doesn't list the game | |
| 84 | Start the game on the PC itself | It works as before | Pass, 2026-12-30 |
| 85 | Uninstall the game in the player's Steam, and start a new session | It stays uninstalled for this player. The PC and the others have it. Steam may say that it couldn't remove a folder | |
| 86 | After an update of a game on the PC: start a session | The player can play without downloading the update | |
| 87 | On the Deck, with a game on the SD card and one on the internal drive: start one of each | Both start, or the terminal says which drive can't have layers. Write down the message | |

## More cleaning up

| # | Do this | Expected | Result |
|---|---|---|---|
| 88 | Under Storage, choose "Reinstall Steam" for a player, and start them | Steam downloads itself, which takes a few minutes. Write down if they are still logged in. Their games are still there | |
| 89 | Change a setting that one of the PC's games keeps in its own folder. Then, under Storage, undo the changes to that game | The setting is back to what the PC has | |
| 90 | After test 85, undo the changes to the game that the player uninstalled | The player has it again the next time | |
| 91 | Delete the data of a small Windows game with Steam Cloud, and start it | It starts as if it's new, and gets its saves from the cloud | |
| 150 | After 0.7.1: open the games of a player under Storage, and choose "Sorted by size" | The list is sorted by name, and by size again if you choose it once more | |
| 151 | There, choose "Remove all games", and confirm. Start that player | Their downloads are gone, and the free space grows. The PC's games are still in their library | |

## Uninstalling

These delete all players on the PC. Do them last, or before a fresh start.

| # | Do this | Expected | Result |
|---|---|---|---|
| 92 | Run the one-liner while SplitSteam is installed | A numbered menu, with Uninstall. Enter alone never deletes anything | Pass, 2026-12-30 |
| 93 | Choose Uninstall, with Steam open. Type `uninstall`. Close Steam when asked, and press Enter | "SplitSteam is uninstalled", without "Still there" | |
| 94 | Open Steam | SplitSteam is gone from the library. Your other non-Steam games and your own games are still there, and one of them starts | |
| 95 | Run `ls -d ~/.local/share/splitsteam ~/.config/splitsteam ~/.local/state/splitsteam ~/.local/bin/splitsteam; podman images; ls /etc/systemd/system \| grep splitsteam` | No file is found, and nothing named SplitSteam is listed | |
| 95b | Run the one-liner again, now that nothing is installed | A menu with Install, Uninstall and Exit. Exit changes nothing | |
| 96 | Compare `df -h ~` with before | The space of the players and the image is back. On Btrfs, that can take a minute | |

## Name and pictures

The names of the picture files come from what other projects describe, not from Valve.

| # | Do this | Expected | Result |
|---|---|---|---|
| 97 | Look at SplitSteam in your Steam library, on the desktop and in Game Mode | A cover with four screens, and a wide background with the logo at the bottom left | |
| 99 | Choose a cover of your own for it in Steam, and run the one-liner again with Repair | Your cover stays | |
| 100 | Remove SplitSteam from Steam, restart Steam, and run `splitsteam add-to-steam` twice | It's in the library once, with its icon and pictures. The second time, it says that it's already there | |

## Screen saver

Tested here with the real lock screen of KWin 6, but not with a whole desktop. In Game Mode, Steam's own screen saver came
up over the whole screen with 0.13.1.

| # | Do this | Expected | Result |
|---|---|---|---|
| 102 | In Desktop Mode, set the screen to lock and turn off after 1 minute, in the system settings. Start a session, and touch nothing for 3 minutes | The picture stays on | |
| 103 | End the session, move the mouse, and then touch nothing for 2 minutes | The screen locks and turns off, as before | |
| 104 | On the Deck in Game Mode, set the shortest time to sleep. Start a session, and play with a controller for longer than that | Write down if the screen gets dark, or the Deck sleeps | |
| 230 | With the version after 0.13.2, in Game Mode: in Steam's Settings, Power, set "Start screensaver after" to the shortest time. Start a session, play with controllers, and don't touch a keyboard or mouse for twice that time | No screen saver, and the picture doesn't get darker | |
| 231 | End the session, and touch nothing for that time | Steam's screen saver starts, as before | |
| 152 | While a game runs on two screens, put the PC to sleep with its power button or from the desktop. Wake it, and wait 10 seconds | Both games are still there, with picture and sound, and each controller works in its own game. Write down what doesn't | |

## SD card, after the fix

The Deck's error was repeated here with the same kind of folder and a similar `crun` (1.27), and
the fix makes it go away.

| # | Do this | Expected | Result |
|---|---|---|---|
| 105 | On the Deck, run the installer and choose the SD card | "Player image is ready", and "Big files are now in …" | Pass, SteamOS 3.9.10, 0.5.3 |
| 106 | Start a session with two players from the card, log in, and quit | It works as from the home folder | Pass, 2026-12-30, 0.5.3 and later. A controller lost its connection once, and didn't come back: see 75 |
| 108 | After the session, run `podman unshare grep -c splitsteam-drives /proc/self/mountinfo` | 0 | |
| 109 | Uninstall | The `splitsteam` folder on the card is gone, and your own games there are still there | |

## Way out with a controller, new players, and restarting one

110, 115, 115b and 80 follow one new player. The second screen has a player who has logged in before.

| # | Do this | Expected | Result |
|---|---|---|---|
| 111 | In Desktop Mode, while both play a game: press Guide five times quickly, and hold it the last time for 2 seconds | Both screens close within half a minute, and Steam on the PC can use the controllers again | |
| 112 | The same in Game Mode | You are back in Game Mode | Pass, 2026-12-30, Bazzite Game Mode, 0.7.0 |
| 113 | Press Guide five times quickly without holding it, and hold it once for 3 seconds | The session goes on | Fail, 2026-12-30: everything closed. A hold within four seconds of the first press counts as the last press, so the step was unclear. 113a and 113b replace it |
| 113a | Press Guide five times quickly, don't hold it, and leave it alone for 10 seconds | The session goes on | Pass, 2026-12-30, 0.7.1 |
| 113b | Then hold Guide once for 3 seconds | The session goes on | Pass, 2026-12-30, 0.7.1 |
| 142 | After 0.7.1: press Guide five times quickly, wait two seconds, and hold it for 3 seconds. The same with three presses | Neither closes the session or opens the menu | Pass, 2027-01-01, 0.8.0 |
| 143 | Then do both without the wait | Three presses and a hold open the menu, and five end the session | Pass, 2027-01-01, 0.8.0 |
| 110 | With non-Steam games on the PC, start two screens. One has "New player" | "New on screen …" before the start. That screen says that the first time takes a few minutes | |
| 115 | Log in to Steam there | The PC's Steam games are there, with "Play". Write down if they only appear after a restart | |
| 115b | Choose "Restart" in that player's Steam menu. Not "Restart Steam", if there is one | "Restarting Steam…", then Steam, at the same place. The other player keeps playing. The PC's non-Steam games are there, and the controller works on that screen only | |
| 80 | End the session, and choose "Delete player" for them under Storage | They are gone from the list. If you start them again, they have to log in | |
| 117 | Choose "Restart" with only one player | The screen comes back, and the session goes on | Pass, 2026-12-30 |

## The menu while you play

| # | Do this | Expected | Result |
|---|---|---|---|
| 119 | While two play a game: press Guide three times quickly, and hold it the last time for a second | The join screen is over the games, which are faintly visible. Write down if the games pause | Pass, 2026-12-30, Bazzite Game Mode, 0.7.0, over Steam itself. Not yet with games |
| 121 | While a game runs on both screens, open the menu, press buttons and move the sticks. Choose Resume. If Steam's menu is open, close it with B | In the menu, only the join screen reacts. After that, both play on where they were, and both controllers work. Write down the game if one doesn't | |
| 122 | Open the menu with a third controller that nobody uses, press a button to join, choose 3 screens and Resume | The two games go on, smaller. The third screen says "Starting Steam…", and then shows Steam | Pass, 2026-12-30, Bazzite Game Mode, 0.7.0, with Steam itself and no game |
| 123 | In the menu, choose a screen, and swap it with another player. Resume | The games change places, and each controller stays with its player | |
| 124 | In the menu, take a controller to another screen with R1, and Resume | It works only on that screen | Pass, 2026-12-30, Bazzite Game Mode, 0.7.0, in Steam itself |
| 126 | Look at a game that got another size | The picture fills its screen without being stretched. Write down how sharp it is | 2026-12-30, Bazzite Game Mode, 0.7.0: the size is fine, but the old shape doesn't suit a screen of another shape. 0.7.1 changes that: see 135 to 139 |
| 127 | In the menu, choose "End for everyone" | It asks first. Then all screens close, and Steam on the PC can use the controllers again | |
| 128 | Open the menu, and then press Guide five times and hold it | Everything closes | |
| 129 | 119 to 121 in Desktop Mode | The same | |

## Texts on empty screens

| # | Do this | Expected | Result |
|---|---|---|---|
| 130 | Start a session with two players | "Starting Steam…" on each screen, until its Steam appears. Write down how long a screen is black without a text | Pass, 2026-12-30, Bazzite Game Mode, 0.7.0. No long black screen |
| 133 | Choose "Shut down" in one player's Steam menu | "Closing Steam…", then "… has closed Steam", and how to play again | Pass, 2026-12-30, Bazzite Game Mode, 0.7.0 |
| 134 | After that, open the menu. Set Screens one higher, and Resume | That player's Steam starts again | |

## A new resolution while you play

| # | Do this | Expected | Result |
|---|---|---|---|
| 135 | Start with two players side by side, and Picture on Fill | Steam looks as before on both screens | Pass, 2026-12-30, 0.7.1 |
| 136 | In the menu, choose Stacked, and Resume | Within a few seconds, Steam fills both screens without black sides, and is sharp | Pass, 2026-12-30, 0.7.1 |
| 137 | Add a third screen, and then remove it | The same after each change | Pass, 2026-12-30, 0.7.1 |
| 138 | Start a game on each screen, and change the layout | Write down if each game changes its resolution, or is scaled with its old shape. It must not be cut off, tiny or stretched | Pass, 2026-12-30, 0.7.1 |
| 139 | Start with 16:9 for Picture, and change the layout while you play | The picture is 16:9, as large as the screen allows, and centred, before and after. A game's settings offer that resolution | |
| 140 | Start a game, open Steam's menu over it, and use the on-screen keyboard | They work as before | |
| 141 | Play a demanding game. If it isn't smooth, put `gamescope_args=--xwayland-count 1` in the settings and compare | No difference | |

## Everyone on the join screen

From the version after 0.7.1. Tested here with a real KWin, and pictures of up to eight controllers.

| # | Do this | Expected | Result |
|---|---|---|---|
| 144 | Join with two controllers, and move with both at the same time | Each has its own colour, and P1 or P2 at what it has selected. If both select the same, it's white, with both names | Pass, 2027-01-01, 0.8.0 |
| 145 | Go up with the D-pad, from Start to the top | Picture, Layout, Screens, then the screens on the left, then Storage | Pass, 2027-01-01, 0.8.0 |
| 146 | On the screens, press right a few times, with 2 × 2 too | It goes around all screens. Up and down go to the one above or below | Pass, 2027-01-01, 0.8.0 |
| 147 | Press A on a screen, and choose somebody. Meanwhile, press buttons on the other controller | A list of players, in the colour of the first controller. The other one can't change it. After that, the screen has the player you chose | Pass, 2027-01-01, 0.8.0 |
| 148 | Press L1 and R1 on both controllers | Each still goes to another screen | Pass, 2027-01-01, 0.8.0 |
| 149 | Repeat 144 to 148 in the menu while you play | The same, and nothing happens to the games before Resume | Pass, 2027-01-01, 0.8.0 |

## The menu with Select

From the version after 0.8.0. An 8BitDo Lite 2 could open neither Steam's menu nor ours with its Home button
(2027-01-01, 0.8.0), so now Select does the same as Guide, on all controllers.

| # | Do this | Expected | Result |
|---|---|---|---|
| 153 | While you play with an 8BitDo Lite 2: press Select (the − button) three times quickly, and hold it the last time for a second | The join screen is over the games. If not, run `splitsteam doctor --input`, press Select, and write down which name appears | |
| 154 | The same with a controller that has a Guide button, once with Select and once with Guide | The join screen, both times | |
| 155 | In a game that uses Select, press it six times quickly without holding it. Wait two seconds, and hold it for 3 seconds | Only the game reacts | |
| 156 | Press Select five times quickly, and hold it the last time for 2 seconds | Everything closes | |

## Our own KWin

From the version after 0.8.1. Tested here with real containers, two windows, the join screen and a desktop at 150%, but
without a graphics card, Gamescope or Steam, and with a slightly older KWin than the image has.

Before: open SplitSteam's Properties in Steam, and change the launch options from `play` to `play --kwin own`. The
join screen says `kwin=own` at the top right. `kwin=pc` there means that the PC's is used. Play the same game before and after that, with the same
layout, so that you can compare.

| # | Do this | Expected | Result |
|---|---|---|---|
| 157 | In Desktop Mode, start SplitSteam | The join screen fills the screen, without the panel, and says `kwin=own` at the top right | Pass, 2027-01-01, Steam Deck, 0.9.1. Pass, 2027-01-01, Bazzite, 0.9.2 |
| 158 | Start two players, and play | Both have their half, sharp and without borders. Sound and controllers work | Pass, 2027-01-01, Steam Deck, 0.9.1. Works on Bazzite, 0.9.2 |
| 159 | Compare speed, stutter and delay with `kwin=pc` | No difference that you notice. Write down the frame rate for both | Pass, 2027-01-01, Steam Deck, 0.9.1. No frame rates written down |
| 160 | Open the menu, change the layout, swap the players, and Resume | As before | Pass, 2027-01-01, Steam Deck, 0.9.1 |
| 161 | Press Alt+Tab, and come back | You get to other windows of the PC, and back to all players at once | Pass, 2027-01-01, Steam Deck, 0.9.1. Pass, 2027-01-01, Bazzite, 0.9.2 |
| 162 | End the session | The desktop is as before, and no window is left | Pass, 2027-01-01, Steam Deck, 0.9.1 |
| 163 | 157 to 160 and 162 in Game Mode | The same. If the screen stays black or shows Steam, write that down with `splitsteam logs kwin` | Pass, 2027-01-01, Steam Deck, 0.9.1. Also works on Bazzite, 0.9.2. Speed there not compared yet |
| 164 | During a session, run `pkill -9 -f "splitsteam play"` in a terminal. Start SplitSteam again | The players disappear within a few seconds, and the next start works | Pass, 2027-01-01, Steam Deck, 0.9.1 |
| 165a | Use the mouse on both players with `kwin=own`, in Desktop Mode | Clicks land where the cursor is, for the player below it | Fail, 2027-01-01, Steam Deck, 0.9.1: at first clicks went to the wrong player or the wrong place, and later not. Cause unknown |
| 165 | Change the launch options back to `play` | The join screen says `kwin=pc`, and all is as in 0.8.1 | Pass, 2027-01-01, Steam Deck, 0.9.1 |

## Starting without a controller

From the version after 0.9.0. Tested here with the join screen only.

| # | Do this | Expected | Result |
|---|---|---|---|
| 166 | Start SplitSteam in Desktop Mode, don't join with a controller, and click Start | Both players start. Their Steam can be used with the mouse and keyboard | |
| 167 | Click the other screen, and type there | Only that one reacts | |
| 168 | Press Guide or Select three times on a controller, and hold the last press. Join, and Resume | The controller works on its screen | |
| 169 | The same as 166 on a Steam Deck in Game Mode, with its touchscreen or trackpad and without other controllers | Write down what works | |

## The menu keeps controllers connected

From 0.9.2. The unit tests use a fake kernel, so only these show that it works.

| # | Do this | Expected | Result |
|---|---|---|---|
| 170 | Play Megabonk on both screens. Open the menu and choose Resume, without changing anything | Both controllers work at once, and the game never says that one is gone | Pass, 2027-01-01, Bazzite with `kwin=own`, 0.9.2 |
| 171 | In the menu, press buttons and move both sticks and the triggers. Resume | The game did nothing meanwhile | Pass, 2027-01-01, Bazzite with `kwin=own`, 0.9.2 |
| 172 | Hold a stick and a trigger while you open the menu with Guide or Select | The game stops walking and shooting when the menu opens, and nothing is stuck after Resume | Pass, 2027-01-01, Bazzite with `kwin=own`, 0.9.2 |
| 173 | In the menu, press Guide or Select five times, and hold the last press | Everything ends, as before | Pass, 2027-01-01, Bazzite with `kwin=own`, 0.9.2 |
| 174 | In the menu, take a controller to another screen with R1. Resume | It works only there. The game that it came from may say that it's gone | Pass, 2027-01-01, Bazzite with `kwin=own`, 0.9.2 |
| 175 | Repeat 170 with each kind of controller that you have, with a cable and with Bluetooth | The same | Pass with an 8BitDo Lite 2, 2027-01-01, 0.9.2. Others not written down yet |
| 176 | Open the menu while the controller vibrates | Write down if it goes on vibrating until Resume | |

## Only our own KWin

From the version after 0.9.2. The PC's KWin and KDE's tools are no longer used.

| # | Do this | Expected | Result |
|---|---|---|---|
| 177 | Update from the join screen in Desktop Mode, with `play --kwin own` still in the launch options | It starts again by itself. No label at the top right | |
| 178 | Set the launch options to only `play`, and start in Desktop Mode and in Game Mode | Both work, and the picture is as sharp as before | |
| 179 | In Desktop Mode, set the screen to turn off after 1 minute. Play for 3 minutes with only controllers | It stays on. Some time after you exit, it turns off | |
| 180 | In Desktop Mode with a scale of 125% or 150% | The tiles fill the screen, and are sharp | |
| 181 | In Desktop Mode with two monitors connected | All players are on one of them, at its full size | |
| 182 | During a session, in a terminal: `splitsteam doctor --input`, and press buttons | It lists the players' controllers | |
| 183 | On Bazzite with GNOME, if you have it: install, and play | The installer warns that it's untested. Write down what happens | |

## Other Linux systems

From the version after 0.10.0. A live USB is not enough: the player image needs about 7 GB. Use an installed
system, with AMD graphics. Write down its name and version.

| # | Do this | Expected | Result |
|---|---|---|---|
| 184 | On Bazzite: update, and look at the installer's output | No new question, and no new rule for `/dev/uinput` | |
| 185 | On Bazzite: start SplitSteam from the PC's menu, with Steam closed | It works as from Steam | |
| 186 | On Fedora, Arch or Ubuntu 24.04 or newer: run the installer | If something is missing, it shows the command and asks. It ends with "Done!" | |
| 187 | There: `splitsteam doctor` | Only check marks | |
| 188 | There: start from the menu, and play with two controllers | Both have their own Steam. Controllers only work on their own screen | |
| 189 | There: start a Windows game on both screens | It starts. If not, send `splitsteam logs p1` | |
| 190 | There: uninstall | `/etc/udev/rules.d/70-splitsteam.rules` and the entry in the menu are gone | |

## Your own folders

| # | Do this | Expected | Result |
|---|---|---|---|
| 191 | Update in a terminal, and answer `y` to "Open the settings now?" | The file opens in a text editor, and explains all settings. If you had a file already, it's unchanged | |
| 192 | Change nothing, and start | The PC's games and emulators are there as before | |
| 193 | Put a file in a new folder `/data/test` or `/srv/test`, set `folders=~:` and that folder, and add a non-Steam game that opens something in it | It works for the players. What they change isn't on the PC | |
| 194 | Set `folders=~/Emulation`, or another folder in your home, and start | Only that is visible. Your Steam games are still there | |

## A portable drive

| # | Do this | Expected | Result |
|---|---|---|---|
| 195 | Part 1 of [the guide](PORTABLE.md), on an AMD PC | SplitSteam runs from the external drive. `/boot/efi` is on it. The PC's own system starts as before | |
| 196 | Part 2, on another AMD PC | The same logins and games. Controllers work | |
| 197 | Part 3, and start the PC with the RTX 3080 | The desktop appears. Send what part 4 asks for | |
| 198 | Start the AMD PC again, and choose the version for AMD | The desktop appears, and SplitSteam still works | |

## Back to Steam

| # | Do this | Expected | Result |
|---|---|---|---|
| 199 | Restart the PC into Game Mode, start SplitSteam, play, and choose "End for everyone" | Steam's library appears within a few seconds, without "Abort game". If not, send `splitsteam logs play` | Fail, 2027-01-02, before the fix |
| 200 | Start it again, and let all players choose "Shut down" | The same | |
| 201 | Start it again, and close it with five presses of Guide or Select | The same | |

## Storage by what it frees

| # | Do this | Expected | Result |
|---|---|---|---|
| 202 | Open Storage, a player, and "Remove games" | The game that frees the most is first. Each says "Also on this PC" or "Not on this PC", and that's right | |
| 203 | Remove one that is also on this PC, and start that player | The game is in their library, without downloading | |

## Reset an app or game

With Megabonk, which keeps its picture's size for player 1.

| # | Do this | Expected | Result |
|---|---|---|---|
| 241 | On the join screen, open Storage, player 1, and "Reset an app or game" | Megabonk is there, with a size and a date. Steam isn't, and nothing of sound or the desktop | |
| 242 | Choose Megabonk. Read the question, and choose "Reset" | "Cancel" was chosen first. It says that settings and saves go. Afterwards Megabonk isn't in the list, or only the one by Proton | |
| 243 | Start with two screens, and start Megabonk as player 1 | It fills player 1's part of the screen. If it doesn't, turn off Steam Cloud for it and try 242 again | |
| 244 | End the session. Open Storage, player 1, "Backups of apps and games", Megabonk, and choose "Put back" | It asks first. Then there is a new backup, of what Megabonk made in 243 | |
| 245 | Start Megabonk as player 1 again | It has the old size and settings again | |
| 246 | Reset it again, and then delete all its backups, one at a time | They are gone from the list, and the row for backups too | |
| 247 | Look at player 2's Megabonk | Nothing has changed there | |

## Settings, and our own Podman

On Bazzite, which has a Podman of its own.

| # | Do this | Expected | Result |
|---|---|---|---|
| 204 | Update, and start | All is as before. On the join screen, "Settings" says "Now: This PC's" for Podman | |
| 205 | Open Settings | On top is what SplitSteam is, and below that what it uses, with a line that says what for: SplitSteam, Podman, Gamescope, KWin, Mesa and the system. None is "unknown" | |
| 206 | Turn off "This PC's games and files", and choose "Restart SplitSteam" | It starts again by itself. The players don't see the PC's games. Turn it on again the same way | |
| 207 | Choose "SplitSteam's own" for Podman, wait, and restart | The join screen appears again. Two players start, with their logins and games. If not, run `splitsteam settings podman=auto` and send `splitsteam logs play` and `splitsteam logs install` | Fail, 0.13.0: windows on top of each other, no menu, and the second start hangs |
| 208 | With that, play the same game over the LAN, use non-Steam games, and close with "End for everyone" | All of it works, and Steam's library comes back without "Abort game" | |
| 209 | The same in Game Mode, and after restarting the PC | It starts | |
| 210 | Change back to "This PC's" | Quick, without a download | |
| 211 | In Settings, choose "Remove…" for the unused player image | The row is gone. `podman images` still has SplitSteam's image, because that one is used | |
| 221 | In Settings, go down with the controller to the end, and up again | The page moves along, and what is chosen is always visible. At the end are Back and the settings that are only in the file | |
| 222 | Change two settings with left and right, without a restart between them | Each says what is used now, in yellow with what comes after a restart. "Restart SplitSteam" is at the bottom | |
| 223 | Restart the PC. Then repeat 207 with the next version, with two players, and open the menu with Guide three times | The players are next to each other, and the menu opens | Pass, 0.13.1 |
| 224 | With SplitSteam's own Podman, end everything with Guide five times. Start again, three times in a row | It ends and starts each time | Pass, 0.13.1 |
| 225 | In Game Mode, change a setting, and choose "Restart SplitSteam". Once with each Podman | The join screen comes back within half a minute, without "Abort game" | Pass, 0.13.1 |
| 226 | In the menu, give P1's controller to player 2, play, and give it back. Once with gyro off, and once on | It works for player 1 again, in Steam and in a game | Fail, 0.13.1: a player who had a controller when their Steam started loses it when the menu opens, and for good. Others are fine |

## Gyro and touchpads

With a PS4 or PS5 controller, and Steam Input on for that controller in the players' Steam. First without it: once with a cable, and
once over Bluetooth if that works for you.

| # | Do this | Expected | Result |
|---|---|---|---|
| 212 | In Settings on the join screen, turn on "Gyro and touchpads", and choose "Restart SplitSteam" | It starts again. The controller joins as before | |
| 213 | Start with two screens. In that player's Steam, open Settings, Controller | The controller has its real name, and there is something to set for gyro | |
| 214 | Give a game a layout with the gyro as mouse or stick, and move the controller | The picture follows. Nothing happens on the other screen | |
| 215 | Move a finger over the touchpad, in a game and in Steam | It does what the layout says. The PC's pointer doesn't move | Pass, PS5 |
| 216 | While playing, turn the controller off and on | It's back for the same player, and the gyro works again | |
| 217 | Open the menu with Guide three times, and go around in it | The menu works. The game doesn't react, also not to gyro and touchpad | |
| 218 | Close the menu, and play on | Buttons, sticks and gyro work in the same game within a few seconds. Say which game, and if Steam shows a message | |
| 219 | Give the controller to the other player in the menu | Its gyro works there, and no longer for the first player | |
| 220 | End the session | The PC's Steam has the controller again, with gyro, and its touchpad moves the PC's pointer as before | |
| 227 | With the next version and gyro on, start with a controller for each of two players. Open and close the menu three times, and play a few seconds each time | Both controllers work each time, in Steam and in a game. Say if the game notices that they were gone | |
| 228 | In the menu, give P1's controller to player 2, resume, and give it back | It works there, and then for player 1 again, with gyro | |
| 229 | Look at Steam's list of controllers in Settings, Controller, after 228 | Each controller is there once, not twice | |
| 239 | With the next version, play Megabonk with a PS5 controller and gyro on. Open and close the menu three times | The controller works each time. Before, the game lost it for good | |
| 240 | The same while tilting the controller and with a finger on the touchpad, and in an emulator | Nothing moves in the game while the menu is open. Say which emulator | |

With Valve's new Steam Controller on its puck. The setting "Gyro and touchpads" doesn't matter for it.

| # | Do this | Expected | Result |
|---|---|---|---|
| 232 | Press A on it on the join screen | It joins as "Steam Controller". Stick and D-pad move its cursor, and the touchpads no longer move the PC's pointer | |
| 233 | Start with two screens. In that player's Steam, open Settings, Controller | Steam shows a Steam Controller, and it works. Nothing happens on the other screen | |
| 234 | In a game, use the sticks, both touchpads, the back buttons and gyro, and feel for vibration | All of it does what the layout says | |
| 235 | Press the Steam button three times, and hold it. Go around in the menu, and close it | The menu works, the game doesn't react, and afterwards the controller works in the same game, as if nothing happened. Say which one | |
| 236 | Give it to the other player in the menu, play, and give it back | It works for the right player each time | |
| 237 | Turn it off and on while playing | It works again for the same player | |
| 238 | End the session | The PC's Steam has it again | |

If 213 or 233 fails, send `~/.local/share/splitsteam/players/p1/home/.local/share/Steam/logs/controller.txt`, with the number of that player.
