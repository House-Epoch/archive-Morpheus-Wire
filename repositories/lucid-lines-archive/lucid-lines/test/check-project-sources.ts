import 'dotenv/config';
import { db } from '../src/db/index.js';
import { projects, sources, entities } from '../src/db/schema.js';
import { eq } from 'drizzle-orm';

async function main() {
  const p = await db.select().from(projects).where(eq(projects.id, '658cb2c5-cdb9-4873-986c-16e0ccb960cb'));
  console.log('Project:', p[0]?.name, p[0]?.id);

  const srcs = await db.select({ id: sources.id, name: sources.name }).from(sources).where(eq(sources.projectId, '658cb2c5-cdb9-4873-986c-16e0ccb960cb'));
  for (const s of srcs) {
    const ents = await db.select({ id: entities.id, name: entities.name, entityType: entities.entityType })
      .from(entities).where(eq(entities.sourceId, s.id));
    console.log(`\nSource: ${s.name} (${s.id}) — ${ents.length} entities`);
    ents.sort((a, b) => a.name.localeCompare(b.name));
    ents.forEach(e => console.log(`  ${e.entityType.padEnd(10)} ${e.name}`));
  }
  process.exit();
}
main().catch(e => { console.error(e); process.exit(1); });
