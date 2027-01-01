# Graphics cards

**Goal:** SplitSteam runs on the graphics card that somebody has, and says clearly if it can't.

## Behaviour

- The installer recognises AMD, Intel and Nvidia, and says which card it found.
- Each player gets what that card needs, without a question and without a setting.
- All players use the same card. On a PC with two, that's the fastest one that the screen can use, and
  a setting can name another.
- `splitsteam doctor` names the card and its driver. `splitsteam doctor --gpu` shows what the players
  get, and says so if they'd draw without the card.
- What works less well on a card is said before installing, and not found out by playing.

| | AMD | Intel | Nvidia |
|---|---|---|---|
| **Driver** | In the player image | In the player image | From the PC |
| **Cards** | Those that Bazzite supports | Arc first | GTX 16, RTX and newer first. GTX 9 and 10 if it works |
| **Game Mode** | Yes | Bazzite has it for Arc, with caveats | Bazzite has it, with more caveats |
| **How hard for us** | | Small | Large |

## When something is special

- **A card that we don't support:** the installer stops before it changes anything, and says which are.
- **The driver of the PC was updated, but it wasn't restarted:** Nvidia needs a restart. Say that,
  instead of a black screen.
- **Another card than the last time:** works, without installing again. The
  [portable drive](portable-drive.md) needs that.
- **No driver in a container:** don't start. Steam would draw with the processor, which is so slow that it
  looks broken.

## Intel

Intel's driver is part of Mesa, as AMD's is. The player image needs two more packages
(`vulkan-intel` and `lib32-vulkan-intel`), and the installer has to accept the card.

Graphics that are built into a processor may work, but are slow for several games at once. Bazzite's
documentation says that only Arc starts [Game Mode](https://docs.bazzite.gg/General/Installation_Guide/Installing_Bazzite_for_Handheld_PCs/).
Desktop Mode could still work for the others.

## Nvidia

The part of Nvidia's driver that runs in the container must be exactly the version that the PC has. So
it can't be in the image: each system update could break it. It has to come from the PC.

- Podman has a way to do that, called CDI, with Nvidia's Container Toolkit. It's
  [reported](https://taoofmac.com/space/notes/2024/10/05/2130) to be part of Bazzite's Nvidia image.
- Steam also needs the 32-bit part. The toolkit has been
  [leaving that out](https://github.com/NVIDIA/nvidia-container-toolkit/pull/2035), and sometimes
  [the Vulkan files too](https://github.com/NVIDIA/nvidia-container-toolkit/issues/2128). We have to check
  for both, and may have to add them ourselves.
- Gamescope in a window has an
  [open problem with Nvidia](https://github.com/ValveSoftware/gamescope/issues/2643). Every screen
  of ours is such a window.

### GTX 9 and 10

Bazzite has a [version of its own](https://docs.bazzite.gg/General/FAQ/) for these, with driver 580, the last
one that supports them. Because the driver comes from the PC, SplitSteam should need nothing special for it.

- That version has no Game Mode, so only Desktop Mode.
- Some DirectX 12 games are [reported](https://github.com/picxsou/vkd3d-proton-pascal-nvdgc) to miss parts of
  the picture with newer versions of Proton. That's between the card and Proton, and we don't work around it.
- They get no promise: if they need a lot of extra work, they are out again.

## Out of scope

- Different cards for different players
- Cards that are older than the ones above
- Installing or changing the PC's driver

## Decisions

- **Mesa for AMD and Intel in one image,** so that nobody has to choose. It gets a little larger.
- **Only a card that somebody has tried counts as supported.** Until then it's experimental, and
  the installer says so and asks.
- **Nvidia before Intel,** although it's more work, because many more people have one. It also decides how
  useful the [portable drive](portable-drive.md) is.

## Open questions

- Who can test Intel? We have AMD, and for Nvidia an RTX 3080, a GTX 1080 and a GTX 1080 Ti.
- Does Nvidia's free driver, NVK, play well enough? It's in Mesa, so it could be in the image, but the
  PC would need the matching kernel driver too.
- How much memory on the card does each screen need?
