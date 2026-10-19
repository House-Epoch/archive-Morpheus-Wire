import type { IpcMain } from 'electron';
import { getActiveDbOrNull } from '../services/db-manager.js';
import { commitSave, type SaveSource } from '@lucidlines/engine';

export function registerSaveHandlers(ipcMain: IpcMain): void {
  ipcMain.handle('save:commit', async (_event, source: SaveSource) => {
    const db = getActiveDbOrNull();
    if (!db) throw new Error('No project open');
    return commitSave(db, source);
  });

  ipcMain.handle('save:pending', async () => {
    const db = getActiveDbOrNull();
    if (!db) return { count: 0 };
    const result = db.prepare(
      'SELECT COUNT(*) as count FROM change_ledger WHERE processed = 0'
    ).get() as { count: number };
    return { count: result.count };
  });
}
