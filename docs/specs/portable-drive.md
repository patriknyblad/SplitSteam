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
  or number of controllers. Nothing has to be installed again.
- The only choice is which graphics the PC has. See below.
- It starts to a normal desktop. SplitSteam is installed, and is on the desktop, in the menu and in Steam.
  It doesn't start by itself, because the drive is also good for other things.
- Everything stays on the drive: logins, saves, games and settings.
- It uses the whole drive, however large it is.
- **The friend's own drives are never changed.** They aren't even opened, unless somebody asks for it.
- SplitSteam and the system get their updates as on any other PC.
- The shared part can have a password of its own, because it has the Steam logins. You choose one at the
  first start.

## Which hardware

| | Should work | Won't |
|---|---|---|
| **Processor** | 64-bit Intel and AMD | ARM, and so Macs with Apple Silicon |
| **Start** | UEFI, which PCs have had for about ten years | Older BIOS |
| **Graphics** | AMD, Intel, and Nvidia from GTX 16 and RTX. GTX 9 and 10 with a third system | Older Nvidia cards |
| **Laptops with two cards** | On the fast one, if it can reach the screen | |
| **Network, sound, Bluetooth** | What Bazzite supports | |

What [graphics cards](graphics-cards.md) SplitSteam itself supports decides the rest. The image can only
be as good as that.

### Two systems, one set of players

Bazzite has one version for AMD and Intel, and another for Nvidia. Somebody
[reported](https://github.com/ublue-os/bazzite/issues/6124) that their AMD card had no picture with the
Nvidia one. So the drive has both, and you choose when it starts:

    This PC has AMD or Intel graphics
    This PC has Nvidia graphics

| Part of the drive | What's on it |
|---|---|
| **Start** | The menu above |
| **Bazzite for AMD and Intel** | Only the system |
| **Bazzite for Nvidia** | Only the system |
| **Shared,** all the rest of the drive | The home folder: Steam, SplitSteam, the players, saves, games and settings |

- You always go on where you left off, whichever system you started the last time.
- Both have the same user, with the same number, so that the files belong to the same person.
- The menu begins on what you chose last, and waits for you, because the PC can be another one.
- **The wrong one was chosen:** if there is a picture, SplitSteam says to restart and choose the other.
  If there isn't, the guide says so. Nothing is damaged.
- Each system can be replaced or repaired without touching the shared part. Another one can be added later.
- GTX 9 and 10 cards need a third version of Bazzite. If SplitSteam works well on them, the menu gets
  "This PC has an older Nvidia card (GTX 9 or 10)".

## Making the image

- Made from both versions of Bazzite, with the few changes that we need, and built by itself when Bazzite changes.
  Universal Blue has a [template](https://github.com/ublue-os/image-template) for that.
- You write it to the drive with a normal program for that. There is no installer that could choose the
  wrong drive on somebody's PC.
- The first start makes the shared part in the rest of the drive, asks for a name and passwords, and gets
  Steam. Because the shared part is made there and isn't in the image, each drive has a key of its own.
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
- **The installer can put the start files on the PC's own drive,** and then the external one starts nowhere else. So the
  guide has the PC's drives unplugged, and checks it afterwards.
- **Bluetooth** controllers have to be paired again on each PC. Bring cables.

## Steps

1. **By hand:** the [guide](../PORTABLE.md). Both versions of Bazzite are in one installation, and share its home
   folder. Start it on several PCs, and write down what doesn't work. The one for AMD is enough to begin.
2. **SplitSteam in two systems,** see below.
3. **Our image,** with what we learned.

### What SplitSteam needs for this

Most of it's in the home folder, and so shared already. With two installations, each has its own broker. With
both versions in one installation, `/usr/local` is shared too, and so is the broker. Only its units in `/etc`
are copied when the second version is added. So SplitSteam should be installed before that. For two installations:

- After an update of SplitSteam in one system, the other still has the old broker. SplitSteam has to
  notice that when it starts, and bring it up to date. That asks for the password once.
- Podman's files are in the home folder too. Both systems must accept what the other one left there.

## Out of scope

- A live system that forgets everything
- Installing something on the friend's PC
- Getting around Secure Boot, BitLocker or a password of the PC
- The friend's installed games. Maybe later, and only to read

## Decisions

- **A choice at the start, and not one system for all cards.** One system that picks its drivers would be
  nicer, but we'd have to make and maintain that ourselves. This uses both versions as Bazzite makes them.
- **The whole home folder is shared,** and not only our files. Then the PC's Steam, its games and all
  settings are the same too.
- **No hibernation.** The other system would change files that the sleeping one still uses.

- **Bazzite as the base.** It supports the most hardware of the systems that we know, and we test there.
  SteamOS supports less, and another system would double the work.
- **The desktop version,** and not the one that starts in Game Mode, which has caveats on Intel and Nvidia.
- **The same SplitSteam as everywhere,** with the same updates. The image has no special version.

## Open questions

- Do both systems get along with one home folder if one has newer updates than the other? It may be
  necessary to update them together.
- How much room do two systems take?
- Can both be in one Bazzite installation? Bazzite
  [supports switching](https://docs.bazzite.gg/General/FAQ/) between its versions for AMD and Nvidia, and can
  [keep both](https://docs.bazzite.gg/Installing_and_Managing_Software/Updates_Rollbacks_and_Rebasing/rolling_back_system_updates/).
  That would save room, and share even more. The guide does it this way to find out. It uses `bootc switch`:
  with `rpm-ostree rebase`, Aurora, which is made in the same way, [kept Nvidia's settings](https://github.com/ublue-os/aurora/issues/3438)
  in the version for AMD, and the screen stayed black. What we don't know: how to update both.
- Where can people download it? It's probably too large for GitHub's releases.
- How much work is it to keep up with Bazzite, and who tests each new image?
- Does Steam ask for a code again on another PC?
