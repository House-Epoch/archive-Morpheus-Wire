/**
 * Save Pipeline — CLR-001
 * ONE operation, 4 entry points:
 *   World Bible Edit | Chronograph Edit | Script Type/Edit | Point Rearrange
 *
 * Steps:
 *   1. Branch dirty graph
 *   2. Stage potential state
 *   3. User saves (via UI)
 *   4. Warning modal (via UI)
 *   5. Continue → save dirty fields to continuity
 *   6. Display saved
 *   7. Stage continuity fixes (Haiku)
 *   8. Feed to Input Judge
 */
import type Database from 'better-sqlite3';
import { insertChangeLedger, getUnprocessedChanges, markChangesProcessed } from '../context/db.js';

export type SaveSource = 'world_bible' | 'chronograph' | 'script' | 'point_rearrange';

export interface DirtyField {
  table: string;
  entityName: string;
  fieldName: string | null;
  oldValue: string | null;
  newValue: string | null;
  impactCategory: number;
}

export interface SaveResult {
  savedCount: number;
  warnings: SaveWarning[];
  changeIds: number[];
}

export interface SaveWarning {
  severity: 'low' | 'medium' | 'high';
  message: string;
  affectedEntity?: string;
  affectedField?: string;
}

/**
 * Classify dirty fields by graph type (CLR-001).
 */
export function classifyDirtyFields(fields: DirtyField[]): {
  worldGraph: DirtyField[];
  storyGraph: DirtyField[];
} {
  const WORLD_TABLES = new Set(['characters', 'locations', 'factions', 'props', 'world_params']);
  const worldGraph: DirtyField[] = [];
  const storyGraph: DirtyField[] = [];

  for (const f of fields) {
    if (WORLD_TABLES.has(f.table)) {
      worldGraph.push(f);
    } else {
      storyGraph.push(f);
    }
  }

  return { worldGraph, storyGraph };
}

/**
 * Generate warnings for the save confirmation modal.
 * Filters by severity threshold (CLR: solve save warning noise during build).
 */
export function generateWarnings(fields: DirtyField[]): SaveWarning[] {
  const warnings: SaveWarning[] = [];

  // Only generate warnings for high-impact changes
  for (const f of fields) {
    if (f.impactCategory >= 3) {
      warnings.push({
        severity: 'high',
        message: `Deleting ${f.entityName} from ${f.table} may affect related entities`,
        affectedEntity: f.entityName,
        affectedField: f.fieldName ?? undefined,
      });
    } else if (f.impactCategory === 2 && f.fieldName) {
      // Only warn about significant field changes
      const significantFields = new Set([
        'name', 'role', 'type', 'status', 'goal_public', 'central_conflict',
        'signaled', 'narrative_thread_id',
      ]);
      if (significantFields.has(f.fieldName)) {
        warnings.push({
          severity: 'medium',
          message: `Changing ${f.fieldName} of ${f.entityName} — may affect continuity`,
          affectedEntity: f.entityName,
          affectedField: f.fieldName,
        });
      }
    }
  }

  return warnings;
}

/**
 * Commit staged changes to the database.
 * Called after user confirms the warning modal.
 */
export function commitSave(db: Database.Database, source: SaveSource): SaveResult {
  const unprocessed = getUnprocessedChanges(db);
  const changeIds = unprocessed.map((c: any) => c.id as number);

  if (changeIds.length === 0) {
    return { savedCount: 0, warnings: [], changeIds: [] };
  }

  // Mark all as processed
  markChangesProcessed(db, changeIds);

  // Build dirty field list for warning generation
  const dirtyFields: DirtyField[] = unprocessed.map((c: any) => ({
    table: c.table_name,
    entityName: c.entity_name,
    fieldName: c.field_name,
    oldValue: c.old_value,
    newValue: c.new_value,
    impactCategory: c.impact_category,
  }));

  const warnings = generateWarnings(dirtyFields);

  return {
    savedCount: changeIds.length,
    warnings,
    changeIds,
  };
}

/**
 * Stage a dirty field for the save pipeline.
 * This is the entry point for all mutations.
 */
export function stageDirtyField(
  db: Database.Database,
  changeType: string,
  table: string,
  entityName: string,
  fieldName: string | null,
  oldValue: string | null,
  newValue: string | null,
  impactCategory: number,
): void {
  insertChangeLedger(db, changeType, table, entityName, fieldName, oldValue, newValue, impactCategory);
}
