// Prints the last stored chat entries of a project, as the page shows them.
// node --env-file=.env handoff/scripts/last-reply.mjs <project> [n]
import { api, signIn } from './_studio.mjs';

const [project, n = '3'] = process.argv.slice(2);
if (!project) { console.error('usage: last-reply.mjs <project> [n]'); process.exit(1); }
const token = await signIn();
const c = await api(token, '/chat?project=' + encodeURIComponent(project));
for (const m of (c.messages ?? []).slice(-Number(n))) console.log(`--- ${m.role}${m.open ? ' (open)' : ''}\n${m.content}`);
