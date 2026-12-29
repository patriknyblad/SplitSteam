# splitsteam: build plan

You are starting in a new, nearly empty repo. Read this whole file first, then:

1. Save this file as `docs/PLAN.md`.
2. Create `CLAUDE.md` from the block in section 1.
3. Ask me for the GitHub owner, then replace `OWNER` everywhere.
4. If `splitseat.tar.gz` or a `splitseat/` folder is here, it is our untested
   prototype. Move its files to the paths in section 4. If it is missing, ask
   me for it before writing a replacement.
5. Start Phase 1. Stop at the end of each phase, tell me what to test, and wait
   for my result.

**Current phase: 1.** Code written, waiting for the hardware tests in
`docs/TESTING.md`.

---

## 1. Contents of CLAUDE.md

~~~~markdown
# splitsteam

splitsteam lets two people play on one Bazzite PC with a split screen. You
launch it from Steam like any other game. Each player gets their own Steam
client in Big Picture, in their own container, controlled only by their own
controller. They can play different games, or the same game together over a
virtual LAN.

The full plan and current phase are in `docs/PLAN.md`. Hardware test results
are in `docs/TESTING.md`.

## How it works

1. Steam on the host starts `splitsteam play` as a non-Steam game.
2. The CLI asks the broker, a small root service, for a session.
3. Players press a button to join, which assigns their controllers.
4. A nested KWin session opens and tiles two windows side by side.
5. Each window is a rootless Podman container running Gamescope and Steam.
6. When both players quit, or the host exits the game, everything is cleaned up.

## Rules

- Target: Bazzite KDE, Wayland, x86_64, AMD GPU. Nothing else for now.
- Host code is Bash and Python 3 standard library only. No pip packages.
- Prefer putting a dependency in the container image over the host.
- Never install a host package without explicit consent. Never run
  `rpm-ostree install` silently.
- Only the broker runs as root. Keep it small, and never let root execute a
  file that the user can write to.
- Never touch, move or delete `players/`. It holds saves and installed games.
- Never edit Steam's files while Steam is running, and back them up first.
- The installer must be safe to run any number of times.
- All installer output goes through the helpers in `install.sh`, so the style
  stays consistent.

## Input isolation: the important part

- `/dev/uinput` is not namespaced. Virtual pads made by Steam Input in a
  container appear on the host, and must reach only the player who made them.
- The broker finds the owner by copying the process's uinput file descriptor
  with `pidfd_getfd`, then calling `UI_GET_SYSNAME`. The player is read from the
  `SPLITSTEAM_PLAYER` environment variable.
- Each container's `/dev/input` is a bind mount of `/dev/splitsteam/pN`. The
  broker adds and removes device nodes there live.
- That folder is on devtmpfs because `/run` is mounted `nodev`.
- udev events do not reach containers. SDL uses inotify instead
  (`SDL_JOYSTICK_DISABLE_UDEV=1`).
- Bluetooth pads can live under `/devices/virtual/misc/uhid`. Only
  `/devices/virtual/input/` means uinput.
- Steam's own sandbox needs `seccomp=unconfined` and `unmask=ALL`. Containers
  keep players apart. They are not a security boundary.

## Commands

    make check      # shellcheck, bash -n, Python unit tests
    make package    # build the release files into dist/

## Working here

- You probably cannot run this for real: it needs Bazzite, an AMD GPU and two
  controllers. Say clearly what you tested and what you did not.
- Give me short numbered steps for hardware tests, with the expected result.
- Verify command flags against documentation or `--help`. Do not guess them.
- Add a unit test for any logic that does not need hardware.
- Keep this file short and update it when a rule or design decision changes.
~~~~

---

## 2. Goal and scope

**The experience I want**

- Single player: I use Bazzite as normal. splitsteam changes nothing.
- Multiplayer: I start "splitsteam" from my Steam library in Game Mode. We each
  press a button, and get our own Steam side by side.
- Install and update: I paste the same one-liner into a terminal. To update, I can
  also run `splitsteam update`.

**Not in version 1**

- Joining halfway through a running single-player game
- More than two players
- Nvidia or Intel GPUs, GNOME, other distros
- Raw HID features: gyro, touchpads, Steam Controller
- Any way around Steam licensing. Each player uses their own account, and the
  same game needs two owned copies.

---

## 3. The one-liner

    curl -fsSL https://github.com/patriknyblad/splitsteam/releases/latest/download/install.sh | bash

This needs a public repo. It installs, updates, repairs and uninstalls.

Flags go after `bash -s --`:

| Flag | Effect |
|---|---|
| `--yes` | Accept normal prompts. Never accepts host package installs. |
| `--version X` | Install a specific version |
| `--no-steam` | Don't offer to add it to Steam |
| `--uninstall` | Remove everything, also the players. The menu has it too. Always asks. |

### What it does

1. **Check the system.** Bazzite, KDE, x86_64, AMD, not run as root, enough disk
   space, no session running.
2. **Check dependencies.** See below.
3. **Compare versions.** If installed, show the current and new versions with
   short release notes, and ask whether to update. If already current, offer
   repair, reinstall or exit.
4. **Show the plan.** List what will be downloaded, with sizes, where it goes,
   and which steps need `sudo`. Ask once to continue.
5. **Download** to a temporary folder and verify SHA-256 checksums.
6. **Pull the player image** by the digest pinned in the release.
7. **Install the broker** with `sudo`, only if it changed. Most updates should
   not ask for a password. If it fails, the old one is put back.
8. **Switch** to the new version atomically. This comes after everything that
   can fail, so the previous version keeps working until then.
9. **Offer to add it to Steam**, if it isn't there already.
10. **Finish** with a short summary and what to do next.

### Dependencies must be impossible to miss

Expected on Bazzite KDE already: `podman`, `python3`, `kwin_wayland`, `curl`,
`tar`, `sha256sum`, `systemd`. Verify this list on a real machine.

If something is missing, stop and show a bold yellow box such as:

    ⚠️  SPLITSTEAM NEEDS TO INSTALL SOMETHING ON YOUR SYSTEM

        Package   podman
        Why       Runs each player's Steam in its own container
        How       sudo rpm-ostree install podman
        Reboot    Yes, before splitsteam will work

        Install it now? [y/N]

- The default is always No, and `--yes` does not skip it.
- Show the exact command before running it.
- After a No, exit cleanly and print the command to run by hand.
- Before pulling the player image, show its download size. Say that it stays
  inside Podman and adds no packages to the host.

### Look and feel

- Fun and clear, never noisy. One line per step.
- Bold for what matters, dim for paths and details, green for done, yellow for
  attention, red for errors.
- One emoji per step at most: 🎮 🔍 📦 🔐 🚀 ✅ ⚠️ ❌
- A spinner for slow steps, replaced by a tick when done.
- Errors say what failed, what it means and what to try, plus the log path.

Example of an update:

    🎮 splitsteam
       Two players. One screen. Zero fighting over the controller.

    🔍 Checking your system
       ✓ Bazzite 43, KDE        ✓ AMD Radeon RX 7800 XT
       ✓ Podman 5.6             ✓ 212 GB free

    📦 Update available   0.3.0 → 0.4.0
       • Controllers reconnect to the right player
       • Faster startup

       Update now? [Y/n]

### Technical requirements

- Put everything in `main()` and call it on the last line, so a partial
  download never runs.
- Read prompts from `/dev/tty`, because stdin is the script. If there is no
  terminal, use safe defaults, or stop with a clear message.
- Support `NO_COLOR`, `TERM=dumb`, non-terminal output and 80 columns.
- Restore the cursor and clean up temporary files on exit and Ctrl+C.
- Log everything to `~/.local/state/splitsteam/install.log`.
- A failed or interrupted install must leave the previous version working.

---

## 4. File layout

### Repo

    install.sh              the one-liner's target
    VERSION
    CLAUDE.md  README.md  LICENSE  Makefile
    bin/splitsteam          CLI: play, stop, doctor, logs, rollback, version
    lib/                    Python and shell used by the CLI
    broker/broker.py        root service
    broker/*.in             systemd unit templates
    container/Containerfile
    container/base/Containerfile
    container/entrypoint.sh
    kwin/                   tiling script
    assets/                 original Steam library artwork
    scripts/package.sh      builds the release files
    CHANGELOG.md            release notes that the installer shows
    tests/
    docs/PLAN.md  docs/TESTING.md
    .github/workflows/check.yml  tag.yml  release.yml

### On the user's machine

    ~/.local/share/splitsteam/
      releases/0.4.0/       replaced by updates, never edited
      releases/0.3.0/       kept for rollback
      current -> releases/0.4.0
      previous -> releases/0.3.0
      players/p1/  p2/      saves and games, never touched by updates
    ~/.config/splitsteam/config
    ~/.local/state/splitsteam/      logs
    ~/.local/bin/splitsteam -> ../share/splitsteam/current/bin/splitsteam

    /usr/local/lib/splitsteam/broker.py             owned by root
    /etc/systemd/system/splitsteam-broker.socket
    /etc/systemd/system/splitsteam-broker.service

An update adds one release folder and moves one symlink. Keep the current and
previous releases, and delete older ones.

The broker is a root-owned copy, because root must not run code from the user's
home. Use `install` rather than `mv`, then `restorecon`, so SELinux labels are
correct.

---

## 5. Main components

### Broker

Adapt the prototype's `broker.py` into a socket-activated systemd service.

- Socket: `/run/splitsteam/broker.sock`, accessible only to the installing
  user. Also check the caller with `SO_PEERCRED`.
- Protocol: one JSON object per line. Commands: `start`, `assign`, `status`,
  `stop`. Events: `joined`, `connected`, `disconnected`.
- A session lasts as long as its connection. If the CLI crashes, the broker
  removes the device nodes by itself.
- Accept no paths or commands from the client. Validate every field.
- Reconnected controllers return to the same player.
- Harden the unit where possible, but check that `/dev`, `/proc` and
  `pidfd_getfd` still work.

### Session, started by `splitsteam play`

- Work in both Desktop Mode and Game Mode.
- Remove variables that the host Steam adds, such as `LD_PRELOAD` and
  `LD_LIBRARY_PATH`, before starting anything.
- Start nested KWin at the display's resolution, with one script that places
  p1 left and p2 right without borders. Game Mode shows one main window per
  game, so two separate windows will not work there.
- Show the "press a button to join" screen. Run it from the player image, so it
  adds no host dependency.
- Start both containers on one Podman network, so each player has an IP.
- If one player quits, keep the other running. End when both have quit.
- On exit, signal or crash, stop both containers and close the broker session.

### Player image

- Arch-based, with Mesa/RADV, Gamescope and Steam, built from the prototype's
  Containerfile.
- Built in GitHub Actions and published to GHCR. Releases pin its digest.
- No Steam credentials or player data in the image.

### Adding to Steam

- Ask first: "Add splitsteam to your Steam library? [Y/n]"
- Prefer `steamos-add-to-steam` with a `.desktop` file, if it is present and
  works on current Bazzite.
- Otherwise edit `shortcuts.vdf`. Ask before closing Steam, back up the file,
  and write a tested binary VDF reader and writer. If there are several Steam
  accounts, ask which one.
- Never create a duplicate. The shortcut points to `~/.local/bin/splitsteam`,
  so updates never need to change it.
- Steam Input must be **off** for this shortcut on the host, and **on** inside
  the containers. Automate it if there is a reliable way. Otherwise show clear
  steps in the installer.

---

## 6. Phases

### Phase 1: repo, installer and releases

*Done: 0.1.3, 2026-12-28.*

- Create the repo structure and move the prototype in, renamed to splitsteam.
- Write `install.sh`, `make check`, `make package` and the workflows. A `v*`
  tag builds the image, then publishes the tarball, checksums and `install.sh`.
  A separate workflow makes the tag from `main`.
- Install the broker as a service. `splitsteam play` runs in Desktop Mode with
  two windows that split the main screen. Leave out the Steam shortcut for now.
- Test the installer in CI against a fake home folder and a local release:
  install, rerun, update, failed download, bad checksum, rollback, uninstall.

**Done when** I can install and update on my Bazzite PC with the one-liner.

### Phase 2: prove controller isolation

*Done: 0.1.3, 2026-12-28. All five tests passed.*

This is the biggest risk. Do not start Phase 3 until it passes.

- Add `splitsteam doctor --input`, which shows live which player receives each
  button press.
- I test on real hardware, with Steam Input on in both containers:
  1. Controller 1 only reaches p1, and controller 2 only reaches p2.
  2. The same is true for the virtual pads.
  3. A reconnected controller returns to the same player.
  4. Both players can run a game at once, with sound.
  5. A LAN game hosted by p1 is visible to p2.

**Done when** all five pass and are recorded in `docs/TESTING.md`.

### Phase 3: Game Mode

- Nested KWin, the join screen (in 0.1.7) and full cleanup. The tiling script from Phase 1,
  `kwin/tile.js`, should work there too.
- Add the Steam library step to the installer, with artwork.
- Test: launch, join, play, quit normally, choose "Exit game" on the host, press
  the Guide button, and suspend and resume.

**Done when** I can go from Game Mode to two players and back using only
controllers.

### Phase 4: comfort

- Share games that are on another drive than the players' data. Sharing within
  one Btrfs file system, with reflinks, came in 0.1.2. Layers replaced that later.
- HDR, and the banding that was seen on an HDR OLED TV in 0.1.1.
- Remember players and preferred controllers.
- Better `doctor` output and a README with screenshots.

---

## 7. Open questions to settle early

Verify these instead of assuming, and record the answers in this file.

1. Which KDE and KWin versions does current Bazzite ship, and which flags start
   a nested session under Game Mode?
   *Bazzite 45 (20261207, `bazzite-deck`) has KWin 6.8.4. The flags are still open.*
2. Does `steamos-add-to-steam` still work on current Bazzite?
   *It's there, in `/usr/bin`, and passes a `.desktop` file to Steam. That's what
   `splitsteam add-to-steam` uses. Not tried on real hardware yet.*
3. Can Steam Input be disabled for one shortcut from a script?
4. Does the host Steam react to controllers while splitsteam is running,
   especially the Guide button?
   *Yes, if Steam runs in the background on the desktop: it reacts to both players'
   DualSense pads (0.1.3). When Steam runs splitsteam, Big Picture still reacts to
   Guide. From 0.1.4 the broker takes the players' pads away from it.*
5. Do Gamescope windows inside nested KWin still receive input when unfocused?
6. How large is the player image, and what latency does the nesting add?
   *Size: 2.2 GB unpacked in CI, December 2026. Latency: not measured yet.*

Projects worth studying: PartyDeck (KWin tiling and Game Mode launch), CouchPlay
(privileged helper and Steam Input handling), Games on Whales/Wolf (Steam in
containers). Check each licence before reusing code. CouchPlay is GPL-3.0.
