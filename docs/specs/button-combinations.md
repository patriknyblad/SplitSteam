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
| Any controller | Guide, also called PS or Home, or Select, also called View, Share, Create or Minus. Both do the same |
| [Keyboard](keyboard-and-mouse.md) | The Super key, also called the Windows key. *Proposal* |
| Mouse | None. Use the keyboard or a controller |

- All presses must be the same button. Two of Guide and one of Select are not three.
- The texts on the screen name both, so nobody has to know what their controller sends.

## When something is special

- **Steam reacts too:** it also sees the Guide button, so its own menu can be open after ours. B
  closes it.
- **The game reacts too:** it gets the presses of Select, and may open a map or a menu a few times.
  That's better than keeping Select from games. With Guide, that doesn't happen.
- **The Guide button never reaches the PC,** as on an 8BitDo Lite 2: Select works.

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

- **Select on all controllers,** and not only on those without a Guide button. We can't tell which those
  are: a controller can say that it has one and never send it. And so there is one rule for everybody.
- **One button alone.** L + R + Start + Select is a reset in many games and a shortcut in emulators, and
  other combinations have the same problem. In emulators, Select is held *with* another button, and that
  starts our count again.
- **A hold at the end.** Impatient people press Guide a few times too, and games use Select for maps
  and scores. Without the right number of quick presses before it, a hold does nothing. The hold is shorter than what
  turns a controller off.
- **Closing doesn't ask.** It's for when nothing else works, so a question might not be visible.
- **Super on a keyboard,** because games rarely use it. The PC's own start menu doesn't open, because
  the keyboard belongs to the player.

## Open questions

- Is Select pressed like this in any game or emulator by accident?
- Does Steam or Gamescope do something with the Super key by itself?
- What do controllers with neither button use, such as some arcade sticks?
