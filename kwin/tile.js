// KWin script: gives each player's window its tile of the screen.
//
// lib/splitsteam/tiling.py puts a line like this in front, and loads it:
//   const config = {screen: "DP-1", units: [4, 1], tiles: [[0, 0, 2, 1], [2, 0, 2, 1]],
//                   players: {1234: 0, 1300: 1}, backdrop: false,
//                   menu: false, leaving: []};
// The screen is divided in units, and a tile is [x, y, width, height] in those. players
// maps a window's process ID to its tile. All windows are called "gamescope", so the
// process is what tells them apart. During menu, the join screen is in front of them.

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

// container/join-screen.py, which stays in front until all players have a window. It then
// stays behind them, for the tiles that are still empty. The menu brings it to the front.
function isJoinScreen(window) {
    return window.caption === "SplitSteam" && window.fullScreen;
}

function playerWindows() {
    return workspace.windowList().filter(isPlayer);
}

function joinScreens() {
    return workspace.windowList().filter(isJoinScreen);
}

function backdrops() {
    return config.backdrop && !config.menu ? joinScreens() : [];
}

// The players go on behind it, and nobody plays until it's gone.
function showMenu() {
    const [menu] = joinScreens();
    if (!config.menu || !menu) {
        return;
    }
    playerWindows().forEach(window => { window.keepAbove = false; });
    menu.keepAbove = true;
    workspace.raiseWindow(menu);
    workspace.activeWindow = menu;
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
    if (config.menu) {
        if (isPlayer(active)) {
            showMenu();
        }
        return;
    }
    // A click next to the tiles. The backdrop must never cover the players.
    const first = current || playerWindows()[0];
    if (first && backdrops().includes(active)) {
        workspace.activeWindow = first;
        return;
    }
    // While nobody has a window, the backdrop's texts say why.
    const playing = isPlayer(active) || backdrops().includes(active);
    if (isPlayer(active)) {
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

// When a player quits, another one gets the focus, or the backdrop, and not Steam on the PC.
// Gamescope also takes its window away while it has nothing to show. KWin
// moves the focus just before it removes the window. If you had switched to another
// window yourself, longer ago, then you stay there.
function removed(window) {
    const closing = window === current || isJoinScreen(window)
        || (left && window === left.window && Date.now() - left.time < 500);
    const other = playerWindows().find(each => each !== window)
        || backdrops().find(each => each !== window);
    if (closing && other) {
        workspace.activeWindow = other;
    }
}

function adopt(window) {
    if (config.menu && isJoinScreen(window)) {
        showMenu();
    }
    if (!isPlayer(window)) {
        return;
    }
    window.noBorder = true;
    window.keepAbove = !config.menu;
    place(window);
    if (config.menu) {
        showMenu();
    } else {
        workspace.raiseWindow(window);
        if (backdrops().includes(workspace.activeWindow)) {
            workspace.activeWindow = window;
        }
    }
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

for (const window of workspace.windowList().filter(each => config.leaving.includes(each.pid))) {
    window.keepAbove = false;
    window.minimized = true;
}
playerWindows().forEach(adopt);
showMenu();
// Not if you are in another window of the PC.
const [front] = [...playerWindows(), ...backdrops()];
if (backdrops().length && (!workspace.activeWindow
        || isPlayer(workspace.activeWindow) || isJoinScreen(workspace.activeWindow)
        || config.leaving.includes(workspace.activeWindow.pid))) {
    workspace.activeWindow = front;
    stack(front);
}
workspace.windowAdded.connect(adopt);
workspace.windowActivated.connect(stack);
workspace.windowRemoved.connect(removed);
workspace.screensChanged.connect(() => playerWindows().forEach(place));
