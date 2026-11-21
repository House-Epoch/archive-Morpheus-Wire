import 'dotenv/config';
import { db } from '../src/db/index.js';
import { sources, entities, entityFields } from '../src/db/schema.js';
import { desc, eq } from 'drizzle-orm';

// Get most recent source
const [latest] = await db.select().from(sources).orderBy(desc(sources.createdAt)).limit(1);
if (!latest) { console.log('No sources'); process.exit(0); }
console.log('Latest source:', latest.id, latest.originalName, latest.createdAt);

// Get entities for that source
const ents = await db.select().from(entities).where(eq(entities.sourceId, latest.id));
console.log(`\nEntities (${ents.length}):`);
for (const e of ents) {
  console.log(`  ${e.name} [${e.entityType}] conf=${e.confidence} noise=${e.isNoise}`);
  
  // Check fields
  const fields = await db.select().from(entityFields).where(eq(entityFields.entityId, e.id));
  if (fields.length > 0) {
    console.log(`    Fields: ${fields.map(f => f.fieldName).join(', ')}`);
  } else {
    console.log(`    Fields: (none)`);
  }
}
process.exit(0);
