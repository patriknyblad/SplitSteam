# Join screen

**Goal:** everybody is on the right screen within a minute, without an explanation, and can change
that later without ending anybody's game.

It's there before a session starts. During a session, the same screen is the menu.

## Behaviour

- Any button on a controller joins. It gets the first screen that has no controller, and a colour
  and a name: P1, P2 and so on.
- Everybody can choose everything, at the same time. Each controller's selection has its colour and
  its name. If several select the same thing, the outline is white with all their names.
- From top to bottom: Storage, updates and Settings, a preview of the screens, Screens, Layout, Picture, Start.
- The preview shows who plays where, and with which controllers. Left and right go around all
  screens. Choose one for a list of who can play there. If that player is on another screen,
  the two swap.
- L1 and R1 take your controller to another screen, so several can share one. B leaves.
- A screen without a controller is fine, and so is starting without any. Mouse and keyboard work on the
  screen that you clicked last. A controller without a screen isn't fine, and Start says so.
- The number of screens, the layout, the picture and the players are remembered for the next time.
- A mouse and a keyboard can do everything too.

### Lists and questions

- Only the controller that opened one can answer it. If it disconnects, anybody can.
- "Cancel" comes first and is already chosen. The other button says what it does, such as "Remove".
- "Back" is only for going up a page.

### During a session: the menu

A [button combination](button-combinations.md) opens it over the games. It works as before the start,
with these differences:

- Nothing happens to the players before **Resume**, which is there instead of Start. One line says what
  will happen then.
- Those who stay continue where they were. New ones start.
- If a player has no screen any more, their Steam closes. We ask first, because what isn't saved is
  lost.
- **End for everyone** ends the session, after a question.
- While it's open, the games don't get what anybody presses. They do keep running, and their
  controllers stay connected.
- B takes only your controller away. Your game goes on, and any button brings the controller back.
- Picture, Storage, updates and Settings can only be changed before the start.

### Settings

A few things to change, and what is used now. Everything else stays in [the file](../SETTINGS.md), which explains it.

- **Podman:** the PC's, or [SplitSteam's own](run-anywhere.md#podman). It says the version of each. If the PC has none, there
  is nothing to choose, and it says why.
- **This PC's games and files:** shared with the players, or not.
- **Other settings:** what the file says, and how to open it.
- **Versions:** SplitSteam, Podman, Gamescope, KWin, Mesa, and the PC's system and kernel. So they are in one place, and not
  on the first page.
- **Remove the unused player image,** if the Podman that isn't used has one.

Changes count from the next start. As soon as there is one, "Restart SplitSteam" is there and chosen.

It only changes its own line in the file. All others stay as they are.

## When something is special

- **Nobody has joined:** it says to press any button, or to start and use mouse and keyboard. Controllers
  can still join later, through the menu.
- **A new player:** it says that they have to log in first, and then restart their Steam to see
  the PC's non-Steam games.
- **Little memory:** it warns if there isn't enough for that many screens, but you can start.
- **A controller disconnects:** its place stays, and it's back when it reconnects.
- **The join screen can't open:** the terminal takes over, and each controller gets a screen.

## Out of scope

- Names or pictures for controllers
- Different settings for each player's picture
- Pausing games while the menu is open. We can't do that for all of them

## Decisions

- **One screen for both,** so there is nothing new to learn while you play.
- **Colours are only for controllers.** The screens in the preview are neutral, so that a colour
  always means a person.
- **P1 is a controller, and a player has a name.** "New player 3" isn't "P3".
- **The window only draws.** The program on the host decides everything, and the window runs in the
  player image. So it needs no package on the PC.
- **Versions are for finding problems,** so they are in Settings, and the first page only has what you need to play.
- **It fits at 1280×800,** the screen of a Steam Deck.
