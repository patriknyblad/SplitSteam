# Installer

**Goal:** one line that anybody can paste, to install, update, repair or remove SplitSteam.

    curl -fsSL https://github.com/patriknyblad/splitsteam/releases/latest/download/install.sh | bash

## Behaviour

It always asks what you want. The menu only has what makes sense now:

- Install, or update to the newest version, with the release notes and the size
- Repair what is missing or changed, or reinstall everything
- Go back to the version from before
- Uninstall. Also offered when nothing seems to be installed, because a failed try can leave things
- Exit

Enter never deletes anything. It only changes something if there is a new version.

Then, in this order:

1. **Check the system:** x86_64, AMD, systemd, and no session running. What it's called doesn't matter.
2. **Check what we need** on the host. See below.
3. **Ask where the big files go,** the first time: the home folder, a drive, or any other folder.
4. **Show the plan:** what is downloaded, how large it is, where it goes, and what needs `sudo`.
5. **Download and verify** with SHA-256, also our own Podman if it changed. The player image is fixed by its digest.
6. **Install the broker,** only if it changed. Most updates don't ask for a password.
7. **Switch** to the new version, in one step.
8. **Add it to the PC's menu, and offer to add it to Steam.** See [steam-library.md](steam-library.md).
9. **Offer to open the settings.** The answer is No unless somebody types yes. With `--yes`, it doesn't ask.
10. **Say what to do next,** in a few lines.

### Flags

They go after `bash -s --`.

| Flag | Effect |
|---|---|
| `--yes` | Accept normal prompts. Never installs packages on the host |
| `--version X` | Install a specific version |
| `--storage DIR` | Keep the big files on another drive. `internal` goes back to the home folder |
| `--podman own` or `auto` | Only change [which Podman is used](run-anywhere.md#podman), and get what it needs |
| `--no-steam` | Don't offer to add it to Steam |
| `--rollback` | Go back to the previous version |
| `--uninstall` | Remove everything, also the players. Always asks |

### If something is missing on the host

Bazzite has all that we need, and Podman comes with SplitSteam if the PC has none. If something is missing anyway, that must be impossible to overlook:

    ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    ⚠️  SPLITSTEAM NEEDS SOMETHING THAT YOUR SYSTEM DOESN'T HAVE

        Package   shadow-utils
        Why       Gives each container user IDs of its own

        Found     rpm-ostree, which adds packages here
        How       sudo rpm-ostree install shadow-utils
        Reboot    Yes, before SplitSteam will work
    ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    Install it now? [y/N]

- The answer is No unless somebody types yes. `--yes` doesn't count.
- After a No, it prints the command, and stops without changing anything.
- It says which program for packages it found, and uses that. If it finds none, it says what is needed and
  why. Then it's up to the user to add that in their system's way, and to run the installer again. Only rpm-ostree needs a reboot; elsewhere it just goes on.
- SteamOS can't get packages. There it asks for an update of SteamOS instead.

### Uninstalling

Removes everything that we ever added: the players with their logins, games and saves, the image,
the broker, the settings, the program, and the entry and pictures in Steam. It says so first, and
you have to type "uninstall". The PC's own Steam, games and files stay.

## When it goes wrong

- Everything that can fail comes before the switch. A failed or interrupted install leaves the
  previous version working.
- It can run any number of times. Running it again is the way to repair.
- If the new broker doesn't work, the old one is put back.
- If the chosen drive isn't connected, it says so, and never makes a folder in its place.
- A download that was cut off never runs: the script does nothing before its last line.

## What it puts where

    ~/.local/share/splitsteam/
      releases/0.8.0/          never edited, replaced by updates
      current, previous        links to releases
      podman/                  our own Podman. The last two releases share it if it's the same
      own-containers/          its images, if it's used. On another drive, if one was chosen
      players/                 logins, saves and games
      storage                  a link, if the big files are on another drive
    ~/.config/splitsteam/      settings. The file explains all of them, and is never overwritten
    ~/.local/state/splitsteam/ logs, and what was chosen last
    ~/.local/bin/splitsteam    the command
    ~/.local/share/applications/splitsteam.desktop

    /usr/local/lib/splitsteam/ the broker, owned by root. On SteamOS: /etc/splitsteam
    /etc/systemd/system/       splitsteam-broker.socket and .service
    /etc/udev/rules.d/         70-splitsteam.rules, only if the PC has no such rule
    /etc/apparmor.d/           splitsteam-podman, only on Ubuntu, and only if our own Podman is used

On SteamOS, also a file in `/etc/atomic-update.conf.d`, which makes system updates keep the broker.

## Out of scope

- Packages for a package manager
- Moving the players to another drive. It explains how to do that by hand

## Decisions

- **The broker is a copy that root owns,** because root must never run a file that the user can change.
- **The last two releases stay,** so that going back needs no download.
- **Questions use `/dev/tty`,** because stdin is the script itself. Without a terminal, it takes the
  safe way or stops.
