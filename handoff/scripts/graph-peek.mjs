// Lists the characters, locations and props a project's story graph holds (read-only, through the Studio API).
// node --env-file=.env handoff/scripts/graph-peek.mjs <project>
import { api, signIn } from './_studio.mjs';

const project = process.argv[2];
if (!project) { console.error('usage: graph-peek.mjs <project>'); process.exit(1); }
const token = await signIn();
for (const kind of ['characters', 'locations', 'props']) {
  const r = await api(token, '/call', { method: 'POST', body: { service: 'sa', name: 'story_atom_find', args: { project_id: project, query: '', kind } } });
  const data = r?.structuredContent ?? r;
  const nodes = data?.nodes ?? [];
  console.log(`${kind} (${data?.total ?? nodes.length}): ${nodes.map(n => n.name ?? n.node).join(', ') || '-'}`);
}
