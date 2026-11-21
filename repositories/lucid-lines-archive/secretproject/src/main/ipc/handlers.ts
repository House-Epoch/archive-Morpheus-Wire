import type { IpcMain } from 'electron';
import { registerProjectHandlers } from './project-handlers.js';
import { registerEntityHandlers } from './entity-handlers.js';
import { registerEntityMutationHandlers } from './entity-mutation-handlers.js';
import { registerPointHandlers } from './point-handlers.js';
import { registerSaveHandlers } from './save-handlers.js';
import { registerEngineHandlers } from './engine-handlers.js';
import { registerAccountHandlers } from './account-handlers.js';
import { registerContextHandlers } from './context-handlers.js';
import { registerNarrativeHandlers } from './narrative-handlers.js';
import { registerContinuityHandlers } from './continuity-handlers.js';
import { registerPromptHandlers } from './prompt-handlers.js';
import { registerExportHandlers } from './export-handlers.js';

export function registerAllHandlers(ipcMain: IpcMain): void {
  registerProjectHandlers(ipcMain);
  registerEntityHandlers(ipcMain);
  registerEntityMutationHandlers(ipcMain);
  registerPointHandlers(ipcMain);
  registerSaveHandlers(ipcMain);
  registerEngineHandlers(ipcMain);
  registerAccountHandlers(ipcMain);
  registerContextHandlers();
  registerNarrativeHandlers();
  registerContinuityHandlers();
  registerPromptHandlers();
  registerExportHandlers();
}
