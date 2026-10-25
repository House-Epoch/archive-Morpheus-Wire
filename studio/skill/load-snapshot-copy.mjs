// EXP-001: write a NEW Story Atom project holding a finished project as it stood at CUTOFF (its Time Graph output).
// Same rollback as snapshot-rollback.mjs; the copy method is the chat lead's sa-copy-owner.mjs (PostgREST upsert of the
// project's rows with project_id substituted, then every row read back and compared). The source project is only read.
// Refuses to run when the target project already exists. Env values are never printed.
// Usage: node --env-file=<storyatom .env> studio/skill/load-snapshot-copy.mjs --name "<new project name>" [--source <id>] [--cutoff <iso>] [--dry]
import { isDeepStrictEqual } from 'node:util';

const a = process.argv.slice(2), opt = k => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : null; };
const SOURCE = opt('--source') || 'project_test_5_run';
const NAME = opt('--name');
const CUTOFF = opt('--cutoff') || '2026-10-24T22:25:42.855Z';
const DRY = a.includes('--dry');
if (!NAME) { console.error('usage: --name "<new project name>" [--source <id>] [--cutoff <iso>] [--dry]'); process.exit(2); }
const cut = Date.parse(CUTOFF);

const KEYS = { sa_projects: ['id'], sa_sources: ['project_id', 'id'], sa_time_points: ['project_id', 'id'], sa_nodes: ['project_id', 'id'],
  sa_edges: ['project_id', 'child_id', 'parent_id'], sa_node_versions: ['project_id', 'node_id', 'version'], sa_workspaces: ['project_id', 'id'] };
const ORDER = Object.keys(KEYS);
const slug = s => String(s ?? '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
const NEW = `project_${slug(NAME) || 'untitled'}`;
if (NEW === SOURCE) throw new Error('new project id equals the source id');

const BASE = String(process.env.SUPABASE_URL ?? '').replace(/\/+$/, ''), KEY = process.env.SUPABASE_SECRET_KEY;
if (!BASE || !KEY) throw new Error('SUPABASE_URL / SUPABASE_SECRET_KEY missing (pass the Story Atom .env)');
const HEAD = { apikey: KEY, Authorization: `Bearer ${KEY}`, Accept: 'application/json' };
const enc = encodeURIComponent;
async function page(table, filter, orderCols) {
  const rows = [];
  for (let off = 0; ; off += 1000) {
    const r = await fetch(`${BASE}/rest/v1/${table}?${filter}&order=${orderCols.map(c => `${c}.asc`).join(',')}&limit=1000&offset=${off}`, { headers: HEAD });
    if (!r.ok) throw new Error(`${table}: HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
    const p = await r.json(); rows.push(...p);
    if (p.length < 1000) break;
  }
  return rows;
}
async function upsert(table, rows) {
  for (let i = 0; i < rows.length; i += 200) {
    const chunk = rows.slice(i, i + 200);
    const q = new URLSearchParams({ on_conflict: KEYS[table].join(','), columns: [...new Set(chunk.flatMap(r => Object.keys(r)))].sort().join(',') });
    const r = await fetch(`${BASE}/rest/v1/${table}?${q}`, { method: 'POST', body: JSON.stringify(chunk),
      headers: { ...HEAD, 'Content-Type': 'application/json', Prefer: 'resolution=merge-duplicates,missing=default,return=minimal' } });
    if (!r.ok) throw new Error(`${table}: upsert HTTP ${r.status} ${(await r.text()).slice(0, 300)}`);
  }
}
const filterOf = (t, id) => (t === 'sa_projects' ? `id=eq.${enc(id)}` : `project_id=eq.${enc(id)}`);
const keyStr = (t, row) => JSON.stringify(KEYS[t].map(c => row[c]));
const norm = v => JSON.parse(JSON.stringify(v), (k, x) => (typeof x === 'string' && /^\d{4}-\d\d-\d\dT[\d:.]+(Z|\+00:00)$/.test(x) ? new Date(x).toISOString() : x));
const before = r => !r.created_at || Date.parse(r.created_at) <= cut;

if (!DRY && (await page('sa_projects', filterOf('sa_projects', NEW), ['id'])).length) throw new Error(`target ${NEW} already exists; refusing to overwrite`);
const src = {};
for (const t of ORDER) src[t] = await page(t, filterOf(t, SOURCE), KEYS[t]);
if (!src.sa_projects[0]) throw new Error(`source ${SOURCE} not found`);

// the rollback: each node at its last version written at or before the cutoff; later nodes, edges, versions and media left out
const latest = new Map();
for (const v of src.sa_node_versions) if (before(v) && (!latest.has(v.node_id) || v.version > latest.get(v.node_id).version)) latest.set(v.node_id, v);
const out = {
  sa_projects: [{ ...src.sa_projects[0], id: NEW, name: NAME, living_stage_completed_at: null, cover_media_id: null }],
  sa_sources: src.sa_sources.filter(before).map(r => ({ ...r, project_id: NEW })),
  sa_time_points: src.sa_time_points.filter(before).map(r => ({ ...r, project_id: NEW, time_of_day: null, media: [], frame_review: {} })),
  sa_nodes: src.sa_nodes.filter(n => latest.has(n.id)).map(n => {
    const v = latest.get(n.id), d = v.data ?? {};
    return { ...n, project_id: NEW, kind: d.kind ?? n.kind, level: d.level ?? n.level, name: d.name ?? n.name, description: d.description ?? null, confidence: d.confidence ?? null,
      fields: d.fields ?? {}, time_points: d.time_points ?? [], version: v.version, updated_at: v.created_at, stale: false, stale_reason: null, stale_from: null, media: [] };
  }),
  sa_edges: src.sa_edges.filter(before).map(r => ({ ...r, project_id: NEW })),
  sa_node_versions: src.sa_node_versions.filter(before).map(r => ({ ...r, project_id: NEW })),
  sa_workspaces: src.sa_workspaces.filter(before).map(r => ({ ...r, project_id: NEW })),
};
const ws = out.sa_workspaces.map(w => w.id);
if (out.sa_projects[0].current_workspace_id && !ws.includes(out.sa_projects[0].current_workspace_id)) out.sa_projects[0].current_workspace_id = null;
console.log(`source ${SOURCE} -> new ${NEW} at cutoff ${CUTOFF}`);
console.log('source rows:', JSON.stringify(Object.fromEntries(ORDER.map(t => [t, src[t].length]))));
console.log('copy rows:  ', JSON.stringify(Object.fromEntries(ORDER.map(t => [t, out[t].length]))));
if (DRY) { console.log('dry run: nothing written'); process.exit(0); }

for (const t of ORDER) { await upsert(t, out[t]); console.log(`wrote ${t}: ${out[t].length}`); }
let bad = 0;
for (const t of ORDER) {
  const got = new Map((await page(t, filterOf(t, NEW), KEYS[t])).map(r => [keyStr(t, r), r]));
  let diff = 0;
  for (const w of out[t]) { const g = got.get(keyStr(t, w)); if (!g || !isDeepStrictEqual(norm(g), norm(w))) diff++; }
  diff += [...got.keys()].filter(k => !out[t].some(w => keyStr(t, w) === k)).length;
  console.log(`verify ${t}: expected ${out[t].length}, read back ${got.size}, differing ${diff}${diff ? '  MISMATCH' : ''}`);
  bad += diff;
}
console.log(bad ? `VERIFY FAILED: ${bad}` : `VERIFY OK: ${NEW} holds ${SOURCE} as of ${CUTOFF}`);
if (bad) process.exit(1);
