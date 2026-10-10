const { app, BrowserWindow, ipcMain, dialog, shell, session, Menu } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { spawn } = require('child_process');
const { randomUUID } = require('crypto');
const { pathToFileURL } = require('url');
const { rendererBoundary } = require('./renderer-boundary.cjs');

const SETTINGS_FILE = process.env.MORPHEUS_SETTINGS_FILE || path.join(os.homedir(), '.morpheuswire', 'settings.json');

function loadLocalSettings() {
  if (fs.existsSync(SETTINGS_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(SETTINGS_FILE, 'utf8'));
    } catch {}
  }
  return {
    servers: { vitePort: 5173, sidecarPort: 8002, pythonPath: 'auto' },
    electron: { windowWidth: 1440, windowHeight: 920, devTools: false },
    llm: { providerId: 'agy', modelId: 'gemini-3.8-flash', reasoningEffort: 'high' }
  };
}

const currentSettings = loadLocalSettings();
const configuredVitePort = currentSettings?.servers?.vitePort || 5173;
const rendererDevUrl = process.env.VITE_DEV_SERVER_URL || `http://localhost:${configuredVitePort}`;
const rendererDistHtml = path.join(__dirname, '../dist/index.html');
const trustedRenderer = rendererBoundary({ devUrl: rendererDevUrl, distHtml: rendererDistHtml });
const { runJsonProcess, verifiedWorkspace, registerVerifiedProject, localMediaFile } = require('./local-projects.cjs');

const activeProjectDirs = new Map();
const LOCAL_PROJECTS_REGISTRY = path.join(os.homedir(), '.morpheuswire', 'local_projects.json');
const LOCAL_WORKSPACE_DATABASE = process.env.MORPHEUS_LOCAL_WORKSPACE_DB ||
  path.join(os.homedir(), '.morpheuswire', 'local_workspace.sqlite3');
const repoRoot = path.resolve(__dirname, '../../..');
const activeOutlineRuns = new Map();

async function localRegistryCommand(args) {
  return runJsonProcess(findPython(), ['-B', '-m', 'core.local_workspace_registry', '--database', LOCAL_WORKSPACE_DATABASE, ...args], { cwd: repoRoot });
}

handleTrusted('outline:getGlobalModelConfig', async () => {
  return localRegistryCommand(['get-global-model-config']);
});

handleTrusted('outline:getRunState', async (_event, { projectDir }) => {
  return localRegistryCommand(['get-outline-run-state', '--project-path', String(projectDir || '')]);
});

handleTrusted('outline:setGlobalModelConfig', async (event, { expectedRevision, providerId, modelId, reasoningEffort }) => {
  const saved = await localRegistryCommand(['set-global-model-config', '--provider-id', providerId, '--model-id', modelId, '--reasoning-effort', reasoningEffort,
    '--expected-revision', String(expectedRevision)]);
  event.sender.send('outline:globalModelConfigChanged', saved);
  return saved;
});

function activateLocalProjectDir(inspection) {
  return registerVerifiedProject(activeProjectDirs, inspection);
}

async function recordLocalProjectOpen(inspection) {
  const resolved = activateLocalProjectDir(inspection);
  const receipt = await runJsonProcess(findPython(), [
    '-B', '-m', 'core.local_workspace_registry', '--database', LOCAL_WORKSPACE_DATABASE,
    'record-open', '--project-path', resolved, '--project-id', inspection.identity.projectId,
  ], { cwd: repoRoot });
  const samePath = typeof receipt?.projectPath === 'string' &&
    path.resolve(receipt.projectPath).toLowerCase() === resolved.toLowerCase();
  if (!samePath || receipt?.projectId !== inspection.identity.projectId) {
    throw new Error('Local project open could not be saved to the workspace catalog.');
  }
  return receipt;
}

async function inspectLocalProjects(projectDirs, includeContents = false) {
  if (!Array.isArray(projectDirs) || projectDirs.length < 1 || projectDirs.length > 8 ||
      projectDirs.some(dir => typeof dir !== 'string' || !dir)) {
    throw new Error('Select an existing project directory.');
  }
  const result = await runJsonProcess(findPython(),
    ['-B', '-m', 'core.project_identity', '--batch', ...(includeContents ? [] : ['--identity-only']), '--', ...projectDirs],
    { cwd: path.resolve(__dirname, '../../..') });
  if (!Array.isArray(result?.items) || result.items.length !== projectDirs.length) {
    throw new Error('Local identity inspection returned invalid data.');
  }
  return result.items;
}

async function readLocalWorkspace(inspection) {
  if (inspection?.outcome !== 'ok') throw new Error('An existing project identity is required.');
  const snapshot = await runJsonProcess(findPython(),
    ['-B', '-m', 'cli.morpheus_cli', 'workspace', inspection.path],
    { cwd: path.resolve(__dirname, '../../..'), maxStdoutBytes: 48 * 1024 * 1024 });
  return verifiedWorkspace(inspection, snapshot);
}

let mainWindow;

function findPython() {
  const currentSettings = loadLocalSettings();
  if (currentSettings?.servers?.pythonPath && currentSettings.servers.pythonPath !== 'auto' && fs.existsSync(currentSettings.servers.pythonPath)) {
    return currentSettings.servers.pythonPath;
  }
  const repoRoot = path.resolve(__dirname, '../../..');
  const venvPython = path.join(repoRoot, '.venv', 'Scripts', 'python.exe');
  if (fs.existsSync(venvPython)) return venvPython;
  return 'python';
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1024,
    minHeight: 700,
    title: 'Morpheus Studio',
    backgroundColor: '#090a0f',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      nodeIntegration: false,
      contextIsolation: true,
      // Electron 44.5.1 on Windows does not expose the configured preload in
      // this local file renderer with sandbox=true. A minimal, dependency-free
      // CJS probe also failed from a no-space path; sandbox=false restores the
      // fixed preload. Keep Node integration off and IPC frame validation on.
      sandbox: false,
      webSecurity: false, // Allows direct loading of local media files
    },
  });

  const devUrl = rendererDevUrl;
  const distHtml = rendererDistHtml;
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.webContents.on('will-navigate', (event) => {
    if (!trustedRenderer.allowedUrl(event.url)) event.preventDefault();
  });
  mainWindow.webContents.on('will-redirect', (event) => {
    if (event.isMainFrame && !trustedRenderer.allowedUrl(event.url)) event.preventDefault();
  });

  if ((process.env.NODE_ENV === 'production' || app.isPackaged) && fs.existsSync(distHtml)) {
    mainWindow.loadFile(distHtml);
  } else {
    mainWindow.loadURL(devUrl).catch(() => {
      if (fs.existsSync(distHtml)) {
        mainWindow.loadFile(distHtml);
      } else {
        setTimeout(() => mainWindow.loadURL(devUrl), 1500);
      }
    });
  }

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

function handleTrusted(channel, handler) {
  ipcMain.handle(channel, (event, ...args) => {
    if (!mainWindow || event.sender !== mainWindow.webContents ||
        !trustedRenderer.allowedFrame(event.senderFrame, mainWindow.webContents)) {
      throw new Error('This native operation requires the Morpheus application window.');
    }
    return handler(event, ...args);
  });
}

// IPC Handlers
handleTrusted('dialog:selectDirectory', async () => {
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ['openDirectory', 'createDirectory'],
    title: 'Select or Create Morpheus Project Folder',
  });
  if (result.canceled || result.filePaths.length === 0) {
    return null;
  }
  return result.filePaths[0];
});

handleTrusted('shell:openInExplorer', async (_event, targetPath) => {
  if (targetPath) {
    shell.showItemInFolder(targetPath);
  }
  return true;
});

handleTrusted('project:read', async (_event, projectDir) => {
  const [inspection] = await inspectLocalProjects([projectDir], true);
  return inspection;
});

async function listLocalProjects() {
  const found = new Map();
  const addFound = (dir) => {
    if (typeof dir !== 'string' || !dir || !fs.existsSync(dir)) return;
    const resolved = path.resolve(dir);
    found.set(resolved.toLowerCase(), resolved);
  };
  const databaseRoots = await runJsonProcess(findPython(), [
    '-B', '-m', 'core.local_workspace_registry', '--database', LOCAL_WORKSPACE_DATABASE, 'list',
  ], { cwd: repoRoot }).catch((error) => {
    console.warn('Local SQLite project catalog unavailable:', error.message);
    return [];
  });

  for (const item of databaseRoots) {
    const dir = typeof item?.projectPath === 'string' ? item.projectPath : '';
    addFound(dir);
  }

  for (const dir of activeProjectDirs.values()) {
    addFound(dir);
  }

  // Import candidates from the legacy path-only JSON list without changing it.
  // A successful folder open will commit them to SQLite; this file remains a
  // recovery source until the user chooses to remove it explicitly.
  if (fs.existsSync(LOCAL_PROJECTS_REGISTRY)) {
    try {
      const list = JSON.parse(fs.readFileSync(LOCAL_PROJECTS_REGISTRY, 'utf8'));
      if (Array.isArray(list)) {
        for (const p of list) {
          addFound(p);
        }
      }
    } catch {}
  }

  const scanDirs = [
    path.join(repoRoot, 'scratch'),
    path.join(repoRoot, 'output'),
    path.join(repoRoot, 'projects'),
    path.join(repoRoot, 'output', 'parity-instance-a', 'projects'),
  ];
  for (const base of scanDirs) {
    if (fs.existsSync(base)) {
      try {
        const entries = fs.readdirSync(base, { withFileTypes: true });
        for (const ent of entries) {
          if (ent.isDirectory()) {
            const candidate = path.join(base, ent.name);
            if (
              fs.existsSync(path.join(candidate, 'project.json')) ||
              fs.existsSync(path.join(candidate, 'project_manifest.json'))
            ) {
              addFound(candidate);
            }
          }
        }
      } catch {}
    }
  }

  const projects = [];
  const directories = [...found.values()];
  for (let offset = 0; offset < directories.length; offset += 8) {
    let inspections;
    try { inspections = await inspectLocalProjects(directories.slice(offset, offset + 8)); }
    catch (error) {
      console.warn('Local project inspection failed:', error.message);
      continue;
    }
    // Reuse the existing workspace projection for workflow state. An inspection
    // alone is not evidence of progress or a completed operation.
    for (let index = 0; index < inspections.length; index += 3) {
      const cards = await Promise.all(inspections.slice(index, index + 3).map(async inspection => {
        if (inspection.outcome !== 'ok') return null;
        try {
          const snapshot = await readLocalWorkspace(inspection);
          activateLocalProjectDir(inspection);
          return snapshot.project;
        } catch (error) {
          console.warn('Local project recall failed:', error.message);
          return null;
        }
      }));
      projects.push(...cards.filter(Boolean));
    }
  }
  return projects;
}

let localListingInFlight = null;
handleTrusted('project:listLocal', () => {
  // Home and recent-project queries share one scan while it is in progress.
  // Every later scan reads fresh files; this is not an accepted-state cache.
  if (localListingInFlight) return localListingInFlight;
  localListingInFlight = listLocalProjects().finally(() => { localListingInFlight = null; });
  return localListingInFlight;
});

handleTrusted('project:workspace', async (_event, projectDir) => {
  const [inspection] = await inspectLocalProjects([projectDir]);
  const snapshot = await readLocalWorkspace(inspection);
  await recordLocalProjectOpen(inspection);
  return snapshot;
});

handleTrusted('project:init', async (_event, options = {}) => {
  const python = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  return new Promise((resolve, reject) => {
    const args = [
      '-m', 'cli.morpheus_cli',
      'init',
    ];
    if (options.targetDir && options.targetDir !== 'undefined' && options.targetDir !== 'null') {
      args.push(options.targetDir);
    }
    args.push(
      '--name', options.name || 'Untitled',
      '--scope', options.scope || 'film',
      '--style', options.style || 'live_clear',
      '--json'
    );
    if (options.prompt) args.push('--prompt', options.prompt);

    const proc = spawn(python, args, { cwd: repoRoot });
    let stdout = '';
    let stderr = '';

    proc.stdout.on('data', (d) => { stdout += d.toString(); });
    proc.stderr.on('data', (d) => { stderr += d.toString(); });

    proc.on('close', (code) => {
      if (code === 0) {
        try {
          const parsed = JSON.parse(stdout);
          const targetDir = parsed.root || parsed.targetDir || options.targetDir;
          resolve({ ok: true, targetDir, ...parsed });
        } catch {
          resolve({ ok: true, raw: stdout });
        }
      } else {
        reject(new Error(stderr || `Process exited with code ${code}`));
      }
    });
  });
});

handleTrusted('pipeline:runStage', async (event, { projectDir, stage, runId, testModelOverride }) => {
  const python = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  return new Promise((resolve, reject) => {
    const args = [
      '-m', 'cli.morpheus_cli',
      'run', projectDir,
      '--stage', stage,
      '--json'
    ];
    if (testModelOverride) {
      args.push('--test-provider', String(testModelOverride.providerId || ''),
        '--test-model', String(testModelOverride.modelId || ''),
        '--test-effort', String(testModelOverride.reasoningEffort || ''));
    }

    const outlineRunId = stage === 'world' ? (runId || randomUUID()) : undefined;
    const proc = spawn(python, args, { cwd: repoRoot, env: { ...process.env, ...(outlineRunId ? { MORPHEUS_LOCAL_RUN_ID: outlineRunId, MORPHEUS_LOCAL_WORKSPACE_DB: LOCAL_WORKSPACE_DATABASE } : {}) } });
    if (outlineRunId) activeOutlineRuns.set(outlineRunId, proc);
    let stdout = '';
    let stderr = '';

    proc.stdout.on('data', (chunk) => {
      const text = chunk.toString();
      stdout += text;
      const lines = text.split('\n');
      for (const line of lines) {
        if (line.trim().startsWith('{')) {
          try {
            const parsed = JSON.parse(line.trim());
            if (parsed.event === 'progress') {
              event.sender.send('pipeline:progress', parsed);
            }
          } catch {}
        }
      }
    });

    proc.stderr.on('data', (d) => { stderr += d.toString(); });

    proc.on('close', (code) => {
      if (outlineRunId) activeOutlineRuns.delete(outlineRunId);
      if (code === 0) {
        try {
          resolve(JSON.parse(stdout));
        } catch {
          resolve({ ok: true, raw: stdout });
        }
      } else {
        reject(new Error(stderr || `Stage ${stage} failed with code ${code}`));
      }
    });
  });
});

handleTrusted('outline:cancel', async (_event, { runId }) => {
  const proc = activeOutlineRuns.get(runId);
  if (!proc || !proc.pid) return { ok: false, message: 'No active outline run was found.' };
  if (process.platform === 'win32') {
    await new Promise((resolve) => {
      const killer = spawn('taskkill', ['/PID', String(proc.pid), '/T', '/F'], { windowsHide: true });
      killer.on('close', resolve); killer.on('error', resolve);
    });
  } else proc.kill('SIGTERM');
  await localRegistryCommand(['finish-outline-run', '--run-id', runId, '--state', 'cancelled', '--error', 'Cancelled from the local workspace.']).catch(() => null);
  return { ok: true };
});

const CREDENTIALS_FILE = path.join(os.homedir(), '.morpheuswire', 'credentials.json');

handleTrusted('credentials:load', async () => {
  if (!fs.existsSync(CREDENTIALS_FILE)) return {};
  try {
    return JSON.parse(fs.readFileSync(CREDENTIALS_FILE, 'utf8'));
  } catch {
    return {};
  }
});

handleTrusted('credentials:save', async (_event, creds) => {
  const dir = path.dirname(CREDENTIALS_FILE);
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
  let existing = {};
  if (fs.existsSync(CREDENTIALS_FILE)) {
    try { existing = JSON.parse(fs.readFileSync(CREDENTIALS_FILE, 'utf8')); } catch {}
  }
  const merged = { ...existing, ...creds };
  fs.writeFileSync(CREDENTIALS_FILE, JSON.stringify(merged, null, 2), 'utf8');
  return { ok: true, path: CREDENTIALS_FILE };
});

// Adapters & Local Subscriptions IPC Handlers
handleTrusted('adapters:getStatus', async (_event, live = false) => {
  const pythonPath = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  return new Promise((resolve) => {
    const args = ['-m', 'cli.morpheus_cli', 'adapters', 'status', '--json'];
    if (live) args.push('--live');
    const proc = spawn(pythonPath, args, { cwd: repoRoot, env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    let stdout = '';
    proc.stdout.on('data', (d) => { stdout += d.toString(); });
    proc.on('close', (code) => {
      try {
        resolve(JSON.parse(stdout));
      } catch {
        resolve({ ok: false, error: stdout || `Failed with code ${code}` });
      }
    });
  });
});

handleTrusted('adapters:setLLM', async (_event, engine) => {
  const pythonPath = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  return new Promise((resolve) => {
    const proc = spawn(pythonPath, ['-m', 'cli.morpheus_cli', 'adapters', 'set-llm', engine, '--json'], {
      cwd: repoRoot,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
    });
    let stdout = '';
    proc.stdout.on('data', (d) => { stdout += d.toString(); });
    proc.on('close', () => {
      try { resolve(JSON.parse(stdout)); } catch { resolve({ ok: false, raw: stdout }); }
    });
  });
});

handleTrusted('adapters:testLLM', async (_event, engine) => {
  const pythonPath = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  return new Promise((resolve) => {
    const proc = spawn(pythonPath, ['-m', 'cli.morpheus_cli', 'adapters', 'test-llm', engine, '--json'], {
      cwd: repoRoot,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
    });
    let stdout = '';
    proc.stdout.on('data', (d) => { stdout += d.toString(); });
    proc.on('close', () => {
      try { resolve(JSON.parse(stdout)); } catch { resolve({ ok: false, raw: stdout }); }
    });
  });
});

handleTrusted('adapters:configMCP', async (_event, mcpOptions) => {
  const pythonPath = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  const args = ['-m', 'cli.morpheus_cli', 'adapters', 'config-mcp', '--json'];
  if (mcpOptions.enabled === true) args.push('--enable');
  if (mcpOptions.enabled === false) args.push('--disable');
  if (mcpOptions.transport) args.push('--transport', mcpOptions.transport);
  if (mcpOptions.command) args.push('--command', mcpOptions.command);
  if (mcpOptions.endpoint) args.push('--endpoint', mcpOptions.endpoint);
  if (mcpOptions.imageTool) args.push('--image-tool', mcpOptions.imageTool);
  if (mcpOptions.videoTool) args.push('--video-tool', mcpOptions.videoTool);

  return new Promise((resolve) => {
    const proc = spawn(pythonPath, args, { cwd: repoRoot, env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    let stdout = '';
    proc.stdout.on('data', (d) => { stdout += d.toString(); });
    proc.on('close', () => {
      try { resolve(JSON.parse(stdout)); } catch { resolve({ ok: false, raw: stdout }); }
    });
  });
});

handleTrusted('adapters:testMCP', async () => {
  const pythonPath = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  return new Promise((resolve) => {
    const proc = spawn(pythonPath, ['-m', 'cli.morpheus_cli', 'adapters', 'test-mcp', '--json'], {
      cwd: repoRoot,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
    });
    let stdout = '';
    proc.stdout.on('data', (d) => { stdout += d.toString(); });
    proc.on('close', () => {
      try { resolve(JSON.parse(stdout)); } catch { resolve({ ok: false, raw: stdout }); }
    });
  });
});

// File Settings & Server Relaunch Handlers
handleTrusted('settings:get', async () => {
  return runJsonProcess(findPython(), ['-m', 'cli.morpheus_cli', 'settings', 'get', '--json'], { cwd: repoRoot });
});

handleTrusted('settings:save', async (_event, newSettings) => {
  const dir = path.dirname(SETTINGS_FILE);
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(SETTINGS_FILE, JSON.stringify(newSettings, null, 2), 'utf8');
  return { ok: true, path: SETTINGS_FILE };
});

handleTrusted('settings:openFile', async () => {
  if (!fs.existsSync(SETTINGS_FILE)) {
    await runJsonProcess(findPython(), ['-m', 'cli.morpheus_cli', 'settings', 'get', '--json'], { cwd: repoRoot }).catch(() => null);
  }
  if (fs.existsSync(SETTINGS_FILE)) {
    shell.showItemInFolder(SETTINGS_FILE);
    return { ok: true, path: SETTINGS_FILE };
  }
  return { ok: false, error: 'Settings file could not be found.' };
});

handleTrusted('servers:relaunch', async () => {
  const relaunchScript = path.join(repoRoot, 'bin', 'relaunch-servers.ps1');
  return new Promise((resolve) => {
    const proc = spawn('powershell.exe', [
      '-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass',
      '-File', relaunchScript, '-OnlyServers', '-Json', '-Quiet'
    ], { cwd: repoRoot });
    let stdout = '';
    let stderr = '';
    proc.stdout.on('data', d => { stdout += d.toString(); });
    proc.stderr.on('data', d => { stderr += d.toString(); });
    proc.on('close', (code) => {
      let parsed = { ok: code === 0 };
      try { parsed = JSON.parse(stdout); } catch {}
      if (mainWindow && parsed.ok) {
        setTimeout(() => {
          if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.reload();
          }
        }, 1000);
      }
      resolve(parsed);
    });
  });
});

handleTrusted('app:restart', async () => {
  app.relaunch();
  app.exit(0);
});

handleTrusted('servers:getStatus', async () => {
  const s = loadLocalSettings();
  const vPort = s?.servers?.vitePort || 5173;
  const sPort = s?.servers?.sidecarPort || 8002;
  const sEnabled = Boolean(s?.servers?.sidecarEnabled);

  let viteUp = false;
  try {
    const res = await fetch(`http://localhost:${vPort}/`, { method: 'HEAD', signal: AbortSignal.timeout(1200) });
    viteUp = res.status < 500;
  } catch {}

  let sidecarUp = false;
  if (sEnabled) {
    try {
      const res = await fetch(`http://127.0.0.1:${sPort}/health`, { method: 'GET', signal: AbortSignal.timeout(1200) });
      sidecarUp = res.status < 500;
    } catch {}
  }

  return {
    vite: { port: vPort, up: viteUp, url: `http://localhost:${vPort}` },
    sidecar: { port: sPort, enabled: sEnabled, up: sidecarUp, url: `http://127.0.0.1:${sPort}` },
    settingsPath: SETTINGS_FILE
  };
});

function buildAppMenu() {
  const template = [
    {
      label: 'File',
      submenu: [
        {
          label: 'Open Settings File...',
          click: () => {
            if (fs.existsSync(SETTINGS_FILE)) shell.showItemInFolder(SETTINGS_FILE);
          }
        },
        { type: 'separator' },
        { role: 'quit' }
      ]
    },
    {
      label: 'Servers',
      submenu: [
        {
          label: 'Relaunch Local Servers',
          accelerator: 'CmdOrCtrl+Shift+S',
          click: async () => {
            const relaunchScript = path.join(repoRoot, 'bin', 'relaunch-servers.ps1');
            const proc = spawn('powershell.exe', [
              '-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass',
              '-File', relaunchScript, '-OnlyServers', '-Quiet'
            ], { cwd: repoRoot });
            proc.on('close', (code) => {
              if (code === 0 && mainWindow) {
                setTimeout(() => mainWindow?.webContents.reload(), 1000);
              }
            });
          }
        },
        {
          label: 'Restart Application',
          accelerator: 'CmdOrCtrl+Shift+R',
          click: () => {
            app.relaunch();
            app.exit(0);
          }
        },
        {
          label: 'Reload View',
          accelerator: 'CmdOrCtrl+R',
          click: () => mainWindow?.webContents.reload()
        }
      ]
    },
    {
      label: 'View',
      submenu: [
        { role: 'toggleDevTools' },
        { type: 'separator' },
        { role: 'resetZoom' },
        { role: 'zoomIn' },
        { role: 'zoomOut' },
        { type: 'separator' },
        { role: 'togglefullscreen' }
      ]
    }
  ];
  return Menu.buildFromTemplate(template);
}

app.whenReady().then(() => {
  Menu.setApplicationMenu(buildAppMenu());
  session.defaultSession.webRequest.onBeforeRequest(
    { urls: ['*://*/api/projects/*/file/*', '*://*/api/projects/*/thumbnail/*', '*://*/bridge/projects/*/cover*'] },
    (details, callback) => {
      try {
        if (!mainWindow || details.webContentsId !== mainWindow.webContents.id ||
            !trustedRenderer.allowedFrame(details.frame, mainWindow.webContents)) {
          return callback({});
        }
        const allowedOrigins = new Set([
          'https://app.morpheuswire.io', 'https://morpheuswire.io',
          'https://web-production-8fa2c.up.railway.app',
          'http://localhost:5173', 'http://127.0.0.1:5173',
        ]);
        for (const configured of [process.env.VITE_DEV_SERVER_URL, process.env.VITE_BRIDGE_URL]) {
          try {
            const origin = new URL(configured).origin;
            if (origin !== 'null') allowedOrigins.add(origin);
          } catch {}
        }
        if (!allowedOrigins.has(new URL(details.url).origin)) return callback({});
        const file = localMediaFile(activeProjectDirs, details.url);
        if (file) return callback({ redirectURL: pathToFileURL(file).toString() });
      } catch {
        // Invalid or uncontained requests never become local file redirects.
      }
      callback({});
    }
  );

  createWindow();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

app.on('activate', () => {
  if (mainWindow === null) {
    createWindow();
  }
});
