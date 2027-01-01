"""The PC's files for the players, each with a writable layer of their own.

A container sees the PC's folders at their usual paths. What a player changes goes to
their layer (overlayfs, through Podman's :O volumes), and the PC's files stay as they are.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

from . import games, paths

DRIVES = ("/run/media", "/media", "/var/mnt", "/mnt")  # with a folder for each drive
FLATPAK = "/var/lib/flatpak"
UNSUPPORTED = re.compile(r'[:,"\\\x00-\x1f]')  # by Podman's or the kernel's options

# Private, or of no use to a game. The players see an empty folder instead.
# It can't be complete: containers keep players apart, but are not a security boundary.
HIDDEN = """
.cache .steam .ssh .gnupg .pki .password-store .aws .azure .kube .docker .mozilla .thunderbird
.config/BraveSoftware .config/chromium .config/google-chrome .config/microsoft-edge
.config/mozilla .config/vivaldi .config/opera .config/gh .config/gcloud .config/rclone
.config/1Password .config/Bitwarden .config/discord .config/Signal .config/Slack
.config/splitsteam .config/kdeconnect
.local/share/keyrings .local/share/kwalletd .local/share/containers .local/share/Trash
.var/app/org.mozilla.firefox .var/app/org.mozilla.Thunderbird .var/app/com.google.Chrome
.var/app/org.chromium.Chromium .var/app/com.brave.Browser .var/app/com.microsoft.Edge
.var/app/com.vivaldi.Vivaldi .var/app/com.bitwarden.desktop .var/app/com.discordapp.Discord
.var/app/org.signal.Signal .var/app/com.valvesoftware.Steam snap/steam
""".split()
PERSONAL = ("DESKTOP", "DOCUMENTS", "DOWNLOAD", "MUSIC", "PICTURES", "VIDEOS")


def inside(path, folder):
    return path == folder or folder in path.parents


def target(path):
    """Where a folder is in the container. Bazzite calls /var/home both that and /home."""
    text = str(path)
    for real, usual in (("/var/home", "/home"), ("/mnt", "/var/mnt")):
        if text == real or text.startswith(real + "/"):
            return usual + text[len(real):]
    return text


def mount_points(table=None):
    """Folders where something is mounted. A layer over a folder doesn't include those."""
    if table is None:
        table = Path("/proc/self/mountinfo").read_text()
    found = set()
    for line in table.splitlines():
        before, _, after = line.partition(" - ")
        point = re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), before.split()[4])
        # Other people's servers and archives, which other users can't see anyway.
        if not after.startswith("fuse."):
            found.add(Path(point))
    return found


def personal_folders(home, wanted):
    """The user's documents and such, unless a game starts from there."""
    names = {name: name.title() for name in PERSONAL} | {"DOWNLOAD": "Downloads"}
    try:
        text = (home / ".config/user-dirs.dirs").read_text()
        names |= dict(re.findall(r'^XDG_(\w+)_DIR="\$HOME/([^"]+)"', text, re.M))
    except OSError:
        pass
    folders = [home / names[name].strip("/") for name in PERSONAL]
    return [folder for folder in folders if folder != home
            and not any(f"{prefix}/" in wanted for prefix in (str(folder), target(folder)))]


class Plan:
    """What to mount: layers over folders, empty covers, and frames.

    A layer can't contain the place where layers are stored. Folders above that are
    built up as a frame: an ordinary folder with a layer for each folder in it.
    """

    def __init__(self, home, store, hidden, mounts):
        self.home, self.store = home, store
        self.hidden = sorted({path.resolve() for path in hidden if path.is_dir()})
        self.mounts = mounts
        self.layers, self.covers, self.frames = [], [], []
        self.links, self.empty = [], []  # in frames

    def add(self, root, frame=False):
        if frame:
            self.frames.append(root)
        self.visit(root, frame)

    def visit(self, folder, split):
        if not split:
            self.layers.append(folder)
            self.covers += [path for path in self.hidden if inside(path, folder)]
            for point in sorted(self.mounts):
                if folder in point.parents and not any(inside(point, h) for h in self.hidden):
                    # Its own children are found when we get to it.
                    if not any(folder in p.parents and p in point.parents for p in self.mounts):
                        self.visit_child(point)
            return
        try:
            children = sorted(folder.iterdir())
        except OSError:
            return
        for child in children:
            if child.is_symlink():
                self.links.append(child)
            elif child in self.hidden:
                self.empty.append(child)
            elif child.is_dir():
                self.visit_child(child)

    def visit_child(self, child):
        if (any(inside(child, path) for path in self.hidden) or UNSUPPORTED.search(str(child))
                or not os.access(child, os.R_OK | os.X_OK)):
            return
        self.visit(child, inside(self.store, child) or child == self.home)


def make_plan(home, store, wanted, folders, mounts=None):
    """folders: what the players may see. wanted: the commands of the PC's non-Steam games."""
    home, store = home.resolve(), store.resolve()
    roots = sorted({folder.resolve() for folder in folders
                    if folder.is_dir() and str(folder) != FLATPAK})
    steam = games.pc_steam(home)
    hidden = [home / name for name in HIDDEN] + personal_folders(home, wanted)
    hidden = [folder for folder in hidden if folder.resolve() not in roots]  # chosen on purpose
    # Also what is next to the store: Podman's images, and the other player's files.
    never = [home / games.STEAM, steam, paths.DATA, paths.STATE, paths.PLAYER_DATA.parent, store]
    # Steam's own games have their own way to the players.
    never += games.libraries(steam)
    never = [folder.resolve() for folder in never]
    hidden += never
    plan = Plan(home, store, hidden, mount_points() if mounts is None else mounts)
    if home not in roots:
        plan.frames.append(home)  # programs write there
    for root in roots:
        if UNSUPPORTED.search(str(root)) or any(inside(root, folder) for folder in never):
            continue
        above = [other for other in roots if other != root and inside(root, other)]
        # Its parent shows it already, unless it's in something that is hidden.
        if above and not any(inside(root, folder) and any(inside(folder, other) for other in above)
                             for folder in hidden):
            continue
        plan.add(root, frame=str(root) in DRIVES or inside(store, root) or inside(home, root))
    return plan


PROBE = """
store=$1; shift
for folder; do
    rm -rf "$store/upper" "$store/work"
    mkdir -p "$store/upper" "$store/work" "$store/merged"
    if mount -t overlay overlay -o \\
        "lowerdir=$folder,upperdir=$store/upper,workdir=$store/work,userxattr" "$store/merged"
    then
        ls "$store/merged" > /dev/null && printf '%s\\n' "$folder"
        umount "$store/merged"
    fi
done
rm -rf "$store"
"""


def usable(folders, store):
    """Try each layer, because not every file system can do this.

    One that fails would keep a player from starting. Uses mounts that nobody else sees.
    """
    store.mkdir(parents=True, exist_ok=True)
    probe = store / "probe"
    done = subprocess.run(
        [*paths.podman_command(), "unshare", "unshare", "--mount", "sh", "-c", PROBE, "sh",
         str(probe), *map(str, folders)],
        check=False, timeout=60, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    worked = set(done.stdout.splitlines())
    return [folder for folder in folders if str(folder) in worked]


def podman_args(plan, layers, folder, flatpak=None):
    """Prepare one player's layers in folder, and return Podman's options for them."""
    args = []
    for root in plan.frames:
        frame = folder / "frames" / quote(str(root), safe="")
        frame.mkdir(parents=True, exist_ok=True)
        for link in plan.links:
            place = frame / link.relative_to(root) if inside(link, root) else None
            if place and not place.is_symlink() and not place.exists():
                place.parent.mkdir(parents=True, exist_ok=True)
                place.symlink_to(os.readlink(link))
        for layer in layers:
            if inside(layer, root) and not any(other != layer and inside(layer, other)
                                               for other in layers):
                # Or Podman makes it, and the folders above it can't be written to.
                (frame / layer.relative_to(root)).mkdir(parents=True, exist_ok=True)
        for folder_here in plan.empty:
            if inside(folder_here, root):
                (frame / folder_here.relative_to(root)).mkdir(parents=True, exist_ok=True)
        args += ["-v", f"{frame}:{target(root)}"]
    for layer in layers:
        name = quote(str(layer), safe="")
        if len(name) > 250:
            continue
        upper, work = folder / "changes" / name, folder / "work" / name
        work.mkdir(parents=True, exist_ok=True)
        if not upper.exists():  # later it belongs to whoever owns the PC's folder
            upper.mkdir(parents=True)
            shutil.copymode(layer, upper)
        args += ["-v", f"{layer}:{target(layer)}:O,upperdir={upper},workdir={work}"]
    for cover in sorted(set(plan.covers)):
        if any(inside(cover, layer) for layer in layers) and not UNSUPPORTED.search(str(cover)):
            # Without notmpcopyup, Podman would copy the private files into the cover.
            args += ["--mount",
                     f"type=tmpfs,destination={target(cover)},tmpfs-mode=1777,notmpcopyup"]
    if flatpak and Path(flatpak).is_dir():
        args += ["-v", f"{flatpak}:{FLATPAK}:ro"]
    return args + ["-e", f"SPLITSTEAM_PC_HOME={target(plan.home)}"]
