// Renders the Morpheus Wire brand art (app icon, installer panels) through Chromium so the
// logo's gradient stroke and the wordmark are drawn exactly as the app draws them.
// Run with Electron: `electron scripts/brand/render-brand.cjs <outDir>`; compose_brand.py
// then turns the PNGs into the .ico and the installer bitmaps.
const { app, BrowserWindow } = require('electron');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

// A throwaway profile: the renders never touch the studio's own Electron data.
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'morpheus-brand-'));
app.setPath('userData', scratch);
let counter = 0;

const LOGO_PATH = 'M 756 842 C 640 640 520 410 390 382 C 250 352 222 700 222 1025 C 222 1465 248 1760 318 1820 '
  + 'C 420 1625 590 1080 756 842 C 850 645 930 548 1024 548 C 1118 548 1200 645 1286 842 C 1448 615 1575 400 1686 382 '
  + 'C 1830 358 1814 700 1814 1025 C 1814 1460 1787 1760 1734 1820 C 1610 1625 1468 1080 1286 842 '
  + 'C 1192 1012 1116 1068 1024 1068 C 928 1068 850 1014 756 842 Z';

const GRADIENT = '<linearGradient id="g" x1="180" y1="1024" x2="1860" y2="1024" gradientUnits="userSpaceOnUse">'
  + '<stop offset="0" stop-color="#9B5CFF"/><stop offset="0.45" stop-color="#9FB0FF"/><stop offset="1" stop-color="#66E8FF"/>'
  + '</linearGradient>';

/** The mark alone, as an inline SVG of `px` pixels. Heavier strokes keep small icons legible. */
function mark(px, strokeWidth, glow = true) {
  const blur = glow ? '<filter id="f" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="38"/></filter>' : '';
  const halo = glow ? `<path d="${LOGO_PATH}" fill="none" stroke="url(#g)" stroke-width="${strokeWidth * 1.6}" stroke-linecap="round" stroke-linejoin="round" opacity="0.55" filter="url(#f)"/>` : '';
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${px}" height="${px}" viewBox="0 0 2048 2048"><defs>${GRADIENT}${blur}</defs>${halo}`
    + `<path d="${LOGO_PATH}" fill="none" stroke="url(#g)" stroke-width="${strokeWidth}" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

const page = (body, w, h, extra = '') => `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:${w}px;height:${h}px;overflow:hidden;background:transparent}
*{box-sizing:border-box} ${extra}</style></head><body>${body}</body></html>`;

/** Rounded navy plate with a soft violet-cyan glow and the mark: the desktop and taskbar icon. */
function iconPage(size, px) {
  // Design by the final icon size; draw at `px`.
  const stroke = size <= 32 ? 230 : size <= 64 ? 175 : 136;
  const markPx = Math.round(px * (size <= 32 ? 0.86 : 0.74));
  const radius = Math.round(px * 0.225);
  const inset = Math.round(px * (size <= 32 ? 0.02 : 0.035));
  return page(`<div class="plate"><div class="glow"></div><div class="m">${mark(markPx, stroke, size >= 64)}</div></div>`, px, px, `
.plate{position:absolute;inset:${inset}px;border-radius:${radius}px;overflow:hidden;
  background:radial-gradient(120% 100% at 20% 0%,#1d2440 0%,#0e1424 45%,#070b14 100%);
  box-shadow:inset 0 0 0 ${Math.max(1, px / 128)}px rgba(155,170,255,0.22)}
.glow{position:absolute;inset:0;background:radial-gradient(55% 45% at 50% 52%,rgba(123,92,255,0.34),rgba(77,201,255,0.10) 60%,transparent 75%)}
.m{position:absolute;inset:0;display:flex;align-items:center;justify-content:center}`);
}

/** The welcome and finish page panel (NSIS draws it at 164x314). */
function sidebarPage(w, h, version) {
  const s = w / 164;
  return page(`<div class="bg"></div><div class="lines"></div>
<div class="m">${mark(Math.round(118 * s), 120)}</div>
<div class="word"><div class="name">MORPHEUS</div><div class="wire">WIRE</div><div class="tag">Story to screen,<br>on your machine.</div></div>
<div class="foot">Experimental · v${version}</div>`, w, h, `
body{font-family:'Segoe UI Variable Display','Segoe UI',sans-serif;color:#fff}
.bg{position:absolute;inset:0;background:radial-gradient(90% 55% at 50% 30%,#21184a 0%,#0d1326 55%,#05080f 100%)}
.lines{position:absolute;inset:0;opacity:.18;background:repeating-linear-gradient(115deg,transparent 0 ${10 * s}px,rgba(102,232,255,.35) ${10 * s}px ${10.6 * s}px)}
.lines{mask-image:radial-gradient(70% 40% at 50% 32%,#000,transparent 75%)}
.m{position:absolute;left:0;right:0;top:${34 * s}px;display:flex;justify-content:center}
.word{position:absolute;left:0;right:0;top:${170 * s}px;text-align:center}
.name{font-weight:700;font-size:${21 * s}px;letter-spacing:${5.2 * s}px;margin-left:${5 * s}px}
.wire{font-weight:600;font-size:${13 * s}px;letter-spacing:${11 * s}px;margin-left:${11 * s}px;margin-top:${2 * s}px;
  background:linear-gradient(90deg,#C4A6FF,#B9C6FF,#8DF0FF);-webkit-background-clip:text;color:transparent}
.tag{margin-top:${18 * s}px;font-size:${9.5 * s}px;line-height:1.5;color:rgba(214,226,255,.72);letter-spacing:${.3 * s}px}
.foot{position:absolute;left:0;right:0;bottom:${14 * s}px;text-align:center;font-size:${8 * s}px;letter-spacing:${1.4 * s}px;
  color:rgba(170,186,230,.55);text-transform:uppercase}`);
}

/** The banner over the inner pages (NSIS draws it at 150x57). */
function headerPage(w, h) {
  const s = w / 150;
  return page(`<div class="bg"></div><div class="row"><div class="m">${mark(Math.round(36 * s), 150, false)}</div>
<div class="t"><div class="a">MORPHEUS</div><div class="b">WIRE</div></div></div>`, w, h, `
body{font-family:'Segoe UI Variable Display','Segoe UI',sans-serif;color:#fff}
.bg{position:absolute;inset:0;background:linear-gradient(90deg,#0B0E14 0%,#121a30 100%)}
.row{position:absolute;inset:0;display:flex;align-items:center;gap:${7 * s}px;padding-left:${12 * s}px}
.a{font-weight:700;font-size:${12.5 * s}px;letter-spacing:${2.6 * s}px;line-height:1.05}
.b{font-weight:600;font-size:${8.5 * s}px;letter-spacing:${6.4 * s}px;line-height:1.3;
  background:linear-gradient(90deg,#C4A6FF,#B9C6FF,#8DF0FF);-webkit-background-clip:text;color:transparent}`);
}

let win = null;

async function render(html, width, height, out) {
  // One offscreen window for every render: resized, reloaded, captured.
  if (!win) {
    win = new BrowserWindow({ width, height, show: false, frame: false, transparent: true,
      useContentSize: true, webPreferences: { offscreen: true } });
  }
  win.setContentSize(width, height);
  const file = path.join(scratch, `page-${counter++}.html`);
  fs.writeFileSync(file, html, 'utf8');
  await win.loadFile(file);
  await new Promise((resolve) => setTimeout(resolve, 300));
  const image = await win.webContents.capturePage({ x: 0, y: 0, width, height });
  const size = image.getSize();
  if (size.width !== width || size.height !== height) throw new Error(`${out}: captured ${size.width}x${size.height}`);
  fs.writeFileSync(out, image.toPNG());
}

app.disableHardwareAcceleration();
app.whenReady().then(async () => {
  const outDir = path.resolve(process.argv[2] || 'installer/brand/raw');
  const version = process.argv[3] || '0.0.0';
  fs.mkdirSync(outDir, { recursive: true });
  // Rendered at four times their final size; compose_brand.py downsamples for clean edges.
  for (const size of [16, 20, 24, 32, 40, 48, 64, 96, 128, 256, 512]) {
    const px = size * 4 > 2048 ? 2048 : size * 4;
    await render(iconPage(size, px), px, px, path.join(outDir, `icon-${size}.png`));
  }
  await render(sidebarPage(164 * 4, 314 * 4, version), 164 * 4, 314 * 4, path.join(outDir, 'sidebar.png'));
  await render(headerPage(150 * 4, 57 * 4), 150 * 4, 57 * 4, path.join(outDir, 'header.png'));
  console.log(`rendered brand art to ${outDir}`);
  app.quit();
}).catch((error) => { console.error(error); app.exit(1); });
