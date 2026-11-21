import 'dotenv/config';
import { db } from '../src/db/index.js';
import { points, sources } from '../src/db/schema.js';
import { eq } from 'drizzle-orm';

async function main() {
  const allSources = await db.select({ id: sources.id, name: sources.name }).from(sources);
  for (const s of allSources) {
    const pts = await db.select({
      id: points.id,
      title: points.title,
      ordinal: points.ordinal,
      pointClass: points.pointClass,
      grainLevel: points.grainLevel,
      coarseLevel: points.coarseLevel,
      parentId: points.parentId,
    }).from(points).where(eq(points.sourceId, s.id));

    const g1 = pts.filter(p => p.grainLevel === 1);
    const coarse = pts.filter(p => p.pointClass === 'coarse');
    console.log(`Source: ${s.name} — ${pts.length} total, ${coarse.length} coarse, ${g1.length} G1 scenes`);

    // Check for duplicate G1 titles
    const titles = g1.map(p => p.title);
    const uniqueTitles = new Set(titles);
    if (titles.length > uniqueTitles.size) {
      console.log(`  ⚠ DUPLICATES: ${titles.length} scenes but ${uniqueTitles.size} unique`);
      const groups: Record<string, number> = {};
      for (const t of titles) { groups[t ?? '?'] = (groups[t ?? '?'] || 0) + 1; }
      for (const [t, c] of Object.entries(groups)) {
        if (c > 1) console.log(`    ${c}x: ${t}`);
      }
    }

    // Check multiple CP3 points
    if (coarse.length > 1) {
      console.log(`  ⚠ Multiple coarse points:`);
      coarse.forEach(c => console.log(`    CL${c.coarseLevel}: ${c.title} (${c.id})`));
    }

    // Show parentId distribution for G1
    const parentIds = new Set(g1.map(p => p.parentId));
    console.log(`  G1 scenes point to ${parentIds.size} parent(s): ${[...parentIds].join(', ')}`);
  }
  process.exit();
}
main().catch(e => { console.error(e); process.exit(1); });
