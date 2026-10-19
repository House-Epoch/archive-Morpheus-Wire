import 'dotenv/config';
import { db } from '../src/db/index.js';
import { entities, sources, points } from '../src/db/schema.js';
import { eq } from 'drizzle-orm';

async function main() {
  const allSources = await db.select({ id: sources.id, name: sources.name }).from(sources);
  for (const s of allSources) {
    const ents = await db.select({ id: entities.id, name: entities.name, entityType: entities.entityType })
      .from(entities).where(eq(entities.sourceId, s.id));
    const pts = await db.select({ id: points.id }).from(points).where(eq(points.sourceId, s.id));

    console.log(`\n${s.name}: ${ents.length} entities, ${pts.length} points`);

    // Check duplicates
    const names = ents.map(e => e.name);
    const unique = new Set(names);
    if (names.length > unique.size) {
      console.log(`  ⚠ DUPES: ${names.length} total, ${unique.size} unique`);
      const counts: Record<string, number> = {};
      names.forEach(n => { counts[n] = (counts[n] || 0) + 1; });
      Object.entries(counts).filter(([, c]) => c > 1).slice(0, 15).forEach(([n, c]) => console.log(`    ${c}x: ${n}`));
    } else {
      console.log('  No duplicates');
    }

    // Show entity types
    const types: Record<string, number> = {};
    ents.forEach(e => { types[e.entityType] = (types[e.entityType] || 0) + 1; });
    console.log('  Types:', Object.entries(types).map(([t, c]) => `${t}=${c}`).join(', '));
  }
  process.exit();
}
main().catch(e => { console.error(e); process.exit(1); });
