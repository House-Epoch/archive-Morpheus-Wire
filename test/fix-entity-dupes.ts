/**
 * Fix duplicate entities: for each source, keep one copy of each entity name, delete the rest.
 * Usage: npx tsx test/fix-entity-dupes.ts
 */
import 'dotenv/config';
import { db } from '../src/db/index.js';
import {
  entities, entityFields, entityEvidence, entityAliases,
  entityRelationships, entityFactions, entityGlyphs, entityImages, sources,
} from '../src/db/schema.js';
import { eq, inArray } from 'drizzle-orm';

async function safeDeleteByEntityIds(ids: string[]) {
  if (ids.length === 0) return;

  const tables = [
    { table: entityFields, col: entityFields.entityId, name: 'entityFields' },
    { table: entityEvidence, col: entityEvidence.entityId, name: 'entityEvidence' },
    { table: entityAliases, col: entityAliases.entityId, name: 'entityAliases' },
    { table: entityRelationships, col: entityRelationships.entityId, name: 'entityRelationships' },
    { table: entityFactions, col: entityFactions.entityId, name: 'entityFactions' },
    { table: entityGlyphs, col: entityGlyphs.entityId, name: 'entityGlyphs' },
    { table: entityImages, col: entityImages.entityId, name: 'entityImages' },
  ];

  for (const { table, col, name } of tables) {
    try {
      await db.delete(table).where(inArray(col, ids));
    } catch (e: any) {
      console.log(`  ⚠ Skipped ${name}: ${e.message?.slice(0, 80)}`);
    }
  }

  await db.delete(entities).where(inArray(entities.id, ids));
}

async function main() {
  const allSources = await db.select({ id: sources.id, name: sources.name }).from(sources);

  for (const source of allSources) {
    const ents = await db.select({ id: entities.id, name: entities.name, createdAt: entities.createdAt })
      .from(entities).where(eq(entities.sourceId, source.id));

    // Group by name
    const byName = new Map<string, typeof ents>();
    for (const e of ents) {
      const arr = byName.get(e.name) || [];
      arr.push(e);
      byName.set(e.name, arr);
    }

    // Find duplicates — keep newest, delete rest
    const toDelete: string[] = [];
    for (const [, group] of byName) {
      if (group.length <= 1) continue;
      group.sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime());
      for (let i = 1; i < group.length; i++) {
        toDelete.push(group[i].id);
      }
    }

    if (toDelete.length === 0) {
      console.log(`${source.name}: ${ents.length} entities — no duplicates`);
      continue;
    }

    console.log(`${source.name}: ${ents.length} entities, deleting ${toDelete.length} duplicates (keeping ${ents.length - toDelete.length})`);

    // Batch in chunks of 50 to avoid query size issues
    for (let i = 0; i < toDelete.length; i += 50) {
      const batch = toDelete.slice(i, i + 50);
      await safeDeleteByEntityIds(batch);
    }

    console.log(`  ✓ Cleaned`);
  }

  // Verify
  console.log('\n--- Verification ---');
  for (const source of allSources) {
    const ents = await db.select({ id: entities.id, name: entities.name })
      .from(entities).where(eq(entities.sourceId, source.id));
    const unique = new Set(ents.map(e => e.name));
    console.log(`${source.name}: ${ents.length} entities (${unique.size} unique names)`);
  }

  process.exit(0);
}

main().catch(e => { console.error(e); process.exit(1); });
