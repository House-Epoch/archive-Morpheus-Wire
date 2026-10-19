/**
 * Export IPC handlers — export project data to files.
 */
import { ipcMain, dialog, BrowserWindow } from 'electron';
import fs from 'node:fs';
import path from 'node:path';
import { getActiveDb, getActiveProjectId, getActiveProjectDir } from '../services/db-manager';
import {
  getAllCharacters,
  getAllLocations,
  getAllFactions,
  getAllProps,
  getAllNarratives,
  getWorldParams,
  getEntityProfiles,
  getProject,
} from '@lucidlines/engine';

export function registerExportHandlers(): void {
  // Export world bible as JSON
  ipcMain.handle('export:worldBible', async (event) => {
    const db = getActiveDb();
    const projectId = getActiveProjectId();
    if (!projectId) throw new Error('No active project');

    const project = getProject(db, projectId);
    const data = {
      project: project ?? { name: projectId },
      worldParams: getWorldParams(db),
      characters: getAllCharacters(db),
      locations: getAllLocations(db),
      factions: getAllFactions(db),
      props: getAllProps(db),
      narratives: getAllNarratives(db),
      exportedAt: new Date().toISOString(),
    };

    const win = BrowserWindow.fromWebContents(event.sender);
    const result = await dialog.showSaveDialog(win!, {
      title: 'Export World Bible',
      defaultPath: `${(project as any)?.name ?? 'project'}-world-bible.json`,
      filters: [{ name: 'JSON', extensions: ['json'] }],
    });

    if (result.canceled || !result.filePath) return { exported: false };
    fs.writeFileSync(result.filePath, JSON.stringify(data, null, 2), 'utf-8');
    return { exported: true, path: result.filePath };
  });

  // Export entity profiles as markdown
  ipcMain.handle('export:profiles', async (event) => {
    const db = getActiveDb();
    const projectId = getActiveProjectId();
    if (!projectId) throw new Error('No active project');

    const project = getProject(db, projectId);
    const characters = getAllCharacters(db) as Array<{ name: string; role: string | null }>;

    const lines: string[] = [`# ${(project as any)?.name ?? 'Project'} — Entity Profiles\n`];

    for (const c of characters) {
      lines.push(`## ${c.name}`);
      if (c.role) lines.push(`**Role:** ${c.role}`);
      const profiles = getEntityProfiles(db, c.name) as Array<{ field_name: string; field_value: string | null }>;
      for (const p of profiles) {
        if (p.field_value) {
          lines.push(`- **${p.field_name}:** ${p.field_value}`);
        }
      }
      lines.push('');
    }

    const win = BrowserWindow.fromWebContents(event.sender);
    const result = await dialog.showSaveDialog(win!, {
      title: 'Export Entity Profiles',
      defaultPath: `${(project as any)?.name ?? 'project'}-profiles.md`,
      filters: [{ name: 'Markdown', extensions: ['md'] }],
    });

    if (result.canceled || !result.filePath) return { exported: false };
    fs.writeFileSync(result.filePath, lines.join('\n'), 'utf-8');
    return { exported: true, path: result.filePath };
  });

  // Export points hierarchy as markdown outline
  ipcMain.handle('export:outline', async (event) => {
    const db = getActiveDb();
    const projectId = getActiveProjectId();
    if (!projectId) throw new Error('No active project');

    const project = getProject(db, projectId);
    const points = db.prepare(
      'SELECT * FROM points WHERE project_id = ? ORDER BY parent_id, idx',
    ).all(projectId) as Array<{
      id: string; parent_id: string | null; tier: string;
      title: string; idx: number; content_dialogue: string | null;
    }>;

    const childMap = new Map<string | null, typeof points>();
    for (const p of points) {
      const arr = childMap.get(p.parent_id) ?? [];
      arr.push(p);
      childMap.set(p.parent_id, arr);
    }

    const lines: string[] = [`# ${(project as any)?.name ?? 'Project'} — Story Outline\n`];

    function renderLevel(parentId: string | null, depth: number): void {
      const children = childMap.get(parentId) ?? [];
      for (const c of children) {
        const prefix = '#'.repeat(Math.min(depth + 2, 6));
        lines.push(`${prefix} ${c.title} _(${c.tier})_`);
        if (c.content_dialogue) {
          lines.push(`> ${c.content_dialogue.slice(0, 200)}`);
        }
        lines.push('');
        renderLevel(c.id, depth + 1);
      }
    }

    renderLevel(null, 0);

    const win = BrowserWindow.fromWebContents(event.sender);
    const result = await dialog.showSaveDialog(win!, {
      title: 'Export Story Outline',
      defaultPath: `${(project as any)?.name ?? 'project'}-outline.md`,
      filters: [{ name: 'Markdown', extensions: ['md'] }],
    });

    if (result.canceled || !result.filePath) return { exported: false };
    fs.writeFileSync(result.filePath, lines.join('\n'), 'utf-8');
    return { exported: true, path: result.filePath };
  });
}
