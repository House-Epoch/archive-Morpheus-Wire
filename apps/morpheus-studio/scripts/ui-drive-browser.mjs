// UI DRIVER (localhost, real browser): drives the dev-server app in the machine's Chromium browser (Chrome, else Edge),
// in a throwaway profile, with real mouse/keyboard input, and screenshots each step.
//   node scripts/ui-drive-browser.mjs <url> <steps.json> <shots dir> [--headful]
// Steps: {wait:ms} {waitFor:selector,timeout?} {waitText:text,timeout?} {click:selector} {clickText:text} {type:text}
//        {key:'Enter'} {upload:selector,path} {shot:name} {eval:js} {expect:js,label?} {note?} {critical?:false}
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import puppeteer from 'puppeteer-core';

const [url, stepsFile, shotsDir] = process.argv.slice(2);
const headful = process.argv.includes('--headful');
const steps = JSON.parse(fs.readFileSync(stepsFile, 'utf8'));
fs.rmSync(shotsDir, { recursive: true, force: true }); fs.mkdirSync(shotsDir, { recursive: true });
const log = (...a) => { const line = a.map(x => typeof x === 'string' ? x : JSON.stringify(x)).join(' '); console.log(line); fs.appendFileSync(path.join(shotsDir, 'drive.log'), line + '\n'); };
const browserPath = [process.env.UI_BROWSER, 'C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Microsoft/Edge/Application/msedge.exe'].filter(Boolean).find(p => fs.existsSync(p));
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-ui-profile-'));
const browser = await puppeteer.launch({ executablePath: browserPath, headless: !headful, userDataDir: profile, defaultViewport: { width: 1440, height: 900 }, args: ['--no-first-run', '--no-default-browser-check'] });
const page = await browser.newPage();
page.on('console', m => { if (['error', 'warn'].includes(m.type())) log('[console:' + m.type() + ']', m.text().slice(0, 400)); });
page.on('pageerror', e => log('[pageerror]', String(e.message).slice(0, 400)));
const requests = new Set();
page.on('request', r => { const u = new URL(r.url()); if (!['127.0.0.1', 'localhost'].includes(u.hostname) && !u.protocol.startsWith('data') && !u.protocol.startsWith('blob')) requests.add(u.origin); });
log('[browser]', browserPath, headful ? 'headful' : 'headless');
let failures = 0;
await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 120000 });   // a freshly restarted dev server compiles on first load
const findByText = async text => (await page.$$('button, a, [role=button], label, li')).find(async () => false) && null;
for (const s of steps) {
  try {
    if (s.wait) await new Promise(r => setTimeout(r, s.wait));
    else if (s.waitFor) await page.waitForSelector(s.waitFor, { timeout: s.timeout ?? 15000 });
    else if (s.waitText) await page.waitForFunction(t => document.body.innerText.includes(t), { timeout: s.timeout ?? 15000 }, s.waitText);
    else if (s.click) { await page.waitForSelector(s.click, { timeout: 5000 }); await page.click(s.click); }
    else if (s.clickText) {
      const handle = await page.evaluateHandle(t => [...document.querySelectorAll('button, a, [role=button], label, li')].find(e => e.textContent.trim().includes(t)) || null, s.clickText);
      const el = handle.asElement(); if (!el) throw new Error('nothing to click: ' + s.clickText);
      await el.click();
    }
    else if (s.type !== undefined) await page.keyboard.type(s.type, { delay: 10 });
    else if (s.key) await page.keyboard.press(s.key);
    else if (s.upload) { const input = await page.$(s.upload); if (!input) throw new Error('no file input: ' + s.upload); await input.uploadFile(s.path); }
    else if (s.shot) { await new Promise(r => setTimeout(r, 400)); await page.screenshot({ path: path.join(shotsDir, s.shot + '.png') }); log('[shot]', s.shot); }
    else if (s.eval) log('[eval]', await page.evaluate(s.eval));
    else if (s.expect) { const ok = await page.evaluate(s.expect); log(ok ? '[pass]' : '[FAIL]', s.label || s.expect); if (!ok) failures++; }
    if (s.note) log('[step]', s.note);
  } catch (e) {
    failures++; log('[FAIL]', JSON.stringify(s).slice(0, 200), e.message.split('\n')[0]);
    await page.screenshot({ path: path.join(shotsDir, 'failure-' + Date.now() + '.png') });
    if (s.critical !== false) break;
  }
}
log('[network] non-local origins requested:', requests.size ? [...requests] : 'none');
log('[done]', failures ? `${failures} failure(s)` : 'all steps passed');
await browser.close();
fs.rmSync(profile, { recursive: true, force: true });
process.exit(failures ? 1 : 0);
