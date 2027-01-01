# Microphones

**Goal:** voice chat hears the player who is talking, and not somebody else on the couch.

## Behaviour

- Each screen has a **Microphone** choice, next to [Sound](sound.md): the same as the headphones, any
  other that the PC has, or none.
- "Same as the headphones" is the default. If they have no microphone, it's the PC's default one.
- Steam's voice chat and games use it without further settings.
- A change in the menu works at once.
- The choice belongs to the player, and is remembered.
- With "None", games and Steam record silence, and not another microphone.

## When something is special

- **The microphone disconnects:** silence, and never another one without asking. It's back when the
  microphone is.
- **Two screens use the same one:** allowed. Both hear everything, and the join screen says so.
- **The PC has no microphone:** the choice isn't shown.

## Out of scope

- Removing noise or echo, and the other players' voices in the room
- Push to talk. Steam and games have that
- Voice chat between the players. They sit next to each other
- A real barrier. A container can reach all of the PC's microphones, today too

## Decisions

- **Routed on the PC, like sound.** The same parts do both.
- **Sound falls back to the default, and a microphone doesn't.** Hearing the wrong speaker is
  annoying. Recording the wrong person isn't ours to decide.

## Open questions

- Many Bluetooth headsets sound much worse while their microphone is on. Should such a headset
  start without it, and say why?
