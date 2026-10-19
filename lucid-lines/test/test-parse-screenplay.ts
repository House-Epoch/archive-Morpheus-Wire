import 'dotenv/config';
import { db } from '../src/db/index.js';
import { sources } from '../src/db/schema.js';
import { desc, eq } from 'drizzle-orm';
import { normalizeSourceText } from '../src/context_engine/extraction/script-linter.js';
import { parseScriptAuto } from '../src/context_engine/extraction/scene-parser.js';

const [latest] = await db.select().from(sources).orderBy(desc(sources.createdAt)).limit(1);
if (!latest?.rawText) { console.log('No source text'); process.exit(0); }
console.log('Source text length:', latest.rawText.length);

const { text: normalized } = normalizeSourceText(latest.rawText);
const [format, scenes] = parseScriptAuto(normalized);
console.log('Format:', format);
console.log('Scene count:', scenes.length);
for (const s of scenes.slice(0, 5)) {
  console.log(`  Scene ${s.scene_number}: ${s.scene_heading} | chars: ${s.characters_present.join(', ')}`);
}
process.exit(0);
