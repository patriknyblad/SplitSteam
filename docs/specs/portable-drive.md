# Portable drive

**Goal:** an image that you write to a fast drive, and that starts on as many PCs as possible, with
SplitSteam already in it. Bring it to a friend, start their PC from it, and play. Afterwards their PC is as
it was.

## The evening

1. At home, you write the image to an external NVMe drive, start it once, and let everyone log in and
   download their games.
2. At your friend's place, you connect it, and choose it in the PC's start menu.
3. You start SplitSteam, as on any other PC. Everyone connects a controller and joins.
4. You shut down, and take the drive with you. Your friend's PC starts as always.

## Behaviour

- It starts on any PC in the table below, also after another one with a different processor, card, screen
  or number of controllers. Nothing has to be installed or chosen again.
- It starts to a normal desktop. SplitSteam is installed, and is on the desktop, in the menu and in Steam.
  It doesn't start by itself, because the drive is also good for other things.
- Everything stays on the drive: logins, saves, games and settings.
- It uses the whole drive, however large it is, from the first start.
- **The friend's own drives are never changed.** They aren't even opened, unless somebody asks for it.
- SplitSteam and the system get their updates as on any other PC.
- The drive can have a password of its own, because it has Steam logins. It asks for that at the first start.

## Which hardware

| | Should work | Won't |
|---|---|---|
| **Processor** | 64-bit Intel and AMD | ARM, and so Macs with Apple Silicon |
| **Start** | UEFI, which PCs have had for about ten years | Older BIOS |
| **Graphics** | AMD, Intel, and Nvidia from GTX 16 and RTX | Older Nvidia cards |
| **Laptops with two cards** | On the fast one, if it can reach the screen | |
| **Network, sound, Bluetooth** | What Bazzite supports | |

What [graphics cards](graphics-cards.md) SplitSteam itself supports decides the rest. The image can only
be as good as that.

### One image for all cards

This is the hard part. Bazzite has one image for AMD and Intel, and another for Nvidia. Somebody
[reported](https://github.com/ublue-os/bazzite/issues/6124) that their AMD card had no picture with the
Nvidia one. In this order:

1. **One image that decides at each start.** It has all drivers, and only loads Nvidia's if there is such a
   card.
2. **Two systems on one drive,** with a choice at the start. They share the players and games.
3. **Two images to choose from.** The last resort: then you have to know your friend's card.

## Making the image

- Made from Bazzite, with the few changes that we need, and built by itself when Bazzite changes.
  Universal Blue has a [template](https://github.com/ublue-os/image-template) for that.
- You write it to the drive with a normal program for that. There is no installer that could choose the
  wrong drive on somebody's PC.
- The first start makes the partition as large as the drive, asks for a name and passwords, and gets Steam.
- It has nothing of Steam's in it, no password that we know, and no keys that two drives share.
- The release says on which PCs somebody has tried it.

### The drive

NVMe in a USB case with 10 Gbit/s or more. A USB stick is too slow for a system and several games.

## When something is special

- **A card that we don't support:** the desktop still appears, and SplitSteam says why it can't start.
- **A slow USB port:** SplitSteam says so, and to try another one.
- **No internet:** what Steam can play offline works. New logins don't.
- **Little memory:** it suggests fewer screens, as always.
- **The drive is pulled out:** everything stops, and what wasn't saved is lost.

## What can go wrong on somebody else's PC

It isn't our PC, so this matters more than anything above. The guide has it on one page, to read before
you go.

- **Secure Boot.** Bazzite needs its [key added to each PC](https://docs.bazzite.gg/General/Installation_Guide/secure_boot/)
  once, or Secure Boot turned off. Both change a setting of the friend's PC. Ask them first, and
  turn it on again afterwards.
- **BitLocker.** Changing such settings can make Windows ask for its recovery key at the next start.
  Without that key, the friend loses their files. So: find the key *before* changing anything, or don't.
- **The clock.** Windows and Linux read the PC's clock differently, so Windows can show the wrong time
  afterwards. The image must prevent that.
- **Writing to the wrong drive** at home erases it. The guide says how to be sure.
- **Bluetooth** controllers have to be paired again on each PC. Bring cables.

## Steps

1. **By hand:** a normal Bazzite on a drive, with SplitSteam installed as always. Start it on several PCs,
   and write down what doesn't work.
2. **Our image** for AMD and Intel, with what we learned.
3. **Nvidia in the same image,** once SplitSteam supports it.

## Out of scope

- A live system that forgets everything
- Installing something on the friend's PC
- Getting around Secure Boot, BitLocker or a password of the PC
- The friend's installed games. Maybe later, and only to read

## Decisions

- **Bazzite as the base.** It supports the most hardware of the systems that we know, and we test there.
  SteamOS supports less, and another system would double the work.
- **The desktop version,** and not the one that starts in Game Mode, which has caveats on Intel and Nvidia.
- **The same SplitSteam as everywhere,** with the same updates. The image has no special version.

## Open questions

- Which of the three ways works for all cards?
- Where can people download it? It's probably too large for GitHub's releases.
- How much work is it to keep up with Bazzite, and who tests each new image?
- Can an image that is written to a drive have encryption with a key of its own?
- Does Steam ask for a code again on another PC?
