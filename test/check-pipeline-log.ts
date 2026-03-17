import 'dotenv/config';
import { db } from '../src/db/index.js';
import { pipelineLogs } from '../src/db/schema.js';
import { desc, eq } from 'drizzle-orm';

const logs = await db.select()
  .from(pipelineLogs)
  .where(eq(pipelineLogs.stage, 'world_context'))
  .orderBy(desc(pipelineLogs.createdAt))
  .limit(10);

for (const l of logs) {
  console.log(`[${l.level}] ${l.stage}: ${l.message}`);
  if (l.metadata) console.log(`  ${JSON.stringify(l.metadata).slice(0, 200)}`);
}
process.exit(0);
