import 'dotenv/config';
import { db } from '../src/db/index.js';
import { points, sources, entities, narrativeThreads, threadPoints } from '../src/db/schema.js';
import { eq } from 'drizzle-orm';

async function main() {
  const srcs = await db.select().from(sources).limit(5);
  console.log('Sources:', srcs.map(s => ({ id: s.id, name: s.name })));

  for (const s of srcs) {
    const pts = await db.select().from(points).where(eq(points.sourceId, s.id));
    const ents = await db.select().from(entities).where(eq(entities.sourceId, s.id));
    const threads = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, s.id));

    const coarse = pts.filter(p => p.pointClass === 'coarse');
    const grain = pts.filter(p => p.pointClass === 'grain');

    console.log('\nSource:', s.name);
    console.log('  Points:', pts.length, '(coarse:', coarse.length, 'grain:', grain.length, ')');
    coarse.forEach(p => console.log('    Coarse:', { level: p.coarseLevel, title: p.title, parentId: p.parentId, id: p.id }));
    grain.forEach(p => console.log('    Grain:', { level: p.grainLevel, title: p.title?.slice(0, 50), parentId: p.parentId }));
    console.log('  Entities:', ents.length);
    console.log('  Threads:', threads.length);

    for (const t of threads) {
      const tps = await db.select().from(threadPoints).where(eq(threadPoints.threadId, t.id));
      console.log('    Thread:', t.name, '- points:', tps.length, tps.map(tp => ({ pos: tp.position, intensity: tp.intensity })));
    }
  }
  process.exit();
}
main();
