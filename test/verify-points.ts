import 'dotenv/config';
import { db } from '../src/db/index.js';
import {
  points,
  sources,
  entities,
  pointCharacters,
  narrativeThreads,
  threadPoints,
} from '../src/db/schema.js';
import { eq, and, sql } from 'drizzle-orm';

async function main() {
  console.log('=== Point Hierarchy Diagnostic ===\n');

  const srcs = await db.select().from(sources);
  console.log(`Total sources in DB: ${srcs.length}\n`);

  if (srcs.length === 0) {
    console.log('No sources found. DB may be empty.');
    process.exit(0);
  }

  for (const s of srcs) {
    console.log(`\n${'─'.repeat(60)}`);
    console.log(`SOURCE: ${s.name} (${s.id})`);
    console.log(`${'─'.repeat(60)}`);

    const allPoints = await db.select().from(points).where(eq(points.sourceId, s.id));

    // --- Point counts by class ---
    const coarsePoints = allPoints.filter(p => p.pointClass === 'coarse');
    const grainPoints  = allPoints.filter(p => p.pointClass === 'grain');
    console.log(`\n[Point Counts]`);
    console.log(`  Total points : ${allPoints.length}`);
    console.log(`  Coarse (CP)  : ${coarsePoints.length}`);
    console.log(`  Grain  (GP)  : ${grainPoints.length}`);

    // Coarse level breakdown
    const cp3 = coarsePoints.filter(p => p.coarseLevel === 3);
    const cp2 = coarsePoints.filter(p => p.coarseLevel === 2);
    const cp1 = coarsePoints.filter(p => p.coarseLevel === 1);
    console.log(`    CP3 (series/feature/book)    : ${cp3.length}`);
    console.log(`    CP2 (season/act/chapter)     : ${cp2.length}`);
    console.log(`    CP1 (episode/sequence/panel) : ${cp1.length}`);

    // Grain level breakdown
    const g1 = grainPoints.filter(p => p.grainLevel === 1); // scenes
    const g2 = grainPoints.filter(p => p.grainLevel === 2); // beats
    const g3 = grainPoints.filter(p => p.grainLevel === 3); // frames
    console.log(`    G1 (scenes) : ${g1.length}`);
    console.log(`    G2 (beats)  : ${g2.length}`);
    console.log(`    G3 (frames) : ${g3.length}`);

    // --- G2 Beat prose check ---
    console.log(`\n[G2 Beat Prose Content]`);
    const g2WithProse    = g2.filter(p => p.prose && p.prose.trim().length > 0);
    const g2WithoutProse = g2.filter(p => !p.prose || p.prose.trim().length === 0);
    console.log(`  G2 beats with prose    : ${g2WithProse.length}`);
    console.log(`  G2 beats without prose : ${g2WithoutProse.length}`);

    // --- G2 pointCharacters check ---
    console.log(`\n[G2 Beat → Character Links]`);
    if (g2.length > 0) {
      const g2Ids = g2.map(p => p.id);
      let totalPcLinks = 0;
      let beatsWithChars = 0;
      // Batch check: query all pointCharacters for this source's G2 beats
      const pcRows = await db
        .select()
        .from(pointCharacters)
        .where(sql`${pointCharacters.pointId} = ANY(ARRAY[${sql.join(g2Ids.map(id => sql`${id}::uuid`), sql`, `)}])`);
      const pcByPoint = new Map<string, typeof pcRows>();
      for (const pc of pcRows) {
        if (!pcByPoint.has(pc.pointId)) pcByPoint.set(pc.pointId, []);
        pcByPoint.get(pc.pointId)!.push(pc);
      }
      for (const id of g2Ids) {
        const links = pcByPoint.get(id) ?? [];
        if (links.length > 0) beatsWithChars++;
        totalPcLinks += links.length;
      }
      console.log(`  G2 beats with ≥1 character link : ${beatsWithChars} / ${g2.length}`);
      console.log(`  Total pointCharacters rows      : ${totalPcLinks}`);
    } else {
      console.log('  No G2 beats to check.');
    }

    // --- Thread data ---
    console.log(`\n[Narrative Threads]`);
    const threads = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, s.id));
    console.log(`  Threads : ${threads.length}`);

    let totalTpRows = 0;
    let tpWithDecimalPosition = 0;
    for (const t of threads) {
      const tps = await db.select().from(threadPoints).where(eq(threadPoints.threadId, t.id));
      totalTpRows += tps.length;
      // position is integer in schema, but check actual values for any fractional storage
      const decimalPositions = tps.filter(tp => tp.position !== null && !Number.isInteger(tp.position));
      tpWithDecimalPosition += decimalPositions.length;
      console.log(`    "${t.name}" (${t.threadType ?? 'no-type'}) — ${tps.length} thread_points`);
      if (tps.length > 0) {
        const sample = tps.slice(0, 3).map(tp => `pos=${tp.position} int=${tp.intensity?.toFixed(2)}`);
        console.log(`      sample: ${sample.join(' | ')}`);
      }
    }
    console.log(`  Total thread_points rows       : ${totalTpRows}`);
    console.log(`  thread_points w/ decimal pos   : ${tpWithDecimalPosition}`);

    // --- First 3 G2 beats preview ---
    console.log(`\n[First 3 G2 Beats Preview]`);
    if (g2.length === 0) {
      console.log('  (none)');
    } else {
      const sample = g2
        .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
        .slice(0, 3);
      for (const beat of sample) {
        const prosePreview = beat.prose ? beat.prose.slice(0, 100).replace(/\n/g, ' ') : '(no prose)';
        const proseLen     = beat.prose?.length ?? 0;
        console.log(`  Beat ord=${beat.ordinal ?? '?'} | breadcrumb="${beat.breadcrumb ?? '—'}"`);
        console.log(`    title   : ${beat.title ?? '(none)'}`);
        console.log(`    prose   : "${prosePreview}${proseLen > 100 ? '…' : ''}"`);
        console.log(`    prose len: ${proseLen} chars`);
      }
    }
  }

  console.log(`\n${'═'.repeat(60)}`);
  console.log('Diagnostic complete.');
  process.exit(0);
}

main().catch(err => {
  console.error('Error:', err);
  process.exit(1);
});
