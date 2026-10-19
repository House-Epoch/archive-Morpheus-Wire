/**
 * Prompt generation IPC handlers — CLR-024/018
 */
import { ipcMain } from 'electron';
import { getActiveDb, getActiveProjectId } from '../services/db-manager';
import { generatePrompts, generateSingleBeatPrompt } from '@lucidlines/engine';

export function registerPromptHandlers(): void {
  ipcMain.handle(
    'prompt:generate',
    async (_event, parentId: string | null, options?: { promptType?: string; maxBeats?: number }) => {
      const db = getActiveDb();
      const projectId = getActiveProjectId();
      if (!projectId) throw new Error('No active project');
      return generatePrompts(db, projectId, parentId, options as any);
    },
  );

  ipcMain.handle(
    'prompt:single',
    async (_event, pointId: string, promptType?: string) => {
      const db = getActiveDb();
      return generateSingleBeatPrompt(db, pointId, (promptType as any) ?? 'general');
    },
  );
}
