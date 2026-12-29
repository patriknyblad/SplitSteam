// KWin script: gives each player's window its tile of the screen.
//
// lib/splitsteam/tiling.py puts a line like this in front, and loads it:
//   const config = {screen: "DP-1", units: [4, 1], tiles: [[0, 0, 2, 1], [2, 0, 2, 1]],
//                   players: {1234: 0, 1300: 1}, backdrop: false};
// The screen is divided in units, and a tile is [x, y, width, height] in those. players
// maps a window's process ID to its tile. All windows are called "gamescope", so the
// process is what tells them apart.

let current = isPlayer(workspace.activeWindow) ? workspace.activeWindow : null;
let left = null;  // the player's window that last lost the focus, and when

function tile(area, index) {
    const [x, y, width, height] = config.tiles[index];
    const across = units => area.x + Math.floor(area.width * units / config.units[0]);
    const down = units => area.y + Math.floor(area.height * units / config.units[1]);
    return {x: across(x), y: down(y),
            width: across(x + width) - across(x), height: down(y + height) - down(y)};
}

function isPlayer(window) {
    return Boolean(window) && window.pid in config.players;
}

// container/join-screen.py, which stays in front until all players have a window. If the
// tiles don't fill the screen, it then stays behind them as a black backdrop.
function isJoinScreen(window) {
    return window.caption === "SplitSteam" && window.fullScreen;
}

function playerWindows() {
    return workspace.windowList().filter(isPlayer);
}

function backdrops() {
    return config.backdrop ? workspace.windowList().filter(isJoinScreen) : [];
}

function place(window) {
    const screen = workspace.screens.find(each => each.name === config.screen)
        || workspace.activeScreen;
    const want = tile(screen.geometry, config.players[window.pid]);
    const have = window.frameGeometry;
    // Fractional scaling can leave a window a pixel off. That's fine.
    if (["x", "y", "width", "height"].some(key => Math.abs(want[key] - have[key]) > 2)) {
        window.frameGeometry = want;
    }
}

// Above the panel while one of the players is active, and out of the way when
// you switch to another window.
function stack(active) {
    if (!active) {
        return;
    }
    // A click next to the tiles. The backdrop must never cover the players.
    const first = current || playerWindows()[0];
    if (first && backdrops().includes(active)) {
        workspace.activeWindow = first;
        return;
    }
    const playing = isPlayer(active);
    if (playing) {
        current = active;
    } else if (current) {
        left = {window: current, time: Date.now()};
        current = null;
    }
    for (const window of [...backdrops(), ...playerWindows()]) {
        window.keepAbove = playing;
        if (playing) {
            workspace.raiseWindow(window);
        }
    }
}

// When a player quits, another one gets the focus, and not Steam on the PC. KWin
// moves the focus just before it removes the window. If you had switched to another
// window yourself, longer ago, then you stay there.
function removed(window) {
    const closing = window === current || isJoinScreen(window)
        || (left && window === left.window && Date.now() - left.time < 500);
    const other = playerWindows().find(each => each !== window);
    if (closing && other) {
        workspace.activeWindow = other;
    }
}

function adopt(window) {
    if (!isPlayer(window)) {
        return;
    }
    window.noBorder = true;
    window.keepAbove = true;
    place(window);
    workspace.raiseWindow(window);
    // Gamescope can resize itself while it starts. Put it back, but give up
    // rather than argue forever.
    let corrections = 20;
    window.frameGeometryChanged.connect(() => {
        if (!window.move && !window.resize && corrections > 0) {
            corrections--;
            place(window);
        }
    });
}

playerWindows().forEach(adopt);
if (backdrops().length && playerWindows().length) {
    workspace.activeWindow = playerWindows()[0];
    stack(playerWindows()[0]);
}
workspace.windowAdded.connect(adopt);
workspace.windowActivated.connect(stack);
workspace.windowRemoved.connect(removed);
workspace.screensChanged.connect(() => playerWindows().forEach(place));
