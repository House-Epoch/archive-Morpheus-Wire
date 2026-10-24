// Dev-only live harness for the pregraph (never imported by the server). Signs in the dev test account from the
// gitignored .env (values never printed), then either reads a project's graph back from Story Atom or drives a pregraph
// run on a local operator instance. Usage (from the homepage folder):
//   node --env-file=.env studio/pregraph-live.mjs read <project_id>
//   node --env-file=.env studio/pregraph-live.mjs run <file> [--from N --words M] [--name X] [--port 3102]
import { readFileSync } from 'node:fs';
import { createClient } from '@supabase/supabase-js';

const env = process.env;
const HOMEPAGE = (env.STUDIO_HOMEPAGE_ORIGIN || 'https://morpheuswire.io').replace(/\/+$/, '');

export async function signIn() {
  const sb = createClient(env.SUPABASE_URL, env.SUPABASE_PUBLISHABLE_KEY, { auth: { persistSession: false, autoRefreshToken: false } });
  const { data, error } = await sb.auth.signInWithPassword({ email: env.MW_STUDIO_DEV_TEST_EMAIL, password: env.MW_STUDIO_DEV_TEST_PASSWORD });
  if (error) throw new Error('sign-in failed: ' + error.message);
  return data.session.access_token;
}

/** A Story Atom MCP client acting as the signed-in person (same exchange the operator uses). */
export async function storyAtom(jwt) {
  const r = await fetch(HOMEPAGE + '/oauth/session', { method: 'POST', headers: { Authorization: 'Bearer ' + jwt } });
  if (!r.ok) throw new Error('cloud session ' + r.status);
  const token = (await r.json()).access_token;
  let session, seq = 0;
  const rpc = async (method, params) => {
    const res = await fetch(env.STORY_ATOM_ORIGIN.replace(/\/+$/, '') + '/mcp', { method: 'POST', headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json',
      Accept: 'application/json, text/event-stream', 'MCP-Protocol-Version': '2025-06-18', ...(session ? { 'Mcp-Session-Id': session } : {}) },
      body: JSON.stringify({ jsonrpc: '2.0', id: ++seq, method, params }) });
    session = res.headers.get('mcp-session-id') || session;
    const text = await res.text();
    if (!text) return null;
    const json = (res.headers.get('content-type') || '').includes('event-stream')
      ? text.split('\n').filter(l => l.startsWith('data:')).map(l => JSON.parse(l.slice(5))).find(m => 'result' in m || 'error' in m) : JSON.parse(text);
    if (json?.error) throw new Error(json.error.message);
    return json?.result;
  };
  await rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'pregraph-live', version: '0' } });
  await rpc('notifications/initialized', {}).catch(() => {});
  return { call: async (name, args) => (await rpc('tools/call', { name, arguments: args })) };
}

/** Graph read-back: node counts by kind, characters with their parents, validator problems by kind. */
export async function readBack(sa, project) {
  const sc = r => r?.structuredContent ?? {};
  // find caps its list per call; one call per kind keeps every node.
  const KINDS_READ = ['time', 'space', 'genre', 'theme', 'setting', 'era', 'principles', 'tone', 'story_time', 'time_of_day', 'world', 'culture', 'existence',
    'advancements', 'events', 'characters', 'locations', 'props', 'factions', 'narratives', 'information', 'goals', 'conflicts', 'arcs', 'plot', 'perspective',
    'narrator', 'relationships', 'motifs', 'character_interior', 'progression', 'wardrobe', 'action', 'dialogue'];
  const nodes = [];
  for (const kind of KINDS_READ) nodes.push(...(sc(await sa.call('story_atom_find', { project_id: project, kind })).nodes ?? []));
  const byKind = {};
  for (const n of nodes) byKind[n.kind] = (byKind[n.kind] || 0) + 1;
  const chars = [];
  for (const n of nodes.filter(n => n.kind === 'characters')) {
    const d = sc(await sa.call('story_atom_node', { project_id: project, node: n.node ?? n.id }));
    chars.push({ name: d.node?.name, born_from: (d.born_from || []).map(b => b.node) });
  }
  const next = sc(await sa.call('story_atom_next', { project_id: project }));
  const problems = {};
  for (const p of next.validation?.problems ?? []) problems[p.kind] = (problems[p.kind] || 0) + 1;
  return { project, stage: next.stage, done: next.done === true, nodes: nodes.length, by_kind: byKind, characters: chars, problems };
}

async function main() {
  const [mode, arg, ...rest] = process.argv.slice(2);
  const opt = k => { const i = rest.indexOf('--' + k); return i >= 0 ? rest[i + 1] : undefined; };
  const jwt = await signIn();
  if (mode === 'read') { console.log(JSON.stringify(await readBack(await storyAtom(jwt), arg), null, 1)); return; }
  if (mode === 'raw') { const sa = await storyAtom(jwt); console.log(JSON.stringify((await sa.call(arg, JSON.parse(rest[0] || '{}')))?.structuredContent ?? null, null, 1)); return; }
  if (mode === 'resume') return;
  if (mode !== 'run') throw new Error('mode: read | raw | run | resume');
  const port = opt('port') || '3102', base = `http://localhost:${port}/studio-api`;
  let text = readFileSync(arg, 'utf8');
  if (opt('words')) { const w = text.split(/\s+/).filter(Boolean); const from = Number(opt('from') || 0); text = w.slice(from, from + Number(opt('words'))).join(' '); }
  const h = { Authorization: 'Bearer ' + jwt, 'Content-Type': 'application/json' };
  const post = async (p, b) => { const r = await fetch(base + p, { method: 'POST', headers: h, body: JSON.stringify(b ?? {}) }); const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(p + ' ' + r.status + ' ' + JSON.stringify(j).slice(0, 300)); return j; };
  const name = opt('name') || 'pg slice ' + new Date().toISOString().slice(11, 16).replace(':', '');
  const started = await post('/pregraph', { name, text });
  console.log('started', JSON.stringify(started).slice(0, 400));
  const id = started.id ?? started.run ?? started.pregraph_id;
  if (started.status === 'awaiting_approval') console.log('approve', JSON.stringify(await post(`/pregraph/${id}/approve`)).slice(0, 300));
  const t0 = Date.now();
  for (;;) {
    await new Promise(r => setTimeout(r, 10000));
    const s = await (await fetch(`${base}/pregraph/${id}`, { headers: h })).json();
    const last = (s.events || []).slice(-1)[0];
    console.log(Math.round((Date.now() - t0) / 1000) + 's', s.status, JSON.stringify(last ?? {}).slice(0, 240));
    if (!['running', 'queued', 'waiting', 'starting', 'pending', 'awaiting_approval'].includes(s.status) || Date.now() - t0 > 3600e3) {
      console.log('final', JSON.stringify({ ...s, events: undefined }).slice(0, 1500));
      if (s.project) console.log(JSON.stringify(await readBack(await storyAtom(jwt), s.project), null, 1));
      return;
    }
  }
}
if (import.meta.url === `file:///${process.argv[1].replace(/\\/g, '/')}` || process.argv[1]?.endsWith('pregraph-live.mjs')) main().catch(e => { console.error('error:', e.message); process.exit(1); });

// resume: run the pregraph in-process on an existing project as the dev test person (no operator needed).
//   node --env-file=.env studio/pregraph-live.mjs resume <project_id>
if (process.argv[2] === 'resume') (async () => {
  const { runPregraph, CONFIG } = await import('./pregraph.mjs');
  const { answersLogFor } = await import('./answers-log.mjs');
  const { appendFileSync, mkdirSync } = await import('node:fs');
  mkdirSync('logs/pg', { recursive: true });
  const project = process.argv[3], stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const file = `logs/pg/${stamp}_resume-${project}.jsonl`;
  const sa = await storyAtom(await signIn());
  const r = await runPregraph({ client: sa, project, config: { ...CONFIG, answersLog: answersLogFor(file.replace(/\.jsonl$/, '.answers.jsonl'), project) }, report: e => { console.log('event', JSON.stringify(e).slice(0, 300)); appendFileSync(file, JSON.stringify({ event: e }) + '\n'); },
    record: async e => { appendFileSync(file, JSON.stringify({ cost: { ...e, metrics: undefined } }) + '\n'); } });
  console.log('result', JSON.stringify({ ...r, problems: r.problems?.slice(0, 10) }));
  console.log(JSON.stringify(await readBack(sa, project)));
  console.log('log', file);
})().catch(e => { console.error('error:', e.message); process.exit(1); });
