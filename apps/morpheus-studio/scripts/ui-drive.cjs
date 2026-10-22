// UI DRIVER: uses the app the way a person does, in a real Electron window, and screenshots each step.
//   electron scripts/ui-drive.cjs <url> <steps.json> <shots dir>
// Steps: {goto:url} {wait:ms} {waitFor:selector, timeout?} {waitText:text, timeout?} {click:selector} {clickText:text}
//        {type:text} {key:'Enter'} {upload:selector, path} {shot:name} {eval:js} {expect:js}
// Clicks and typing are real input events at the element's position; uploads go through the file input (CDP).
const { app, BrowserWindow } = require('electron');
const fs = require('fs');
const path = require('path');

// settings come from the environment (Electron treats extra command-line arguments, URLs especially, as its own)
const url = process.env.UI_URL, stepsFile = process.env.UI_STEPS, shotsDir = process.env.UI_SHOTS;
fs.mkdirSync(shotsDir, { recursive: true });
fs.writeFileSync(path.join(shotsDir, 'boot.txt'), JSON.stringify({ argv: process.argv, url, stepsFile, shotsDir }) + '\n');
process.on('uncaughtException', e => { fs.appendFileSync(path.join(shotsDir, 'boot.txt'), 'uncaught ' + e.stack + '\n'); app.exit(2); });
process.on('unhandledRejection', e => { fs.appendFileSync(path.join(shotsDir, 'boot.txt'), 'rejection ' + (e && e.stack || e) + '\n'); app.exit(2); });
const steps = JSON.parse(fs.readFileSync(stepsFile, 'utf8'));
const log = (...a) => { const line = a.map(x => typeof x === 'string' ? x : JSON.stringify(x)).join(' '); console.log(line); fs.appendFileSync(path.join(shotsDir, 'drive.log'), line + '\n'); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

app.whenReady().then(async () => {
  const win = new BrowserWindow({ width: 1440, height: 900, show: true, backgroundColor: '#070b14', webPreferences: { contextIsolation: true } });
  const wc = win.webContents;
  app.on('window-all-closed', e => e.preventDefault());
  win.on('closed', () => log('[window] closed'));
  wc.on('render-process-gone', (_e, d) => log('[renderer gone]', d));
  wc.on('did-fail-load', (_e, code, desc, u) => log('[load failed]', code, desc, u));
  wc.on('console-message', e => { const level = e.level ?? 0; const msg = String(e.message ?? ''); if ((level === 'warning' || level === 'error' || level >= 2) && !/Electron Security Warning/.test(msg)) log('[console]', msg.slice(0, 400)); });
  wc.debugger.attach('1.3');
  const cdp = (m, p) => wc.debugger.sendCommand(m, p);
  const js = code => wc.executeJavaScript(code, true);
  const centre = async sel => js(`(() => { const el = ${JSON.stringify(sel)}.startsWith('text=') ? [...document.querySelectorAll('button,a,[role=button],label,option,li')].find(e => e.textContent.trim().includes(${JSON.stringify(sel)}.slice(5))) : document.querySelector(${JSON.stringify(sel)}); if (!el) return null; el.scrollIntoView({block:'center'}); const r = el.getBoundingClientRect(); return { x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2) }; })()`);
  const waitUntil = async (test, timeout = 15000) => { const t0 = Date.now(); while (Date.now() - t0 < timeout) { if (await js(test).catch(() => false)) return true; await sleep(250); } return false; };
  let failures = 0;
  log('[load]', url);
  await wc.loadURL(url);
  log('[loaded]', wc.getTitle());
  for (const s of steps) {
    try {
      log('[run]', JSON.stringify(s).slice(0, 160));
      if (s.goto) await wc.loadURL(s.goto);
      else if (s.wait) await sleep(s.wait);
      else if (s.waitFor) { if (!(await waitUntil(`!!document.querySelector(${JSON.stringify(s.waitFor)})`, s.timeout))) throw new Error('not found: ' + s.waitFor); }
      else if (s.waitText) { if (!(await waitUntil(`document.body.innerText.includes(${JSON.stringify(s.waitText)})`, s.timeout))) throw new Error('text not shown: ' + s.waitText); }
      else if (s.click || s.clickText) {
        const p = await centre(s.click || 'text=' + s.clickText);
        if (!p) throw new Error('nothing to click: ' + (s.click || s.clickText));
        await sleep(150);
        wc.sendInputEvent({ type: 'mouseMove', x: p.x, y: p.y });
        wc.sendInputEvent({ type: 'mouseDown', x: p.x, y: p.y, button: 'left', clickCount: 1 });
        wc.sendInputEvent({ type: 'mouseUp', x: p.x, y: p.y, button: 'left', clickCount: 1 });
      }
      else if (s.type !== undefined) { for (const ch of s.type) { wc.sendInputEvent({ type: 'char', keyCode: ch }); await sleep(8); } }
      else if (s.key) { wc.sendInputEvent({ type: 'keyDown', keyCode: s.key }); wc.sendInputEvent({ type: 'keyUp', keyCode: s.key }); }
      else if (s.upload) {
        const { root } = await cdp('DOM.getDocument', { depth: -1, pierce: true });
        const { nodeId } = await cdp('DOM.querySelector', { nodeId: root.nodeId, selector: s.upload });
        if (!nodeId) throw new Error('no file input: ' + s.upload);
        await cdp('DOM.setFileInputFiles', { nodeId, files: [path.resolve(s.path)] });
      }
      else if (s.shot) { await sleep(400); const img = await wc.capturePage(); fs.writeFileSync(path.join(shotsDir, s.shot + '.png'), img.toPNG()); log('[shot]', s.shot); }
      else if (s.eval) log('[eval]', await js(s.eval));
      else if (s.expect) { const ok = await js(s.expect); log(ok ? '[pass]' : '[FAIL]', s.label || s.expect); if (!ok) failures++; }
      if (s.note) log('[step]', s.note);
    } catch (e) { failures++; log('[FAIL]', JSON.stringify(s), e.message); const img = await wc.capturePage(); fs.writeFileSync(path.join(shotsDir, 'failure-' + Date.now() + '.png'), img.toPNG()); if (s.critical !== false) break; }
  }
  log('[done]', failures ? `${failures} failure(s)` : 'all steps passed');
  app.exit(failures ? 1 : 0);
});
