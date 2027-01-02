# Settings

SplitSteam needs no settings. It fits itself to your screen, and finds your games in the usual places. Use them
if you want something else. Players, screens and the picture's shape aren't here. You choose those on the join
screen. It also has a page "Settings", for `podman`, `share_games` and `gyro`.

Open the file with:

    splitsteam settings

It's `~/.config/splitsteam/config`. The installer also offers to open it. To change one without opening it:

    splitsteam settings refresh=60

- Each setting has its own line: `name=value`, without quotes.
- A line that starts with `#` is off. Remove the `#` to turn it on. A `#` after a value doesn't work.
- Changes count the next time you start SplitSteam.
- If something is wrong, SplitSteam doesn't start, and says which setting it is.
- Updates never change the file. To get a new one with all explanations, rename yours and run
  `splitsteam settings`.

| Setting | What it's for | Without it |
|---|---|---|
| [`folders`](#folders) | The PC's folders that the players can see | The usual places |
| [`share_games`](#share_games) | Share the PC's games at all | `yes` |
| [`width`, `height`](#width-and-height) | What each player's games run at | As large as their part of the screen |
| [`refresh`](#refresh) | Most frames per second | What your screen does |
| [`layout`](#layout) | How the screen is split the first time | `side-by-side` |
| [`gamescope_args`](#gamescope_args) | Extra options for Gamescope | None |
| [`gyro`](#gyro) | Gyro and touchpads of PlayStation controllers. Being tested | `no` |
| [`podman`](#podman) | Which Podman runs the players | `auto` |

## folders

    folders=~:/data/roms:/data/SteamLibrary

Your games are somewhere else? Add that folder, with a `:` between folders. `~` is your home folder.

- The players see each folder at the same place as you. What they change is only for them.
- Steam's own folder and Steam libraries are recognised. Their games are in everyone's Steam.
- What isn't there is skipped. If a folder can't be shown, `splitsteam logs play` says why.
- Documents, pictures, downloads, passwords and browsers in your home folder are hidden. To show one of them
  anyway, name it, such as `~/Documents/ROMs`.
- Folders of the system, such as `/usr` and `/etc`, can't be shared. Names with `,` or `:` can't either.

This is used if you don't set it, and it's good to start from:

    folders=~:/run/media:/media:/var/mnt:/mnt:/var/lib/flatpak

| Part | What's there |
|---|---|
| `~` | Your home folder: Steam, emulators, and the games in it |
| `/run/media`, `/media`, `/var/mnt`, `/mnt` | Other drives and SD cards |
| `/var/lib/flatpak` | Programs from Flatpak. The players can only read these |

Without the setting, the players only see these folders if your Steam has non-Steam games. Your Steam games are
always shared. If you do set it, they always see them.

More examples:

    # Only the emulators
    folders=~/Emulation:~/Applications
    # Everything as usual, and one more folder
    folders=~:/run/media:/media:/var/mnt:/mnt:/var/lib/flatpak:/data/roms

## share_games

    share_games=no

`no`: the players see nothing of your PC, whatever `folders` says. They download their games themselves. More
about sharing is in the [guide](GUIDE.md#your-installed-games).

## width and height

    width=1280
    height=720

What each player's games run at, in pixels. Lower is faster, and the picture is made larger to fill their
part of the screen. Try this first if games are slow.

- Set both, and keep the shape of each player's part. Two players next to each other on a 4K screen have
  1920 × 2160 each, so `960` and `1080` fit.
- If you chose a shape for the picture on the join screen, such as 16:9, only `height` counts.
- It's the same for all players.

## refresh

    refresh=60

How many frames per second each player gets at most. A lower number leaves more for the other players.

## layout

    layout=top-bottom

`side-by-side`, `top-bottom`, or columns and rows, such as `2x2` for four players. Only used until you choose one on
the join screen. SplitSteam remembers that. For one session, there is also `splitsteam play --layout 2x2`.

## gamescope_args

    gamescope_args=-F fsr --sharpness 5

[Gamescope](https://github.com/ValveSoftware/gamescope) shows each player's picture. These are added to its
options, for all players. The example makes a smaller picture look sharper with AMD's FSR, together with
`height`. The sharpness goes from `0`, the most, to `20`.

For people who know what they do: a wrong option keeps the players from starting. Then remove it, and look at
`splitsteam logs p1`.

## gyro

    gyro=yes

For PS4 and PS5 controllers: gives each player's Steam all that the controller has, such as gyro, touchpad and lights.

- **It's being tested.** We don't know yet how well it works. Turn it off again if a controller misbehaves.
- PS4 and PS5 controllers stay connected while the SplitSteam menu is open. Others go away for that time, and some games
  never notice that they came back.
- The new Steam Controller always has all of it, also without this setting.

## podman

    podman=own

[Podman](https://podman.io) runs each player's Steam in a container.

- `auto`: your PC's Podman, if it's 4.3 or newer. Otherwise SplitSteam's own, which always comes along.
- `own`: always SplitSteam's own. It has its own images and settings, and doesn't touch your PC's.

Change it on the join screen, under "Settings", or with `splitsteam settings podman=own`. Both also get the player image for
it, which each Podman needs for itself. Players, games and saves stay as they are.

If SplitSteam doesn't start after that, run `splitsteam settings podman=auto`.
