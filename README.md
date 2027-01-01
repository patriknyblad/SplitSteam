<p align="center"><img src="art/banner.svg" alt="SplitSteam: split screen anything" width="100%"></p>

<p align="center">
<a href="https://github.com/patriknyblad/splitsteam/releases/latest"><img src="https://img.shields.io/github/v/release/patriknyblad/splitsteam?label=release&color=4db5ff" alt="Latest release"></a>
<a href="https://github.com/patriknyblad/splitsteam/actions/workflows/check.yml"><img src="https://github.com/patriknyblad/splitsteam/actions/workflows/check.yml/badge.svg?event=pull_request" alt="Checks"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/patriknyblad/splitsteam?color=5fd68a" alt="License"></a>
<img src="https://img.shields.io/badge/made_for-Bazzite_KDE-e47bff" alt="Made for Bazzite KDE">
<img src="https://img.shields.io/badge/status-early_days-ff9a52" alt="Status: early days">
</p>

**Split screen anything.** One gaming PC, one big TV, and a couch full of friends. SplitSteam divides the screen in up to
**eight**, and gives each player a Steam of their own: their account, their games, their saves, and
a controller that only works on their part of the screen.

You start it from Steam, like any other game.

## What will you play tonight?

- **Hold a LAN party on one PC.** Four-player Borderlands co-op, or Left 4 Dead, everyone with
  their own picture. The players share a virtual network, so LAN games find each other.
- **Play different games on the same TV.** One builds a farm, one is stuck on a boss, and
  nobody has to wait for their turn.
- **Race on the couch.** Start the same single-player game twice, count down from three, and
  see who finishes first. Your own speedrun event, with snacks.
- **Bring out the emulators.** The games and emulators that you added to Steam show up for
  every player, and everyone has their own saves. *(Experimental)*
- **Mix it up.** Two friends share one screen in a local co-op game, while a third plays
  something else next to them.

These are ideas, not promises: so far, we've played Left 4 Dead over the virtual LAN with two
players. What works depends on the game, and on how much your PC can take, because every screen runs
a whole game.
To play the same game on several screens, each account must own it. Some online games with
anti-cheat may refuse to run like this.

## See it

![Four controllers join, and choose how to divide the screen](docs/images/join.gif)

*The join screen, with example players. You never need a mouse or a keyboard here.*

## Install

You need:

- An x86_64 PC with AMD graphics and Linux. Bazzite with KDE is what we test on. SteamOS on a
  Steam Deck is experimental. Others such as Fedora, Arch or Ubuntu (24.04 or newer) are
  allowed, but nobody has tried them yet. Be the first
- One to sixteen controllers, ideally Xbox-type. Gyro, touchpads and the Steam Controller
  don't work yet
- Normally a Steam account for each screen. The same account can be on several, but Steam
  decides what it may play at the same time

Then run this in a terminal:

    curl -fsSL https://github.com/patriknyblad/splitsteam/releases/latest/download/install.sh | bash

It always asks what you want, and shows what it will do before it does it. Run the same line again
at any time to update, repair, go back to the previous version, or uninstall.

> **Early days.** It works, in Desktop Mode and in Game Mode, but it has only been
> [tested](docs/TESTING.md) on one PC, with two players. If you try it, please
> [tell us how it went](https://github.com/patriknyblad/splitsteam/issues).

## Play

1. Connect the controllers.
2. In Desktop Mode, run `splitsteam play`, or start it from Steam as described below.
3. Press any button on each controller to join. Each one gets a screen of its own, as
   long as there are free ones.
4. L1 and R1 take your controller to another screen, so several people can play a local
   multiplayer game on one. B leaves, or ○ on a PlayStation controller.
5. Every controller has its own colour, and can choose who plays on each screen, the number of
   screens, their layout, and then Start. The D-pad, the left stick, a mouse and a keyboard
   all work.

To start it from Steam instead, let the installer add it to your library, or run
`splitsteam add-to-steam` while Steam is open. In its properties in Steam, disable
Steam Input. This also works in Game Mode.

"Check for updates" on the join screen looks for a new version, and can install it. If
the controller service changed, it asks for your PC password, like `sudo` does in a
terminal. The password goes only to `sudo`, and is never saved or logged. Use a real
keyboard if you can: on the on-screen one, others can see which keys you choose.

While you play, Steam on the PC can't use the players' controllers. It gets them
back when SplitSteam exits.

To stop, choose "Shut down" in your Steam menu. It only closes that player, never the PC.
"Restart" starts only that player again.
When all have shut down, SplitSteam exits.

To change something while you play, press the Guide, PS or Select button three times quickly, and hold it
the last time for a second. The join screen comes back over the games. Let someone join or leave,
swap screens or controllers, and choose Resume. Everyone else continues where they were.

Stuck, and no keyboard nearby? On any controller, press the Guide, PS or Select button five times quickly,
and hold it the last time for two seconds. That closes everyone's screen.

The [guide](docs/GUIDE.md) explains the rest: layouts, commands, sharing the PC's installed games,
emulators, storage, settings, and what to do if a game doesn't start.

## How it works

There is no magic, and no changed games. SplitSteam puts together parts that Linux already has.

```mermaid
flowchart TB
    pads["🎮 Controllers"] --> broker["<b>Broker</b><br>sends each controller to one player"]
    broker --> p1 & p2
    pc[("The PC's games<br>read-only")] -.-> p1 & p2
    subgraph p1["Player 1's container"]
        direction TB
        s1["Steam"] --> g1["Game"] --> w1["Gamescope"]
    end
    subgraph p2["Player 2's container"]
        direction TB
        s2["Steam"] --> g2["Game"] --> w2["Gamescope"]
    end
    p1 & p2 <--> lan(["Virtual LAN"])
    p1 & p2 --> kwin["<b>KWin</b><br>places the windows side by side"] --> tv["📺 Your TV"]
```

1. **Everyone gets a small world of their own.** Each player's Steam runs in a
   [Podman](https://podman.io) container. It's like a separate PC, but without the cost of a
   virtual machine: the games use your graphics card directly. That's why several Steams can run
   at once, although Steam normally allows only one.
2. **Every world has its own screen.** Inside each container runs
   [Gamescope](https://github.com/ValveSoftware/gamescope), which the Steam Deck uses too. The game
   thinks that it has a whole monitor. In reality that's a window, and KWin, the window manager
   of your desktop, places it on its part of the TV.
3. **Every controller has one owner.** Linux shows controllers as files. A small service, the
   broker, puts each controller's file only in the container of the player who holds it. The other
   games can't react to it, because for them it doesn't exist.
4. **The worlds can talk to each other.** The containers share a virtual network, so
   a game that one player hosts shows up for the others, as if you had run cables between PCs.
5. **Games are shared, changes aren't.** The players see the games installed on the PC through a
   transparent sheet. Whatever they change is drawn on their own sheet, and the PC's files stay as
   they are. So a 100 GB game takes 100 GB once, not eight times.
6. **And then it's gone.** When the last player shuts down, the containers, windows and
   controllers are put back. Your PC is a normal PC again.

### What it does to your PC

- Everything runs as you, except the broker. Only that runs as root, because it handles the
  controllers. It's [one file](broker/broker.py) that you can read.
- It's Python and Bash, without extra packages. The installer never adds something to your system
  without asking.
- No tracking and no accounts of ours. You log in to Steam itself, and the login stays in that
  player's folder on your PC.
- Uninstalling removes everything that SplitSteam added, and asks first. That includes all
  players, with their Steam logins, downloaded games, and **saves that aren't in Steam Cloud**.
  The PC's own Steam, games and files stay as they are.

The containers keep the players apart. They are **not** a security boundary: Steam's own
sandbox needs protections turned off that would make them one. Only run software you would also
run directly on your PC.

## Is SplitSteam right for you?

Others solve similar problems, and solve them well. Which one fits depends on your PC and on what
you want to play.

| | Good to know | Choose it if |
|---|---|---|
| **SplitSteam** | Linux (Bazzite), AMD. A real Steam for each player, so it needs no handler for each game, and everyone can play something different. Needs an account for each player, and more memory | You want everyone to have their own Steam on one TV |
| [PartyDeck](https://github.com/partydeck/partydeck) | Linux and SteamOS. Starts one game several times and arranges the windows, up to four on a monitor. Has handlers for specific games, and can stand in for Steam's multiplayer. Also keyboards and mice | You want to play one game together, on Linux |
| [Nucleus Co-op](https://nucleus-coop.github.io/) | Windows. Free and open source. Has handlers, made by its community, for hundreds of games | You use Windows, and your game is on their list |
| [ASTER](https://astermultiseat.com/) | Windows, paid. Turns one PC into several workplaces, each with its own monitor | You want separate desktops, not one shared TV |
| [Wolf](https://github.com/games-on-whales/wolf) | A Linux server with containers, as here, but it streams to other devices with Moonlight | Everyone has a screen of their own, maybe in another room |

And if your game has split screen or
[Remote Play Together](https://store.steampowered.com/remoteplay) already, try that first. It's
the easiest.

*From public descriptions, as of December 2026. We haven't tried them side by side. Is something wrong?
Please tell us.*

## Why I made this

Some of the best gaming happens on a couch, shoulder to shoulder, with someone you like close enough
to elbow. For years I've wanted to bring that feeling to the games that never got a split screen.

And I tried. Oh, how I tried. I ran several virtual machines with a graphics card each, so that two
gamers could have a LAN on one PC. I streamed two PCs to a third, just to get a split screen on the
living room TV. I put Steam in Docker containers and had them show up on my Ubuntu desktop. I
isolated a game's files to run several copies side by side. And there were many more. Every one of
them somewhat worked, and every one of them was janky. But I could never quite let go of the idea.

Then came Bazzite, and the pieces finally fell into place. Only one was missing: time. I've been a
software developer for more than 15 years, but I'm also a dad, and I would never have found the hours
to solve this by myself. Thanks to Claude, the project I had carried around for so long finally got
to see the light of day.

So now my friends and I can sink into the couch for a good old co-op session by the TV, with a
massive library of PC games and emulators, ready for a LAN. No jank. Just us, the
controllers, and "one more round".

I hope it brings your friends to your couch too.

*Sincerely, Patrik Nyblad*

## Help out

Tell us which games work and which don't, on which PC. That helps most right now.
[docs/roadmap.md](docs/roadmap.md) has what's next, [docs/product.md](docs/product.md) what it should become, and [docs/TESTING.md](docs/TESTING.md) what has been
tested. To check a change to the code, run `make -j4 check`.

## License

[GPL-3.0](LICENSE): use it, change it and share it, as long as what you share stays just as open.

If you publish your own version, please give it another name and icon, so that nobody mixes it up
with this one.

Not affiliated with Valve. Steam is a trademark of Valve Corporation.
