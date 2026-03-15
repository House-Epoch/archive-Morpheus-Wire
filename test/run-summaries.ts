/**
 * Manual test: run Grok summarization on all sources with unsummarized points.
 * Usage: npx tsx test/run-summaries.ts
 */
import 'dotenv/config';
import { db } from '../src/db/index.js';
import { points, sources } from '../src/db/schema.js';
import { eq, isNull, and } from 'drizzle-orm';
import { summarizeUnsummarized } from '../src/jobs/aftereffects.js';

async function main() {
  const allSources = await db.select({ id: sources.id, name: sources.name }).from(sources);
  console.log(`Found ${allSources.length} sources\n`);

  for (const source of allSources) {
    const unsummarized = await db
      .select({ id: points.id })
      .from(points)
      .where(and(eq(points.sourceId, source.id), isNull(points.summary)));

    if (unsummarized.length === 0) {
      console.log(`${source.name}: all points have summaries ✓`);
      continue;
    }

    console.log(`${source.name}: ${unsummarized.length} points need summaries — running Grok...`);
    await summarizeUnsummarized(source.id);
    console.log(`${source.name}: done ✓`);
  }

  process.exit(0);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
