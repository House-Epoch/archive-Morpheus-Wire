/**
 * Narrative data IPC handlers — exposes narrative engine DB tables to renderer.
 * Used by Chronograph view for tension curves, emotion throughlines, etc.
 */
import { ipcMain } from 'electron';
import { getActiveDbOrNull } from '../services/db-manager';

export function registerNarrativeHandlers(): void {
  ipcMain.handle('narrative:tensionCurve', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM tension_curve ORDER BY position_pct').all();
    } catch { return []; }
  });

  ipcMain.handle('narrative:emotionalThroughline', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM emotional_throughline ORDER BY position_pct').all();
    } catch { return []; }
  });

  ipcMain.handle('narrative:pacingRhythm', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM pacing_rhythm ORDER BY position_pct').all();
    } catch { return []; }
  });

  ipcMain.handle('narrative:anchors', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM narrative_anchors ORDER BY story_pct').all();
    } catch { return []; }
  });

  ipcMain.handle('narrative:sceneBeats', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM scene_beats ORDER BY scene_index').all();
    } catch { return []; }
  });

  ipcMain.handle('narrative:characterArcs', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM character_arcs ORDER BY entity_name').all();
    } catch { return []; }
  });

  ipcMain.handle('narrative:storyRoles', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM story_roles ORDER BY confidence DESC').all();
    } catch { return []; }
  });

  ipcMain.handle('narrative:conflictPairs', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM conflict_pairs ORDER BY intensity DESC').all();
    } catch { return []; }
  });

  ipcMain.handle('narrative:thematicThreads', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM thematic_threads ORDER BY theme_name').all();
    } catch { return []; }
  });

  ipcMain.handle('narrative:profile', async () => {
    const db = getActiveDbOrNull();
    if (!db) return [];
    try {
      return db.prepare('SELECT * FROM narrative_profile ORDER BY field_index').all();
    } catch { return []; }
  });
}
