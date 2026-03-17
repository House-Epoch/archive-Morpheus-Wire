import 'dotenv/config';
import { db } from '../src/db/index.js';
import { entities } from '../src/db/schema.js';
import { eq } from 'drizzle-orm';

async function main() {
  const SOURCE_ID = 'cb4bf125-976f-4935-95ce-05bed03db050';

  const all = await db
    .select({ id: entities.id, name: entities.name, entityType: entities.entityType, isNoise: entities.isNoise })
    .from(entities)
    .where(eq(entities.sourceId, SOURCE_ID));

  console.log('All entities for Inter-Knotted:\n');
  for (const e of all) {
    console.log(`  [${e.isNoise ? 'NOISE' : 'ACTIVE'}] ${e.entityType.padEnd(10)} ${e.name}`);
  }
  process.exit(0);
}

main();
