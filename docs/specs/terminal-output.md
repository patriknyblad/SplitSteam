# Terminal output

**Goal:** you can follow what happens at a glance, and enjoy it a little.

This is for the installer. The `splitsteam` command follows it too, with less decoration.

## Look and feel

- Fun and clear, never noisy. One line for each step.
- **Bold** for what matters and dim for paths and details.
- Green for done, yellow for attention, red for errors. Colour is never the only sign: there is
  also a ✓, ⚠️ or ❌.
- One emoji for each step at most, always with the same meaning:

  | | |
  |---|---|
  | 🎮 | SplitSteam itself |
  | 🔍 | checking |
  | 📦 | what is installed or available |
  | 🔐 | needs your password |
  | 🚀 | installing or starting |
  | ✅ | finished |
  | ⚠️ | look at this |
  | ❌ | failed |

- Slow steps have a spinner, which a tick replaces. Nothing that takes more than a second is silent.
- Sizes are for people: 2.2 GB.

An update looks like this:

    🎮 SplitSteam
       Split screen anything.

    🔍 Checking your system
       ✓ Bazzite 45, KDE
       ✓ AMD Radeon RX 7800 XT
       ✓ Podman 5.6
       ✓ 212.0 GB free  /home/robin

    📦 Update available   0.7.1 → 0.8.0
       • Every controller can use the join screen, with its own colour
       • Storage: remove all games of a player at once

       1  Change to 0.8.0  1.2 MB to download
       2  Go back to 0.7.0, the version from before
       3  Uninstall: remove everything, also the players and their games
       4  Exit

       What would you like to do? [1]

## Questions

- The answer for Enter is visible: `[Y/n]`, `[y/N]` or a number.
- Enter never deletes, and never installs something on the host.
- Before something big, say what will happen, and then ask once.
- To delete what can't come back, you have to type a word.

## Errors

They say what failed, what that means, and what to try, and where the log is:

    ❌ The download failed.
       Nothing was changed.
       Try: again in a moment
       Log: ~/.local/state/splitsteam/install.log

Use words that a player knows. The technical message goes in the log.

## Everywhere

- Works with `NO_COLOR`, `TERM=dumb`, 80 columns, and output that goes to a file. Without a
  terminal there is no colour and no spinner.
- The cursor always comes back, also after Ctrl+C.
- Everything is in the log too, except passwords, which are never written anywhere.

## Decisions

- **All installer output goes through the helpers in `install.sh`** (`title`, `ok`, `note`, `warn`,
  `die`, `confirm`, `spin`), so that it stays the same everywhere.
