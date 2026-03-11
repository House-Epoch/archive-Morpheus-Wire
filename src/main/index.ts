import { config } from 'dotenv';
import { join, resolve, dirname } from 'path';
import { existsSync } from 'fs';
import { app, BrowserWindow, ipcMain } from 'electron';
import { registerAllHandlers } from './ipc/handlers.js';

// Load .env — try multiple locations:
// 1. Project root (dev mode: out/main/index.js → ../../.env)
// 2. Next to the exe (production: resources/app.asar → exe dir)
// 3. User data dir (fallback)
const envCandidates = [
  resolve(__dirname, '../../.env'),                             // dev
  resolve(process.resourcesPath ?? __dirname, '..', '.env'),   // prod: next to exe
  join(app.getPath('userData'), '.env'),                        // user data
];
for (const p of envCandidates) {
  if (existsSync(p)) {
    config({ path: p });
    break;
  }
}

let mainWindow: BrowserWindow | null = null;

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    backgroundColor: '#111827',
    show: false,
    webPreferences: {
      preload: join(__dirname, '../preload/index.mjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });

  // Show when ready to prevent white flash
  mainWindow.on('ready-to-show', () => {
    mainWindow?.show();
  });

  // Dev: Vite dev server. Prod: built files.
  if (process.env.NODE_ENV === 'development') {
    mainWindow.loadURL('http://localhost:5173');
  } else {
    mainWindow.loadFile(join(__dirname, '../renderer/index.html'));
  }

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

app.whenReady().then(() => {
  registerAllHandlers(ipcMain);
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on('window-all-closed', () => {
  app.quit();
});
