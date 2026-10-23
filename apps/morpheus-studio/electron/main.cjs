// Electron shell: starts the local engine (engine/server.mjs), waits for its health route, then shows the UI.
// The engine serves the built UI itself (dist/) and the /api routes, so the window needs no other bridge.
const { app, BrowserWindow, Menu, shell } = require('electron');
const path = require('path');
const fs = require('fs');
const net = require('net');
const http = require('http');
const { spawn } = require('child_process');
const { resolveAppIcon } = require('./app-icon.cjs');

const studioRoot = path.resolve(__dirname, '..');
const devUrl = process.env.VITE_DEV_SERVER_URL || '';
const stateFile = () => path.join(app.getPath('userData'), 'window-state.json');

let mainWindow = null;
let engine = null;
let quitting = false;

const say = (msg) => console.log(`[shell] ${msg}`);

function readState() { try { return JSON.parse(fs.readFileSync(stateFile(), 'utf8')); } catch { return {}; } }
function saveState(win) {
  try {
    const b = win.getNormalBounds();
    fs.mkdirSync(path.dirname(stateFile()), { recursive: true });
    fs.writeFileSync(stateFile(), JSON.stringify({ ...b, maximized: win.isMaximized() }));
  } catch { /* window state is a convenience only */ }
}

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once('error', reject);
    srv.listen(0, '127.0.0.1', () => { const { port } = srv.address(); srv.close(() => resolve(port)); });
  });
}

function healthy(port) {
  return new Promise((resolve) => {
    const req = http.get({ host: '127.0.0.1', port, path: '/api/health', timeout: 1500 }, (res) => {
      let body = '';
      res.on('data', (c) => { body += c; });
      res.on('end', () => { try { resolve(res.statusCode === 200 && JSON.parse(body).ok === true); } catch { resolve(false); } });
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => { req.destroy(); resolve(false); });
  });
}

async function startEngine() {
  const port = Number(process.env.MORPHEUS_ENGINE_PORT) || await freePort();
  // Electron's own node runtime: no system Node.js is needed.
  engine = spawn(process.execPath, [path.join(studioRoot, 'engine', 'server.mjs'), '--port', String(port)], {
    cwd: studioRoot, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, ELECTRON_RUN_AS_NODE: '1', MORPHEUS_ENGINE_PORT: String(port) },
  });
  say(`engine spawned pid=${engine.pid} port=${port}`);
  engine.stdout.on('data', (d) => process.stdout.write(`[engine] ${d}`));
  engine.stderr.on('data', (d) => process.stderr.write(`[engine] ${d}`));
  let exited = null;
  engine.on('exit', (code) => { exited = code; engine = null; say(`engine exited code=${code}`); if (!quitting) app.quit(); });
  for (let i = 0; i < 120; i++) {
    if (exited !== null) throw new Error(`The engine stopped during start-up (exit ${exited}).`);
    if (await healthy(port)) { say(`engine health ok port=${port}`); return port; }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error('The engine did not answer its health route in time.');
}

function stopEngine() {
  quitting = true;
  if (engine && !engine.killed) { try { engine.kill(); } catch { /* already gone */ } }
}

function createWindow(url) {
  const st = readState();
  const icon = resolveAppIcon();
  mainWindow = new BrowserWindow({
    width: st.width || 1440, height: st.height || 920,
    ...(Number.isFinite(st.x) && Number.isFinite(st.y) ? { x: st.x, y: st.y } : {}),
    minWidth: 1024, minHeight: 700, title: 'Morpheus Wire', backgroundColor: '#060b12', show: false,
    ...(icon ? { icon } : {}),
    webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true },
  });
  if (st.maximized) mainWindow.maximize();
  mainWindow.once('ready-to-show', () => mainWindow?.show());
  mainWindow.on('close', () => { if (mainWindow) saveState(mainWindow); });
  mainWindow.on('closed', () => { mainWindow = null; });
  // The window only ever shows the UI origin; anything else opens in the system browser.
  const origin = new URL(url).origin;
  mainWindow.webContents.setWindowOpenHandler(({ url: target }) => {
    if (/^https?:/i.test(target)) shell.openExternal(target);
    return { action: 'deny' };
  });
  mainWindow.webContents.on('will-navigate', (event, target) => {
    if (new URL(target).origin !== origin) { event.preventDefault(); if (/^https?:/i.test(target)) shell.openExternal(target); }
  });
  mainWindow.webContents.on('did-finish-load', () => say(`window loaded ${mainWindow?.webContents.getURL()}`));
  mainWindow.webContents.on('did-fail-load', (_e, code, desc, failed) => say(`window load failed ${code} ${desc} ${failed}`));
  mainWindow.loadURL(url);
}

app.on('before-quit', stopEngine);
app.on('window-all-closed', () => app.quit());

app.whenReady().then(async () => {
  Menu.setApplicationMenu(null);
  try {
    const port = await startEngine();
    createWindow(devUrl || `http://127.0.0.1:${port}/`);
  } catch (e) {
    say(`start-up failed: ${e.message}`);
    stopEngine();
    app.exit(1);
  }
});
