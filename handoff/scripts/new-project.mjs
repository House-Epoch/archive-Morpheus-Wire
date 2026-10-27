// Builds a new project from the sample treatment (or another text file) and waits for the graph build to finish.
// node --env-file=.env handoff/scripts/new-project.mjs "Loop 1 - Orchid Gambit - chat" [path/to/story.txt]
// Spends OpenAI budget (the pre-graph build). Prints the project id at the end.
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { api, signIn } from './_studio.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const name = process.argv[2] || `Loop - Orchid Gambit - ${new Date().toISOString().slice(0, 16).replace('T', ' ')}`;
const file = process.argv[3] || path.join(here, '..', 'sample', 'orchids-gambit-treatment.txt');
const text = await readFile(file, 'utf8');
const token = await signIn();
console.log(`Building "${name}" from ${path.basename(file)} (${text.split(/\s+/).filter(Boolean).length} words)`);
const started = await api(token, '/pregraph', { method: 'POST', body: { name, text } });
console.log('build', started.id, 'project', started.project, 'status', started.status);
const t0 = Date.now();
let last = '';
for (;;) {
  await new Promise(r => setTimeout(r, 10000));
  const view = await api(token, '/pregraph/' + encodeURIComponent(started.id)).catch(e => ({ status: 'poll_error: ' + e.message }));
  const line = `${view.status}${view.step ? ' / ' + view.step : ''}${view.done !== undefined ? ' ' + view.done + '/' + (view.total ?? '?') : ''}`;
  if (line !== last) { console.log(`${Math.round((Date.now() - t0) / 1000)}s`, line); last = line; }
  if (/^(done|failed|declined|expired|blocked)/.test(String(view.status))) break;
  if (Date.now() - t0 > 45 * 60 * 1000) { console.log('Still running after 45 min; check the Studio page.'); break; }
}
console.log('PROJECT', started.project);
