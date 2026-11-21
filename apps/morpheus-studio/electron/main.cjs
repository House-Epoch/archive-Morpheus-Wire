const { app, BrowserWindow, ipcMain, dialog, shell, session, Menu, protocol, screen } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { pathToFileURL } = require('url');
const { spawnSync } = require('child_process');
const { rendererBoundary, APP_ORIGIN } = require('./renderer-boundary.cjs');
const { handleAppRequest } = require('./app-protocol.cjs');
const { resolveAppIcon } = require('./app-icon.cjs');
const { createStudioChannels } = require('./studio-channels.cjs');
const { startOperator, launch: operatorLaunch } = require('./operator-process.cjs');
const { backendRoot, findPython: resolvePython, defaultProjectsDir } = require('./engine.cjs');

const SETTINGS_FILE = process.env.MORPHEUS_SETTINGS_FILE || path.join(os.homedir(), '.morpheuswire', 'settings.json');
const LOCAL_WORKSPACE_DATABASE = process.env.MORPHEUS_LOCAL_WORKSPACE_DB ||
  path.join(os.homedir(), '.morpheuswire', 'local_workspace.sqlite3');

function loadLocalSettings() {
  try { return JSON.parse(fs.readFileSync(SETTINGS_FILE, 'utf8')); } catch { return {}; }
}

function saveWindowState(bounds, maximized) {
  // Merge into the existing settings file; never clobber other keys.
  const settings = loadLocalSettings();
  settings.electron = {
    ...(settings.electron || {}),
    windowWidth: Math.round(bounds.width),
    windowHeight: Math.round(bounds.height),
    windowX: Math.round(bounds.x),
    windowY: Math.round(bounds.y),
    windowMaximized: Boolean(maximized),
  };
  try {
    fs.mkdirSync(path.dirname(SETTINGS_FILE), { recursive: true });
    fs.writeFileSync(SETTINGS_FILE, JSON.stringify(settings, null, 2), 'utf8');
  } catch {}
}

const repoRoot = backendRoot({ packaged: app.isPackaged, resourcesPath: process.resourcesPath, devRoot: path.resolve(__dirname, '../../..') });
const operatorRoot = app.isPackaged && fs.existsSync(path.join(process.resourcesPath, 'app.asar.unpacked', 'operator', 'server.mjs'))
  ? path.join(process.resourcesPath, 'app.asar.unpacked')
  : path.resolve(__dirname, '..');
const findPython = () => resolvePython({ settings: loadLocalSettings(), root: repoRoot });

function projectsRoot() {
  const configured = loadLocalSettings()?.workspace?.defaultProjectsDir;
  if (typeof configured === 'string' && configured.trim()) return path.resolve(configured.trim());
  return defaultProjectsDir({ packaged: app.isPackaged, documentsPath: app.getPath('documents') });
}
// The installed app carries FFmpeg in resources/bin; every engine process finds it on PATH.
if (app.isPackaged) {
  const bundledBin = path.join(process.resourcesPath, 'bin');
  if (fs.existsSync(bundledBin)) process.env.PATH = `${bundledBin}${path.delimiter}${process.env.PATH || ''}`;
  // The bundled Python carries its own packages; a user's own site-packages must not shadow them.
  process.env.PYTHONNOUSERSITE = '1';
  // Story text is full of typographic characters; never let a legacy console code page reject them.
  process.env.PYTHONUTF8 = '1';
}
// Every engine process inherits this, so `init auto` lands somewhere writable.
const initialProjectsRoot = projectsRoot();
if (initialProjectsRoot && !process.env.MORPHEUS_PROJECTS_DIR) process.env.MORPHEUS_PROJECTS_DIR = initialProjectsRoot;

const rendererDevUrl = process.env.VITE_DEV_SERVER_URL || `http://localhost:${loadLocalSettings()?.servers?.vitePort || 5173}`;
const rendererDist = path.join(__dirname, '../dist');
const trustedRenderer = rendererBoundary({ devUrl: rendererDevUrl });
// The installed UI is served from app://studio so it and project media share one origin.
protocol.registerSchemesAsPrivileged([
  { scheme: 'app', privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true, corsEnabled: true } },
]);
let mainWindow;
let splashWindow = null;
let splashShownAt = 0;
// The launch splash stays long enough for the mark to read, then hands over to the studio.
const SPLASH_MIN_MS = 2600;

function handleTrusted(channel, handler) {
  ipcMain.handle(channel, (event, args) => {
    if (!mainWindow || event.sender !== mainWindow.webContents ||
        !trustedRenderer.allowedFrame(event.senderFrame, mainWindow.webContents)) {
      throw new Error('This native operation requires the Morpheus application window.');
    }
    return handler(args ?? {}, event);
  });
}

const studio = createStudioChannels({
  repoRoot, python: findPython, settingsFile: SETTINGS_FILE, workspaceDb: LOCAL_WORKSPACE_DATABASE,
  projectsRoot, scanRepoProjects: !app.isPackaged, packaged: app.isPackaged,
  chatTimeout: () => loadLocalSettings()?.llm?.timeoutSeconds,
});
for (const [channel, handler] of Object.entries(studio.handlers)) {
  handleTrusted(channel, (args, event) => handler(args, { progress: (p) => event.sender.send('pipeline:progress', p) }));
}
app.on('before-quit', () => studio.dispose());

handleTrusted('dialog:selectDirectory', async () => {
  const result = await dialog.showOpenDialog(mainWindow, { properties: ['openDirectory', 'createDirectory'], title: 'Choose a folder' });
  return result.canceled || result.filePaths.length === 0 ? null : result.filePaths[0];
});
handleTrusted('dialog:selectFiles', async () => {
  const result = await dialog.showOpenDialog(mainWindow, { properties: ['openFile', 'multiSelections'], title: 'Add to the chat' });
  return result.canceled ? [] : result.filePaths;
});
handleTrusted('shell:openInExplorer', ({ path: target }) => {
  if (target) shell.showItemInFolder(target);
  return true;
});
handleTrusted('settings:openFile', async () => {
  if (!fs.existsSync(SETTINGS_FILE)) await studio.handlers['settings:get']().catch(() => null);
  if (!fs.existsSync(SETTINGS_FILE)) return { ok: false, error: 'Settings file could not be found.' };
  shell.showItemInFolder(SETTINGS_FILE);
  return { ok: true, path: SETTINGS_FILE };
});
/** PATH as Windows has it now (machine, then user), or null when it cannot be read. */
function currentWindowsPath() {
  if (process.platform !== 'win32') return null;
  const read = spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
    "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"],
  { encoding: 'utf8', windowsHide: true, timeout: 10000 });
  const value = read.status === 0 ? String(read.stdout || '').trim().replace(/;+$/, '') : '';
  return value || null;
}

// One restart path for the menu and the renderer: stop everything the studio
// started (running stages, engine and model CLI processes, sign-in), then
// relaunch the whole app on a fresh PATH, so tools installed or updated from
// Settings during this session (Node.js, model CLIs, Higgsfield) are found.
async function restartApp() {
  try { await studio.dispose(); } catch {}
  const fresh = currentWindowsPath();
  if (fresh) process.env.PATH = fresh; // the relaunched app prepends its bundled tools again
  app.relaunch();
  app.exit(0);
}

async function loadStudioUpdater() {
  const updateScript = path.join(operatorRoot, 'scripts', 'studio-update.mjs');
  return import(pathToFileURL(updateScript).href);
}

handleTrusted('app:restart', () => { restartApp(); });
handleTrusted('app:updateStatus', async () => {
  const { checkUpdateStatus } = await loadStudioUpdater();
  return checkUpdateStatus({ repoRoot, appRoot: operatorRoot, fetchRemote: true });
});
handleTrusted('app:installUpdate', async (options = {}) => {
  const { applyUpdate } = await loadStudioUpdater();
  const res = applyUpdate({
    repoRoot,
    appRoot: operatorRoot,
    pullUpstream: options.pullUpstream !== false,
    buildUi: options.buildUi !== false,
    forceBuildUi: options.forceBuildUi === true,
  });
  if (res.ok && res.updated && options.restart !== false) {
    setTimeout(() => { restartApp(); }, 250);
  }
  return res;
});

// ---------------------------------------------------------------------------
// Window

/** The animated Morpheus Wire mark, on screen at once while the studio loads behind it. */
function createSplash() {
  const icon = resolveAppIcon();
  splashWindow = new BrowserWindow({
    width: 560, height: 380, frame: false, transparent: true, resizable: false, maximizable: false,
    minimizable: false, fullscreenable: false, center: true, alwaysOnTop: true, skipTaskbar: true,
    title: 'Morpheus Wire', backgroundColor: '#00000000', ...(icon ? { icon } : {}),
    webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true },
  });
  // Shown at once: the window stays transparent until the mark paints, and the studio (whose own
  // first paint is just as quick) waits out the splash's minimum from here.
  splashShownAt = Date.now();
  splashWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  splashWindow.webContents.on('will-navigate', (event) => event.preventDefault());
  splashWindow.on('closed', () => { splashWindow = null; });
  const query = `?v=${encodeURIComponent(app.getVersion())}`;
  const builtSplash = fs.existsSync(path.join(rendererDist, 'splash.html'));
  if ((process.env.NODE_ENV === 'production' || app.isPackaged) && builtSplash) {
    splashWindow.loadURL(`${APP_ORIGIN}/splash.html${query}`).catch(() => splashWindow?.close());
  } else {
    splashWindow.loadURL(`${rendererDevUrl}/splash.html${query}`).catch(() => {
      if (builtSplash) splashWindow?.loadURL(`${APP_ORIGIN}/splash.html${query}`).catch(() => splashWindow?.close());
      else splashWindow?.close();
    });
  }
}

/** Show the studio once it has painted and the splash has had its moment; the splash fades out. */
function revealMain() {
  const wait = splashWindow && splashShownAt ? Math.max(0, SPLASH_MIN_MS - (Date.now() - splashShownAt)) : 0;
  setTimeout(() => {
    mainWindow?.show();
    const splash = splashWindow;
    if (!splash) return;
    let opacity = 1;
    const fade = setInterval(() => {
      opacity -= 0.1;
      if (opacity <= 0 || splash.isDestroyed()) {
        clearInterval(fade);
        if (!splash.isDestroyed()) splash.close();
        return;
      }
      splash.setOpacity(opacity);
    }, 22);
  }, wait);
}

function createWindow() {
  const appIconPath = resolveAppIcon();
  const settings = loadLocalSettings();
  const saved = settings?.electron || {};
  // Restore the previous position only when it lands on a display that exists.
  const position = {};
  if (Number.isFinite(saved.windowX) && Number.isFinite(saved.windowY)) {
    const rect = { x: saved.windowX, y: saved.windowY, width: saved.windowWidth || 1440, height: saved.windowHeight || 920 };
    const onScreen = screen.getAllDisplays().some((d) => {
      const a = d.workArea;
      return rect.x < a.x + a.width && rect.x + rect.width > a.x && rect.y < a.y + a.height && rect.y + rect.height > a.y;
    });
    if (onScreen) { position.x = saved.windowX; position.y = saved.windowY; }
  }
  mainWindow = new BrowserWindow({
    width: saved.windowWidth || 1440,
    height: saved.windowHeight || 920,
    ...position,
    minWidth: 1024,
    minHeight: 700,
    title: 'Morpheus Wire',
    backgroundColor: '#060b12',
    // Native framed window: the caption bar carries minimize, maximize/restore
    // and close with the platform's spacing, and the menu bar stays visible.
    frame: true,
    titleBarStyle: 'default',
    autoHideMenuBar: false,
    show: false,
    ...(appIconPath ? { icon: appIconPath } : {}),
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      nodeIntegration: false,
      contextIsolation: true,
      // Electron 44.5.1 on Windows does not expose the configured preload with
      // sandbox=true. Node integration stays off and IPC frame validation stays on.
      sandbox: false,
      // The installed app serves media from its own origin; only the dev server
      // needs its media requests redirected to local files.
      webSecurity: app.isPackaged,
    },
  });
  if (saved.windowMaximized) mainWindow.maximize();
  // Paint only when the UI is ready, so the window never flashes a blank frame.
  mainWindow.once('ready-to-show', () => revealMain());
  // Remember the frame for the next launch (and for Restart).
  mainWindow.on('close', () => {
    if (!mainWindow) return;
    saveWindowState(mainWindow.getNormalBounds(), mainWindow.isMaximized());
  });
  if (appIconPath && typeof mainWindow.setIcon === 'function') {
    try { mainWindow.setIcon(appIconPath); } catch {}
  }
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.webContents.on('will-navigate', (event) => {
    if (!trustedRenderer.allowedUrl(event.url)) event.preventDefault();
  });
  mainWindow.webContents.on('will-redirect', (event) => {
    if (event.isMainFrame && !trustedRenderer.allowedUrl(event.url)) event.preventDefault();
  });
  const builtUi = fs.existsSync(path.join(rendererDist, 'index.html'));
  if ((process.env.NODE_ENV === 'production' || app.isPackaged) && builtUi) {
    mainWindow.loadURL(`${APP_ORIGIN}/index.html`);
  } else {
    mainWindow.loadURL(rendererDevUrl).catch(() => {
      if (builtUi) mainWindow.loadURL(`${APP_ORIGIN}/index.html`);
      else setTimeout(() => mainWindow.loadURL(rendererDevUrl), 1500);
    });
  }
  if (settings?.electron?.devTools === true) mainWindow.webContents.openDevTools({ mode: 'detach' });
  mainWindow.on('closed', () => { mainWindow = null; });
}

function buildAppMenu() {
  return Menu.buildFromTemplate([
    { label: 'File', submenu: [
      { label: 'Open Settings File…', click: () => { if (fs.existsSync(SETTINGS_FILE)) shell.showItemInFolder(SETTINGS_FILE); } },
      { type: 'separator' },
      { label: 'Check for Updates & Install…', click: async () => {
        try {
          const { applyUpdate } = await loadStudioUpdater();
          const res = applyUpdate({ repoRoot, appRoot: operatorRoot, pullUpstream: true, buildUi: true });
          if (res.ok && res.updated) {
            await dialog.showMessageBox(mainWindow, {
              type: 'info',
              title: 'Morpheus Wire Updated',
              message: `Updated to ${String(res.afterCommit || '').slice(0, 8)}. Restarting Morpheus Wire…`,
            });
            restartApp();
          } else {
            await dialog.showMessageBox(mainWindow, {
              type: 'info',
              title: 'Morpheus Wire Update',
              message: res.ok ? 'Morpheus Wire is already up to date.' : (res.message || 'Update could not be applied.'),
            });
          }
        } catch (err) {
          await dialog.showMessageBox(mainWindow, {
            type: 'error',
            title: 'Morpheus Wire Update Failed',
            message: err.message || String(err),
          });
        }
      } },
      // Relaunches the Electron app and every process it drives (engine
      // channels, MCP sessions); each starts fresh on the way back up.
      { label: 'Restart Morpheus Wire', accelerator: 'CmdOrCtrl+Shift+R', click: () => { restartApp(); } },
      { type: 'separator' },
      { role: 'quit' },
    ] },
    { label: 'View', submenu: [
      { label: 'Reload', accelerator: 'CmdOrCtrl+R', click: () => mainWindow?.webContents.reload() },
      { type: 'separator' },
      { role: 'toggleDevTools' },
      { type: 'separator' },
      { role: 'resetZoom' }, { role: 'zoomIn' }, { role: 'zoomOut' },
      { type: 'separator' },
      { role: 'togglefullscreen' },
    ] },
  ]);
}

// The Studio view talks to the local operator on 127.0.0.1:3106; start it unless one is already listening.
let operator = null;
app.on('before-quit', () => { if (operator) operator.stop(); });

app.whenReady().then(() => {
  // Any request the app itself makes to the verified local operator carries the launch secret (the page never sees it).
  session.defaultSession.webRequest.onBeforeSendHeaders({ urls: ['http://127.0.0.1:3106/studio-api/*'] }, (details, callback) => {
    callback({ requestHeaders: operatorLaunch.verified ? { ...details.requestHeaders, 'X-Studio-Launch': operatorLaunch.secret } : details.requestHeaders });
  });
  startOperator({
    root: operatorRoot,
    env: { ELECTRON_RUN_AS_NODE: '1', MORPHEUS_BACKEND_ROOT: repoRoot },
    log: (line) => console.log(`[operator] ${line}`),
  }).then((started) => { operator = started; }).catch((err) => console.error(`[operator] ${err.message}`));
  if (process.platform === 'win32') app.setAppUserModelId('io.morpheuswire.studio');
  Menu.setApplicationMenu(buildAppMenu());
  protocol.handle('app', (request) => handleAppRequest(request, { distDir: rendererDist, mediaFile: studio.mediaFile }));
  createSplash();
  // On the dev server, project media URLs are redirected to the verified local files.
  session.defaultSession.webRequest.onBeforeRequest(
    { urls: ['http://*/api/projects/*/file/*', 'http://*/api/projects/*/thumbnail/*', 'http://*/bridge/projects/*/cover*'] },
    (details, callback) => {
      try {
        if (!mainWindow || details.webContentsId !== mainWindow.webContents.id ||
            !trustedRenderer.allowedFrame(details.frame, mainWindow.webContents)) {
          return callback({});
        }
        const file = studio.mediaFile(details.url);
        if (file) return callback({ redirectURL: pathToFileURL(file).toString() });
      } catch {
        // Invalid or uncontained requests never become local file redirects.
      }
      callback({});
    },
  );
  createWindow();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
app.on('activate', () => {
  if (mainWindow === null) createWindow();
});
