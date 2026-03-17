/**
 * Entity Template Initialization
 * ===============================
 * After polish confirms entities, this module:
 *   1. Registers each entity in entity_registry (INSERT OR REPLACE)
 *   2. Creates empty schema template fields in entity_profiles (INSERT OR IGNORE)
 *
 * This is a pure DB operation — no LLM calls, instant, free.
 * Idempotent — re-running won't duplicate or overwrite existing values.
 *
 * Knowledge state lifecycle:
 *   empty     → template field created, no value yet
 *   potential  → fuzzy graph inferred a label (≤100 chars)
 *   concrete   → concrete graph confirmed with higher confidence (future)
 *   exposed    → user-reviewed/edited, final (future)
 */

import type Database from 'better-sqlite3';
import {
  migrateSchema,
  insertEntityRegistration,
  insertEntityTemplateField,
} from '../context/db.js';
import { getFieldNames } from './field-prompts.js';

// ─── Types ──────────────────────────────────────────────────

export interface PolishedEntityForTemplate {
  name: string;
  confirmedType: 'character' | 'location' | 'faction' | 'prop';
  confidence: number;
  mentionCount: number;
  aliases: string[];
}

export interface TemplateInitResult {
  entitiesRegistered: number;
  fieldsCreated: number;
  fieldsSkipped: number;
  durationMs: number;
}

// ─── Template Initialization ─────────────────────────────────

/**
 * Initialize entity templates from polished entity list.
 *
 * For each confirmed entity:
 *   1. INSERT OR REPLACE into entity_registry (name, type, confidence, aliases)
 *   2. For each type-specific field → INSERT OR IGNORE into entity_profiles
 *      with field_value=NULL, knowledge_state='empty'
 *
 * Wrapped in a transaction for atomicity. Idempotent.
 */
export function initEntityTemplates(
  db: Database.Database,
  polishedEntities: PolishedEntityForTemplate[]
): TemplateInitResult {
  const startTime = Date.now();

  console.log(`\n${'═'.repeat(60)}`);
  console.log('ENTITY TEMPLATE INIT');
  console.log(`${'═'.repeat(60)}\n`);

  // Ensure schema is up to date (backward compat for older DBs)
  migrateSchema(db);

  let entitiesRegistered = 0;
  let fieldsCreated = 0;
  let fieldsSkipped = 0;

  // Wrap in transaction for atomicity
  const runInTransaction = db.transaction(() => {
    for (const entity of polishedEntities) {
      // 1. Register entity
      insertEntityRegistration(
        db,
        entity.name,
        entity.confirmedType,
        entity.confidence,
        entity.mentionCount,
        entity.aliases,
        'polish'
      );
      entitiesRegistered++;

      // 2. Create empty template fields for this entity type
      const fieldNames = getFieldNames(entity.confirmedType);

      for (const fieldName of fieldNames) {
        // Check if field already exists in any state
        const existing = db.prepare(
          `SELECT field_value, knowledge_state FROM entity_profiles
           WHERE entity_name = ? AND field_name = ?`
        ).get(entity.name, fieldName) as { field_value: string | null; knowledge_state: string } | undefined;

        if (existing) {
          // Row already exists — skip (whether empty template or populated)
          fieldsSkipped++;
          continue;
        }

        // INSERT OR IGNORE — create empty template row
        insertEntityTemplateField(db, entity.name, entity.confirmedType, fieldName);
        fieldsCreated++;
      }
    }
  });

  runInTransaction();

  const durationMs = Date.now() - startTime;

  // Summary by type
  const typeCounts = new Map<string, number>();
  for (const entity of polishedEntities) {
    typeCounts.set(entity.confirmedType, (typeCounts.get(entity.confirmedType) ?? 0) + 1);
  }

  console.log(`  Entities registered: ${entitiesRegistered}`);
  for (const [type, count] of typeCounts) {
    console.log(`    ${type}: ${count}`);
  }
  console.log(`  Template fields created: ${fieldsCreated}`);
  console.log(`  Fields skipped (already populated): ${fieldsSkipped}`);
  console.log(`  Duration: ${durationMs}ms`);
  console.log(`${'═'.repeat(60)}\n`);

  return {
    entitiesRegistered,
    fieldsCreated,
    fieldsSkipped,
    durationMs,
  };
}
