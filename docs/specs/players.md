# Players

**Goal:** everyone has a Steam of their own, as if they had brought their own PC.

## Behaviour

- Each player has their own login, friends, settings, saves and downloads. They stay until you
  delete them.
- It's the real Steam, in Big Picture, with nothing removed.
- All players can play at the same time: different games, or the same one if each account owns it.
- They share a virtual LAN, so a game that one of them hosts shows up for the others.
- **Shut down** in Steam's menu closes only that player, and never the PC. When all have, SplitSteam
  ends.
- **Restart** starts only that player again. That also gives them what is new on the PC.
- Everything else of a session is cleaned up at the end: containers, windows and devices.

## When something is special

- **A new player:** Steam downloads itself first, which takes a few minutes. The empty screen says so.
- **A player's Steam crashes:** the others keep playing. Their screen says what happened, and how to
  start again.
- **SplitSteam is stopped:** every Steam gets 15 seconds to save its state.

## Out of scope

- One Steam program for all players. Steam updates and changes its own files, so each has a copy
- Protection against a player who wants to do harm
- Getting around what Steam allows for one account on several screens

## Decisions

- **Containers, not virtual machines.** Games use the graphics card directly, so nothing is lost
  there, and one card is enough.
- **Rootless.** A container has no more rights than the user.
- **A private system bus for each.** Steam asks it to shut down the PC and whether it's online. We
  answer, and the PC's own bus never gets in.
- **Steam's sandbox needs some protections off.** That's why containers aren't a security boundary.
