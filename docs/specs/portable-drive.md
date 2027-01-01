# Portable drive

**Goal:** bring SplitSteam to a friend on a drive, start their PC from it, and play within ten minutes.
Afterwards their PC is as it was.

## The evening

1. At home, you prepare a fast external drive: a system, SplitSteam, the players and the games.
2. At your friend's place, you connect it, and choose it in the PC's start menu.
3. SplitSteam starts by itself. Everyone connects a controller and joins.
4. You shut down, and take the drive with you. Your friend's PC starts as always.

## Behaviour

- It starts on any PC that SplitSteam supports, also after another one with a different screen, card
  or number of controllers. Nothing has to be installed again.
- It goes straight to the join screen. "Exit" there offers the desktop, or to turn off the PC.
- The players' logins, saves and games stay on the drive, and are there on the next PC.
- **The friend's own drives are never changed.** They aren't even opened, unless somebody asks for it.
- Pulling out the drive while playing stops everything. We say so on the join screen.
- The drive asks for its own password when it starts, because it has Steam logins. You can choose
  not to have one.

### Preparing it

We recommend one setup, and have a guide for it:

- **A complete Bazzite with KDE, installed on the drive,** and not a live system that forgets everything.
- **The desktop version, with SplitSteam starting after the login.** Game Mode has caveats on Intel and
  Nvidia, and we don't need it: the join screen works with a controller anyway.
- **An NVMe drive in a USB case with 10 Gbit/s or more.** A USB stick is too slow for a system and
  several games.
- **Download at home.** Start each player once, log in, and start each game once.

`splitsteam portable` checks such a drive: the speed, the room, that it can start on other PCs, and
that each player has logged in. It changes only what it asks about.

### At the friend's place

A short card to print or keep on a phone:

- How to open the start menu of the PC, often with F12, F11, F8 or Esc
- What to do with Secure Boot, see below
- Bring cables. Bluetooth controllers have to be paired again on each PC

## When something is special

- **The PC isn't supported:** the join screen says why, such as an old Nvidia card.
- **A slow USB port:** it says so, and to try another one.
- **No internet:** what was started before with Steam's offline mode works. New logins don't.
- **Little memory:** it suggests fewer screens, as always.

## What can go wrong on somebody else's PC

This matters more than anything above, because it isn't our PC.

- **Secure Boot.** Bazzite needs its [key added to each PC](https://docs.bazzite.gg/General/Installation_Guide/secure_boot/)
  once, or Secure Boot turned off. Both change a setting of the friend's PC. Ask them first, and
  turn it on again afterwards.
- **BitLocker.** Changing such settings can make Windows ask for its recovery key at the next start.
  Without that key, the friend loses their files. So: find the key *before* changing anything, or don't.
- **The clock.** Windows and Linux read the PC's clock differently, so Windows can show the wrong time
  afterwards. Our setup must prevent that.
- **Installing on the wrong drive.** Preparing the drive can erase a PC. The guide says to prepare it with
  the other drives disconnected, or in a virtual machine.

## Later

1. **The guide and the check** for a normal Bazzite. That's enough to try the whole evening.
2. **Our own image,** made from Bazzite, with SplitSteam in it and these settings. You write it to
   a drive, and it's ready.
3. **The friend's installed games,** if they want, read-only. Steam for Windows on another drive is
   the usual case. It would save the largest downloads.

## Out of scope

- A live system that saves nothing
- Installing SplitSteam on the friend's PC
- Starting a Mac from it
- Getting around Secure Boot, BitLocker or a password of the PC
- One Steam account for everybody

## Decisions

- **Bazzite, and not SteamOS,** because it supports more hardware, and we test there. Another system would
  double the work.
- **A normal installation,** so that updates, saves and repairs work as on any other PC.
- **Nothing of Steam's is in an image of ours.** Each player downloads it, as now.

## Open questions

- **One drive for all graphics cards?** Bazzite has different images for AMD and Intel and for Nvidia. Does
  the Nvidia one also run well on AMD? If not, it takes two drives, or an image of our own. This
  depends on [graphics cards](graphics-cards.md) too.
- Bazzite's documentation doesn't say if installing on an external drive is supported. We have to try.
- Does a drive that was prepared on one PC start on all others, without an entry in their start menu?
- Does Steam ask for a code again on another PC?
