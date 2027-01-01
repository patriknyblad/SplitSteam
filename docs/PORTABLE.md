# SplitSteam on a drive that you carry with you

Put Bazzite and SplitSteam on an external drive, and start other PCs from it. Logins, saves and games stay on the
drive, and the PC is as before when you take it away.

This is the first version of the [portable drive](specs/portable-drive.md), made by hand.

> SplitSteam needs an AMD card so far. On a PC with Nvidia or Intel graphics, the drive should start to the desktop, but
> SplitSteam doesn't work. Those PCs are for [testing](#4-help-us-with-nvidia-and-intel).

## What you need

- **An external NVMe drive,** in a case with 10 Gbit/s or more, and with at least 256 GB. Everything on it is erased. A USB
  stick is too slow.
- **A USB stick** with 16 GB or more, for the installer. It's erased too.
- **A PC with AMD graphics** to make it on. Best is one whose own drive you can unplug or turn off.

## Read this first

Starting from the drive changes nothing on a PC. But on some PCs you have to change a setting, and that can have
consequences:

- **Windows with BitLocker** can ask for its recovery key afterwards. Without the key, everything on it is lost. Look
  for it at [account.microsoft.com/devices/recoverykey](https://account.microsoft.com/devices/recoverykey) *before*
  you change anything about Secure Boot. No key? Then leave that PC alone.
- **Secure Boot** only accepts Bazzite after you add its key, once on each PC. See below.
- **Somebody else's PC:** ask them first.

## 1. Make the drive

1. Download Bazzite from [bazzite.gg](https://bazzite.gg). Choose a desktop PC with AMD graphics, KDE, and no Steam
   Gaming Mode. Also if you have PCs with Nvidia: that comes later.
2. Write it to the USB stick with Fedora Media Writer, as in
   [Bazzite's guide](https://docs.bazzite.gg/General/Installation_Guide/install-guide/).
3. Turn off the PC. **Unplug its own drives, or turn them off in its settings (UEFI).** This is important: the
   installer can otherwise put the part that starts Bazzite on the PC's own drive. Then the external drive starts
   nowhere else.
4. Connect the stick and the external drive, and turn on the PC. Open its start menu, often with F8, F11, F12 or Esc, and
   choose the stick.
5. In the installer, choose the external drive, and let it use all of it. Check the name and the size before you go on.
6. When it's done, take out the stick, and start from the external drive in the same way.
7. Does a blue screen ask about a key? Choose "Enroll MOK", and type `universalblue`. That's for
   [Secure Boot](https://docs.bazzite.gg/General/Installation_Guide/secure_boot/).
8. Check that everything is on the external drive:

       lsblk -o NAME,SIZE,TRAN,MOUNTPOINTS

   `/boot/efi` must be below the external drive, which says `usb`.
9. Update Bazzite, and restart. Then [install SplitSteam](../README.md#install), and let everyone log in.
10. Turn off the PC, connect its own drives again, and start it without the external drive.

**Expected:** SplitSteam works from the external drive, and the PC starts as before without it.

**Can't unplug the PC's drives?** Then be careful in step 5, and don't skip step 8. If `/boot/efi` is on another drive,
stop there and ask us.

## 2. Start another PC from it

1. Turn the PC off. Connect the drive, to a fast USB port if there is one.
2. Turn it on, open its start menu, and choose the drive. It can be called "UEFI" and the name of the drive.
3. Afterwards, shut down. Then take the drive away.

| What happens | What to do |
|---|---|
| **The drive isn't in the menu** | Try another port. Turn off "Fast Boot" in the PC's settings |
| **"Security violation", or something about Secure Boot** | Read about BitLocker above. Then choose "Enroll MOK" if the PC offers it, with `universalblue`. If not, turn Secure Boot off, and on again when you're done |
| **Windows shows the wrong time afterwards** | Set its clock again in its settings |
| **Controllers with Bluetooth don't connect** | Pair them again on each PC, or use a cable |

## 3. Add the version for Nvidia

Bazzite has another version for Nvidia. One drive can hold both, with the same home folder, and so the same players and
games. Nobody has tried this on a portable drive yet, so make sure that parts 1 and 2 work first. SplitSteam must be
installed before this.

On the AMD PC, started from the drive:

1. Keep the version for AMD, whatever happens later:

       sudo ostree admin pin 0

2. Get the one for Nvidia. It's several GB:

       sudo bootc switch --enforce-container-sigpolicy ghcr.io/ublue-os/bazzite-nvidia-open:stable

   That's for RTX and GTX 16. For GTX 9 and 10, it's `bazzite-nvidia` instead of `bazzite-nvidia-open`.
3. Shut down, and start the PC with Nvidia from the drive.
4. When the desktop is there, keep this version too:

       sudo ostree admin pin 0

Now Bazzite's start menu has both. Choose the right one each time, because it doesn't know which PC it's in. If you
don't see the menu, press Esc once while the PC starts. `rpm-ostree status` says which one is running.

**If the screen stays black,** you have the wrong version for this PC. Nothing is broken. Hold the power button, start
again, and choose the other.

**Updates:** the two versions that you kept stay as they are. An update is added to them, and we don't know yet how
well that works with two. Please tell us. To stop keeping one,
find its number with `rpm-ostree status -v`, and run `sudo ostree admin pin -u NUMBER`.

## 4. Help us with Nvidia and Intel

SplitSteam doesn't support these cards yet. What we need to know from each PC:

    (rpm-ostree status; lspci -nnk | grep -A3 -E 'VGA|3D'; nvidia-smi; ls -l /etc/cdi /var/run/cdi; which nvidia-ctk) > ~/pc.txt 2>&1

Send `pc.txt`, and say if the desktop appeared, and what didn't work. It has the names of the graphics card and of
Bazzite's versions, and nothing personal.
