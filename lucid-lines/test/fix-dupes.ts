import 'dotenv/config';
import { db } from '../src/db/index.js';
import {
  entities,
  entityFields,
  entityEvidence,
  entityAliases,
  entityRelationships,
  entityFactions,
  entityGlyphs,
  entityImages,
  narrativeThreads,
  threadPoints,
  sources,
  points,
} from '../src/db/schema.js';
import { eq, inArray, or } from 'drizzle-orm';
import { parseScriptAuto } from '../src/context_engine/index.js';
import { stageThreading } from '../src/jobs/bootstrap.js';
import { PipelineLogger } from '../src/lib/pipeline-logger.js';

const PITCH_SOURCE_ID = '0954bd94-c9ce-411f-833d-31e7dddcc1c9';
const INTER_KNOTTED_SOURCE_ID = '609d0069-e656-46be-8c69-767e1c3be658';

async function main() {
  // ─── PART 1a: Pitch — deduplicate entities ────────────────────────────────
  console.log('\n=== PITCH SOURCE: Entity Deduplication ===');

  const pitchEntitiesBefore = await db.select().from(entities).where(eq(entities.sourceId, PITCH_SOURCE_ID));
  console.log(`Before: ${pitchEntitiesBefore.length} entities`);

  const entityByName = new Map<string, typeof pitchEntitiesBefore>();
  for (const e of pitchEntitiesBefore) {
    if (!entityByName.has(e.name)) entityByName.set(e.name, []);
    entityByName.get(e.name)!.push(e);
  }

  const entityIdsToDelete: string[] = [];
  for (const [name, group] of entityByName) {
    if (group.length > 1) {
      group.sort((a, b) => a.createdAt.getTime() - b.createdAt.getTime());
      const dupes = group.slice(1);
      console.log(`  "${name}": keeping ${group[0].id.slice(0, 8)}, deleting ${dupes.length} dupe(s)`);
      entityIdsToDelete.push(...dupes.map((e) => e.id));
    }
  }

  if (entityIdsToDelete.length > 0) {
    await db.delete(entityFields).where(inArray(entityFields.entityId, entityIdsToDelete));
    await db.delete(entityEvidence).where(inArray(entityEvidence.entityId, entityIdsToDelete));
    await db.delete(entityAliases).where(inArray(entityAliases.entityId, entityIdsToDelete));
    await db.delete(entityGlyphs).where(inArray(entityGlyphs.entityId, entityIdsToDelete));
    await db.delete(entityImages).where(inArray(entityImages.entityId, entityIdsToDelete));
    await db.delete(entityFactions).where(
      or(
        inArray(entityFactions.entityId, entityIdsToDelete),
        inArray(entityFactions.factionId, entityIdsToDelete),
      ),
    );
    await db.delete(entityRelationships).where(
      or(
        inArray(entityRelationships.sourceEntityId, entityIdsToDelete),
        inArray(entityRelationships.targetEntityId, entityIdsToDelete),
      ),
    );
    await db.delete(entities).where(inArray(entities.id, entityIdsToDelete));
    console.log(`Deleted ${entityIdsToDelete.length} duplicate entities`);
  } else {
    console.log('No duplicate entities found');
  }

  const pitchEntitiesAfter = await db.select().from(entities).where(eq(entities.sourceId, PITCH_SOURCE_ID));
  console.log(`After: ${pitchEntitiesAfter.length} entities`);

  // ─── PART 1b: Pitch — deduplicate narrative threads ──────────────────────
  console.log('\n=== PITCH SOURCE: Thread Deduplication ===');

  const pitchThreadsBefore = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, PITCH_SOURCE_ID));
  console.log(`Before: ${pitchThreadsBefore.length} threads`);

  const threadByName = new Map<string, typeof pitchThreadsBefore>();
  for (const t of pitchThreadsBefore) {
    if (!threadByName.has(t.name)) threadByName.set(t.name, []);
    threadByName.get(t.name)!.push(t);
  }

  const threadIdsToDelete: string[] = [];
  for (const [name, group] of threadByName) {
    if (group.length > 1) {
      console.log(`  "${name}": keeping first, deleting ${group.length - 1} dupe(s)`);
      threadIdsToDelete.push(...group.slice(1).map((t) => t.id));
    }
  }

  if (threadIdsToDelete.length > 0) {
    await db.delete(threadPoints).where(inArray(threadPoints.threadId, threadIdsToDelete));
    await db.delete(narrativeThreads).where(inArray(narrativeThreads.id, threadIdsToDelete));
    console.log(`Deleted ${threadIdsToDelete.length} duplicate threads`);
  } else {
    console.log('No duplicate threads found');
  }

  const pitchThreadsAfter = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, PITCH_SOURCE_ID));
  console.log(`After: ${pitchThreadsAfter.length} threads`);

  // ─── PART 2a: inter-knotted.txt — fix entity types ───────────────────────
  console.log('\n=== INTER-KNOTTED SOURCE: Fix Entity Types ===');

  const locationsToFix = ['Earth', 'Japan', 'Niagara', 'Alsire', 'Topia', 'Aqua'];
  const interEntities = await db.select().from(entities).where(eq(entities.sourceId, INTER_KNOTTED_SOURCE_ID));
  console.log(`Total entities: ${interEntities.length}`);

  for (const name of locationsToFix) {
    const matches = interEntities.filter((e) => e.name === name);
    if (matches.length === 0) {
      console.log(`  "${name}" — not found`);
      continue;
    }
    for (const e of matches) {
      if (e.entityType !== 'location') {
        await db.update(entities).set({ entityType: 'location' }).where(eq(entities.id, e.id));
        console.log(`  "${name}": ${e.entityType} → location`);
      } else {
        console.log(`  "${name}": already location`);
      }
    }
  }

  // ─── PART 2b: inter-knotted.txt — wipe threads ───────────────────────────
  console.log('\n=== INTER-KNOTTED SOURCE: Wipe Threads ===');

  const interThreadsBefore = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, INTER_KNOTTED_SOURCE_ID));
  console.log(`Wiping ${interThreadsBefore.length} threads...`);

  if (interThreadsBefore.length > 0) {
    const ids = interThreadsBefore.map((t) => t.id);
    await db.delete(threadPoints).where(inArray(threadPoints.threadId, ids));
    await db.delete(narrativeThreads).where(inArray(narrativeThreads.id, ids));
    console.log('Threads wiped');
  }

  // ─── PART 2c: inter-knotted.txt — re-run threading directly ─────────────
  console.log('\n=== INTER-KNOTTED SOURCE: Re-run Threading ===');

  // Load source rawText and parse scenes
  const [source] = await db.select().from(sources).where(eq(sources.id, INTER_KNOTTED_SOURCE_ID)).limit(1);
  if (!source?.rawText) throw new Error('inter-knotted source has no rawText');

  const [, scenes] = parseScriptAuto(source.rawText);
  console.log(`Parsed ${scenes.length} scenes`);

  // Load entities as EntityDbRecord-compatible objects
  const freshInterEntities = await db.select().from(entities).where(eq(entities.sourceId, INTER_KNOTTED_SOURCE_ID));
  const entityRecords = freshInterEntities.map((e) => ({
    id: e.id,
    name: e.name,
    entityType: e.entityType as string,
  }));
  console.log(`Loaded ${entityRecords.length} entities`);

  // Load points as PointDbRecord-compatible objects
  const dbPoints = await db.select().from(points).where(eq(points.sourceId, INTER_KNOTTED_SOURCE_ID));
  const pointRecords = dbPoints.map((p) => ({
    id: p.id,
    pointClass: p.pointClass as 'coarse' | 'grain',
    pointType: p.pointType,
    title: p.title,
    ordinal: p.ordinal,
    parentId: p.parentId,
    grainLevel: p.grainLevel,
    prose: p.prose,
  }));
  console.log(`Loaded ${pointRecords.length} points`);

  const logger = new PipelineLogger('fix-dupes-script');
  await stageThreading(INTER_KNOTTED_SOURCE_ID, scenes, entityRecords, pointRecords, logger);
  await logger.flush();

  const interThreadsAfter = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, INTER_KNOTTED_SOURCE_ID));
  console.log(`Threads after re-run: ${interThreadsAfter.length}`);
  for (const t of interThreadsAfter) {
    const tps = await db.select().from(threadPoints).where(eq(threadPoints.threadId, t.id));
    console.log(`  "${t.name}" — ${tps.length} thread points`);
  }

  process.exit(0);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
