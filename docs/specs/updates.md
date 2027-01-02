# Updates

**Goal:** stay up to date from the couch, and never be stuck with a version that doesn't work.

## Behaviour

- "Check for updates" on the join screen looks for a new version. It shows the notes and asks
  before it installs.
- Afterwards SplitSteam starts again by itself, in the new version.
- `splitsteam update` does the same in a terminal, and so does the one-liner.
- `splitsteam rollback` goes back to the version from before, without a download.
- Updates are only possible before a session starts.
- We never look for updates without being asked.

### The password

Only needed if the broker changed. `sudo` asks for it, and the join screen passes it on.

- Type it with a keyboard, or with a controller on an on-screen keyboard. That one warns that others
  can see which keys you choose.
- It is never stored or logged, and never in an error, a file, the environment or a command line.
  The window only gets dots.

## When it goes wrong

- No connection: says so. Nothing changes, and you can still play.
- A wrong password: asks again.
- A failed update: the version from before keeps working. See [installer.md](installer.md).

## Decisions

- **The normal installer does the work,** so there is one way to install that has to be right.
- **Updates stay small.** The large part of the player image is reused until its packages change.
- **A new version has notes for players.** They say what you notice, not what we did. They are the
  titles of the changes, so each change gets a title for players.
- **What we release is what we tested.** The same files are installed and played with before they
  are published, and a version only exists as a tag.
- **Versions for testing,** such as 0.14.0-test.1, are never offered. From there, updates lead to the
  next normal version. To install one:

      V=0.14.0-test.1
      curl -fsSL https://github.com/patriknyblad/splitsteam/releases/download/v$V/install.sh | bash -s -- --version $V
