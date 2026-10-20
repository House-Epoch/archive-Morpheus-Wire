// Browser coverage for the real Graph Navigator; fixtures stay in the test runner.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { mkdir } from 'node:fs/promises';
const require = createRequire(resolve(process.env.RUNNER_TEMP, 'navigator-check/package.json'));
const { chromium } = require('playwright');
const { PNG } = require('pngjs');
const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader'] });
try {
  const page = await browser.newPage({ viewport: { width: 1100, height: 700 } });
  const errors = []; page.on('pageerror', error => errors.push(error.message));
  await page.route('**/media-harness.html', route => route.fulfill({
    contentType: 'text/html', body: '<html><body style="margin:0"><div id="graph" style="width:1100px;height:700px"></div></body></html>',
  }));
  await page.goto('http://127.0.0.1:5181/media-harness.html');
  await page.evaluate(async () => {
    const { GraphNavigator } = await import('/src/index.ts');
    window.nav = new GraphNavigator(document.querySelector('#graph'));
    window.graph = { timepoints: [{ id: 'time_point_0001', index: 0, label: 'Frame' }], nodes: [], edges: [] };
    await window.nav.load(window.graph);
    window.makeImage = color => URL.createObjectURL(new Blob([
      '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="50"><rect width="200" height="50" fill="' + color + '"/></svg>',
    ], { type: 'image/svg+xml' }));
    window.before = window.nav.snapshot();
  });
  const canvas = page.locator('#graph canvas');
  async function pixels(kind) {
    const png = PNG.sync.read(await canvas.screenshot());
    let count = 0;
    for (let i = 0; i < png.data.length; i += 4) {
      const [r,g,b] = png.data.subarray(i, i+3);
      if (kind === 'cyan' ? r < 65 && g > 155 && b > 155 : r > 155 && g < 65 && b > 155) count++;
    }
    return count;
  }
  async function until(check, label) {
    for (let i = 0; i < 50; i++) { if (await check()) return; await page.waitForTimeout(100); }
    throw Error(label);
  }
  assert.equal(await pixels('cyan'), 0);
  await page.evaluate(async () => {
    window.graph.timepoints[0].thumbnail_url = window.makeImage('#00ffff');
    await window.nav.sync(window.graph);
  });
  await until(async () => await pixels('cyan') > 700, 'the point must visibly become an image frame');
  assert.deepEqual(await page.evaluate(() => window.nav.snapshot().window), await page.evaluate(() => window.before.window));
  const box = await canvas.boundingBox();
  // The thumbnail corner is outside the former dot, but must still select the same point.
  await page.mouse.click(box.x + box.width / 2 + 20, box.y + box.height - 34);
  assert.equal(await page.evaluate(() => window.nav.snapshot().selected?.id), 'time_point_0001');
  await page.mouse.move(1, 1);
  await page.evaluate(async () => {
    window.graph.timepoints[0].thumbnail_url = window.makeImage('#ff00ff');
    await window.nav.sync(window.graph);
  });
  await until(async () => await pixels('magenta') > 700 && await pixels('cyan') === 0, 'media refresh replaces the previous thumbnail');
  assert.equal(await page.evaluate(() => window.nav.snapshot().selected?.id), 'time_point_0001');
  await mkdir('artifacts', { recursive: true });
  await page.screenshot({ path: 'artifacts/graph-navigator-media-frame.png' });
  await page.evaluate(async () => { delete window.graph.timepoints[0].thumbnail_url; await window.nav.sync(window.graph); });
  await until(async () => await pixels('magenta') === 0, 'removing media restores the point');
  await page.route('**/missing-preview.png', route => route.fulfill({ status: 404, body: '' }));
  await page.evaluate(async () => { window.graph.timepoints[0].thumbnail_url = location.origin + '/missing-preview.png'; await window.nav.sync(window.graph); });
  await page.waitForTimeout(300);
  assert.equal(await pixels('cyan'), 0);
  assert.equal(await pixels('magenta'), 0);
  assert.deepEqual(await page.evaluate(() => window.nav.snapshot().window), await page.evaluate(() => window.before.window));
  assert.deepEqual(errors, []);
  console.log('PASS: visible frame, refreshed image, corner selection, removed/failed image fallback, preserved time window and selection.');
} finally { await browser.close(); }
