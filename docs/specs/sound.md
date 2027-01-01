# Sound

**Goal:** every player can have their own game in their own headphones.

Without this, all games play through the same speakers at once.

## Behaviour

- Each screen has a **Sound** choice on the join screen and in the menu: the PC's default output, or
  any other that the PC has, such as a USB or Bluetooth headset, HDMI or the headphone jack.
- It shows the names that the PC uses for them, without technical ones.
- Everything from that player's screen goes there: Steam, its games and voice chat.
- Several screens can use the same output. They are mixed, as now.
- A change in the menu works at once, without restarting a game.
- The choice belongs to the player, and is remembered.
- Pairing a Bluetooth headset happens in the PC's own settings.

## When something is special

- **Nothing was chosen:** the PC's default output, as now.
- **A headset disconnects:** that player's sound goes to the default output. When it comes back,
  so does the sound.
- **The remembered one isn't there at the start:** the default, and the join screen says so.
- **The PC has only one output:** the choice isn't shown.

## Out of scope

- Volume for each player. Steam and games have that
- Headphones plugged into a controller. It may work if the PC shows them as an output, but we do
  nothing for it
- Privacy between players. A container can see all outputs, so somebody could pick another one in a game

## Decisions

- **Routed on the PC, not passed through.** The headset stays connected to the PC, and PipeWire
  sends each player's sound to it. Bluetooth has no device that a container could get, several players
  can share the TV, and it's the same for every kind of output.
- **No new package on the PC.** Whatever tool we need goes in the player image.

## Open questions

- Can a running game move to another output without a gap or silence? There are
  [reports of silence](https://gitlab.freedesktop.org/pipewire/pipewire/-/issues/3461). If so, each
  player can get an output of their own that never changes, and we only connect that to another.
- How much delay does Bluetooth add, and does anybody mind?
