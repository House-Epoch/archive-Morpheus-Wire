// One chat turn the way the page sends it: files go to /attachments first, then the chat gets their ids.
// node --env-file=.env handoff/scripts/try-turn.mjs new "<project name>"            (prints the new project id)
// node --env-file=.env handoff/scripts/try-turn.mjs <project> "<message>" [--file <path>]...
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { API, api, chat, signIn } from './_studio.mjs';

const TYPES = { '.pdf': 'application/pdf', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp' };
const args = process.argv.slice(2);
const token = await signIn();
if (args[0] === 'new') {
  const made = await api(token, '/projects', { method: 'POST', body: { name: args[1] || 'Loop - try-turn' } });
  console.log('PROJECT', made.project_id);
  process.exit(0);
}
const [project, text = ''] = args;
const files = [];
for (let i = 2; i < args.length; i++) if (args[i] === '--file') files.push(args[++i]);
if (!project) { console.error('usage: try-turn.mjs <project> "<message>" [--file <path>]...'); process.exit(1); }
const ids = [];
for (const file of files) {
  const type = TYPES[path.extname(file).toLowerCase()];
  if (!type) { console.error('unsupported file type: ' + file); process.exit(1); }
  const t0 = Date.now();
  const res = await fetch(`${API}/attachments?project=${encodeURIComponent(project)}&name=${encodeURIComponent(path.basename(file))}`,
    { method: 'POST', headers: { Authorization: 'Bearer ' + token, 'Content-Type': type }, body: await readFile(file) });
  const body = await res.json().catch(() => ({}));
  console.log(`upload ${path.basename(file)}: ${res.status} ${Date.now() - t0} ms kind=${body.kind ?? '-'} media=${body.media_id ? 'yes' : 'no'}${body.media_error ? ' media_error=' + body.media_error : ''}${body.error ? ' error=' + body.error : ''}`);
  if (!body.id) process.exit(1);
  ids.push(body.id);
}
const r = await chat(token, { project, text, ...(ids.length ? { files: ids } : {}) });
console.log('status', r.status, 'ms', r.ms);
console.log(r.events.join('\n'));
console.log('--- reply\n' + r.reply);
