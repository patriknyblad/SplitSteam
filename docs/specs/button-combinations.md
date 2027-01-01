# Button combinations

**Goal:** from any device and in any game, you can open the menu or get out, and it never happens by
accident.

These work during a session, whatever the game or Steam is doing. Buttons on the join screen itself
are in [join-screen.md](join-screen.md).

## Behaviour

They all have the same shape: press one button quickly several times, and hold it the last time.

| | Press | Hold the last one | What happens |
|---|---|---|---|
| **Open the menu** | 3 times | 1 second | The [join screen](join-screen.md) appears over the games. Nobody's game ends |
| **Close SplitSteam** | 5 times | 2 seconds | Everything closes, without saving and without a question |

- More than a second between two presses starts the count again. So does any other button.
- Four presses count as three.
- It has to be one device. Two people can't make a combination together.
- Any player can do it, for everyone.
- Closing works even if the join screen doesn't.

### Which button

| Device | Button |
|---|---|
| Controller with a Guide, PS or Home button | That one |
| Controller without one | Select, also called View, Share or Minus. *Proposal* |
| [Keyboard](keyboard-and-mouse.md) | The Super key, also called the Windows key. *Proposal* |
| Mouse | None. Use the keyboard or a controller |

- A controller that has a Guide button only uses that one. Select does nothing special there.
- The join screen shows the right button for the devices that have joined.

## When something is special

- **Steam reacts too:** it also sees the Guide button, so its own menu can be open after ours. B
  closes it.
- **The game reacts too:** it gets the presses of Select, and may open a map or a menu a few times.
  That's better than keeping Select from games.
- **A controller says that it has a Guide button, but hasn't:** the combination doesn't work there.
  Another player has to do it.

## Adding another one

A new combination must:

- Use the same shape, so that there is one thing to learn.
- Use a button that games don't need to be pressed quickly and then held.
- Be for something that can't wait for the menu. Everything else goes in the menu, where you can
  see it.
- Not be easy to mix up with closing everything.

None is planned. Ideas that could pass: making your own screen silent, and showing which screen your
controller is on.

## Out of scope

- Choosing your own combinations
- Shortcuts inside Steam or a game. They keep their own

## Decisions

- **Guide, because games don't use it.** L + R + Start + Select is a reset in many games and a shortcut
  in emulators, and other combinations have the same problem.
- **A hold at the end.** Impatient people press Guide a few times too. The hold is shorter than what
  turns a controller off.
- **Closing doesn't ask.** It's for when nothing else works, so a question might not be visible.
- **Super on a keyboard,** because games rarely use it. The PC's own start menu doesn't open, because
  the keyboard belongs to the player.
- **Select alone, and not with Start,** because emulators use it together with other buttons, and
  another button starts our count again.

## Open questions

- Is Select pressed like this in any game or emulator by accident?
- What does an 8BitDo Lite 2 send? Its manual has a Home button that turns it on, but maybe that one
  never reaches the PC, or only in one of its two modes (S and D). If it does, it's a normal Guide button,
  and we need nothing new for this controller.
- Does Steam or Gamescope do something with the Super key by itself?
- What do controllers with neither button use, such as some arcade sticks?
