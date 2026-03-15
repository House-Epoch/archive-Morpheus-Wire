import 'dotenv/config';
import { db } from '../src/db/index.js';
import { entities, narrativeThreads, threadPoints, sources } from '../src/db/schema.js';
import { eq } from 'drizzle-orm';

async function main() {
  const allSources = await db.select().from(sources);

  for (const source of allSources) {
    console.log(`\n${'='.repeat(50)}`);
    console.log(`Source: ${source.name} (${source.id})`);

    const ents = await db.select().from(entities).where(eq(entities.sourceId, source.id));
    console.log(`\nEntities (${ents.length}):`);
    ents.forEach(e => console.log(`  ${e.name} (${e.entityType}) mentions=${e.mentionCount}`));

    // Check Lyra-like entities
    const lyraLike = ents.filter(e =>
      e.name.toLowerCase().includes('lyra') ||
      e.name.toLowerCase().includes('lyre') ||
      e.name.toLowerCase().includes('lyron')
    );
    if (lyraLike.length > 0) {
      console.log(`\n  ** Lyra-like: ${lyraLike.map(e => `${e.name}(${e.entityType})`).join(', ')}`);
    } else {
      console.log(`\n  ** NO Lyra-like entities found!`);
    }

    const threads = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, source.id));
    console.log(`\nThreads (${threads.length}):`);
    for (const t of threads) {
      const tps = await db.select().from(threadPoints).where(eq(threadPoints.threadId, t.id));
      console.log(`  ${t.name} — ${tps.length} points`);
    }
  }

  // Now check what the /chronograph API would return
  // The frontend calls GET /sources/:id/chronograph
  // Which returns threadTracks from narrativeThreads + threadPoints
  console.log('\n\n=== CHRONOGRAPH API SIMULATION ===');

  for (const source of allSources) {
    const threads = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, source.id));
    if (threads.length === 0) continue;

    console.log(`\nSource: ${source.name}`);
    for (const t of threads) {
      const tps = await db.select().from(threadPoints).where(eq(threadPoints.threadId, t.id));
      console.log(`  Thread "${t.name}" color=${t.color} — ${tps.length} dataPoints`);
      tps.slice(0, 3).forEach(tp =>
        console.log(`    pos=${tp.position} intensity=${tp.intensity}`)
      );
    }
  }

  process.exit();
}
main();
