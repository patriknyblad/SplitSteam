"""install.sh against a fake home, a fake system and a local release server.

Real: bash, curl, tar, checksums, locking, the terminal. Fake (in `stubs`):
sudo, podman, systemctl, udevadm, all package managers, restorecon, lspci and id.
"""
import fcntl
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

STUBS = {
    "sudo": '''
[ -z "$FAIL_SUDO" ] || exit 1
[ "$1" != -n ] || exit 1  # it needs a password
echo "sudo $*" >> "$CALLS"
[ "$1" != -A ] || { shift; "$SUDO_ASKPASS" "password" >> "$CALLS" || exit 1; }
[ "$1" = -v ] || exec "$@"''',
    "podman": '''
echo "podman $*" >> "$CALLS"
if [ "$1" = --root ]; then  # another drive has its own images, and so has our own Podman
    mkdir -p "$2"; IMAGES=$2/images; touch "$IMAGES"; shift 4
    [ "$1" != --tmpdir ] || shift 2
    [ "$1" != pull ] || echo "TMPDIR=$TMPDIR" >> "$CALLS"
fi
case "$1 $2" in
    "--version ") echo "podman version ${PODMAN_VERSION:-5.6.0}" ;;
    "images --format") cat "$IMAGES"; echo "docker.io/library/other@sha256:$(printf 0%.0s $(seq 64))" ;;
    "image exists") grep -qxF "$3" "$IMAGES" ;;
    "pull --quiet")
        [ -z "$SLOW_PULL" ] || { echo $$ > "$SLOW_PULL"; exec sleep 30; }
        [ -z "$FAIL_PULL" ] || exit 1
        [ -z "$LEFTOVER" ] || for fd in 3 9; do
            [ ! -e "/proc/$$/fd/$fd" ] || echo "$fd" >> "$LEFTOVER"
        done
        echo "$3" >> "$IMAGES" ;;
    "run --rm")
        case "$*" in *unshare*) [ -z "$FAIL_SANDBOX" ] || exit 1 ;; esac
        [ -z "$FAIL_RUN" ] || { echo "$FAIL_RUN"; exit 125; } ;;
    "rmi --ignore")
        shift 2
        for image; do sed -i "\\\\|^$image\\$|d" "$IMAGES"; done ;;
    "unshare awk") echo "${ID_RANGES-2}" ;;
    "unshare "*) shift; exec "$@" ;;
esac''',
    "systemctl": '''
echo "systemctl $*" >> "$CALLS"
case "$1" in
    enable) [ -z "$FAIL_BROKER" ] || ! grep -q "$FAIL_BROKER" "$SPLITSTEAM_TEST_ROOT/usr/local/lib/splitsteam/broker.py" || exit 1
        touch "$CALLS.enabled" ;;
    disable) rm -f "$CALLS.enabled" ;;
    is-enabled|is-active) test -e "$CALLS.enabled" ;;
esac''',
    "rpm-ostree": 'echo "rpm-ostree $*" >> "$CALLS"',
    "restorecon": 'echo "restorecon $*" >> "$CALLS"',
    "findmnt": 'printf "$DRIVES"',
    "passwd": 'echo "deck ${PASSWORD:-P} 2026-01-01"',
    "lspci": 'echo "03:00.0 VGA compatible controller: Advanced Micro Devices, '
             'Inc. [AMD/ATI] Navi 32 [Radeon RX 7800 XT] (rev c8)"',
    "newuidmap": "",
    "modprobe": 'echo "modprobe $*" >> "$CALLS"',
    "udevadm": '''
echo "udevadm $*" >> "$CALLS"
[ "$1" != trigger ] || [ -n "$NO_UINPUT" ] || touch "$SPLITSTEAM_TEST_ROOT/dev/uinput"''',
    # Not Bazzite's, so a test has to choose one.
    **dict.fromkeys(("dnf", "apt-get", "pacman", "zypper"), None),
    "id": 'echo "${FAKE_UID:-1000}"',
}


# Our own Podman in the releases. Nothing of it calls the one of the PC.
OWN_PODMAN = """#!/bin/sh
echo own >> "$CALLS"
[ "$1" != --version ] || { echo "podman version 6.2.1"; exit; }
exec "$OWN_PODMAN_STUB" "$@"
"""


def digest(version):
    return "ghcr.io/patriknyblad/splitsteam@sha256:" + version.replace(".", "").ljust(64, "0")


def layers(version):
    """0.2.0 and 0.3.0 share their big layer."""
    big = "b" if version == "0.4.0" else "a"
    own = version.replace(".", "").ljust(64, "0")
    return f"sha256:{big * 64}:900000000,sha256:{own}:5000000"


class InstallerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Build three real releases. Only 0.4.0 changes the broker."""
        cls.shared = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.shared.cleanup)
        # 0.4.0 has a newer one.
        for version in ("6.2.1", "6.3.0"):
            folder = Path(cls.shared.name, version, "podman")
            folder.mkdir(parents=True)
            (folder / "podman").write_text(OWN_PODMAN.replace("6.2.1", version))
            (folder / "podman").chmod(0o755)
            subprocess.run(["tar", "-czf", f"{cls.shared.name}/podman-{version}-x86_64.tar.gz",
                            "-C", folder.parent, "podman"], check=True)
        for version in ("0.2.0", "0.3.0", "0.4.0"):
            source = Path(cls.shared.name, "source")
            shutil.copytree(REPO, source, ignore=shutil.ignore_patterns(".git", "dist"))
            (source / "VERSION").write_text(version + "\n")
            (source / "CHANGELOG.md").write_text(
                f"# Changelog\n\n## {version}\n\n- News in {version}\n- More\n\n## 0.0.1\n\n- Old\n")
            if version == "0.4.0":
                with open(source / "broker/broker.py", "a") as file:
                    file.write("# new broker\n")
            subprocess.run(
                [REPO / "scripts/package.sh", source,
                 Path(cls.shared.name, f"releases/download/v{version}")],
                check=True, capture_output=True,
                env={**os.environ, "IMAGE": digest(version), "IMAGE_LAYERS": layers(version),
                     "PODMAN_FILE": "{}/podman-{}-x86_64.tar.gz".format(
                         cls.shared.name, "6.3.0" if version == "0.4.0" else "6.2.1")})
            shutil.rmtree(source)

        # Every real command except the faked ones, so that a missing command
        # can be tested even where the real one is installed.
        cls.bin = Path(cls.shared.name, "bin")
        cls.bin.mkdir()
        for folder in ("/usr/local/bin", "/usr/bin", "/bin"):
            for command in Path(folder).iterdir():
                link = cls.bin / command.name
                if command.name not in STUBS and not os.path.lexists(link):
                    link.symlink_to(command)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        top = Path(folder.name)
        self.home, self.root, self.server = top / "home", top / "root", top / "server"
        self.home.mkdir()
        self.data = self.home / ".local/share/splitsteam"
        shutil.copytree(Path(self.shared.name, "releases"), self.server / "releases")
        self.publish("0.3.0")

        (self.root / "etc").mkdir(parents=True)
        self.os_release("bazzite")
        self.gpu("0x1002")
        self.calls, self.images = top / "calls", top / "images"
        self.calls.touch()
        self.images.touch()
        self.stubs = top / "stubs"
        self.stubs.mkdir()
        for name, script in STUBS.items():
            if script is not None:
                self.stub(name, script)
        own = top / "own-podman"
        own.write_text("#!/bin/sh\n" + STUBS["podman"] + "\n")
        own.chmod(0o755)
        (self.root / "sys/fs/cgroup").mkdir(parents=True)
        (self.root / "sys/fs/cgroup/cgroup.controllers").touch()
        self.stub("nft", "")
        (self.root / "dev").mkdir()
        (self.root / "dev/uinput").touch()
        self.env = {
            "HOME": str(self.home), "PATH": f"{self.stubs}:{self.bin}",
            "TERM": "xterm-256color", "LANG": "C.UTF-8", "TMPDIR": str(top),
            "CALLS": str(self.calls), "IMAGES": str(self.images),
            "SPLITSTEAM_BASE_URL": f"file://{self.server}",
            "SPLITSTEAM_TEST_ROOT": str(self.root),
            "OWN_PODMAN_STUB": str(own), "XDG_RUNTIME_DIR": str(top / "run"),
        }
        self.top = top

    # --- Helpers

    def stub(self, name, script):
        (self.stubs / name).write_text("#!/bin/sh\n" + script + "\n")
        (self.stubs / name).chmod(0o755)

    def os_release(self, name):
        (self.root / "etc/os-release").write_text(f'NAME="{name.title().replace("os", "OS")}"\nID={name}\nVERSION_ID="43"\n')

    def gpu(self, vendor):
        path = self.root / "sys/class/drm/card1/device/vendor"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(vendor + "\n")

    def publish(self, version):
        latest = self.server / "releases/latest"
        latest.mkdir(exist_ok=True)
        (latest / "download").unlink(missing_ok=True)
        (latest / "download").symlink_to(f"../download/v{version}")

    def run_script(self, *flags, status=0, pass_fds=(), **env):
        """Pipe the script to bash without a terminal, like curl | bash."""
        done = subprocess.run(["bash", "-s", "--", *flags],
                              input=(REPO / "install.sh").read_bytes(),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              env={**self.env, **env}, start_new_session=True, timeout=60,
                              pass_fds=pass_fds)
        output = done.stdout.decode()
        self.assertEqual(done.returncode, status, output)
        return output

    def run_terminal(self, *flags, answers=(), status=0, interrupt_when=None, **env):
        """The same in a terminal. answers: (text to wait for, reply) pairs."""
        quoted = " ".join(flags)
        pid, terminal = pty.fork()
        if pid == 0:
            os.execvpe("bash", ["bash", "-c", f"cat '{REPO}/install.sh' | bash -s -- {quoted}"],
                       {**self.env, **env})
        output, seen, waiting = "", 0, list(answers)
        # Those that a test doesn't answer get the default.
        defaults = [text for text in ("What would you like to do?", "Which one?",
                                     "Open the settings now?")
                    if not any(text in wanted for wanted, _ in answers)]
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if interrupt_when and interrupt_when():
                interrupt_when = None
                os.write(terminal, b"\x03")
            if not select.select([terminal], [], [], 0.05)[0]:
                continue
            try:
                data = os.read(terminal, 65536)
            except OSError:
                break
            if not data:
                break
            output += data.decode(errors="replace")
            for text in [text for text in defaults if text in output]:
                defaults.remove(text)
                os.write(terminal, b"\n")
            if waiting and waiting[0][0] in output[seen:]:
                seen = len(output)
                os.write(terminal, waiting.pop(0)[1].encode() + b"\n")
        else:
            os.kill(pid, signal.SIGKILL)
        os.close(terminal)
        code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
        self.assertEqual(code, status, output)
        self.assertEqual(waiting, [], output)
        return output

    def installed(self):
        """Ask the installed command itself, as the user would."""
        command = self.home / ".local/bin/splitsteam"
        done = subprocess.run(
            ["/usr/bin/python3", "-I", "-c",
             "import os, runpy, sys; os.geteuid = lambda: 1000\n"
             "sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')",
             command, "version"], capture_output=True, text=True, env=self.env, check=False)
        return done.stdout.strip() or done.stderr

    def releases(self):
        return sorted(os.listdir(self.data / "releases"))

    def clear_calls(self):
        self.calls.write_text("")

    def assert_tidy(self):
        """No temporary files anywhere."""
        self.assertEqual([p for p in self.top.iterdir() if p.name.startswith("tmp")], [])
        self.assertFalse([r for r in self.releases() if r.startswith(".")])

    def uninstall(self, *answers):
        """From the menu, where it's the last but one."""
        return self.run_terminal("--uninstall", answers=[("Type", "uninstall"), *answers])

    def save(self):
        path = self.data / "players/p1/home/save"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("precious")
        return path

    # --- Install and update

    def test_install(self):
        output = self.run_script("--yes")
        self.assertIn("AMD Radeon RX 7800 XT", output)
        self.assertIn("Bazzite 43", output)
        self.assertIn("Done!", output)
        self.assertNotIn("\x1b", output)
        self.assertEqual(self.installed(), "0.3.0")
        self.assertEqual(self.images.read_text().strip(), digest("0.3.0"))
        self.assertEqual(os.readlink(self.home / ".local/bin/splitsteam"),
                         "../share/splitsteam/current/bin/splitsteam")
        self.assertTrue(os.access(self.root / "usr/local/lib/splitsteam/broker.py", os.X_OK))
        units = self.root / "etc/systemd/system"
        self.assertIn("SocketUser=1000\n", (units / "splitsteam-broker.socket").read_text())
        self.assertIn("--uid 1000\n", (units / "splitsteam-broker.service").read_text())
        calls = self.calls.read_text()
        self.assertIn("restorecon -R", calls)
        self.assertIn("systemctl enable --now splitsteam-broker.socket", calls)
        self.assert_tidy()

    def test_install_in_a_terminal(self):
        output = self.run_terminal(answers=[("Install now?", "")])
        self.assertIn("Done!", output)
        self.assertIn("\x1b[1m", output)
        self.assertTrue(output.rfind("\x1b[?25h") > output.rfind("\x1b[?25l"))
        self.assertEqual(self.installed(), "0.3.0")

    def test_plain_terminals(self):
        output = self.run_terminal(answers=[("Install now?", "n")], NO_COLOR="1")
        self.assertIsNone(re.search(r"\x1b\[\d*m", output))
        output = self.run_terminal(answers=[("Install now?", "n")], TERM="dumb")
        self.assertNotIn("\x1b", output)

    def test_answer_no(self):
        self.run_terminal(answers=[("Install now?", "n")])
        self.assertFalse(self.data.exists())
        self.assertNotIn("sudo", self.calls.read_text())

    def test_no_terminal_needs_yes(self):
        output = self.run_script(status=1)
        self.assertIn("--yes", output)
        self.assertFalse(self.data.exists())

    def test_rerun_changes_nothing(self):
        self.run_script("--yes")
        self.clear_calls()
        self.run_script("--yes")
        self.run_script()
        output = self.run_terminal(answers=[("What would you like to do?", "")])
        self.assertIn("Nothing was changed", output)
        calls = self.calls.read_text()
        self.assertNotIn("sudo", calls)
        self.assertNotIn("podman pull", calls)
        self.assertEqual(self.installed(), "0.3.0")

    def test_repair(self):
        self.run_script("--yes")
        save = self.save()
        (self.data / "releases/0.3.0/lib/splitsteam/cli.py").write_text("broken")
        (self.root / "usr/local/lib/splitsteam/broker.py").unlink()
        self.images.write_text("")
        self.run_terminal(answers=[("What would you like to do?", "1")])
        self.assertEqual(self.installed(), "0.3.0")
        self.assertTrue((self.root / "usr/local/lib/splitsteam/broker.py").exists())
        self.assertIn(digest("0.3.0"), self.images.read_text())
        self.assertEqual(save.read_text(), "precious")
        self.assert_tidy()

    def test_reinstall(self):
        self.run_script("--yes")
        self.clear_calls()
        self.run_terminal(answers=[("What would you like to do?", "2")])
        self.assertIn("podman pull", self.calls.read_text())
        self.assertIn("sudo install", self.calls.read_text())

    def test_download_size(self):
        """Only layers that the installed release doesn't have are downloaded."""
        self.assertIn("player image, 905.0MB", " ".join(self.run_script("--yes").split()))
        self.publish("0.2.0")
        self.assertIn("player image, 5.0MB", " ".join(self.run_script("--yes").split()))
        self.publish("0.4.0")
        self.assertIn("player image, 905.0MB", " ".join(self.run_script("--yes").split()))
        # The layers went with the image, so nothing can be reused.
        self.images.write_text("")
        self.publish("0.3.0")
        self.assertIn("player image, 905.0MB", " ".join(self.run_script("--yes").split()))

    def test_installed_release_without_layers(self):
        self.run_script("--yes")
        release = self.data / "releases/0.3.0/release.txt"
        release.write_text("".join(line for line in release.read_text().splitlines(True)
                                   if not line.startswith("image_layers=")))
        self.publish("0.2.0")
        self.assertIn("player image, 905.0MB", " ".join(self.run_script("--yes").split()))

    def test_update_with_a_new_broker(self):
        self.run_script("--yes")
        save = self.save()
        self.publish("0.4.0")
        output = self.run_terminal(answers=[("What would you like to do?", "")])
        self.assertIn("0.3.0 → 0.4.0", output)
        self.assertIn("• News in 0.4.0", output)
        self.assertNotIn("Old", output)
        self.assertEqual(self.installed(), "0.4.0")
        self.assertEqual(self.releases(), ["0.3.0", "0.4.0"])
        self.assertIn("# new broker",
                      (self.root / "usr/local/lib/splitsteam/broker.py").read_text())
        self.assertEqual(save.read_text(), "precious")

    def test_update_without_sudo_when_the_broker_is_the_same(self):
        self.publish("0.2.0")
        self.run_script("--yes")
        self.clear_calls()
        self.publish("0.3.0")
        output = self.run_script("--yes")
        self.assertNotIn("sudo", output + self.calls.read_text())
        self.assertEqual(self.installed(), "0.3.0")

    def test_old_releases_are_removed(self):
        for version in ("0.2.0", "0.3.0", "0.4.0"):
            self.publish(version)
            self.run_script("--yes")
        self.assertEqual(self.releases(), ["0.3.0", "0.4.0"])
        self.assertEqual(self.images.read_text().split(), [digest("0.3.0"), digest("0.4.0")])

    def test_specific_version(self):
        self.run_script("--yes", "--version", "0.4.0")
        self.assertEqual(self.installed(), "0.4.0")
        self.assertIn("older", self.run_script("--yes", "--version", "v0.2.0"))
        self.assertEqual(self.installed(), "0.2.0")
        self.run_script("--yes", "--version", "9.9.9", status=1)
        self.run_script("--yes", "--version", "../x", status=1)
        self.assertEqual(self.installed(), "0.2.0")

    # --- Failures leave the old version working

    def check_failed_update(self, message, **env):
        output = self.run_script("--yes", status=1, **env)
        self.assertIn(message, output)
        self.assertIn("install.log", output)
        self.assertEqual(self.installed(), "0.3.0")
        self.assertNotIn("# new broker",
                         (self.root / "usr/local/lib/splitsteam/broker.py").read_text())
        self.assert_tidy()
        # And trying again works.
        shutil.rmtree(self.server / "releases/download")
        shutil.copytree(Path(self.shared.name, "releases/download"),
                        self.server / "releases/download")
        self.run_script("--yes")
        self.assertEqual(self.installed(), "0.4.0")

    def start_update(self):
        self.run_script("--yes")
        self.publish("0.4.0")
        return self.server / "releases/download/v0.4.0"

    def test_failed_download(self):
        (self.start_update() / "splitsteam-0.4.0.tar.gz").unlink()
        self.check_failed_update("download failed")

    def test_bad_checksum(self):
        with open(self.start_update() / "splitsteam-0.4.0.tar.gz", "ab") as file:
            file.write(b"x")
        self.check_failed_update("doesn't match its checksum")

    def test_missing_checksum(self):
        (self.start_update() / "SHA256SUMS").write_text("")
        self.check_failed_update("doesn't match its checksum")

    def test_damaged_release_information(self):
        path = self.start_update() / "release.txt"
        path.write_text(path.read_text().replace("image=ghcr.io", "image=$(touch /tmp/x)"))
        self.check_failed_update("release information is damaged")

    def test_failed_image(self):
        self.start_update()
        self.check_failed_update("image could not be downloaded", FAIL_PULL="1")

    def test_no_sudo(self):
        self.start_update()
        self.check_failed_update("No permission", FAIL_SUDO="1")

    def test_failed_broker_is_put_back(self):
        self.start_update()
        self.check_failed_update("old one was put back", FAIL_BROKER="# new broker")

    def test_interrupted(self):
        self.start_update()
        pulling = self.top / "pulling"
        output = self.run_terminal("--yes", status=130, SLOW_PULL=str(pulling),
                                   interrupt_when=lambda: pulling.exists()
                                   and pulling.read_text().strip())
        self.assertIn("still works", output)
        self.assertTrue(output.rfind("\x1b[?25h") > output.rfind("\x1b[?25l"))
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pulling.read_text()), 0)
        pulling.unlink()
        self.assertEqual(self.installed(), "0.3.0")
        self.assert_tidy()

    def test_partial_script_never_runs(self):
        script = (REPO / "install.sh").read_bytes().rstrip()
        for length in (len(script) - 1, len(script) - 12, len(script) - 30, len(script) // 2):
            subprocess.run(["bash", "-s", "--", "--yes"], input=script[:length],
                           env=self.env, capture_output=True, check=False)
            self.assertEqual(list(self.home.iterdir()), [])

    # --- Checks before anything happens

    def test_unsupported_systems(self):
        def refused(message, **env):
            self.assertIn(message, self.run_script("--yes", status=1, **env))
            self.assertFalse(self.data.exists())

        refused("root", FAKE_UID="0")
        refused("no user IDs for containers", ID_RANGES="1")
        refused("Podman can't start containers", ID_RANGES="")
        self.gpu("0x10de")
        refused("No AMD")
        self.gpu("0x1002")
        self.assertIn("HOME", self.run_script("--yes", status=1, HOME="/"))

    def test_another_system_without_kde(self):
        self.os_release("fedora")
        output = self.run_script("--yes")
        self.assertIn("✓ Fedora 43", output)
        self.assertEqual(self.installed(), "0.3.0")

    def test_other_package_managers(self):
        (self.stubs / "rpm-ostree").unlink()
        (self.stubs / "newuidmap").unlink()
        for manager, command in (("apt-get", "apt-get install uidmap"),
                                 ("pacman", "pacman -S --needed shadow"),
                                 ("zypper", "zypper install shadow-pw-mgmt"),
                                 ("dnf", "dnf install shadow-utils")):
            self.stub(manager, f'echo "{manager} $*" >> "$CALLS"\n'
                               f'echo "#!/bin/sh" > {self.stubs}/newuidmap\n'
                               f'chmod +x {self.stubs}/newuidmap')
            with self.subTest(manager):
                self.clear_calls()
                output = self.run_terminal(answers=[("Install it now?", "y"),
                                                    ("Install now?", "n")])
                self.assertIn(f"sudo {command}", output)
                self.assertIn(f"Found     {manager}", output)
                self.assertRegex(re.sub("\x1b\\[\\d+m", "", output), "Reboot +No")
                self.assertIn(command, self.calls.read_text())
            (self.stubs / manager).unlink()
            (self.stubs / "newuidmap").unlink()
        output = self.run_script("--yes", status=1)
        self.assertIn("Package   newuidmap", output)
        self.assertIn("In your system's own way", output)
        self.assertIn("run this installer again", output)

    def test_without_systemd(self):
        (self.stubs / "systemctl").unlink()
        self.assertIn("doesn't use systemd", self.run_script("--yes", status=1))

    def test_virtual_controllers_without_steam_on_the_pc(self):
        rule = self.root / "etc/udev/rules.d/70-splitsteam.rules"
        self.run_script("--yes")
        self.assertFalse(rule.exists())  # Steam's package has one
        (self.root / "dev/uinput").unlink()
        output = self.run_script("--yes")
        self.assertIn('KERNEL=="uinput"', rule.read_text())
        self.assertIn(str(rule), output)
        self.assertIn("can make controllers", output)
        (self.root / "dev/uinput").unlink()
        self.assertIn("Restart the PC", self.run_script("--yes", NO_UINPUT="1"))
        self.uninstall()
        self.assertFalse(rule.exists())

    def test_it_is_in_the_menu(self):
        entry = self.home / ".local/share/applications/splitsteam.desktop"
        self.run_script("--yes")
        self.assertIn(f"Exec={self.home}/.local/bin/splitsteam play", entry.read_text())
        self.uninstall()
        self.assertFalse(entry.exists())

    def test_sandboxes_are_forbidden(self):
        output = self.run_script("--yes", FAIL_SANDBOX="1")
        self.assertIn("may not let Steam start games", output)
        self.assertEqual(self.installed(), "0.3.0")

    def test_the_image_is_prepared_before_switching(self):
        """Otherwise the first start is so slow that the join screen gives up."""
        self.run_script("--yes")
        source = (REPO / "lib/splitsteam/session.py").read_text()
        ids = re.search(r'"--userns", "([^"]+)"', source)[1]
        self.assertRegex(self.calls.read_text(),
                         f"podman run .*--userns {ids} .*{digest('0.3.0')}")
        self.publish("0.4.0")
        self.assertIn("doesn't start", self.run_script("--yes", status=1, FAIL_RUN="1"))
        self.assertIn("Not enough disk space", self.run_script(
            "--yes", status=1, FAIL_RUN="Error: write /x: no space left on device"))
        self.assertEqual(self.installed(), "0.3.0")

    def test_steamos(self):
        """/usr is read-only there, and updates of SteamOS undo most of /etc."""
        self.os_release("steamos")
        output = self.run_script("--yes", status=1, PASSWORD="NP")
        self.assertIn("running: passwd", output)
        self.assertFalse(self.data.exists())
        self.assertIn("SteamOS 43", self.run_script("--yes"))
        self.assertFalse((self.root / "usr").exists())
        self.assertTrue((self.root / "etc/splitsteam/broker.py").exists())
        service = (self.root / "etc/systemd/system/splitsteam-broker.service").read_text()
        self.assertIn(" /etc/splitsteam/broker.py ", service)
        keep = self.root / "etc/atomic-update.conf.d/splitsteam.conf"
        self.assertIn("\n/etc/splitsteam/**\n", keep.read_text())

        self.clear_calls()
        self.run_script("--yes")
        self.assertNotIn("sudo", self.calls.read_text())
        keep.unlink()  # repaired
        self.run_script("--yes")
        self.assertTrue(keep.exists())

        self.uninstall()
        self.assertEqual([p for p in self.root.rglob("*splitsteam*")], [])

        (self.stubs / "newuidmap").unlink()
        self.assertIn("update SteamOS", self.run_script("--yes", status=1))
        self.assertNotIn("rpm-ostree", self.calls.read_text())

    def drive(self, name="SD Card"):
        path = self.top / name
        path.mkdir()
        return path

    def drives_calls(self):
        return re.findall(r"unshare python3 -I \S+/drives.py (open|close)", self.calls.read_text())

    def test_containers_can_reach_another_drive(self):
        card = self.drive()
        self.run_script("--yes", "--storage", str(card))
        self.assertEqual(self.drives_calls(), ["open", "close"])
        calls = self.calls.read_text()
        self.assertLess(calls.index("drives.py open"), calls.index(" pull "))
        self.assertGreater(calls.index("drives.py close"), calls.index(" run --rm"))
        # Also closed after a failure.
        self.publish("0.4.0")
        self.calls.write_text("")
        self.run_script("--yes", status=1, FAIL_RUN="broken")
        self.assertEqual(self.drives_calls(), ["open", "close"])
        self.assertEqual(self.installed(), "0.3.0")

    def test_no_other_drive_to_reach(self):
        self.run_script("--yes")
        self.assertEqual(self.drives_calls(), [])

    def test_another_drive(self):
        card = self.drive()
        ours = card / "splitsteam"
        self.run_script("--yes", "--storage", str(card))
        self.assertEqual(os.readlink(self.data / "storage"), str(ours))
        self.assertIn(digest("0.3.0"), (ours / "containers/images").read_text())
        self.assertEqual(self.images.read_text(), "")
        self.assertIn(f"TMPDIR={ours}/containers/tmp", self.calls.read_text())
        # Podman's normal storage comes first, for the user's own containers.
        podman = [line for line in self.calls.read_text().splitlines() if "podman" in line
                  and "--version" not in line and "unshare awk" not in line]
        self.assertEqual(podman[0], "podman ps --quiet")

        # Updates remember it, and rolling back does too.
        self.publish("0.4.0")
        self.run_script("--yes")
        self.assertIn(digest("0.4.0"), (ours / "containers/images").read_text())
        self.run_script("--rollback", "--yes")
        self.assertEqual(self.installed(), "0.3.0")
        self.assertEqual(self.images.read_text(), "")

        save = ours / "players/p1/save"
        save.parent.mkdir(parents=True)
        save.write_text("precious")
        self.uninstall()
        self.assertEqual(list(card.iterdir()), [])
        self.assertFalse(self.data.exists())

    def test_uninstall_leaves_other_files_on_the_drive(self):
        card = self.drive()
        self.run_script("--yes", "--storage", str(card))
        (card / "splitsteam/mine").write_text("not splitsteam's")
        self.assertIn("Files that aren't ours", self.uninstall())
        self.assertEqual([path.name for path in (card / "splitsteam").iterdir()], ["mine"])

    def drives(self, *lines):
        """What findmnt says: spaces are escaped."""
        return "".join(line.replace(" ", "\\\\x20").replace("|", " ") + "\\n" for line in lines)

    def test_question_with_the_drives(self):
        """Only drives that work are listed, which here is our own temporary folder."""
        script = (REPO / "install.sh").read_text()
        function = script[script.index("find_drives() {"):script.index("# The first time, ask")]
        card = self.drive()
        function = function.replace("^/(run/media", f"^({self.top}|/run/media")
        done = subprocess.run(
            ["bash", "-c", function + "find_drives"], capture_output=True, text=True, check=True,
            env={**self.env, "DRIVES": self.drives(
                f"{card}|ext4", f"{card}|exfat", "/run/media/gone|ext4", "/|btrfs")})
        self.assertEqual(done.stdout, f"{card}\n")

    def test_question_with_a_typed_folder(self):
        (self.home / "Big Files").mkdir()
        output = self.run_terminal(answers=[
            ("Which one?", "2"), ("Folder:", "/nowhere"),  # a mistake asks again
            ("Which one?", "2"), ("Folder:", "~/Big Files"), ("Install now?", "y")])
        self.assertIn("/nowhere doesn't exist", output)
        self.assertEqual(os.readlink(self.data / "storage"),
                         str(self.home / "Big Files/splitsteam"))
        self.assertNotIn("image removed", output)
        # An update doesn't ask again.
        self.publish("0.4.0")
        output = self.run_terminal(answers=[("What would you like to do?", "")])
        self.assertNotIn("Which one?", output)

    def test_question_with_the_default(self):
        self.run_terminal(answers=[("Which one?", ""), ("Install now?", "y")])
        self.assertFalse((self.data / "storage").is_symlink())
        self.assertEqual(self.images.read_text().split(), [digest("0.3.0")])

    def test_drive_is_missing(self):
        card = self.drive()
        self.run_script("--yes", "--storage", str(card))
        card.rename(self.top / "elsewhere")
        self.publish("0.4.0")
        for flags in ((), ("--storage", "internal")):
            self.assertIn("isn't there", self.run_script("--yes", *flags, status=1))
        self.assertFalse(card.exists())  # nothing is written where the drive should be
        self.assertEqual(self.installed(), "0.3.0")
        self.run_terminal(answers=[("What would you like to do?", "2"), ("Uninstall anyway", "")])
        self.assertTrue(self.data.exists())
        output = self.run_terminal("--uninstall", answers=[
            ("Uninstall anyway", "y"), ("Type", "uninstall")])
        self.assertIn(f"on the other drive: {card}/splitsteam", output)
        self.assertFalse(self.data.exists())
        self.assertFalse(card.exists())

    def test_moving_to_another_drive(self):
        card = self.drive()
        self.run_script("--yes")
        save = self.save()
        output = self.run_script("--yes", "--storage", str(card), status=1)
        self.assertIn("already have saves", output)
        self.assertEqual(save.read_text(), "precious")
        self.assertFalse((card / "splitsteam").exists())
        shutil.rmtree(self.data / "players")
        self.run_script("--yes", "--storage", str(card))
        self.assertEqual(self.images.read_text(), "")  # the old image is gone
        self.run_script("--yes", "--storage", "internal")
        self.assertEqual(self.images.read_text().split(), [digest("0.3.0")])
        self.assertEqual(list(card.iterdir()), [])
        self.assertFalse((self.data / "storage").is_symlink())

    def test_unsuitable_drives(self):
        for bad in ("relative", "/nowhere/at/all", str(self.drive("a:b"))):
            self.run_script("--yes", "--storage", bad, status=1)
        # Like exFAT: no permissions.
        (self.stubs / "chmod").write_text("#!/bin/sh\nexit 1\n")
        (self.stubs / "chmod").chmod(0o755)
        card = self.drive()
        self.assertIn("Linux file system", self.run_script(
            "--yes", "--storage", str(card), status=1))
        self.assertEqual(list(card.iterdir()), [])
        self.assertFalse((self.data / "current").exists())

    # --- Our own Podman

    def own_images(self):
        return (self.data / "own-containers/images").read_text().split()

    def test_own_podman_always_comes_along(self):
        output = self.run_script("--yes")
        self.assertIn("Podman 6.2.1", output)
        self.assertEqual(len(os.listdir(self.data / "podman")), 1)
        self.assertFalse((self.data / "own-containers").exists())  # but the PC's is used
        # The next one is the same, so nothing is downloaded.
        self.publish("0.2.0")
        (self.server / "releases/download/v0.2.0/podman-6.2.1-x86_64.tar.gz").unlink()
        self.run_script("--yes")
        self.assertEqual(self.installed(), "0.2.0")
        self.publish("0.4.0")
        self.run_script("--yes")
        self.assertEqual(len(os.listdir(self.data / "podman")), 2)  # for going back
        self.run_script("--rollback", "--yes")
        self.assertEqual(self.installed(), "0.2.0")
        self.assert_tidy()

    def test_damaged_podman(self):
        for content in (b"bad", None):
            file = self.server / "releases/download/v0.3.0/podman-6.2.1-x86_64.tar.gz"
            file.unlink() if content is None else file.write_bytes(content)
            self.assertIn("The download of Podman", self.run_script("--yes", status=1))
            self.assertFalse((self.data / "current").exists())

    def test_a_pc_without_podman(self):
        for version in (None, "4.2.1", "3.4.4", ""):
            with self.subTest(version):
                if version is None:
                    (self.stubs / "podman").unlink()
                else:
                    self.stub("podman", f'[ "$1" = --version ] && echo "podman version {version}" '
                                        '|| echo "podman $*" >> "$CALLS.wrong"')
                output = self.run_script("--yes")
                self.assertIn("Podman comes with SplitSteam", output)
                self.assertEqual(self.own_images(), [digest("0.3.0")])
                self.publish("0.4.0")
                self.run_script("--yes")
                self.publish("0.2.0")
                self.run_script("--yes")
                self.assertNotIn(digest("0.3.0"), self.own_images())
                save = self.save()
                self.uninstall()
                self.assertFalse(save.exists())
                self.assertFalse(self.data.exists())
                wrong = Path(f"{self.calls}.wrong")
                self.assertNotRegex(wrong.read_text() if wrong.exists() else "", "pull|run|unshare")
                self.publish("0.3.0")

    def test_uninstall_after_a_failed_install_with_own_podman(self):
        (self.stubs / "podman").unlink()
        self.run_script("--yes", status=1, FAIL_RUN="broken")
        self.assertTrue((self.data / "own-containers").exists())
        self.clear_calls()
        self.uninstall()
        self.assertFalse(self.data.exists())
        self.assertIn(f"unshare rm -rf {self.data}/own-containers", self.calls.read_text())

    def test_own_podman_on_another_drive(self):
        (self.stubs / "podman").unlink()
        card = self.drive()
        self.run_script("--yes", "--storage", str(card))
        self.assertIn(digest("0.3.0"), (card / "splitsteam/own-containers/images").read_text())
        self.assertEqual(self.drives_calls(), ["open", "close"])
        self.uninstall()
        self.assertEqual(list(card.iterdir()), [])

    def test_changing_podman(self):
        self.run_script("--yes")
        config = self.home / ".config/splitsteam/config"
        self.clear_calls()
        self.run_script("--podman", "own", "--yes", status=1, FAIL_PULL="1")
        self.assertNotIn("\npodman=", config.read_text())  # it stays as it was
        output = self.run_script("--podman", "own", "--yes")
        self.assertIn("Done!", output)
        self.assertIn("\npodman=own\n", config.read_text())
        self.assertEqual(self.own_images(), [digest("0.3.0")])
        self.assertNotIn("sudo", self.calls.read_text())
        self.assertEqual(self.images.read_text().split(), [digest("0.3.0")])  # until asked
        self.run_script("--remove-unused-image", "--yes")
        self.assertEqual(self.images.read_text().split(), [])
        self.assertEqual(self.own_images(), [digest("0.3.0")])

        # Updates know about it.
        self.publish("0.4.0")
        self.run_script("--yes")
        self.assertIn(digest("0.4.0"), self.own_images())
        self.assertEqual(self.images.read_text().split(), [])

        self.run_script("--podman", "auto", "--yes")
        self.assertNotIn("\npodman=", config.read_text())
        self.assertEqual(self.images.read_text().split(), [digest("0.4.0")])
        self.run_script("--remove-unused-image", "--yes")
        self.assertFalse((self.data / "own-containers").exists())
        self.assertIn("needs own or auto", self.run_script("--podman", "x", status=1))

    def test_what_own_podman_needs(self):
        self.stub("podman", "exit 1")
        (self.stubs / "nft").unlink()
        self.assertIn("Package   nftables", re.sub(r"\x1b\[\d*m", "", self.run_script(
            "--yes", status=1)))
        self.stub("nft", "")
        (self.root / "sys/fs/cgroup/cgroup.controllers").unlink()
        self.assertIn("cgroups", self.run_script("--yes", status=1))
        self.assertFalse(self.data.exists())

    def test_ubuntu_needs_a_rule_for_own_podman(self):
        rule = self.root / "etc/apparmor.d/splitsteam-podman"
        limit = self.root / "proc/sys/kernel/apparmor_restrict_unprivileged_userns"
        limit.parent.mkdir(parents=True)
        limit.write_text("1\n")
        self.stub("apparmor_parser", 'echo "apparmor_parser $*" >> "$CALLS"')
        self.run_script("--yes")
        self.assertFalse(rule.exists())  # the PC's has one
        output = self.run_script("--podman", "own", "--yes")
        self.assertIn("may make containers", output)
        self.assertIn(f'"{self.data}/podman/[0-9a-f]*/bin/{{podman,crun}}"', rule.read_text())
        calls = self.calls.read_text()
        self.assertIn(f"apparmor_parser --replace {rule}", calls)
        self.assertLess(calls.index("--replace"), calls.rindex(" pull "))
        self.clear_calls()
        self.run_script("--yes")
        self.assertNotIn("sudo", self.calls.read_text())
        self.uninstall()
        self.assertFalse(rule.exists())

    def test_going_back_to_a_version_without_podman(self):
        self.publish("0.2.0")
        self.run_script("--yes")
        self.publish("0.3.0")
        self.run_script("--yes")
        file = self.data / "releases/0.2.0/release.txt"
        file.write_text(re.sub("(?m)^podman.*\n", "", file.read_text()))
        self.run_script("--podman", "own", "--yes")
        self.assertIn("can't use its own Podman", self.run_script("--rollback", "--yes", status=1))
        self.assertEqual(self.installed(), "0.3.0")
        self.run_script("--podman", "auto", "--yes")
        self.run_script("--rollback", "--yes")
        self.assertEqual(self.installed(), "0.2.0")

    def test_missing_dependency(self):
        (self.stubs / "newuidmap").unlink()
        output = self.run_terminal("--yes", answers=[("Install it now?", "")])
        self.assertIn("NEEDS SOMETHING THAT YOUR SYSTEM DOESN'T HAVE", output)
        self.assertIn("sudo rpm-ostree install shadow-utils", output)
        self.assertNotIn("rpm-ostree", self.calls.read_text())
        # No terminal means no.
        self.run_script("--yes", status=1)
        self.assertNotIn("rpm-ostree", self.calls.read_text())
        output = self.run_terminal(answers=[("Install it now?", "y")])
        self.assertIn("rpm-ostree install shadow-utils", self.calls.read_text())
        self.assertIn("reboot", output)
        self.assertFalse(self.data.exists())

    def test_refused_while_a_session_runs(self):
        self.run_script("--yes")
        lock = self.home / ".local/state/splitsteam/lock"
        with open(lock, "w") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            file.write("123")
            file.flush()
            for flag in ("--yes", "--rollback", "--uninstall"):
                self.assertIn("is running", self.run_script("--yes", flag, status=1))
            self.assertEqual(lock.read_text(), "123")

    def test_update_from_a_session(self):
        """The join screen lends its lock, and gives sudo a program that asks."""
        self.run_script("--yes")
        self.publish("0.4.0")
        self.clear_calls()
        askpass = self.top / "askpass"
        askpass.write_text("#!/bin/sh\necho asked\n")
        askpass.chmod(0o755)
        lock = self.home / ".local/state/splitsteam/lock"
        leaked = self.top / "leaked"
        with open(lock, "w") as file, open(self.top / "other", "w") as other:
            fcntl.flock(file, fcntl.LOCK_EX)
            file.write("123")
            file.flush()
            # Not the lock, so it's no way around it.
            self.assertIn("is running", self.run_script(
                "--yes", status=1, pass_fds=[other.fileno()],
                SPLITSTEAM_LOCK_FD=str(other.fileno())))
            self.run_script("--yes", pass_fds=[file.fileno()], LEFTOVER=str(leaked),
                            SPLITSTEAM_LOCK_FD=str(file.fileno()), SUDO_ASKPASS=str(askpass))
            self.assertEqual(lock.read_text(), "123")
            with open(lock) as third, self.assertRaises(BlockingIOError):  # still ours
                fcntl.flock(third, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.assertEqual(self.installed(), "0.4.0")
        self.assertIn("asked", self.calls.read_text())
        self.assertFalse(leaked.exists())

    def test_podman_does_not_inherit_the_lock(self):
        """Its leftover process would block every later install and session."""
        leaked = self.top / "leaked"
        self.run_terminal("--yes", LEFTOVER=str(leaked))
        self.assertFalse(leaked.exists())

    # --- Rollback and uninstall

    @unittest.skipIf(os.geteuid() == 0, "SplitSteam refuses to run as root")
    def test_adds_itself_to_steam_once(self):
        (self.home / ".steam").mkdir()
        steam = subprocess.Popen(["python3", "-c", "open('/proc/self/comm', 'w').write('steam');"
                                  "import sys; print(flush=True); sys.stdin.read()"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(steam.communicate)
        steam.stdout.readline()
        account = self.home / ".local/share/Steam/userdata/42/config"
        account.mkdir(parents=True)
        tool = self.stubs / "steamos-add-to-steam"
        tool.write_text(f'#!/bin/sh\necho add >> "$CALLS"\ncat "$1" >> "{account}/shortcuts.vdf"\n')
        tool.chmod(0o755)

        again = ("What would you like to do?", "1")
        self.run_script("--yes", "--no-steam")
        self.assertIn("open Steam and run", self.run_script("--yes"))
        # Steam is closed, and stays closed.
        self.run_terminal(answers=[again, ("Steam library?", ""), ("Press Enter", ""),
                                   ("Press Enter", "s")])
        self.run_terminal(answers=[again, ("Steam library?", "n")])
        output = self.run_terminal(answers=[again])  # a no is remembered
        self.assertNotIn("Your Steam library", output)
        self.assertFalse((account / "shortcuts.vdf").exists())
        (self.home / ".local/state/splitsteam/not-in-steam").unlink()
        (self.home / ".steam/steam.pid").write_text(f"{steam.pid}\n")
        output = self.run_terminal(answers=[again, ("Steam library?", "")])
        self.assertIn("SplitSteam is in your Steam library", output)
        self.assertIn(f"Exec={self.home}/.local/bin/splitsteam play\n",
                      (account / "shortcuts.vdf").read_text())
        self.run_script("--yes")
        self.assertEqual(self.calls.read_text().splitlines().count("add"), 1)
        self.assertFalse((self.data / "splitsteam.desktop").exists())

    @unittest.skipIf(os.geteuid() == 0, "SplitSteam refuses to run as root")
    def test_update_command(self):
        self.publish("0.2.0")
        self.run_script("--yes")
        self.publish("0.3.0")

        def update(**env):
            return subprocess.run([self.home / ".local/bin/splitsteam", "update", "--yes"],
                                  env={**self.env, **env}, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=60, check=False)

        failed = update(SPLITSTEAM_BASE_URL="file:///nowhere")
        self.assertEqual(failed.returncode, 1)
        self.assertIn("Nothing was changed", failed.stderr)
        self.assertEqual((self.data / "current").resolve().name, "0.2.0")
        done = update()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual((self.data / "current").resolve().name, "0.3.0")

    def test_rollback(self):
        self.assertIn("no previous", self.run_script("--rollback", "--yes", status=1))
        self.run_script("--yes")
        self.assertIn("no previous", self.run_script("--rollback", "--yes", status=1))
        self.publish("0.4.0")
        self.run_script("--yes")
        save = self.save()
        self.run_script("--rollback", "--yes")
        self.assertEqual(self.installed(), "0.3.0")
        self.assertNotIn("# new broker",
                         (self.root / "usr/local/lib/splitsteam/broker.py").read_text())
        self.run_script("--rollback", "--yes")  # and forward again
        self.assertEqual(self.installed(), "0.4.0")
        self.assertEqual(save.read_text(), "precious")

    def test_menu(self):
        self.publish("0.2.0")
        self.run_script("--yes")
        self.publish("0.3.0")
        question = "What would you like to do?"
        output = self.run_terminal(answers=[(question, "9"), (question, "x"), (question, "3")])
        self.assertIn("Change to 0.3.0", output)
        self.assertNotIn("Go back", output)
        self.assertEqual(self.installed(), "0.2.0")
        output = self.run_terminal(answers=[(question, "")])
        self.assertNotIn("Update now?", output)  # once is enough
        self.assertEqual(self.installed(), "0.3.0")
        self.clear_calls()
        output = self.run_terminal(answers=[(question, "3"), ("Go back to 0.2.0?", "")])
        self.assertEqual(self.installed(), "0.2.0")
        self.assert_tidy()
        self.run_terminal(answers=[(question, "2"), ("Type", "uninstall")])
        self.assertFalse(self.data.exists())

    def test_menu_without_a_connection(self):
        self.run_script("--yes")
        shutil.rmtree(self.server)
        output = self.run_terminal(answers=[("What would you like to do?", "")])
        self.assertIn("Check your connection", output)
        self.assertNotIn("Repair", output)
        self.assertIn("Can't find the latest", self.run_script("--yes", status=1))
        self.run_terminal(answers=[("What would you like to do?", "1"), ("Type", "uninstall")])
        self.assertFalse(self.data.exists())

    def test_opening_the_settings(self):
        self.stub("xdg-open", 'echo "xdg-open $*" >> "$CALLS"')
        output = self.run_terminal(answers=[("Install now?", "y"), ("Open the settings now?", "")])
        self.assertIn("splitsteam settings", output)
        self.assertNotIn("xdg-open", self.calls.read_text())
        self.publish("0.4.0")
        output = self.run_terminal(answers=[("Open the settings now?", "y")], DISPLAY=":1")
        self.assertIn(f"xdg-open {self.home}/.config/splitsteam/config", self.calls.read_text())
        self.assertIn("Done!", output)
        self.assertNotIn("Open the settings", self.run_script("--yes"))

    def test_uninstall_leaves_nothing(self):
        before = sorted(self.home.rglob("*"))
        self.run_script("--yes")
        self.publish("0.4.0")
        self.run_script("--yes")
        self.save()
        config = self.home / ".config/splitsteam/config"
        self.assertIn("#folders=~:/run/media", config.read_text())
        config.write_text("share_games=no\n")
        self.run_script("--yes")
        self.assertEqual(config.read_text(), "share_games=no\n")
        runtime = self.top / "runtime"
        (runtime / "splitsteam-containers/x").mkdir(parents=True)
        output = self.run_terminal("--uninstall", answers=[("Type", "uninstall")],
                                   XDG_RUNTIME_DIR=str(runtime))
        self.assertNotIn("Still there", output)
        after = [path for path in sorted(self.home.rglob("*")) if path not in before]
        self.assertFalse([path for path in after if not path.is_dir()], after)
        self.assertFalse([path for path in after if "splitsteam" in path.name])
        self.assertEqual([p for p in self.root.rglob("*splitsteam*")], [])
        self.assertEqual(list(runtime.iterdir()), [])
        self.assertEqual(self.images.read_text(), "")
        self.assertIn("rm --force --ignore splitsteam-join splitsteam-kwin splitsteam-p1",
                      self.calls.read_text())
        self.run_terminal(answers=[("Install now?", "")])  # as if it was never here
        self.assertEqual(self.installed(), "0.4.0")

    def test_uninstall_is_always_a_choice(self):
        """Also if we can't see that anything is there."""
        output = self.run_terminal(answers=[("What would you like to do?", "3")])
        self.assertIn("Uninstall: remove what an earlier try may have left", output)
        self.assertNotIn("still here", output)
        self.assertIn("Nothing was changed", output)
        self.run_terminal(answers=[("What would you like to do?", "2"), ("Type", "uninstall")])
        self.assertFalse((self.home / ".local/state/splitsteam").exists())
        shutil.rmtree(self.server)
        self.run_terminal(answers=[("What would you like to do?", "1"), ("Type", "uninstall")])

    def test_uninstall_after_an_install_that_failed(self):
        card = self.drive()
        self.run_script("--yes", "--storage", str(card), status=1, FAIL_RUN="broken")
        self.assertTrue((card / "splitsteam/containers/images").exists())
        self.images.write_text(digest("0.3.0") + "\n" + "docker.io/library/mine@sha256:1\n")
        output = self.run_terminal(
            answers=[("What would you like to do?", "2"), ("Type", "uninstall")])
        self.assertNotIn("Still there", output)
        self.assertEqual(list(card.iterdir()), [])
        self.assertEqual(self.images.read_text(), "docker.io/library/mine@sha256:1\n")
        self.assertFalse(self.data.exists())

    def test_uninstall_only_when_typed(self):
        self.run_script("--yes")
        save = self.save()
        for answer in ("", "y", "yes", "delete"):
            for flags in ((), ("--yes",)):
                self.assertIn("Nothing was changed", self.run_terminal(
                    "--uninstall", *flags, answers=[("Type", answer)]))
        self.assertIn("no terminal", self.run_script("--uninstall", "--yes", status=1))
        self.assertEqual(save.read_text(), "precious")
        self.assertEqual(self.installed(), "0.3.0")

    def test_uninstall_after_a_failure(self):
        """The rest is still there, so it can be run again."""
        self.run_script("--yes")
        save = self.save()
        output = self.run_terminal("--uninstall", answers=[("Type", "uninstall")], status=1,
                                   FAIL_SUDO="1")
        self.assertIn("Nothing was changed", output)
        self.assertTrue(save.exists())
        for name in ("current", "releases", "previous"):  # as if half of it is gone
            path = self.data / name
            shutil.rmtree(path) if name == "releases" else path.unlink(missing_ok=True)
        self.run_terminal(answers=[("What would you like to do?", "2"), ("Type", "uninstall")])
        self.assertFalse(self.data.exists())
        self.assertEqual([p for p in self.root.rglob("*splitsteam*")], [])

    def test_uninstall_names_the_packages(self):
        self.run_script("--yes")
        (self.home / ".local/state/splitsteam/packages").write_text("podman\npodman\n")
        self.assertIn("sudo rpm-ostree uninstall podman", self.uninstall())
        self.assertNotIn("rpm-ostree", self.calls.read_text())

    @unittest.skipIf(os.geteuid() == 0, "SplitSteam refuses to run as root")
    def test_uninstall_leaves_the_steam_library(self):
        def text(key, value):
            return b"\x01" + key + b"\0" + value + b"\0"

        def entry(number, exe):
            return (b"\0" + number + b"\0" + text(b"AppName", b"x")
                    + text(b"Exe", exe) + b"\x08")

        ours = f'"{self.home}/.local/bin/splitsteam"'.encode()
        shortcuts = self.home / ".local/share/Steam/userdata/42/config/shortcuts.vdf"
        shortcuts.parent.mkdir(parents=True)
        content = (b"\0shortcuts\0" + entry(b"0", ours) + entry(b"1", b"/other") + b"\x08\x08")
        steam = subprocess.Popen(["python3", "-c", "open('/proc/self/comm', 'w').write('steam');"
                                  "import sys; print(flush=True); sys.stdin.read()"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(steam.communicate)
        steam.stdout.readline()
        (self.home / ".steam").mkdir()
        pid = self.home / ".steam/steam.pid"

        pid.write_text(f"{steam.pid}\n")
        shortcuts.write_bytes(content)
        self.run_script("--yes")
        output = self.uninstall(("Press Enter", ""), ("Press Enter", "s"))
        self.assertIn("Remove it there", output)
        self.assertEqual(shortcuts.read_bytes(), content)

        self.run_script("--yes")
        pid.unlink()
        self.assertIn("Removed from your Steam library", self.uninstall())
        self.assertEqual(shortcuts.read_bytes(),
                         b"\0shortcuts\0" + entry(b"0", b"/other") + b"\x08\x08")
        self.assertEqual([path.name for path in shortcuts.parent.iterdir()], ["shortcuts.vdf"])


if __name__ == "__main__":
    unittest.main()
