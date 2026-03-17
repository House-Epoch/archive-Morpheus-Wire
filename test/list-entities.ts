import 'dotenv/config';
import { db } from '../src/db/index.js';
import { entities, sources } from '../src/db/schema.js';
import { eq } from 'drizzle-orm';

async function main() {
  const srcs = await db.select({ id: sources.id, name: sources.name }).from(sources);
  for (const s of srcs) {
    const ents = await db.select({ name: entities.name, entityType: entities.entityType, confidence: entities.confidence, mentionCount: entities.mentionCount })
      .from(entities).where(eq(entities.sourceId, s.id));
    console.log(`\n${s.name} (${ents.length} entities):`);
    ents.sort((a, b) => a.name.localeCompare(b.name));
    ents.forEach(e => console.log(`  ${e.entityType.padEnd(10)} conf=${String(e.confidence).padEnd(6)} mentions=${String(e.mentionCount).padEnd(4)} ${e.name}`));
  }
  process.exit();
}
main().catch(e => { console.error(e); process.exit(1); });
