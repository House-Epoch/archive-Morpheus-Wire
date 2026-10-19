import type { IpcMain } from 'electron';
import { dialog } from 'electron';

export function registerAccountHandlers(ipcMain: IpcMain): void {
  ipcMain.handle('account:preferences', async () => {
    return { theme: 'dark', sidebarCollapsed: false };
  });

  ipcMain.handle('account:setPreference', async (_event, _key: string, _value: unknown) => {
    // TODO: persist to account.db
  });

  ipcMain.handle('files:openDialog', async (_event, filters?: Array<{ name: string; extensions: string[] }>) => {
    const result = await dialog.showOpenDialog({
      properties: ['openFile', 'multiSelections'],
      filters: filters || [
        { name: 'Scripts', extensions: ['md', 'txt', 'pdf'] },
        { name: 'All Files', extensions: ['*'] },
      ],
    });
    return result.canceled ? null : result.filePaths;
  });

  ipcMain.handle('files:openDirDialog', async () => {
    const result = await dialog.showOpenDialog({
      properties: ['openDirectory'],
    });
    return result.canceled ? null : result.filePaths[0];
  });
}
