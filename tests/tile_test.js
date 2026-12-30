// Runs kwin/tile.js against a fake KWin. Usage: node tile_test.js path/to/tile.js
const assert = require("assert");
const fs = require("fs");
const code = fs.readFileSync(process.argv[2], "utf8");

function signal() {
    const slots = [];
    const emit = (...args) => slots.forEach(slot => slot(...args));
    emit.connect = slot => slots.push(slot);
    return emit;
}

class Window {
    constructor(pid) {
        Object.assign(this, {pid, noBorder: false, keepAbove: false, move: false, resize: false});
        this.geometry = {x: 50, y: 50, width: 300, height: 200};
        this.changes = 0;
        this.frameGeometryChanged = signal();
    }
    get frameGeometry() { return this.geometry; }
    set frameGeometry(value) {
        this.geometry = value;
        this.changes++;
        this.frameGeometryChanged();
    }
    at() { const g = this.geometry; return [g.x, g.y, g.width, g.height]; }
}

const LAYOUTS = {
    "side-by-side": {units: [4, 1], tiles: [[0, 0, 2, 1], [2, 0, 2, 1]]},
    "top-bottom": {units: [2, 2], tiles: [[0, 0, 2, 1], [0, 1, 2, 1]]},
    "three-of-2x2": {units: [4, 2], tiles: [[0, 0, 2, 1], [2, 0, 2, 1], [1, 1, 2, 1]]},
};

function load(layout, windows, screens, screen = "DP-1", backdrop = false, more = {}) {
    const workspace = {
        windowList: () => windows, screens, activeScreen: screens[0],
        windowAdded: signal(), windowActivated: signal(), windowRemoved: signal(),
        activeWindow: more.active || null, screensChanged: signal(),
        raised: [], raiseWindow(window) { this.raised.push(window.pid); },
    };
    const config = {screen, ...LAYOUTS[layout], players: {10: 0, 20: 1, 25: 2}, backdrop,
                    menu: false, leaving: [], ...more};
    new Function("config", "workspace", code)(config, workspace);
    return workspace;
}

const left = {name: "HDMI-1", geometry: {x: 0, y: 0, width: 1920, height: 1080}};
const main = {name: "DP-1", geometry: {x: 1920, y: 100, width: 2561, height: 1441}};

{   // The right halves of the right screen, and nobody else's windows.
    const [p1, p2, other] = [new Window(10), new Window(20), new Window(30)];
    const workspace = load("side-by-side", [p2, other], [left, main]);
    workspace.windowAdded(p1);
    assert.deepStrictEqual(p1.at(), [1920, 100, 1280, 1441]);
    assert.deepStrictEqual(p2.at(), [3200, 100, 1281, 1441]);
    assert.deepStrictEqual([p1.noBorder, p1.keepAbove], [true, true]);
    assert.deepStrictEqual([other.changes, other.noBorder, other.keepAbove], [0, false, false]);
}
{   // Top and bottom. An unknown screen falls back to the active one.
    const [p1, p2] = [new Window(10), new Window(20)];
    load("top-bottom", [p1, p2], [main], "GONE");
    assert.deepStrictEqual(p1.at(), [1920, 100, 2561, 720]);
    assert.deepStrictEqual(p2.at(), [1920, 820, 2561, 721]);
}
{   // Put back after resizing itself, but not while dragged, and not forever.
    const p1 = new Window(10);
    load("side-by-side", [p1], [main]);
    p1.frameGeometry = {x: 0, y: 0, width: 960, height: 1080};
    assert.deepStrictEqual(p1.at(), [1920, 100, 1280, 1441]);
    p1.move = true;
    p1.frameGeometry = {x: 5, y: 5, width: 1280, height: 1441};
    assert.strictEqual(p1.geometry.x, 5);
    p1.move = false;
    for (let i = 0; i < 100; i++) {
        p1.frameGeometry = {x: 0, y: 0, width: 1, height: 1};
    }
    assert.deepStrictEqual(p1.at(), [0, 0, 1, 1]);
}
{   // Close enough is left alone.
    const p1 = new Window(10);
    p1.geometry = {x: 1920, y: 100, width: 1279, height: 1440};
    load("side-by-side", [p1], [main]);
    assert.strictEqual(p1.changes, 0);
}
{   // Out of the way for other windows, and back together.
    const [p1, p2, other] = [new Window(10), new Window(20), new Window(30)];
    const workspace = load("side-by-side", [p1, p2, other], [main]);
    workspace.windowActivated(other);
    assert.deepStrictEqual([p1.keepAbove, p2.keepAbove], [false, false]);
    workspace.windowActivated(null);
    workspace.raised = [];
    workspace.windowActivated(p2);
    assert.deepStrictEqual([p1.keepAbove, p2.keepAbove], [true, true]);
    assert.deepStrictEqual(workspace.raised, [10, 20]);
}
{   // Follows a new resolution.
    const [p1, screen] = [new Window(10), {name: "DP-1", geometry: {...main.geometry}}];
    const workspace = load("side-by-side", [p1], [screen]);
    screen.geometry = {x: 0, y: 0, width: 1920, height: 1080};
    workspace.screensChanged();
    assert.deepStrictEqual(p1.at(), [0, 0, 960, 1080]);
}
{   // When a player quits, the other one gets the focus.
    const [p1, p2, steam] = [new Window(10), new Window(20), new Window(30)];
    const windows = [p1, p2, steam];
    const workspace = load("side-by-side", windows, [main]);
    workspace.windowActivated(p1);
    workspace.windowActivated(steam);  // KWin does this first
    windows.shift();
    workspace.windowRemoved(p1);
    assert.strictEqual(workspace.activeWindow, p2);
}
{   // But not if you had switched to another window yourself.
    const [p1, p2, steam] = [new Window(10), new Window(20), new Window(30)];
    const workspace = load("side-by-side", [p1, p2, steam], [main]);
    const now = Date.now;
    workspace.windowActivated(p1);
    workspace.windowActivated(steam);
    Date.now = () => now() + 5000;
    workspace.windowRemoved(p1);
    Date.now = now;
    assert.strictEqual(workspace.activeWindow, null);
}
{   // The join screen closes: the players come to the front, and not Steam.
    const [p1, p2, join] = [new Window(10), new Window(20), new Window(30)];
    Object.assign(join, {caption: "SplitSteam", fullScreen: true});
    const workspace = load("side-by-side", [p1, p2, join], [main]);
    workspace.windowRemoved(join);
    assert.strictEqual(workspace.activeWindow, p1);
}
{   // Three screens, the last one centred, with the join screen as a black backdrop.
    const [p1, p2, p3, join, steam] = [10, 20, 25, 40, 30].map(pid => new Window(pid));
    Object.assign(join, {caption: "SplitSteam", fullScreen: true});
    const windows = [p1, p2, p3, join, steam];
    const area = {name: "DP-1", geometry: {x: 0, y: 0, width: 400, height: 200}};
    const workspace = load("three-of-2x2", windows, [area], "DP-1", true);
    assert.deepStrictEqual(p3.at(), [100, 100, 200, 100]);
    assert.strictEqual(workspace.activeWindow, p1);
    assert.deepStrictEqual(workspace.raised.slice(-4), [40, 10, 20, 25]);
    assert.deepStrictEqual([join.keepAbove, steam.keepAbove], [true, false]);
    workspace.windowActivated(steam);
    assert.strictEqual(join.keepAbove, false);
    workspace.windowActivated(p2);
    workspace.windowActivated(join);  // a click next to the tiles
    assert.strictEqual(workspace.activeWindow, p2);
    assert.deepStrictEqual(workspace.raised.slice(-4), [40, 10, 20, 25]);
}
{   // The menu: the join screen is in front, and the players can't get the focus.
    const [p1, p2, join] = [new Window(10), new Window(20), new Window(40)];
    Object.assign(join, {caption: "SplitSteam", fullScreen: true});
    const windows = [p1, p2, join];
    const workspace = load("side-by-side", windows, [main], "DP-1", true, {menu: true});
    assert.deepStrictEqual([p1, p2, join].map(each => each.keepAbove), [false, false, true]);
    assert.strictEqual(workspace.activeWindow, join);
    workspace.windowActivated(p2);
    assert.strictEqual(workspace.activeWindow, join);
    assert.strictEqual(workspace.raised.at(-1), 40);
    const p3 = new Window(25);  // was still starting
    windows.push(p3);
    LAYOUTS["side-by-side"].tiles.push([0, 0, 1, 1]);
    workspace.windowAdded(p3);
    LAYOUTS["side-by-side"].tiles.pop();
    assert.deepStrictEqual([p3.keepAbove, workspace.raised.at(-1)], [false, 40]);
}
{   // The menu's window can also appear later.
    const [p1, join] = [new Window(10), new Window(40)];
    Object.assign(join, {caption: "SplitSteam", fullScreen: true});
    const windows = [p1];
    const workspace = load("side-by-side", windows, [main], "DP-1", true, {menu: true});
    windows.push(join);
    workspace.windowAdded(join);
    assert.deepStrictEqual([p1.keepAbove, join.keepAbove], [false, true]);
}
{   // After the menu, a player who has to go doesn't cover the others.
    const [gone, p2, join] = [new Window(77), new Window(20), new Window(40)];
    Object.assign(join, {caption: "SplitSteam", fullScreen: true});
    gone.keepAbove = true;
    const workspace = load("side-by-side", [gone, p2, join], [main], "DP-1", true,
                           {leaving: [77], active: join});
    assert.deepStrictEqual([gone.keepAbove, gone.minimized], [false, true]);
    assert.strictEqual(workspace.activeWindow, p2);
}
{   // A player who restarts doesn't take the focus from another window of the PC.
    const [p1, join, browser] = [new Window(10), new Window(40), new Window(30)];
    Object.assign(join, {caption: "SplitSteam", fullScreen: true});
    const workspace = load("side-by-side", [p1, join, browser], [main], "DP-1", true,
                           {active: browser});
    assert.strictEqual(workspace.activeWindow, browser);
}
{   // Nobody has a window yet: the backdrop is in front, until one comes.
    const [p1, join, steam] = [new Window(10), new Window(40), new Window(30)];
    Object.assign(join, {caption: "SplitSteam", fullScreen: true});
    const windows = [steam, join];
    const workspace = load("side-by-side", windows, [main], "DP-1", true, {active: join});
    assert.deepStrictEqual([workspace.activeWindow, join.keepAbove], [join, true]);
    windows.push(p1);
    workspace.windowAdded(p1);
    assert.strictEqual(workspace.activeWindow, p1);
    workspace.windowActivated(p1);
    // Its Steam restarts, so Gamescope takes the window away. KWin chooses the PC's Steam.
    workspace.activeWindow = steam;
    workspace.windowActivated(steam);
    windows.pop();
    workspace.windowRemoved(p1);
    assert.strictEqual(workspace.activeWindow, join);
    workspace.windowActivated(join);
    assert.deepStrictEqual([join.keepAbove, workspace.raised.at(-1)], [true, 40]);
}
