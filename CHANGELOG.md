# Changelog

The installer shows these bullet points before an update. Keep them short and
about what the player notices.

## Unreleased

## 0.13.3

- Steam's screen saver no longer starts in Game Mode while you play

## 0.13.2

- With "Gyro and touchpads" on, a controller that was there from the start keeps working after the menu, and can come back to the same player

## 0.13.1

- SplitSteam's own Podman works on a PC that also has one. Before, windows were on top of each other, the menu didn't open, or nothing started
- After a crash and a change of Podman, no old player keeps running in the background
- Settings says "frames per second" instead of "pictures per second"

## 0.13.0

- Settings is now one page: what SplitSteam is, which software it uses and what for, and each setting with its choices and what is used now
- First test of gyro and touchpads on PS4 and PS5 controllers. It's off. Turn it on in Settings on the join screen

## 0.12.0

- New page "Settings" on the join screen: choose which Podman is used and if the players see this PC's games, and look up all versions
- SplitSteam brings its own Podman, so a PC without one needs no package for it. If your PC has Podman, nothing changes, and you can choose
- `splitsteam settings NAME=VALUE` changes a setting without opening the file

## 0.11.1

- In Game Mode, closing SplitSteam takes you back to Steam, and no longer to a black screen that says "Abort game"
- Storage sorts by how much space you get back, and shows that first. Each game says if it's also on this PC

## 0.11.0

- SplitSteam is built for Bazzite and SteamOS, and now also installs on other Linux systems that have what it needs. If something is missing, the installer says what, and can add it with rpm-ostree, dnf, apt, pacman or zypper
- New setting `folders`: which of your PC's folders the players can see, wherever you keep your games. `splitsteam settings` opens the settings file, which now explains everything that you can change
- SplitSteam is also in your PC's menu, so it starts without Steam on the PC
- Your PC's games are also found if your Steam comes from Debian, Ubuntu, Flatpak or Snap

## 0.10.0

- SplitSteam always uses its own KWin now, and needs nothing of the PC's KDE. The launch options in Steam can be just `play` again
- The setting `kwin` and the label on the join screen are gone. `--kwin` in the launch options does no harm
- Known problem: on the desktop, clicks can go to the wrong player while a game captures the mouse. Controllers are fine
- `splitsteam doctor --input` works again during a session

## 0.9.2

- Opening the menu no longer disconnects the controllers, so games such as Megabonk keep working after it. Games don't pause by themselves any more when it opens
- `splitsteam logs play` no longer loses lines in Game Mode

## 0.9.1

- You can start without any controller, and use the mouse and keyboard on the screen that you click

## 0.9.0

- SplitSteam comes with its own KWin, which shows the players' windows. To try it, change the launch options in Steam from `play` to `play --kwin own`. The join screen says which one is used. Later, this makes SplitSteam work on PCs without KDE
- This update downloads the whole player image again, because KWin and newer graphics drivers are in it

## 0.8.1

- The Select button (View, Share or −) now opens the menu and closes everything like Guide and PS, on every controller. So it works on controllers without a Guide button too

## 0.8.0

- Every controller can use the join screen, with its own colour and a small P1, P2 and so on at what it has selected
- The screens come first when you go through the join screen, and left and right go around all of them. Choosing one shows a list of who can play there
- Storage: remove all games of a player at once, undo all changes, or delete all data of Windows games. The lists can be sorted by size or by name
- The Guide or PS presses that open the menu or close everything must follow each other within a second. Holding the button some time after a few presses does nothing now

## 0.7.1

- If a screen gets another size or shape while you play, Steam and many games change their resolution with it, so the picture is sharp and fills the screen

## 0.7.0

- Press the Guide or PS button three times quickly, and hold it the last time, to open the join screen while you play. Players can join, leave, swap screens and take other controllers, and the others continue where they were
- An empty screen says what is going on: that Steam starts, restarts or closes, or that the player has closed it and how to play again

## 0.6.0

- Stuck? Press the Guide or PS button five times quickly, and hold it the last time for two seconds. That closes everyone's screen
- "Restart" in a player's Steam menu starts only that player again, while the others keep playing
- New players have this PC's Steam games from their first start
- The join screen says who has to log in and restart to also see this PC's non-Steam games

## 0.5.3

- Installing on an SD card or another drive works
- The PC's games on such a drive no longer keep a player from starting

## 0.5.2

- The PC's screen saver, lock screen and sleep stay away while you play

## 0.5.1

- The installer always offers to uninstall, also after an install that failed halfway
- Uninstalling also removes what such an install left behind

## 0.5.0

- SplitSteam has an icon, and its own pictures in your Steam library. Pictures that you chose stay

## 0.4.0

- The installer always asks what to do: update, repair, reinstall, go back or uninstall
- Uninstalling removes everything, also the players, their games and the entry in Steam

## 0.3.0

- See what each player takes on your drive, under Storage on the join screen
- The PC's games take no extra space for the players, on any Linux file system or drive
- Update a game on the PC, and all players have the update
- Remove a player's games, clear their caches, or delete a player completely
- Undo a player's changes to the PC's files, delete a game's data, or reinstall their Steam

## 0.2.0

- Up to eight screens, each with its own Steam. Choose how many on the join screen
- With an odd number of screens, choose if screen 1 is larger or the same as the others
- Choose the picture's shape for everyone: fill the screen, 4:3, 16:9 or 21:9
- Up to sixteen controllers. Switch screens with L1 and R1, and share one if you like
- One controller is enough to start
- The join screen shows who plays on each screen, by their name in Steam

## 0.1.10

- Choose where the big files go when you install, such as an SD card
- Experimental: both players get the PC's non-Steam games, such as emulators, with their own saves

## 0.1.9

- Experimental: can be installed on SteamOS, for a Steam Deck with two external controllers
- The first start after installing or updating is no longer slow

## 0.1.8

- Check for updates on the join screen, and install them there
- If an update needs your password, type it on a keyboard or with a controller

## 0.1.7

- A join screen: see who has joined, choose how to split the screen, and start
- It works with only a controller, and explains how to get back out

## 0.1.6

- The installer asks to add SplitSteam to your Steam library. Or run: splitsteam add-to-steam
- Update without looking up the command: splitsteam update

## 0.1.5

- Steam on this PC can use the controllers again when SplitSteam exits, without reconnecting them

## 0.1.4

- Works in Game Mode, when you add SplitSteam to Steam yourself
- Steam on this PC no longer reacts to the players' controllers, or the Guide button
- When one player quits, the other one keeps the screen
- See what happened when Steam started it: splitsteam logs play

## 0.1.3

- "Shut down" and "Restart" in a player's Steam menu now close that player
- When both players have shut down, SplitSteam exits
- Steam no longer says that there is no internet connection, and can leave offline mode

## 0.1.2

- Games already installed on this PC show up for both players, without downloading
- Check that each controller only reaches its own player: splitsteam doctor --input

## 0.1.1

- Both players now fill the screen, whatever its size
- Split it side by side, or top and bottom: splitsteam play --layout top-bottom
- The player logs now include network errors that were lost before

## 0.1.0

- First version: two players side by side, in Desktop Mode
