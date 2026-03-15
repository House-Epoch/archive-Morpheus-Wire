import 'dotenv/config';
import { db } from '../src/db/index.js';
import {
  sources, projects, points, pointCharacters, pointGlyphs,
  frameComponents, narrativeThreads, threadPoints, entities,
} from '../src/db/schema.js';
import { eq, inArray } from 'drizzle-orm';
import { PipelineLogger } from '../src/lib/pipeline-logger.js';
import { stageIngest, stageExtractPoints, stageThreading } from '../src/jobs/bootstrap.js';

async function main() {
  const allSources = await db.select().from(sources);
  console.log(`Found ${allSources.length} sources\n`);

  for (const source of allSources) {
    if (!source.rawText) {
      console.log(`Skipping "${source.name}" — no rawText`);
      continue;
    }

    console.log(`\n${'='.repeat(60)}`);
    console.log(`RE-RUNNING: ${source.name} (${source.id})`);
    console.log(`${'='.repeat(60)}`);

    const logger = new PipelineLogger('rerun-manual');

    // 1. Wipe existing points + related records
    const existingPoints = await db.select({ id: points.id }).from(points).where(eq(points.sourceId, source.id));
    if (existingPoints.length > 0) {
      const pointIds = existingPoints.map(p => p.id);
      await db.delete(pointCharacters).where(inArray(pointCharacters.pointId, pointIds));
      await db.delete(pointGlyphs).where(inArray(pointGlyphs.pointId, pointIds));
      await db.delete(frameComponents).where(inArray(frameComponents.framePointId, pointIds));
      await db.delete(points).where(eq(points.sourceId, source.id));
      console.log(`  ✓ Wiped ${pointIds.length} old points`);
    }

    // 2. Wipe existing threads
    const existingThreads = await db.select({ id: narrativeThreads.id }).from(narrativeThreads).where(eq(narrativeThreads.sourceId, source.id));
    if (existingThreads.length > 0) {
      const threadIds = existingThreads.map(t => t.id);
      await db.delete(threadPoints).where(inArray(threadPoints.threadId, threadIds));
      await db.delete(narrativeThreads).where(eq(narrativeThreads.sourceId, source.id));
      console.log(`  ✓ Wiped ${existingThreads.length} old threads`);
    }

    // 3. Re-ingest (parse scenes)
    console.log(`  → Ingesting...`);
    const { scenes } = await stageIngest(source.id, logger);
    console.log(`  ✓ Parsed ${scenes.length} scenes`);

    if (scenes.length === 0) {
      console.log(`  ⚠ No scenes — skipping`);
      continue;
    }

    // 4. Load entities
    const entityRecords = await db
      .select({ id: entities.id, name: entities.name, entityType: entities.entityType })
      .from(entities)
      .where(eq(entities.sourceId, source.id));
    console.log(`  → ${entityRecords.length} entities loaded`);

    // 5. Extract points (G1 scenes + G2 beats + G3 frames)
    console.log(`  → Extracting points...`);
    const pointRecords = await stageExtractPoints(source.id, scenes, entityRecords, logger);
    const g1 = pointRecords.filter(p => p.pointType === 'scene').length;
    const g2 = pointRecords.filter(p => p.pointType === 'beat').length;
    const g3 = pointRecords.filter(p => p.pointType === 'frame').length;
    console.log(`  ✓ Points: ${pointRecords.length} total (G1=${g1}, G2=${g2}, G3=${g3})`);

    // 6. Build threads with beat-level data
    console.log(`  → Building threads...`);
    await stageThreading(source.id, scenes, entityRecords, pointRecords, logger);
    const newThreads = await db.select({ id: narrativeThreads.id }).from(narrativeThreads).where(eq(narrativeThreads.sourceId, source.id));
    let totalTp = 0;
    let decimalTp = 0;
    for (const t of newThreads) {
      const tps = await db.select().from(threadPoints).where(eq(threadPoints.threadId, t.id));
      totalTp += tps.length;
      decimalTp += tps.filter(tp => tp.position !== null && tp.position % 1 !== 0).length;
    }
    console.log(`  ✓ Threads: ${newThreads.length}, thread_points: ${totalTp} (${decimalTp} beat-level)`);

    console.log(`  ✅ Done!`);
  }

  process.exit(0);
}

main().catch(err => { console.error(err); process.exit(1); });
