// KWin script: gives each player's window its half of the screen.
//
// lib/splitsteam/tiling.py puts a line like this in front, and loads it:
//   const config = {screen: "DP-1", layout: "side-by-side", players: {1234: 0, 1300: 1}};
// where players maps a window's process ID to the first or second half. Both
// windows are called "gamescope", so the process is what tells them apart.

let current = isPlayer(workspace.activeWindow) ? workspace.activeWindow : null;
let left = null;  // the player's window that last lost the focus, and when

function half(area, index) {
    const last = index === 1;
    if (config.layout === "top-bottom") {
        const top = Math.floor(area.height / 2);
        return {x: area.x, y: area.y + (last ? top : 0),
                width: area.width, height: last ? area.height - top : top};
    }
    const left = Math.floor(area.width / 2);
    return {x: area.x + (last ? left : 0), y: area.y,
            width: last ? area.width - left : left, height: area.height};
}

function isPlayer(window) {
    return Boolean(window) && window.pid in config.players;
}

// container/join-screen.py, which stays in front until both players have a window.
function isJoinScreen(window) {
    return window.caption === "splitsteam" && window.fullScreen;
}

function playerWindows() {
    return workspace.windowList().filter(isPlayer);
}

function place(window) {
    const screen = workspace.screens.find(each => each.name === config.screen)
        || workspace.activeScreen;
    const want = half(screen.geometry, config.players[window.pid]);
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
    const playing = isPlayer(active);
    if (playing) {
        current = active;
    } else if (current) {
        left = {window: current, time: Date.now()};
        current = null;
    }
    for (const window of playerWindows()) {
        window.keepAbove = playing;
        if (playing) {
            workspace.raiseWindow(window);
        }
    }
}

// When a player quits, the other one gets the focus, and not Steam on the PC. KWin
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
workspace.windowAdded.connect(adopt);
workspace.windowActivated.connect(stack);
workspace.windowRemoved.connect(removed);
workspace.screensChanged.connect(() => playerWindows().forEach(place));
