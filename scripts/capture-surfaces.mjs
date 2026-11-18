// Captures the Studio's surfaces from a built dist against a disposable cold local server (PLAN-022 T-04 baseline and the
// before/after preservation check): shelf, room, graph, editor at desktop (1280x800) and narrow (390x844), plus computed styles.
//   node scripts/capture-surfaces.mjs <distDir> <outDir> <label>
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const EDGE = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const [distDir, outDir, label] = process.argv.slice(2);
if (!distDir || !outDir || !label) { console.error('usage: capture-surfaces.mjs <distDir> <outDir> <label>'); process.exit(2); }
fs.mkdirSync(outDir, { recursive: true });

const port = 4700 + Math.floor(Math.random() * 200);
const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'capture-'));
const server = spawn(process.execPath, ['studio/server.mjs'], {
  cwd: path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..'),
  env: { PATH: process.env.PATH, STUDIO_PORT: String(port), FILE_DIR: dataDir, STUDIO_COLD_LOCAL: '1', STUDIO_DEV_NO_AUTH: '1', STUDIO_STORE: 'file',
    STUDIO_DIST_DIR: path.resolve(distDir), MORPHEUS_VAULT_MASTER_KEY: '0'.repeat(64), MORPHEUS_LOCAL_PG_URL: 'off', LOCAL_DATABASE_URL: 'off' },
  stdio: ['ignore', 'pipe', 'pipe'],
});
let log = '';
server.stdout.on('data', d => { log += d; });
server.stderr.on('data', d => { log += d; });
await new Promise((resolve, reject) => {
  const t = setTimeout(() => reject(new Error('server did not start\n' + log)), 30000);
  const i = setInterval(() => { if (log.includes('"studio":"listening"')) { clearInterval(i); clearTimeout(t); resolve(); } }, 200);
});
const origin = `http://127.0.0.1:${port}`;
const browser = await chromium.launch({ executablePath: EDGE, headless: true });
const styles = {};
const shots = [];
const styleOf = (page) => page.evaluate(() => {
  const pick = (sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const cs = getComputedStyle(el);
    return { selector: sel, fontFamily: cs.fontFamily, fontSize: cs.fontSize, color: cs.color, background: cs.backgroundColor, backgroundImage: cs.backgroundImage === 'none' ? null : cs.backgroundImage.slice(0, 120), borderRadius: cs.borderRadius };
  };
  return ['body', '.st-bar', '.st-panel', '.st-tabs button[aria-selected="true"]', '.splash-button', '.cc-btn-quiet', '.st-send', '.mw-crumbs', '.sa-graph-navigator', '.ed-card'].map(pick).filter(Boolean);
});
try {
  for (const vp of [{ name: 'desktop', width: 1280, height: 800, scale: 2 }, { name: 'narrow', width: 390, height: 844, scale: 2 }]) {
    const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: vp.scale });
    const page = await ctx.newPage();
    const snap = async (name) => {
      await page.waitForTimeout(1200);
      const file = path.join(outDir, `${label}-${vp.name}-${name}.png`);
      await page.screenshot({ path: file });
      shots.push(path.basename(file));
      styles[`${vp.name}-${name}`] = await styleOf(page);
    };
    await page.goto(`${origin}/#/studio`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-testid="studio-shelf"]');
    await snap('shelf');
    await page.click('[data-testid="tape-project_lantern"]');
    await page.waitForSelector('[data-testid="studio-room"]');
    await snap('room');
    if (vp.name === 'narrow' && await page.locator('[role="tab"][id^="st-mtab-"]').count()) {
      const panelTab = page.locator('#st-mtab-panel, #st-mtab-graph').first();
      await panelTab.click();
      await snap('room-panel');
    }
    const storyTab = page.locator('[data-testid="dest-tab-story"]');
    if (await storyTab.count() && await storyTab.isVisible()) { await storyTab.click(); await page.waitForSelector('.sa-graph-navigator canvas', { state: 'visible' }).catch(() => {}); await snap('graph'); }
    const prodTab = page.locator('[data-testid="dest-tab-production"]');
    if (await prodTab.count() && await prodTab.isVisible()) { await prodTab.click(); await snap('production'); }
    const videoTab = page.locator('#st-tab-video, #st-mtab-video').first();
    if (await videoTab.count() && await videoTab.isVisible()) { await videoTab.click(); await snap('editor'); }
    await ctx.close();
  }
  fs.writeFileSync(path.join(outDir, `${label}-computed-styles.json`), JSON.stringify(styles, null, 2));
  console.log(JSON.stringify({ label, shots }));
} finally {
  await browser.close();
  server.kill();
}
