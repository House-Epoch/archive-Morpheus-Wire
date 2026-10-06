const { app, BrowserWindow, ipcMain, dialog, shell, session } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { spawn } = require('child_process');
const { pathToFileURL } = require('url');

const activeProjectDirs = new Map();
const LOCAL_PROJECTS_REGISTRY = path.join(os.homedir(), '.morpheuswire', 'local_projects.json');

function saveProjectToRegistry(projectDir) {
  try {
    const dir = path.dirname(LOCAL_PROJECTS_REGISTRY);
    if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
    let existing = [];
    if (fs.existsSync(LOCAL_PROJECTS_REGISTRY)) {
      try { existing = JSON.parse(fs.readFileSync(LOCAL_PROJECTS_REGISTRY, 'utf8')); } catch {}
    }
    const resolved = path.resolve(projectDir);
    if (!existing.includes(resolved)) {
      existing.unshift(resolved);
      fs.writeFileSync(LOCAL_PROJECTS_REGISTRY, JSON.stringify(existing.slice(0, 50), null, 2), 'utf8');
    }
  } catch (err) {
    console.warn('Failed to save project to registry:', err);
  }
}

function registerLocalProjectDir(projectDir, manifestOrSnapshot = null) {
  if (!projectDir) return;
  const resolved = path.resolve(projectDir);
  activeProjectDirs.set(resolved, resolved);
  activeProjectDirs.set(path.basename(resolved), resolved);
  if (manifestOrSnapshot) {
    const id = manifestOrSnapshot.id || manifestOrSnapshot.project?.id;
    if (id) activeProjectDirs.set(id, resolved);
  }
  saveProjectToRegistry(resolved);
}

let mainWindow;

function findPython() {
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
      webSecurity: false, // Allows direct loading of local media files
    },
  });

  const devUrl = process.env.VITE_DEV_SERVER_URL || 'http://localhost:5173';
  const distHtml = path.join(__dirname, '../dist/index.html');

  if (process.env.NODE_ENV === 'production' && fs.existsSync(distHtml)) {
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

// IPC Handlers
ipcMain.handle('dialog:selectDirectory', async () => {
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ['openDirectory', 'createDirectory'],
    title: 'Select or Create Morpheus Project Folder',
  });
  if (result.canceled || result.filePaths.length === 0) {
    return null;
  }
  return result.filePaths[0];
});

ipcMain.handle('shell:openInExplorer', async (_event, targetPath) => {
  if (targetPath) {
    shell.showItemInFolder(targetPath);
  }
  return true;
});

ipcMain.handle('project:read', async (_event, projectDir) => {
  const manifestPath = path.join(projectDir, 'project.json');
  if (!fs.existsSync(manifestPath)) {
    return { exists: false, path: projectDir };
  }
  try {
    const raw = fs.readFileSync(manifestPath, 'utf8');
    const data = JSON.parse(raw);
    registerLocalProjectDir(projectDir, data);
    return { exists: true, path: projectDir, manifest: data };
  } catch (err) {
    return { exists: false, error: err.message };
  }
});

ipcMain.handle('project:listLocal', async () => {
  const found = new Map();
  const repoRoot = path.resolve(__dirname, '../../..');

  for (const dir of activeProjectDirs.values()) {
    if (dir && fs.existsSync(dir)) {
      found.set(path.resolve(dir), path.resolve(dir));
    }
  }

  if (fs.existsSync(LOCAL_PROJECTS_REGISTRY)) {
    try {
      const list = JSON.parse(fs.readFileSync(LOCAL_PROJECTS_REGISTRY, 'utf8'));
      if (Array.isArray(list)) {
        for (const p of list) {
          if (p && fs.existsSync(p)) found.set(path.resolve(p), path.resolve(p));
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
              found.set(path.resolve(candidate), path.resolve(candidate));
            }
          }
        }
      } catch {}
    }
  }

  const projects = [];
  for (const projDir of found.values()) {
    try {
      const manifestPath = path.join(projDir, 'project.json');
      const altManifestPath = path.join(projDir, 'project_manifest.json');
      let data = {};
      if (fs.existsSync(manifestPath)) {
        data = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
      } else if (fs.existsSync(altManifestPath)) {
        data = JSON.parse(fs.readFileSync(altManifestPath, 'utf8'));
      }
      const dirName = path.basename(projDir);
      registerLocalProjectDir(projDir, data);
      projects.push({
        id: data.id || `local_${dirName}`,
        name: data.name || dirName,
        description: data.prompt || data.description || '',
        status: data.current_phase === 'completed' || data.phase === 'completed' ? 'complete' : 'generating_assets',
        progress: data.progress || 50,
        createdAt: data.created_at || new Date().toISOString(),
        updatedAt: data.updated_at || new Date().toISOString(),
        lastOpenedAt: data.updated_at || new Date().toISOString(),
        projectScope: data.scope || 'film',
        projectScopes: [data.scope || 'film'],
        mediaStyle: data.media_style || data.style || 'live_clear',
        creativityLevel: data.creative_freedom || 'balanced',
        localPath: projDir,
      });
    } catch (err) {
      console.warn('Error reading local project at', projDir, err);
    }
  }
  return projects;
});

ipcMain.handle('project:workspace', async (_event, projectDir) => {
  const python = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  return new Promise((resolve, reject) => {
    const args = ['-m', 'cli.morpheus_cli', 'workspace', projectDir];
    const proc = spawn(python, args, { cwd: repoRoot, maxBuffer: 50 * 1024 * 1024 });
    let stdout = '';
    let stderr = '';

    proc.stdout.on('data', (d) => { stdout += d.toString(); });
    proc.stderr.on('data', (d) => { stderr += d.toString(); });

    proc.on('close', (code) => {
      if (code === 0) {
        try {
          const parsed = JSON.parse(stdout);
          registerLocalProjectDir(projectDir, parsed);
          resolve(parsed);
        } catch (err) {
          reject(new Error(`Failed to parse workspace JSON: ${err.message}`));
        }
      } else {
        reject(new Error(stderr || `Process exited with code ${code}`));
      }
    });
  });
});

ipcMain.handle('project:init', async (_event, options) => {
  const python = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  return new Promise((resolve, reject) => {
    const args = [
      '-m', 'cli.morpheus_cli',
      'init', options.targetDir,
      '--name', options.name || 'Untitled',
      '--scope', options.scope || 'film',
      '--style', options.style || 'live_clear',
      '--json'
    ];
    if (options.prompt) args.push('--prompt', options.prompt);

    const proc = spawn(python, args, { cwd: repoRoot });
    let stdout = '';
    let stderr = '';

    proc.stdout.on('data', (d) => { stdout += d.toString(); });
    proc.stderr.on('data', (d) => { stderr += d.toString(); });

    proc.on('close', (code) => {
      if (code === 0) {
        try {
          resolve(JSON.parse(stdout));
        } catch {
          resolve({ ok: true, raw: stdout });
        }
      } else {
        reject(new Error(stderr || `Process exited with code ${code}`));
      }
    });
  });
});

ipcMain.handle('pipeline:runStage', async (event, { projectDir, stage }) => {
  const python = findPython();
  const repoRoot = path.resolve(__dirname, '../../..');
  return new Promise((resolve, reject) => {
    const args = [
      '-m', 'cli.morpheus_cli',
      'run', projectDir,
      '--stage', stage,
      '--json'
    ];

    const proc = spawn(python, args, { cwd: repoRoot });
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

const CREDENTIALS_FILE = path.join(os.homedir(), '.morpheuswire', 'credentials.json');

ipcMain.handle('credentials:load', async () => {
  if (!fs.existsSync(CREDENTIALS_FILE)) return {};
  try {
    return JSON.parse(fs.readFileSync(CREDENTIALS_FILE, 'utf8'));
  } catch {
    return {};
  }
});

ipcMain.handle('credentials:save', async (_event, creds) => {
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
ipcMain.handle('adapters:getStatus', async (_event, live = false) => {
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

ipcMain.handle('adapters:setLLM', async (_event, engine) => {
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

ipcMain.handle('adapters:testLLM', async (_event, engine) => {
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

ipcMain.handle('adapters:configMCP', async (_event, mcpOptions) => {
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

ipcMain.handle('adapters:testMCP', async () => {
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

app.whenReady().then(() => {
  session.defaultSession.webRequest.onBeforeRequest(
    { urls: ['*://*/api/projects/*/file/*', '*://*/api/projects/*/thumbnail/*', '*://*/bridge/projects/*/cover*'] },
    (details, callback) => {
      try {
        const fileMatch = details.url.match(/\/api\/projects\/([^/?#]+)\/(?:file|thumbnail)\/([^?#]+)/);
        if (fileMatch) {
          const [, projId, rawRel] = fileMatch;
          const projectDir = activeProjectDirs.get(projId);
          if (projectDir) {
            const relPath = decodeURIComponent(rawRel);
            const fullPath = path.join(projectDir, relPath);
            if (fs.existsSync(fullPath)) {
              return callback({ redirectURL: pathToFileURL(fullPath).toString() });
            }
          }
        }
        const coverMatch = details.url.match(/\/bridge\/projects\/([^/?#]+)\/cover/);
        if (coverMatch) {
          const projId = coverMatch[1];
          const projectDir = activeProjectDirs.get(projId);
          if (projectDir) {
            const candidates = [
              path.join(projectDir, 'project_cover.png'),
              path.join(projectDir, 'reports', 'project_cover.png'),
            ];
            for (const candidate of candidates) {
              if (fs.existsSync(candidate)) {
                return callback({ redirectURL: pathToFileURL(candidate).toString() });
              }
            }
          }
        }
      } catch (err) {
        console.error('Local file redirect error:', err);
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
