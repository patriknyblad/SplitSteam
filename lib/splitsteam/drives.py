"""Let containers reach drives that are below a private folder.

Linux mounts a user's drives below /run/media/USER, which belongs to root, and which only
that user may enter. A container with our user IDs starts as someone else, who may not. So
nothing on such a drive works there: not the player image, and not the PC's games.

We can't change that folder, but in Podman's own view of the files we can cover it with an
open one that has the same drives. The rest of the PC doesn't see that. It has to be taken
away again, because it keeps the drives in use, and doesn't show drives that come later.

Whoever does this holds the session's lock. The installer runs this file by itself, before
the rest is installed, so it must not import anything of ours.
"""
import contextlib
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

NAME = "splitsteam-drives"  # in the list of mounts, to find ours


def private_folders(places):
    """The folders above these places that keep the containers out, from the top down."""
    found = []
    for place in places:
        for folder in reversed(Path(place).resolve().parents):
            try:
                info = folder.stat()
            except OSError:  # just disconnected
                continue
            # The containers know our own user, so a folder of ours is no problem.
            if (not info.st_mode & stat.S_IXOTH and info.st_uid != os.getuid()
                    and folder not in found):
                found.append(folder)
    return sorted(found)


def ours(table):
    """Where our folders are, the last one first. table: the text of mountinfo."""
    found = []
    for line in table.splitlines():
        before, _, after = line.partition(" - ")
        if after.split()[:2] == ["tmpfs", NAME]:
            found.append(re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)),
                                before.split()[4]))
    return found[::-1]


def run(*command):
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL)


def close_all():
    """Also what a crash left. Lazy, because a drive in use must not stop us."""
    while places := ours(Path("/proc/self/mountinfo").read_text()):
        run("umount", "--lazy", places[0])  # with everything in it


def cover(folder, build):
    build.mkdir(parents=True, exist_ok=True)
    run("mount", "-t", "tmpfs", "-o", "mode=755", NAME, str(build))
    # Or taking it away here would also empty the copy.
    run("mount", "--make-private", str(build))
    for entry in folder.iterdir():
        copy = build / entry.name
        if entry.is_symlink():
            copy.symlink_to(os.readlink(entry))
        elif entry.is_dir():
            copy.mkdir()
            run("mount", "--rbind", str(entry), str(copy))
    run("mount", "--rbind", str(build), str(folder))
    run("umount", "--lazy", str(build))
    build.rmdir()


def main(action, *places):
    """In Podman's namespace."""
    close_all()
    if action == "open":
        build = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", NAME)
        try:
            for folder in private_folders(places):
                cover(folder, build)
        except BaseException:
            close_all()
            raise


@contextlib.contextmanager
def opened(podman, places):
    """Open the way to these places for a while. Gives whether that worked."""
    if not private_folders(places):
        yield True
        return
    # Not as a module: that would need our folder in Python's path.
    command = [*podman, "unshare", sys.executable, "-I", __file__]
    try:
        done = subprocess.run([*command, "open", *map(str, places)], check=False,
                              stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if done.returncode:
            print(done.stderr.rstrip(), file=sys.stderr)
        yield not done.returncode
    finally:
        subprocess.run([*command, "close"], check=False, stdin=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main(*sys.argv[1:])
