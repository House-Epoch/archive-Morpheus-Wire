// Read-only: prints the last n stored chat entries of a project in local dev mode (start-studio.ps1 -Dev), tool calls and
// results clipped. It never sends anything; the page is the only driver.
// node handoff/scripts/dev-peek.mjs <project> [n=6] [clip=600]
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const [project, n = '6', clipAt = '600'] = process.argv.slice(2);
if (!project) { console.error('usage: dev-peek.mjs <project> [n] [clip]'); process.exit(1); }
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const file = path.join(root, process.env.FILE_DIR || '.data-loop', 'chats', 'dev-no-auth', project + '.jsonl');
const clip = s => (s.length > Number(clipAt) ? s.slice(0, Number(clipAt)) + ' …' : s);
const entries = readFileSync(file, 'utf8').trim().split('\n').filter(Boolean).map(l => JSON.parse(l));
for (const e of entries.slice(-Number(n))) {
  const body = typeof e.content === 'string' ? e.content : JSON.stringify(e.content ?? '');
  const calls = e.tool_calls ? ' CALLS ' + e.tool_calls.map(c => `${c.function?.name ?? c.name}(${clip(String(c.function?.arguments ?? c.args ?? ''))})`).join(' ') : '';
  console.log(`[${e.role}${e.notice ? ' notice' : ''}]${calls} ${clip(body)}`);
}
