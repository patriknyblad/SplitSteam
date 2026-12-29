// Turns the drawings into the PNG files we use. Needs Playwright with Chromium.
const { chromium } = require("playwright");
const { readFileSync } = require("fs");
const { join } = require("path");

// drawing, file, width, height
const pictures = [
    ["icon", "steam/icon.png", 256, 256],
    ["logo", "steam/logo.png", 1280, 0],
    ["hero", "steam/hero.jpg", 1920, 620],
    ["capsule", "steam/capsule.jpg", 600, 900],
    ["header", "steam/header.jpg", 920, 430],
    ["social", "social.png", 1280, 640],
];

(async () => {
    const browser = await chromium.launch();
    for (const [name, file, width, height] of pictures) {
        const drawing = readFileSync(join(__dirname, `${name}.svg`), "utf8");
        const [, w, h] = drawing.match(/viewBox="0 0 (\d+) (\d+)"/);
        const size = { width, height: height || Math.round(width * h / w) };
        const page = await browser.newPage({ viewport: size });
        await page.setContent(`<style>body{margin:0}svg{display:block;width:100vw;height:100vh}</style>${drawing}`);
        await page.screenshot({ path: join(__dirname, file), ...(file.endsWith(".jpg")
            ? { type: "jpeg", quality: 88 } : { omitBackground: true }) });
        await page.close();
    }
    await browser.close();
})();
