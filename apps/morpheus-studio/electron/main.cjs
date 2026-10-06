const { app, BrowserWindow, ipcMain, dialog, shell, session } = require('electron');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');
const { pathToFileURL } = require('url');

const activeProjectDirs = new Map();

function registerLocalProjectDir(projectDir, manifestOrSnapshot = null) {
  if (!projectDir) return;
  const resolved = path.resolve(projectDir);
  activeProjectDirs.set(resolved, resolved);
  activeProjectDirs.set(path.basename(resolved), resolved);
  if (manifestOrSnapshot) {
    const id = manifestOrSnapshot.id || manifestOrSnapshot.project?.id;
    if (id) activeProjectDirs.set(id, resolved);
  }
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
