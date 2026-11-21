#!/usr/bin/env node
// STORY ATOM MCP — the core loop. Stdio MCP server (hand-rolled JSON-RPC, no deps). The agent drives itself:
// story_atom_start -> job; story_atom_submit(answer) -> next job ... until done. Server holds ALL state.
// Jobs: P1 point form per ~1000-word window  ->  P2 canon pass per window (graph so far + same window, map to canonical ids).
import { readFileSync, writeFileSync, mkdirSync, existsSync, appendFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { EventEmitter } from 'node:events';
import { pathToFileURL } from 'node:url';
export const bus = new EventEmitter(); bus.setMaxListeners(100);
const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const RUNS = resolve(REPO, 'records/loop');
const TP_WORDS = 25, WIN_TPS = Number(process.env.SA_WIN_TPS || 40);   // 40 x 25 = ~1000 words per window
const J = p => JSON.parse(readFileSync(p, 'utf8')), W = (p, o) => writeFileSync(p, JSON.stringify(o, null, 1));
const SKILL = readFileSync(resolve(REPO, 'skills/story-atom/SKILL.md'), 'utf8');
const KINDS = ['characters','locations','props','dialogue','sound','movement','ambience','wardrobe','camera','character_interior','information','story_time','events'];

function windows(st) { const n = Math.ceil(st.tps.length / WIN_TPS); return Array.from({ length: n }, (_, i) => st.tps.slice(i * WIN_TPS, (i + 1) * WIN_TPS)); }
function jobList(st) { const w = windows(st).length; return [...Array.from({ length: w }, (_, i) => ({ job: 'P1_point', win: i })), ...Array.from({ length: w }, (_, i) => ({ job: 'P2_canon', win: i }))]; }
const text = tps => tps.map(t => `[${t.id}] ${t.text}`).join('\n');

function issue(dir) {
  const st = J(`${dir}/state.json`), jobs = jobList(st);
  if (st.cursor >= jobs.length) return { done: true, run: st.run, graph: `${dir}/graph.json`, calls_log: `${dir}/calls.jsonl` };
  if (st.paused) return { run: st.run, paused: true, instructions: 'The operator paused this run. Wait about 20 seconds, then call story_atom_next with {run}. Do not stop.' };
  const j = jobs[st.cursor], tps = windows(st)[j.win];
  st.issued = Date.now(); W(`${dir}/state.json`, st);
  const notes = st.notes || []; if (notes.length) { st.notes = []; W(`${dir}/state.json`, st); }
  const head = { operator_notes: notes.length ? notes : undefined, run: st.run, job: j.job, job_index: st.cursor + 1, jobs_total: jobs.length, window: j.win + 1, time_points: `${tps[0].id}..${tps.at(-1).id}` };
  if (j.job === 'P1_point') return { ...head,
    instructions: 'Fill FORM 1 (point form) for EVERY time point below. Reply by calling story_atom_submit with {run, answer: {points: {"<T id>": {characters:[...], ...}}}}. Include every time point id, even if empty. Names exactly as written.',
    source: text(tps) };
  const g = J(`${dir}/graph.json`);
  return { ...head,
    instructions: 'CANON PASS. Below is the canonical graph so far and the same source window. Fill FORM 1 again for every time point, but every name must be a canonical id (chr_/loc_/prop_/fac_) from CANON, or a NEW canonical entry you add under "canon". Merge aliases into one id. Fix misses and wrong labels by comparing to the source. Reply via story_atom_submit with {run, answer: {canon: [{id, name, type, aliases}], points: {...}}}.',
    canon: g.canon, source: text(tps) };
}

const slug = s => String(s).toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const PFX = { characters: 'chr_', locations: 'loc_', props: 'prop_' };
function absorb(dir, j, ans) {
  const g = J(`${dir}/graph.json`), st = J(`${dir}/state.json`);
  const want = windows(st)[j.win].map(t => t.id), pts = ans.points || {};
  const missing = want.filter(id => !(id in pts)); if (missing.length) throw new Error('missing time points: ' + missing.join(', '));
  if (j.job === 'P2_canon') for (const c of ans.canon || []) { if (!c.id) continue; const e = g.canon.find(x => x.id === c.id);
    if (e) e.aliases = [...new Set([...(e.aliases || []), ...(c.aliases || [])])]; else g.canon.push({ id: c.id, name: c.name || c.id, type: c.type || null, aliases: c.aliases || [] }); }
  const layer = j.job === 'P1_point' ? 'p1' : 'p2';
  g.finds = g.finds.filter(f => !(f.layer === layer && want.includes(f.tp)));
  for (const tp of want) for (const k of KINDS) for (const it of pts[tp]?.[k] || []) {
    g.finds.push({ layer, tp, kind: k, ...(typeof it === 'string' ? { name: it } : it) });
    if (j.job === 'P1_point' && PFX[k]) { const nm = typeof it === 'string' ? it : it.name; if (!nm) continue;
      const id = PFX[k] + slug(nm); if (!g.canon.find(c => c.id === id)) g.canon.push({ id, name: nm, type: k, aliases: [] }); }
  }
  W(`${dir}/graph.json`, g);
  return { finds: Object.values(pts).reduce((a, p) => a + KINDS.reduce((b, k) => b + (p?.[k]?.length || 0), 0), 0) };
}


const UI_TYPE = { characters: 'L4.characters', locations: 'L4.locations', props: 'L4.props', dialogue: 'L6.dialogue', sound: 'L6.sound', movement: 'L6.movement', ambience: 'L6.ambience', wardrobe: 'L6.wardrobe', camera: 'L6.camera', character_interior: 'L5.character_interior', information: 'L4.information', story_time: 'L2.story_time', events: 'L3.events' };
function publish(dir) {
  const st = J(`${dir}/state.json`), g = J(`${dir}/graph.json`), jobs = jobList(st);
  const pdir = resolve(REPO, 'records/projects', st.run); mkdirSync(`${pdir}/states`, { recursive: true });
  const name = `Story Atom loop · ${st.agent || 'agent'} · job ${Math.min(st.cursor, jobs.length)}/${jobs.length}`, src = readFileSync(st.source, 'utf8');
  W(`${pdir}/project.json`, { id: st.run, name, source: st.source, created: new Date(st.started).toISOString(), chars: src.length, pipeline: 'story_atom_mcp_loop', model_calls: st.cursor });
  if (!existsSync(`${pdir}/source.txt`)) writeFileSync(`${pdir}/source.txt`, src);
  const layer = g.finds.some(f => f.layer === 'p2') ? 'p2' : 'p1', nodes = new Map(), edges = [];
  for (const f of g.finds.filter(f => f.layer === layer)) {
    const label = f.name || f.speaker || f.character || f.cue || f.action || f.fact || f.event || f.lane || f.mood || f.state || f.shot || f.kind;
    const id = f.name && /^(chr|loc|prop|fac)_/.test(f.name) ? f.name : `${f.kind}:${label}`;
    const c = g.canon.find(x => x.id === id);
    if (!nodes.has(id)) nodes.set(id, { id, type: UI_TYPE[f.kind] || f.kind, label: c?.name || label, props: { aliases: c?.aliases || [] } });
    edges.push({ source: id, target: f.tp, kind: 'present_at' });
  }
  const live = { id: `${st.run}_live`, label: `${name} · ${layer === 'p2' ? 'canon' : 'pass 1'}`, stage: 'pregraph', created: new Date().toISOString(), ms: Date.now() - st.started,
    provenance: { model: st.agent, calls: st.cursor, pipeline: 'story_atom_mcp_loop' }, counts: { timepoints: st.tps.length, nodes: nodes.size, edges: edges.length },
    graph: { project: { id: st.run, name, sourceName: st.source }, source: { name: st.source, text: src },
      timepoints: st.tps.map((t, i) => ({ id: t.id, index: i, label: `time point ${i + 1}`, start: i * 100, end: i * 100 + 100 })), nodes: [...nodes.values()], edges } };
  W(`${pdir}/states/${st.run}_live.json`, live);
  bus.emit('update', { run: st.run, project: { id: st.run, name }, job: st.cursor, jobs: jobs.length, paused: !!st.paused, state: live });
}

export function control(a) {
  const dir = `${RUNS}/${a.run}`; if (!a.run || !existsSync(dir)) throw new Error('no such run');
  const st = J(`${dir}/state.json`);
  if (a.action === 'pause') st.paused = true; else if (a.action === 'resume') st.paused = false;
  else if (a.action === 'note') (st.notes ||= []).push(String(a.text || '')); else throw new Error('unknown action');
  W(`${dir}/state.json`, st); appendFileSync(`${dir}/calls.jsonl`, JSON.stringify({ at: new Date().toISOString(), operator: a.action, text: a.text }) + '\n'); publish(dir);
  return { ok: true, paused: !!st.paused, pending_notes: (st.notes || []).length };
}
export function startRun(source_path) { return JSON.parse(call('story_atom_start', { source_path })); }

const tools = [
  { name: 'story_atom_start', description: 'START HERE. Starts a Story Atom run on a source file and returns the first job with its instructions. Then loop: fill the job form, call story_atom_submit, repeat until done:true. Call story_atom_skill once if you have not read the rules.', inputSchema: { type: 'object', properties: { source_path: { type: 'string' } }, required: ['source_path'] } },
  { name: 'story_atom_next', description: 'Re-issue the current job for a run.', inputSchema: { type: 'object', properties: { run: { type: 'string' } }, required: ['run'] } },
  { name: 'story_atom_submit', description: 'Submit the filled form for the current job. Returns the next job, or {done:true}.', inputSchema: { type: 'object', properties: { run: { type: 'string' }, answer: { type: 'object' } }, required: ['run', 'answer'] } },
  { name: 'story_atom_skill', description: 'Return the full story-atom skill (forms and rules).', inputSchema: { type: 'object', properties: {} } },
];

function call(name, a) {
  if (name === 'story_atom_skill') return SKILL;
  if (name === 'story_atom_start') {
    const src = resolve(REPO, a.source_path); if (!existsSync(src)) throw new Error('no such source: ' + a.source_path);
    const body = readFileSync(src, 'utf8'), words = body.split(/\s+/).filter(Boolean);
    const tps = []; for (let i = 0; i < words.length; i += TP_WORDS) tps.push({ id: 'T_' + String(tps.length + 1).padStart(4, '0'), text: words.slice(i, i + TP_WORDS).join(' ') });
    const run = 'loop_' + new Date().toISOString().replace(/[-:.]/g, '').replace('T', '_').slice(0, 15);
    const dir = `${RUNS}/${run}`; mkdirSync(dir, { recursive: true });
    W(`${dir}/state.json`, { run, source: src, sha256: createHash('sha256').update(body).digest('hex'), tps, cursor: 0, started: Date.now(), agent: process.env.SA_AGENT || null });
    W(`${dir}/graph.json`, { run, canon: [], finds: [] });
    appendFileSync(`${dir}/calls.jsonl`, JSON.stringify({ at: new Date().toISOString(), tool: 'start', time_points: tps.length, windows: Math.ceil(tps.length / WIN_TPS) }) + '\n');
    publish(dir); return JSON.stringify(issue(dir));
  }
  const dir = `${RUNS}/${a.run}`; if (!a.run || !existsSync(dir)) throw new Error('no such run');
  if (name === 'story_atom_next') return JSON.stringify(issue(dir));
  if (name === 'story_atom_submit') {
    const st = J(`${dir}/state.json`), j = jobList(st)[st.cursor]; if (!j) return JSON.stringify({ done: true });
    const ms = Date.now() - (st.issued || Date.now()), tps = windows(st)[j.win];
    let ans = a.answer; if (typeof ans === 'string') ans = JSON.parse(ans);
    let r; try { r = absorb(dir, j, ans); } catch (e) {
      appendFileSync(`${dir}/calls.jsonl`, JSON.stringify({ at: new Date().toISOString(), job: j.job, window: j.win + 1, ms, rejected: e.message }) + '\n');
      return JSON.stringify({ rejected: e.message, fix: 'resubmit the whole job' });
    }
    appendFileSync(`${dir}/calls.jsonl`, JSON.stringify({ at: new Date().toISOString(), job: j.job, window: j.win + 1, targets: `${tps[0].id}..${tps.at(-1).id}`, time_points: tps.length, ms, finds: r.finds, answer_chars: JSON.stringify(ans).length }) + '\n');
    const s2 = J(`${dir}/state.json`); s2.cursor++; W(`${dir}/state.json`, s2); publish(dir);
    return JSON.stringify(issue(dir));
  }
  throw new Error('unknown tool ' + name);
}

// --- RPC core (shared by stdio and the HTTP service) ---
export function handleRpc(m) {
  if (m.id === undefined) return null;
  try {
    if (m.method === 'initialize') return { jsonrpc: '2.0', id: m.id, result: { protocolVersion: m.params?.protocolVersion || '2025-06-18', capabilities: { tools: {} }, serverInfo: { name: 'story-atom', version: '0.2.0' }, instructions: SKILL } };
    if (m.method === 'tools/list') return { jsonrpc: '2.0', id: m.id, result: { tools } };
    if (m.method === 'tools/call') return { jsonrpc: '2.0', id: m.id, result: { content: [{ type: 'text', text: call(m.params.name, m.params.arguments || {}) }] } };
    if (m.method === 'ping') return { jsonrpc: '2.0', id: m.id, result: {} };
    return { jsonrpc: '2.0', id: m.id, error: { code: -32601, message: 'method not found' } };
  } catch (e) { return { jsonrpc: '2.0', id: m.id, result: { isError: true, content: [{ type: 'text', text: 'ERROR: ' + e.message }] } }; }
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  let buf = '';
  process.stdin.on('data', d => { buf += d; let i; while ((i = buf.indexOf('\n')) >= 0) { const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (line) { const r = handleRpc(JSON.parse(line)); if (r) process.stdout.write(JSON.stringify(r) + '\n'); } } });
}
