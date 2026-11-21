/**
 * Context resolution IPC handlers — CLR-002/002a/004A
 * Exposes the Input Judge (two-phase LLM context resolution) to the renderer.
 */
import { ipcMain } from 'electron';
import { getActiveDb } from '../services/db-manager';
import { resolveContext, clearContextCache } from '@lucidlines/engine';

export function registerContextHandlers(): void {
  ipcMain.handle('context:resolve', async (_event, query: string, options?: {
    pointId?: string;
    maxResponseTokens?: number;
    forceEntityIds?: string[];
    forceStrategy?: string;
  }) => {
    const db = getActiveDb();
    return resolveContext(db, query, options);
  });

  ipcMain.handle('context:clearCache', async () => {
    clearContextCache();
    return { cleared: true };
  });
}
