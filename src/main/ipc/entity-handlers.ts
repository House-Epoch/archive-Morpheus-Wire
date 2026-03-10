import type { IpcMain } from 'electron';
import { getActiveDbOrNull } from '../services/db-manager.js';
import {
  getAllCharacters,
  getAllLocations,
  getAllFactions,
  getAllProps,
  getAllNarratives,
  getAllStructure,
  getWorldParams,
  getEntityProfiles,
  getGraphSignals,
  getBibleSummary,
} from '@lucidlines/engine';

export function registerEntityHandlers(ipcMain: IpcMain): void {
  ipcMain.handle('entity:characters', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getAllCharacters(db);
  });

  ipcMain.handle('entity:locations', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getAllLocations(db);
  });

  ipcMain.handle('entity:factions', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getAllFactions(db);
  });

  ipcMain.handle('entity:props', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getAllProps(db);
  });

  ipcMain.handle('entity:narratives', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getAllNarratives(db);
  });

  ipcMain.handle('entity:structure', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getAllStructure(db);
  });

  ipcMain.handle('entity:worldParams', async () => {
    const db = getActiveDbOrNull();
    if (!db) return null;
    return getWorldParams(db) ?? null;
  });

  ipcMain.handle('entity:characterDetail', async (_event, name: string) => {
    const db = getActiveDbOrNull();
    if (!db) return null;
    const profiles = getEntityProfiles(db, name);
    if (!profiles || (profiles as unknown[]).length === 0) return null;
    return { name, profiles };
  });

  ipcMain.handle('entity:profiles', async (_event, entityName: string) => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getEntityProfiles(db, entityName);
  });

  ipcMain.handle('entity:graphSignals', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    return getGraphSignals(db);
  });

  ipcMain.handle('entity:bibleSummary', async () => {
    const db = getActiveDbOrNull();
    if (!db) {
      return {
        characters: 0,
        locations: 0,
        factions: 0,
        props: 0,
        narratives: 0,
        structure: 0,
        characterRelationships: 0,
        factionRelationships: 0,
        coOccurrences: 0,
        totalTokens: 0,
        totalDurationMs: 0,
      };
    }
    return getBibleSummary(db);
  });
}
