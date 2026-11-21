import 'dotenv/config';
import { db } from '../src/db/index.js';
import {
  sources, points, pointCharacters, pointGlyphs,
  frameComponents, narrativeThreads, threadPoints, entities,
} from '../src/db/schema.js';
import { eq, inArray } from 'drizzle-orm';
import { PipelineLogger } from '../src/lib/pipeline-logger.js';
import { stageIngest, stageExtractPoints, stageThreading } from '../src/jobs/bootstrap.js';

// Structural match for the internal EntityDbRecord / PointDbRecord interfaces
type EntityRec = { id: string; name: string; entityType: string };

async function main() {
  const allSources = await db.select().from(sources);
  console.log('Found ' + allSources.length + ' sources\n');

  const summary: Array<{
    name: string;
    scenes: number;
    points: number;
    g1: number; g2: number; g3: number;
    threads: number;
    threadPoints: number;
  }> = [];

  for (const source of allSources) {
    if (!source.rawText) {
      console.log('Skipping ' + source.name + ' — no rawText');
      continue;
    }

    console.log('\n' + '='.repeat(60));
    console.log('RE-RUNNING: ' + source.name + ' (' + source.id + ')');
    console.log('='.repeat(60));

    const logger = new PipelineLogger('rerun-pipeline-' + source.id.slice(0, 8));

    // 1. Wipe existing points + related records
    const existingPoints = await db.select({ id: points.id }).from(points).where(eq(points.sourceId, source.id));
    if (existingPoints.length > 0) {
      const pointIds = existingPoints.map(p => p.id);
      await db.delete(pointCharacters).where(inArray(pointCharacters.pointId, pointIds));
      await db.delete(pointGlyphs).where(inArray(pointGlyphs.pointId, pointIds));
      await db.delete(frameComponents).where(inArray(frameComponents.framePointId, pointIds));
      await db.delete(points).where(eq(points.sourceId, source.id));
      console.log('  Wiped ' + pointIds.length + ' old points');
    }

    // 2. Wipe existing threads
    const existingThreads = await db.select({ id: narrativeThreads.id }).from(narrativeThreads).where(eq(narrativeThreads.sourceId, source.id));
    if (existingThreads.length > 0) {
      const threadIds = existingThreads.map(t => t.id);
      await db.delete(threadPoints).where(inArray(threadPoints.threadId, threadIds));
      await db.delete(narrativeThreads).where(eq(narrativeThreads.sourceId, source.id));
      console.log('  Wiped ' + existingThreads.length + ' old threads');
    }

    // 3. Re-ingest (NOW includes normalizer pre-processing!)
    console.log('  -> Ingesting (with normalizer)...');
    const { scenes, format } = await stageIngest(source.id, logger);
    console.log('  Done: format=' + format + ', ' + scenes.length + ' scenes');

    if (scenes.length === 0) {
      console.log('  No scenes — skipping');
      continue;
    }

    // 4. Load entities for this source
    const entityRecords: EntityRec[] = await db
      .select({ id: entities.id, name: entities.name, entityType: entities.entityType })
      .from(entities)
      .where(eq(entities.sourceId, source.id));
    console.log('  -> ' + entityRecords.length + ' entities loaded');

    // 5. Extract points (G1 + G2 + G3)
    console.log('  -> Extracting points...');
    const pointRecords = await stageExtractPoints(source.id, scenes, entityRecords as Parameters<typeof stageExtractPoints>[2], logger);
    const g1 = pointRecords.filter(p => p.pointType === 'scene').length;
    const g2 = pointRecords.filter(p => p.pointType === 'beat').length;
    const g3 = pointRecords.filter(p => p.pointType === 'frame').length;
    console.log('  Done: ' + pointRecords.length + ' points (G1=' + g1 + ', G2=' + g2 + ', G3=' + g3 + ')');

    // 6. Build threads
    console.log('  -> Building threads...');
    await stageThreading(source.id, scenes, entityRecords as Parameters<typeof stageThreading>[2], pointRecords, logger);
    const newThreads = await db
      .select({ id: narrativeThreads.id, name: narrativeThreads.name })
      .from(narrativeThreads)
      .where(eq(narrativeThreads.sourceId, source.id));
    let totalTp = 0;
    let decimalTp = 0;
    for (const t of newThreads) {
      const tps = await db.select().from(threadPoints).where(eq(threadPoints.threadId, t.id));
      totalTp += tps.length;
      decimalTp += tps.filter(tp => tp.position !== null && tp.position % 1 !== 0).length;
    }
    console.log('  Done: ' + newThreads.length + ' threads, ' + totalTp + ' thread_points (' + decimalTp + ' beat-level)');
    console.log('  Threads: ' + newThreads.map(t => t.name).join(', '));
    console.log('  COMPLETE');

    summary.push({
      name: source.name,
      scenes: scenes.length,
      points: pointRecords.length,
      g1, g2, g3,
      threads: newThreads.length,
      threadPoints: totalTp,
    });
  }

  console.log('\n' + '='.repeat(60));
  console.log('FINAL SUMMARY');
  console.log('='.repeat(60));
  for (const s of summary) {
    console.log('\n' + s.name);
    console.log('  Scenes  : ' + s.scenes);
    console.log('  Points  : ' + s.points + ' (G1=' + s.g1 + ' G2=' + s.g2 + ' G3=' + s.g3 + ')');
    console.log('  Threads : ' + s.threads + ' (' + s.threadPoints + ' thread_points)');
  }

  process.exit(0);
}

main().catch(err => { console.error(err); process.exit(1); });
