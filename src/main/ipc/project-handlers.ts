import type { IpcMain } from 'electron';
import { readdirSync } from 'fs';
import {
  getProjectsDir,
  getProjectDir,
  createProject,
  openProject,
  closeProject,
  getActiveProjectId,
  readProjectMeta,
} from '../services/db-manager.js';
import {
  initDatabase,
  migrateSchema,
  insertProject,
  getProject,
  createPointTables,
} from '@lucidlines/engine';

export function registerProjectHandlers(ipcMain: IpcMain): void {
  ipcMain.handle('project:list', async () => {
    const dir = getProjectsDir();
    const entries = readdirSync(dir, { withFileTypes: true });
    return entries
      .filter(e => e.isDirectory())
      .map(e => {
        const meta = readProjectMeta(e.name);
        return {
          id: e.name,
          name: meta?.name ?? e.name.replace(/-/g, ' '),
          path: getProjectDir(e.name),
          scope: meta?.scope,
          createdAt: meta?.createdAt ?? new Date().toISOString(),
        };
      });
  });

  ipcMain.handle('project:create', async (_event, params: { name: string; scope: string; pitchIdea?: string }) => {
    const id = params.name.toLowerCase().replace(/\s+/g, '-').replace(/[^a-z0-9-]/g, '');

    const db = createProject(id, params.name, params.scope, initDatabase, migrateSchema, insertProject);
    createPointTables(db);

    const meta = readProjectMeta(id);
    return { id, name: params.name, scope: params.scope, createdAt: meta?.createdAt };
  });

  ipcMain.handle('project:open', async (_event, projectId: string) => {
    const db = openProject(projectId);
    createPointTables(db); // Ensure point tables exist for older projects

    const dbProject = getProject(db) as { name?: string; scope?: string } | undefined;
    const meta = readProjectMeta(projectId);

    return {
      id: projectId,
      name: dbProject?.name ?? meta?.name ?? projectId.replace(/-/g, ' '),
      scope: dbProject?.scope ?? meta?.scope,
      createdAt: meta?.createdAt,
    };
  });

  ipcMain.handle('project:close', async () => {
    closeProject();
  });

  ipcMain.handle('project:metadata', async () => {
    const projectId = getActiveProjectId();
    if (!projectId) throw new Error('No project open');
    const meta = readProjectMeta(projectId);
    return {
      id: projectId,
      name: meta?.name ?? projectId.replace(/-/g, ' '),
      scope: meta?.scope,
      createdAt: meta?.createdAt,
    };
  });
}
