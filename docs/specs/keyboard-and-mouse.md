# Keyboard and mouse

**Goal:** a player can use a keyboard and mouse, next to others with controllers or with a keyboard
and mouse of their own.

## Behaviour

- They join like a controller: press a key, or click. Each gets a colour and a place on the join
  screen, and can move to another screen.
- A player can have any mix, such as a keyboard, a mouse and a controller.
- Each player with a mouse has their own pointer, which stays on their screen.
- A keyboard reaches only its player. The PC, its shortcuts and the other players don't react to it.
- The same for a mouse, also in games that turn the view with it.
- Key layouts are the same as on the PC.
- After the session, or if SplitSteam crashes, the PC has them back at once.
- There is a key combination for the [menu](menu.md), and one that ends everything, as with Guide.

## When something is special

- **It disconnects:** it goes back to the same player when it returns.
- **The only keyboard of the PC joins:** allowed. The combination above is the way out.
- **One receiver for a keyboard and a mouse:** they count as two, and can go to different players.
- **Keyboards that are also a mouse, and mice with keys:** they stay together as one.

## Out of scope

- Typing on two screens with one keyboard
- Macros and lights
- Graphics tablets, touch screens, wheels and flight sticks

## Decisions

- **Taken away from the PC, unlike sound.** If the desktop kept reading it, every key would also do
  something there.
- **Gamescope gets the input, and the game sees a normal keyboard and mouse.** So nothing depends on
  the game.
- **Try to use the normal Gamescope.** It accepts input from other programs, through a library called
  libei. The version that we looked at, 3.17.4, has that for keys, buttons, wheel and relative
  movement. [PartyDeck](https://github.com/partydeck/partydeck) uses a changed Gamescope
  instead, which we'd have to maintain.
- **A test first.** How a mouse feels can't be judged from code. See the [roadmap](../roadmap.md).

## Open questions

- Is aiming as direct as without SplitSteam, and does each Gamescope show a pointer without the
  window having the focus?
- Which combinations open the menu and end everything? They must not be used by games, Steam or
  emulators.
- How do you use the join screen with a keyboard, as now, without joining as a player?
