/**
 * Continuity IPC handlers — CLR-001/008
 */
import { ipcMain } from 'electron';
import { getActiveDb, getActiveProjectId } from '../services/db-manager';
import { checkContinuity, suggestFixes } from '@lucidlines/engine';

export function registerContinuityHandlers(): void {
  ipcMain.handle('continuity:check', async () => {
    const db = getActiveDb();
    const projectId = getActiveProjectId();
    if (!projectId) throw new Error('No active project');
    return checkContinuity(db, projectId);
  });

  ipcMain.handle('continuity:suggestFixes', async (_event, conflicts: unknown[]) => {
    return suggestFixes(conflicts as any);
  });
}
