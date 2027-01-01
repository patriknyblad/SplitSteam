# Macs with Apple Silicon

**Goal:** SplitSteam also runs on a Mac with Apple Silicon, in the SteamOS that Valve made for ARM.

Games for PCs are made for x86. Valve uses FEX to run them on ARM, and Proton for Windows games.
This is an exploration: each step decides if the next one is worth it.

## What exists

As far as we could find in January 2027:

| | |
|---|---|
| **Steam Frame** | SteamOS for ARM, with [FEX and a KDE desktop](https://en.wikipedia.org/wiki/Steam_Frame). Made by Valve |
| **Steam for macOS** | [Runs natively](https://9to5mac.com/2025/06/12/steam-finally-goes-native-on-apple-silicon-heres-how-to-try-it/), but without FEX or Proton. Only games for macOS |
| **SteamOS on a Mac** | [Steamac](https://github.com/fxgl/steamac), also called FX Steam Launcher. It runs Valve's SteamOS for the Steam Frame in a virtual machine. Not made by Valve, and young |
| **Linux on a Mac** | [Asahi](https://asahilinux.org/2024/10/aaa-gaming-on-asahi-linux/) runs Steam in a small virtual machine, because Apple's processors and x86 games expect memory in blocks of different sizes |
| **SteamOS for other ARM PCs** | Valve has [talked about it](https://www.neoteo.com/en/valve-explores-broader-steamos-support-for-arm). We found no download |

## Behaviour

It's the same SplitSteam, inside SteamOS for ARM.

- **On a Mac,** SteamOS runs in a virtual machine, and SplitSteam in there. It fills the screen of the
  Mac, or of a TV that's connected to it.
- At first up to four controllers, because Steamac [passes on that
  many](https://github.com/fxgl/steamac/pull/12).
- SplitSteam doesn't run in macOS itself. It has no containers, KWin or Gamescope.
- The same installer recognises ARM, and gets the player image for it.
- It says before installing that this is slower than a PC, and how many screens make sense.

## What has to change

- **Everything in [ARM](arm.md):** a player image and an installer for that processor.
- **The broker** tells real controllers from Steam's virtual ones by
  where Linux shows them. If Steamac makes its controllers in the same way as Steam does, the broker
  ignores them, and needs another way to tell.

## Steps

1. Find out if SteamOS in Steamac has what we need: Podman, KWin, and how it shows two controllers. One
   evening with a Mac and a list of commands.
2. Start one player's container in Steamac on a Mac, by hand, and play one game.
3. Start two, and measure.
4. Only then: the image, the installer and a guide.

**Stop if** two simple games can't run well at once on a Mac with 16 GB, or if Valve's ARM Steam can't be used
in an image.

## Out of scope

- The Steam Frame itself. Only the person who wears it sees the picture. Its SteamOS matters to us, because
  that's what runs on the Mac
- Other ARM computers. They are in [ARM](arm.md)
- Making our own virtual machine for macOS

## Decisions

- **Steamac, and not Asahi.** In Steamac, the whole system already has the memory blocks that Steam
  expects. In Asahi, all players would have to be in a virtual machine too, and we'd have to make that.

## Open questions

- How fast is it? Each game is translated twice, for the processor and for Apple's graphics, and the
  players share one Mac.
- How much memory does each player need? The Mac itself needs some too.
- Is Steamac stable enough to build on? Its DualSense support was
  [only for the first player](https://github.com/fxgl/steamac/pull/54).
- Will Valve release something for macOS itself? Then look at this again before building more.
