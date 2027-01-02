# ARM

**Goal:** the same one-liner installs SplitSteam on a computer with an ARM processor.

Games for PCs are made for x86. On ARM, Valve's Steam uses FEX to run them, and Proton for Windows games.

## Behaviour

- The installer recognises the processor, and gets what fits. There is no flag and no other address.
- Everything looks and works the same.
- Before installing, it says that PC games are slower there, and how many screens make sense.
- A system that we haven't tried is refused, as on x86. It says which ones work.

## Where

| | | |
|---|---|---|
| **Macs** | SteamOS in a virtual machine | Has its own spec: [Macs with Apple Silicon](apple-silicon.md) |
| **[Armada](https://armadaos.dev/)** | Fedora with KDE, Steam for ARM, FEX and Proton | The closest to Bazzite, so probably the least work. Calls itself a prototype, and is for handhelds |
| **SteamOS for ARM** | By Valve, for now only on the Steam Frame | When Valve has it for other computers |
| **Android handhelds** | [DroidDeck](droiddeck.md), an app with Steam for ARM | Has its own spec. Needs no image of ours, so it doesn't wait for the rest |
| **Batocera and ROCKNIX** | Small systems for handhelds | Only after [Batocera on a PC](run-anywhere.md). ROCKNIX [has Steam](https://retrolunch.com/blog/posts/2026-04-15-rocknix-steam-support.html) for some Snapdragon chips |

Handhelds only make sense with a TV and controllers, and most are too slow for two PC games at once. Light
games may work.

## What has to change

- **A player image for ARM.** Ours is based on Arch Linux, which has no official version for ARM, and has the
  x86 Steam. We need another base, Valve's Steam for ARM, and FEX.
- **Graphics drivers** for these chips in that image. They are part of Mesa.
- **The installer and the releases** accept ARM. Each release has two images under one name, and a PC only
  downloads its own.
- **Building** an ARM image must not make each release wait.
- **The programs on the host** are Python and Bash, so they need no ARM version. The broker uses nothing
  that's special to x86. Both have to be tried.

## Decisions

- **Steam for ARM, with FEX only for the games.** Running all of the x86 Steam in FEX would cost more speed,
  once for each player.
- **One image for all ARM systems.** What's special about a Mac or a handheld belongs to its system.
- **The Mac first,** because we have one.

## Open questions

- May we put Valve's Steam for ARM in an image, or must each player download it at the first start?
- Does FEX work in our containers without extra rights?
