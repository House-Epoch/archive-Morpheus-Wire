import type { IpcMain } from 'electron';
import { getActiveDbOrNull, getActiveProjectId } from '../services/db-manager.js';
import {
  insertPoint,
  getChildPoints,
  getPoint,
  getPointsByTier,
  getSignaledPoints,
  updatePoint,
  deletePoint,
  reorderPoint,
  signalPoint,
  unsignalPoint,
  getAncestorChain,
  getSignalLog,
} from '@lucidlines/engine';
import type { PointTier } from '@lucidlines/engine';

export function registerPointHandlers(ipcMain: IpcMain): void {
  ipcMain.handle('point:create', async (
    _event,
    parentId: string | null,
    tier: PointTier,
    title: string,
    opts?: Record<string, unknown>
  ) => {
    const db = getActiveDbOrNull();
    const projectId = getActiveProjectId();
    if (!db || !projectId) throw new Error('No project open');
    return insertPoint(db, projectId, parentId, tier, title, opts as any);
  });

  ipcMain.handle('point:children', async (_event, parentId: string | null) => {
    const db = getActiveDbOrNull();
    const projectId = getActiveProjectId();
    if (!db || !projectId) return [];
    return getChildPoints(db, projectId, parentId);
  });

  ipcMain.handle('point:get', async (_event, pointId: string) => {
    const db = getActiveDbOrNull();
    if (!db) return null;
    return getPoint(db, pointId) ?? null;
  });

  ipcMain.handle('point:byTier', async (_event, tier?: PointTier) => {
    const db = getActiveDbOrNull();
    const projectId = getActiveProjectId();
    if (!db || !projectId) return [];
    return getPointsByTier(db, projectId, tier);
  });

  ipcMain.handle('point:signaled', async () => {
    const db = getActiveDbOrNull();
    const projectId = getActiveProjectId();
    if (!db || !projectId) return [];
    return getSignaledPoints(db, projectId);
  });

  ipcMain.handle('point:update', async (_event, pointId: string, fields: Record<string, unknown>) => {
    const db = getActiveDbOrNull();
    if (!db) throw new Error('No project open');
    return updatePoint(db, pointId, fields as any);
  });

  ipcMain.handle('point:delete', async (_event, pointId: string) => {
    const db = getActiveDbOrNull();
    if (!db) throw new Error('No project open');
    deletePoint(db, pointId);
    return { deleted: true };
  });

  ipcMain.handle('point:reorder', async (_event, pointId: string, newIdx: number) => {
    const db = getActiveDbOrNull();
    if (!db) throw new Error('No project open');
    reorderPoint(db, pointId, newIdx);
    return { reordered: true };
  });

  ipcMain.handle('point:signal', async (_event, pointId: string, reason?: string) => {
    const db = getActiveDbOrNull();
    if (!db) throw new Error('No project open');
    signalPoint(db, pointId, reason);
    return { signaled: true };
  });

  ipcMain.handle('point:unsignal', async (_event, pointId: string, reason?: string) => {
    const db = getActiveDbOrNull();
    if (!db) throw new Error('No project open');
    unsignalPoint(db, pointId, reason);
    return { unsignaled: true };
  });

  ipcMain.handle('point:ancestors', async (_event, pointId: string) => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getAncestorChain(db, pointId);
  });

  ipcMain.handle('point:signalLog', async (_event, pointId: string) => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getSignalLog(db, pointId);
  });
}
