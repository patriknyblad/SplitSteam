# SplitSteam

SplitSteam divides the screen of one Bazzite PC among one to eight players. You
launch it from Steam like any other game. Each player has their own Steam
client in Big Picture, in their own container, controlled only by the controllers
that chose that screen. They can play different games, or the same game together
over a virtual LAN.

- `docs/product.md`: who it's for, and the principles that settle trade-offs
- `docs/roadmap.md`: what is done and what is next. Only there, because it goes out of date
- `docs/specs/`: how each feature should behave, built or not. Read the spec before you change a
  feature, and update it if the behaviour ends up different
- `docs/SETTINGS.md`: every setting. A new one goes there, and with an example into `paths.SETTINGS`
- `docs/glossary.md`: what our words mean. Use the same ones everywhere
- `docs/TESTING.md`: results on real hardware

## How it works

1. Steam on the host starts `splitsteam play` as a non-Steam game.
2. The CLI asks the broker, a small root service, for a session.
3. On the join screen, any button joins, and every controller can choose the screens.
4. KWin gives every screen a tile.
5. Each tile is the window of a rootless Podman container running Gamescope and Steam.
6. When all players quit, or the host exits the game, everything is cleaned up.

## Rules

- Target: any Linux PC with systemd, Wayland, x86_64 and an AMD GPU. It's built for Bazzite
  and SteamOS. Check what a PC can do, and not what it's called.
- On SteamOS, `/usr` is read-only and is never unlocked. The broker is in
  `/etc/splitsteam`, and `/etc/atomic-update.conf.d` makes system updates keep it.
- The players' Steam needs to write to `/dev/uinput`. Steam's package allows that, and where it's missing, the
  installer adds a udev rule.
- Host code is Bash and Python 3 standard library only. No pip packages.
- Prefer putting a dependency in the container image over the host.
- Never install a host package without explicit consent. Never run
  `rpm-ostree install` silently.
- Only the broker runs as root. Keep it small, and never let root execute a
  file that the user can write to.
- `players/` holds saves and installed games. Only delete there what the user chose on the
  storage pages (`storage.py`), after saying what is lost. Each choice does one thing.
- Uninstalling is the exception: it removes everything that we ever added, after the user
  typed "uninstall". So whatever SplitSteam writes somewhere new, `uninstall` must remove.
- Resetting an app moves its folder to `players/pN/backups`, and never deletes. Only what isn't an app
  is left out (`NO_APPS`), so no game needs a rule of its own.
- `storage.py` deletes and moves by name, never by a path it was given, and never follows a link out
  of a player's folder.
- Never let two Steam clients write to one library. A player sees the PC's games in layers
  (`games.py`). Steam's manifest must fit the files that it sees, so we lend it for one
  session, and take it back. A player's own games and copies are never touched.
- The PC's own files are only ever shown to players in layers (`layers.py`), so they
  can't change. Whatever is private is covered. Nothing there knows about one emulator.
  A layer can't contain its own storage, so folders above that are built up as a frame.
- `/run/media/USER` is private to the user, which keeps our containers out of drives there.
  `drives.py` opens it in Podman's mount namespace only, while we hold the lock. The
  installer runs that file alone, so it must not import anything of ours.
- Which folders, is up to the setting `folders`. Its default has the usual places of all systems, and what isn't
  there is skipped.
- `shortcuts.py` changes a player's list of non-Steam games, but only our own entries.
- Never edit Steam's files while Steam is running, and back them up first.
- The installer must be safe to run any number of times.
- The installer does everything that can fail before it switches versions.
- The installer and a session hold the same lock, `~/.local/state/splitsteam/lock`.
- `~/.local/share/splitsteam/storage` links to another drive, if one was chosen. The
  players and the image are there. There are two Podmans: the PC's, and our own, which comes with every release
  (`podman/`, `scripts/podman.sh`). They never share images, settings or locks. So run Podman through `paths.podman_command()` and
  `"${PODMAN[@]}"`, and never create a folder where a missing drive should be.
- Steam waits for everything that a game leaves running. So systemd starts Podman's own lasting process, before we
  use Podman (`game_end.py`). Nothing else of ours may outlive `play`.
- All installer output goes through the helpers in `install.sh`, so the style
  stays consistent.

## Input isolation: the important part

- `/dev/uinput` is not namespaced. Virtual pads made by Steam Input in a
  container appear on the host, and must reach only the player who made them.
- The broker finds the owner by copying the process's uinput file descriptor
  with `pidfd_getfd`, then calling `UI_GET_SYSNAME`. The player is read from the
  `SPLITSTEAM_PLAYER` environment variable.
- A player (`p1` to `p8`) is a login with its saves. It can be on any screen, and have any
  number of controllers. `paths.PLAYERS` has all of them, not only those who play.
- A controller that joined has a folder of its own (`/dev/splitsteam/cN`), where the join
  screen reads it. At the start, `assign` moves it to its player. In the menu it stays
  there, and only the menu hears it (`inputs.grab`): some games never notice that one came back.
  A program that still has the old file open loses it (`remove_nodes`).
- Each container's `/dev/input` is a bind mount of `/dev/splitsteam/pN`. The
  broker adds and removes device nodes there live.
- That folder is on devtmpfs because `/run` is mounted `nodev`.
- udev events do not reach containers. SDL uses inotify instead
  (`SDL_JOYSTICK_DISABLE_UDEV=1`).
- Gyro and touchpads are in a controller's raw file, `hidraw`. With `gyro=yes`, the broker gives it to the player too, and
  `raw-controllers.sh` links it into the container's `/dev`. Nobody can grab a raw file. So in the menu, `quiet-controllers.c`, which is loaded into Steam and games, makes the controller rest. Where that
  library is missing or doesn't know the controller, the broker takes the file away.
  SDL lists raw files from `/sys/class/hidraw`, and never tries one again that it couldn't open. So that folder is ours in the
  containers, with only what is there. The raw file comes first, and the normal one later, or Steam sees two controllers. `docs/specs/gyro-and-touchpads.md` has the details.
- Valve's Steam Controller only has a raw file that works. So we read that one ourselves (`inputs.File`, and `steam_controllers` in the
  broker), and its player always gets it, whatever `gyro` says.
- The PC's own Steam would react to the players' pads too. While a pad is a
  player's, the broker takes the PC's device files away from Steam: `hide` for the
  permissions, `revoke` for files that are already open. Steam ignores a pad that is
  only readable again, so `replug` makes its driver let go of it for a second.
- Bluetooth pads can live under `/devices/virtual/misc/uhid`. Only
  `/devices/virtual/input/` means uinput.
- Steam's own sandbox needs `seccomp=unconfined` and `unmask=ALL`. Containers
  keep players apart. They are not a security boundary.

## The containers' system bus

- Steam expects services on the system bus. Each container has a private bus,
  started by `container/system-bus.sh`. Never mount the host's bus there.
- Steam's power menu asks `login1` to turn the PC off. `power-menu.sh` listens for
  that and quits Steam. For "Restart" it leaves a note in the player's home, and
  `session.py` starts that player again. New players need that for the PC's non-Steam games,
  because Steam keeps that list per account.
- Steam asks NetworkManager if it's online. `network-status.py` answers yes.

## Windows

- All windows are called "gamescope". `kwin/tile.js` tells them apart by process
  ID, which `lib/splitsteam/tiling.py` finds below each container.
- KWin is a container of our own, for Desktop and Game Mode (`own_kwin.py`, `own-kwin.sh`).
  Only that one has `--pid host`, so that KWin sees the players' real process IDs. In Game Mode
  its window needs the label `STEAM_GAME`, or Gamescope doesn't show it.
- We use nothing of the PC's KDE, so that other desktops can work. `desktop.py` asks the desktop for its
  screens over Wayland, and keeps the screen saver away over D-Bus.
- `tiling.arrange` decides where the tiles are, for KWin, Gamescope and the join screen's
  preview. The join screen stays behind them as a black backdrop. Gamescope takes its window away
  while Steam shows nothing, so the backdrop says what is going on (`Table.what_happens`).
- The picture's shape is only a different `-w` and `-h` for Gamescope. The window stays as
  large as the tile, and Gamescope makes the rest black.
- The desktop doesn't see the players' pads, so it would start the screen saver.
  `session.stay_awake` holds a request against that during a session. In Game Mode, Steam's own screen saver looks at
  Gamescope's count of key presses, so `game_mode.Awake` raises that.
- KWin moves the focus before it reports a closed window. `tile.js` gives it to
  another player.
- The join screen is `container/join-screen.py`, in the player image. It only draws:
  `lib/splitsteam/lobby.py` reads the controllers and sends it the whole state. It
  calls GTK through ctypes, so it needs no extra package. It must always be usable
  with only a controller. Each controller has a cursor (`Cursor`), and its colour is only used for
  that controller. P1 is a controller there, and p1 a player.
- During a session the join screen is also the menu (`session.Table.menu`). Containers go on
  behind it. Only a player who is removed is stopped, after a question.
- Gamescope gives Steam the window's new size only if it has two X servers. We hide the second
  one from Steam (`start-steam.sh`). `picture-size.py` asks for a smaller or other shape.
- In a question, "Cancel" comes first and is chosen, and the other button says what it does.
  "Back" is only for going up a page. Say what happens, to whom, and when.
- `force_quit.py` lets any controller open the menu (Guide or Select three times, and hold) or end a
  session (five times). Only one button alone, because games and emulators have combinations
  with all of them. `docs/specs/button-combinations.md` has the rules for new ones.
- The join screen's Settings (`settings.py`) change only their own line in the settings file, and count from the next start.
  Changing Podman is the installer's work, so that the setting changes last.
- Updates from the join screen (`update.py`) run the normal installer. It borrows the
  session's lock, through `SPLITSTEAM_LOCK_FD`. Then SplitSteam replaces itself.
- `sudo` gets the password through `askpass.py`. Never store it or put it in a log,
  error, file, environment, command line, or anything sent to the window. The window
  only gets dots. The join screen's container has no log, because typed keys pass
  through its output.
- KWin works in scaled units, and Gamescope's sizes are in real pixels.

## Name and pictures

- The product is called SplitSteam. Its tagline is "Split screen anything". The command, files, paths, containers and units are
  `splitsteam`.
- `art/draw.py` draws the icon and all pictures, and `art/render.js` makes PNG and JPEG files of
  them. Never use Valve's logo, or something that looks like it.
- `artwork.py` adds `art/steam` to the PC's Steam library, and remembers what it wrote. It never
  replaces a picture that the user chose.
- The README is the welcome. Details go in `docs/GUIDE.md`.

## Commands

    make -j4 check  # shellcheck, bash -n, Python unit tests
    tests/image_layers.py IMAGE --flatpak   # needs Podman. CI runs it when the image changes
    tests/raw_controllers.py IMAGE   # a virtual controller and our real broker. Only for CI
    tests/own_podman.sh FILE   # our own Podman, from scripts/podman.sh. As an ordinary user
    tests/real_pc.py DIST LOGS   # installs, updates, plays with two controllers, uninstalls. Only for CI
    make package    # build the release files into dist/

The packages in the player image are in `container/base`. Releases reuse that part,
so updates stay small. To update Gamescope, Steam or Mesa, change its date. To update our
own Podman, change its version and digest in `scripts/podman.sh`.

Nobody writes to `main`: everything is a pull request, and its check `ready` must pass. The
title of a pull request is what players read in the release notes, so say what they notice. If
they notice nothing, start it with "Internal:", and it's left out.

The version is only in the tag. To release: run the `tag` workflow on `main`, and choose
patch, minor or major. It collects the titles in the text of the tag. `release` builds that, tests
exactly those files with `tests/real_pc.py`, and publishes them. On another branch, the same makes a
version for testing, such as 0.14.0-test.1. Only those who ask the installer for it get it.

## Working here

- You probably cannot run this for real: it needs Bazzite, an AMD GPU and two
  controllers. Say clearly what you tested and what you did not. In CI, `tests/real_pc.py` has
  stand-ins for Steam, Gamescope and the graphics card (`tests/standin`), and only Desktop Mode.
- A feature that can break a session or the installer gets a step in `tests/real_session.py` or `real_pc.py`.
- Give me short numbered steps for hardware tests, with the expected result.
- Verify command flags against documentation or `--help`. Do not guess them.
- Add a unit test for any logic that does not need hardware.
- Keep this file short and update it when a rule or design decision changes.
