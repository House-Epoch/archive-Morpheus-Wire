import type { IpcMain } from 'electron';
import { getActiveDbOrNull } from '../services/db-manager.js';
import {
  insertCharacter,
  insertLocation,
  insertFaction,
  insertProp,
  insertNarrative,
  insertWorldParams,
  insertChangeLedger,
} from '@lucidlines/engine';
import { randomUUID } from 'crypto';

type EntityType = 'characters' | 'locations' | 'factions' | 'props' | 'narratives';

const TABLE_MAP: Record<EntityType, string> = {
  characters: 'characters',
  locations: 'locations',
  factions: 'factions',
  props: 'props',
  narratives: 'narratives',
};

const INSERT_MAP: Record<EntityType, (db: any, data: Record<string, string | null>) => void> = {
  characters: insertCharacter,
  locations: insertLocation,
  factions: insertFaction,
  props: insertProp,
  narratives: insertNarrative,
};

export function registerEntityMutationHandlers(ipcMain: IpcMain): void {
  /**
   * Create a new entity. Returns the new entity row.
   */
  ipcMain.handle(
    'entity:create',
    async (_event, type: EntityType, data: Record<string, string | null>) => {
      const db = getActiveDbOrNull();
      if (!db) throw new Error('No project open');

      const id = data.id ?? randomUUID();
      const row = { id, ...data };
      const insertFn = INSERT_MAP[type];
      if (!insertFn) throw new Error(`Unknown entity type: ${type}`);

      insertFn(db, row);

      // Log the change
      insertChangeLedger(db, 'INSERT', TABLE_MAP[type], data.name ?? id, null, null, null, 2);

      // Return the inserted row
      return db.prepare(`SELECT * FROM ${TABLE_MAP[type]} WHERE id = ?`).get(id);
    }
  );

  /**
   * Update an existing entity. Partial update — merges with existing.
   */
  ipcMain.handle(
    'entity:update',
    async (_event, type: EntityType, id: string, fields: Record<string, string | null>) => {
      const db = getActiveDbOrNull();
      if (!db) throw new Error('No project open');

      const table = TABLE_MAP[type];
      if (!table) throw new Error(`Unknown entity type: ${type}`);

      // Get current row for change ledger
      const existing = db.prepare(`SELECT * FROM ${table} WHERE id = ?`).get(id) as Record<string, unknown> | undefined;
      if (!existing) throw new Error(`Entity not found: ${type}/${id}`);

      // Build SET clause for changed fields only
      const entries = Object.entries(fields).filter(([key]) => key !== 'id');
      if (entries.length === 0) return existing;

      const setClauses = entries.map(([key]) => `${key} = ?`).join(', ');
      const values = entries.map(([, v]) => v);

      db.prepare(`UPDATE ${table} SET ${setClauses} WHERE id = ?`).run(...values, id);

      // Log each changed field
      for (const [key, val] of entries) {
        const oldVal = existing[key] as string | null;
        if (oldVal !== val) {
          insertChangeLedger(db, 'UPDATE', table, (existing.name as string) ?? id, key, oldVal as string | null, val, 2);
        }
      }

      return db.prepare(`SELECT * FROM ${table} WHERE id = ?`).get(id);
    }
  );

  /**
   * Delete an entity by type and id.
   */
  ipcMain.handle(
    'entity:delete',
    async (_event, type: EntityType, id: string) => {
      const db = getActiveDbOrNull();
      if (!db) throw new Error('No project open');

      const table = TABLE_MAP[type];
      if (!table) throw new Error(`Unknown entity type: ${type}`);

      const existing = db.prepare(`SELECT name FROM ${table} WHERE id = ?`).get(id) as { name: string } | undefined;
      db.prepare(`DELETE FROM ${table} WHERE id = ?`).run(id);

      if (existing) {
        insertChangeLedger(db, 'DELETE', table, existing.name, null, null, null, 3);
      }

      return { deleted: true };
    }
  );

  /**
   * Update world parameters (single row, upsert).
   */
  ipcMain.handle(
    'entity:updateWorldParams',
    async (_event, params: Record<string, string | null>) => {
      const db = getActiveDbOrNull();
      if (!db) throw new Error('No project open');

      insertWorldParams(db, params);
      insertChangeLedger(db, 'UPDATE', 'world_params', 'world', null, null, null, 2);

      return db.prepare('SELECT * FROM world_params WHERE id = 1').get();
    }
  );
}
