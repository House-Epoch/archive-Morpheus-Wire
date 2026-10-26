// Lists the dev test account's projects (id and name).
// node --env-file=.env handoff/scripts/list-projects.mjs
import { api, signIn } from './_studio.mjs';

const token = await signIn();
const p = await api(token, '/projects');
for (const x of p.projects ?? p) console.log(x.project_id, ' ', x.name ?? '');
