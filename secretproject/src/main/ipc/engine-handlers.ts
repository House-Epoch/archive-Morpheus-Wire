/**
 * Engine IPC handlers — wire full pipeline + individual engine operations.
 * CLR-006/007/013
 */
import type { IpcMain } from 'electron';
import { BrowserWindow } from 'electron';
import { getActiveDb, getActiveProjectId, getActiveProjectDir } from '../services/db-manager';
import { runFullPipeline } from '../services/ingestion-runner';
import {
  runGraphEngine,
  runNarrativeEngine,
  detectChanges,
  reactToChanges,
} from '@lucidlines/engine';
import fs from 'node:fs';
import path from 'node:path';

export function registerEngineHandlers(ipcMain: IpcMain): void {
  // Full ingestion pipeline
  ipcMain.handle('engine:pipeline', async (event, scriptPath: string) => {
    const win = BrowserWindow.fromWebContents(event.sender) ?? null;
    return runFullPipeline(scriptPath, win);
  });

  // Graph engine (re-run)
  ipcMain.handle('engine:graph', async (_event, mode: string) => {
    const db = getActiveDb();
    const projectDir = getActiveProjectDir();
    if (!projectDir) throw new Error('No active project');

    // Read script text from project dir
    const scriptFile = findScriptFile(projectDir);
    if (!scriptFile) throw new Error('No script file found in project');
    const scriptText = fs.readFileSync(scriptFile, 'utf-8');

    return runGraphEngine(db, scriptText, mode as 'source' | 'canon');
  });

  // Narrative engine (re-run)
  ipcMain.handle('engine:narrative', async () => {
    const db = getActiveDb();
    const projectDir = getActiveProjectDir();
    if (!projectDir) throw new Error('No active project');

    const scriptFile = findScriptFile(projectDir);
    if (!scriptFile) throw new Error('No script file found in project');
    const scriptText = fs.readFileSync(scriptFile, 'utf-8');

    return runNarrativeEngine(db, scriptText);
  });

  // Detect changes
  ipcMain.handle('engine:detectChanges', async () => {
    const db = getActiveDb();
    const projectDir = getActiveProjectDir();
    if (!projectDir) return { dirty: { graph: false, temporal: false, narrative: false, narrativeLLM: false }, changes: [], ledgerIds: [] };

    const scriptFile = findScriptFile(projectDir);
    if (!scriptFile) return { dirty: { graph: false, temporal: false, narrative: false, narrativeLLM: false }, changes: [], ledgerIds: [] };
    const scriptText = fs.readFileSync(scriptFile, 'utf-8');

    return detectChanges(db, scriptText);
  });

  // React to changes (selective recomputation)
  ipcMain.handle('engine:react', async () => {
    const db = getActiveDb();
    const projectDir = getActiveProjectDir();
    if (!projectDir) throw new Error('No active project');

    const scriptFile = findScriptFile(projectDir);
    if (!scriptFile) throw new Error('No script file found in project');
    const scriptText = fs.readFileSync(scriptFile, 'utf-8');

    const detection = detectChanges(db, scriptText);
    return reactToChanges(db, scriptText, detection.dirty);
  });
}

/** Find the script file in the project directory */
function findScriptFile(projectDir: string): string | null {
  const exts = ['.md', '.txt', '.pdf'];
  for (const ext of exts) {
    const p = path.join(projectDir, 'script' + ext);
    if (fs.existsSync(p)) return p;
  }
  // Fallback: find any text file
  try {
    const files = fs.readdirSync(projectDir);
    for (const f of files) {
      if (exts.some((e) => f.endsWith(e))) {
        return path.join(projectDir, f);
      }
    }
  } catch { /* ignore */ }
  return null;
}
