// STAGE RECORDER — mechanical observability for the Story Atom service. No model calls, no judgement.
// Reads a run's state.json + graph.json + calls.jsonl and produces, per stage:
//   records/loop/<run>/stages/<stage>.json   live snapshot (written at every stage boundary)
//   records/runs/<run>.json                  the run record the clinical-research PDF is built from (written once, at the end)
// Stage map: pregraph = Temporal pass (A_point / P1_point) · adjust = Graph repair (B_window / P2_canon / S_*) · use = Graph fidelity (not built yet)
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';
import { writeRunRecord } from './records.js';
import * as SM from '../../story-atom/service/schema_mode.mjs';
const { TYPES } = SM;

export const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const J = p => JSON.parse(readFileSync(p, 'utf8'));
const slug = s => String(s ?? '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const UI_NEW = Object.fromEntries(TYPES.map(([t, l, k]) => [t, `${l}.${k}`]));
const UI_OLD = { characters: 'L4.characters', locations: 'L4.locations', props: 'L4.props', dialogue: 'L6.dialogue', sound: 'L6.sound', movement: 'L6.movement', ambience: 'L6.ambience', wardrobe: 'L6.wardrobe', camera: 'L6.camera', character_interior: 'L5.character_interior', information: 'L4.information', story_time: 'L2.story_time', events: 'L3.events' };
const PFX_OLD = { characters: 'chr_', locations: 'loc_', props: 'prop_' };
const ENT = new Set(['L4.characters', 'L4.locations', 'L4.props', 'L4.factions']);
const label = f => String(f.written || f.name || f.speaker || f.character || f.cue || f.action || f.fact || f.event || f.lane || f.mood || f.state || f.shot || f.kind).trim();
const pct = (a, b) => b ? Math.round(1000 * a / b) / 10 : 0;
const r1 = x => Math.round(x * 10) / 10;

export const stageOf = job => /^(A_point|P1_point)$/.test(job) ? 'pregraph' : /^(B_window|P2_canon)$|^S_/.test(job) ? 'adjust' : 'use';
export const STAGE_NAME = { pregraph: 'Temporal pass', adjust: 'Graph repair', use: 'Graph fidelity' };
const calls = dir => existsSync(`${dir}/calls.jsonl`) ? readFileSync(`${dir}/calls.jsonl`, 'utf8').trim().split('\n').filter(Boolean).map(l => JSON.parse(l)) : [];
export function finished(dir) {
  const c = calls(dir).filter(x => (x.tool === 'submit' || (!x.tool && x.job)) && !x.rejected), n = j => c.filter(x => x.job === j).length;
  return n('P1_point') > 0 && n('P2_canon') >= n('P1_point');
}
export const modeOf = g => g.layers ? (Object.values(g.layers.A.nodes).some(n => !SM.CORE.includes(n.type)) ? 'schema_full' : 'schema') : g.sorted ? 'hsort' : 'twopass';

// the graph as it stood at the end of a stage: nodes {id,type,label,at:Set,owned}, edges {source,target,kind}
function graphAt(g, stage) {
  const nodes = new Map(), edges = [], add = (id, type, lab, tps, owned) => {
    const n = nodes.get(id) || { id, type, label: lab, at: new Set(), owned: false }; tps.forEach(t => n.at.add(t)); n.owned ||= !!owned; nodes.set(id, n); };
  if (g.layers) {
    const v = SM.view(g, stage === 'pregraph' ? 'A' : 'B');
    for (const n of v.nodes) add(n.id, n.type, n.label, n.props.at || []);
    for (const e of v.edges) if (e.kind !== 'present_at') edges.push({ source: e.source, target: e.target, kind: e.kind });
    if (stage !== 'pregraph') g._merges = g.layers.B.merges.length;
    return { nodes, edges };
  }
  const p1 = g.finds.filter(f => f.layer === 'p1');
  if (g.sorted && stage === 'adjust') {
    for (const [kind, groups] of Object.entries(g.sorted)) for (const x of groups) {
      const tps = p1.filter(f => f.kind === kind && x.members.includes(label(f))).map(f => f.tp);
      add(x.id, UI_OLD[kind] || kind, x.name, tps, kind === 'dialogue' && (x.from || []).length);
    }
    for (const f of p1.filter(f => !g.sorted[f.kind])) add(`${f.kind}:${slug(label(f))}`, UI_OLD[f.kind] || f.kind, label(f), [f.tp], f.kind === 'dialogue' && f.speaker);
    for (const groups of Object.values(g.sorted)) for (const x of groups) for (const fn of x.from || []) {
      for (const a of ['characters', 'locations', 'props']) { const t = (g.sorted[a] || []).find(y => y.name === fn || y.members.includes(fn)); if (t) { edges.push({ source: x.id, target: t.id, kind: 'comes_from' }); break; } } }
    return { nodes, edges };
  }
  const layer = stage === 'pregraph' ? 'p1' : 'p2';
  for (const f of g.finds.filter(f => f.layer === layer)) {
    const lab = label(f), id = f.id || (PFX_OLD[f.kind] ? PFX_OLD[f.kind] + slug(lab) : `${f.kind}:${slug(lab)}`);
    add(id, UI_OLD[f.kind] || f.kind, lab, [f.tp], f.kind === 'dialogue' && f.speaker);
  }
  return { nodes, edges };
}

const baseTokens = id => slug(String(id).replace(/^(chr|loc|prop|fac|character|location|prop|faction)_/, '')).split('_').filter(Boolean);
function measure(G, tpsN) {
  const nodes = [...G.nodes.values()], rel = G.edges, counts = {};
  for (const n of nodes) counts[n.type] = (counts[n.type] || 0) + 1;
  const touched = new Set(); rel.forEach(e => { touched.add(e.source); touched.add(e.target); });
  const ents = nodes.filter(n => ENT.has(n.type)), dups = [];
  for (let i = 0; i < ents.length; i++) for (let j = i + 1; j < ents.length; j++) {
    if (ents[i].type !== ents[j].type) continue; const a = baseTokens(ents[i].id), b = baseTokens(ents[j].id);
    if (a.join('_') !== b.join('_') && a.length && b.length && (a.every(t => b.includes(t)) || b.every(t => a.includes(t)))) dups.push(`${ents[i].id} ~ ${ents[j].id}`);
  }
  const dlg = nodes.filter(n => n.type === 'L6.dialogue'), owned = dlg.filter(n => n.owned || rel.some(e => e.source === n.id && /spoken_by|comes_from/.test(e.kind))).length;
  const act = nodes.filter(n => n.type === 'L6.action'), actOwned = act.filter(n => rel.some(e => e.source === n.id && e.kind === 'done_by')).length;
  const nonEnt = nodes.filter(n => !ENT.has(n.type)), floating = nonEnt.filter(n => !touched.has(n.id)).length;
  const charTps = new Set(nodes.filter(n => n.type === 'L4.characters').flatMap(n => [...n.at]));
  return { counts, nodes, rel, ents, dups, dlg, owned, act, actOwned, nonEnt, floating, charTps };
}

export function stageRecord(dir, stage) {
  const st = J(`${dir}/state.json`), g = J(`${dir}/graph.json`), all = calls(dir);
  const sub = all.filter(c => (c.tool === 'submit' || (!c.tool && c.job)) && stageOf(c.job) === stage), ok = sub.filter(c => !c.rejected), rej = sub.filter(c => c.rejected);
  const G = graphAt(g, stage), m = measure(G, st.tps.length);
  const fork = all.find(c => c.tool === 'fork');
  if (!sub.length) {
    if (stage === 'pregraph' && fork) return { status: 'skipped', node_counts: m.counts, edge_count: m.rel.length, observations: [`Temporal pass locked from ${fork.from} (${fork.p1_finds} finds) — not re-run in this record`] };
    return { status: 'not_reached' };
  }
  const t0 = Date.parse(sub[0].at) - (sub[0].ms || 0), t1 = Date.parse(sub.at(-1).at), agent = sub.reduce((a, c) => a + (c.ms || 0), 0);
  const ms = ok.map(c => c.ms || 0), chars = ok.reduce((a, c) => a + (c.answer_chars || 0), 0), tpsDone = ok.reduce((a, c) => a + (c.time_points || 0), 0);
  const metrics = {
    jobs: { value: ok.length, unit: 'calls' },
    rejections: { value: rej.length, unit: 'calls', better: 'lower' },
    agent_ms: { value: agent, unit: 'ms', better: 'lower' },
    ms_per_job_mean: { value: ms.length ? Math.round(ms.reduce((a, b) => a + b, 0) / ms.length) : 0, unit: 'ms', better: 'lower' },
    ms_per_job_max: { value: ms.length ? Math.max(...ms) : 0, unit: 'ms', better: 'lower' },
    ms_per_time_point: { value: tpsDone ? Math.round(agent / tpsDone) : 0, unit: 'ms', better: 'lower' },
    answer_chars: { value: chars, unit: 'chars', better: 'lower' },
    nodes_total: { value: m.nodes.length, unit: 'nodes' },
    entity_nodes: { value: m.ents.length, unit: 'nodes' },
    relation_edges: { value: m.rel.length, unit: 'edges', better: 'higher' },
    duplicate_candidates: { value: m.dups.length, unit: 'pairs', better: 'lower' },
    floating_pct: { value: pct(m.floating, m.nonEnt.length), unit: '%', better: 'lower' },
    dialogue_owned_pct: { value: pct(m.owned, m.dlg.length), unit: '%', better: 'higher' },
    action_owned_pct: { value: pct(m.actOwned, m.act.length), unit: '%', better: 'higher' },
    character_coverage_pct: { value: pct(m.charTps.size, st.tps.length), unit: '%', better: 'higher' },
    nodes_per_time_point: { value: r1(m.nodes.length / Math.max(1, st.tps.length)), unit: 'nodes' },
  };
  const obs = [`${ok.length} jobs accepted, ${rej.length} rejected; wall ${Math.round((t1 - t0) / 1000)} s, agent ${Math.round(agent / 1000)} s`];
  const slow = [...ok].sort((a, b) => (b.ms || 0) - (a.ms || 0)).slice(0, 3); if (slow.length) obs.push('Slowest jobs: ' + slow.map(c => `${c.job} ${c.targets || c.level || ''} ${c.ms} ms`).join(' · '));
  if (rej.length) obs.push('Rejections: ' + rej.slice(0, 5).map(c => `${c.job} ${c.targets || ''} — ${String(c.rejected).slice(0, 80)}`).join(' · '));
  if (m.dups.length) obs.push(`Duplicate candidates (name-token overlap, unverified): ${m.dups.slice(0, 10).join(' · ')}${m.dups.length > 10 ? ` · +${m.dups.length - 10} more` : ''}`);
  if (stage === 'adjust') {
    const before = new Set(graphAt(g, 'pregraph').nodes.keys()), after = new Set(G.nodes.keys());
    const added = [...after].filter(x => !before.has(x)).length, dropped = [...before].filter(x => !after.has(x)).length;
    if (g._merges !== undefined) metrics.character_merges = { value: g._merges, unit: 'merges' };
    metrics.ids_added = { value: added, unit: 'nodes' }; metrics.ids_dropped = { value: dropped, unit: 'nodes' };
    obs.push(`vs temporal pass: ${added} node ids added, ${dropped} dropped/merged away`);
  }
  return { status: 'ran', duration_ms: Math.max(0, t1 - t0), node_counts: m.counts, edge_count: m.rel.length, metrics, observations: obs,
    artifacts: [`records/loop/${st.run}/stages/${stage}.json`], _nodes: m.nodes.map(n => ({ id: n.id, type: n.type, label: n.label, at: [...n.at].sort() })) };
}

/** Snapshot one stage to records/loop/<run>/stages/<stage>.json. Cheap, deterministic, safe to call any time. */
export function recordStage(dir, stage) {
  const rec = stageRecord(dir, stage); mkdirSync(`${dir}/stages`, { recursive: true });
  writeFileSync(`${dir}/stages/${stage}.json`, JSON.stringify({ stage, name: STAGE_NAME[stage], recorded: new Date().toISOString(), ...rec }, null, 1));
  return rec;
}

const CHANGE = {
  schema: 'Pass A: 6 time points per call (SA_A_WIN), story_time / character / location / dialogue / action, owners closed in-call (spoken_by, done_by). Pass B: graph repair over ~1000-token windows — character merges with cited evidence and dialogue owners only.', schema_full: 'Pass A: one agent call per 25-word time point with the FULL schema (full-word tags, lowercase snake ids, optional connections; unknown owners float). Pass B: the same instruction unchanged over ~1000-token windows.',
  hsort: 'Temporal pass locked from a prior run; graph repair by horizontal per-type sorters (L4, L6) — merges applied only with cited evidence.',
  twopass: 'Pass one point form per 40-time-point window; pass two vertical canon pass over the same windows.',
};
/** Write the append-only run record (feeds the PDF). Returns its path, or null if it already exists. */
export function recordRun(dir) {
  const st = J(`${dir}/state.json`), g = J(`${dir}/graph.json`), mode = modeOf(g), stages = {};
  for (const s of ['pregraph', 'adjust', 'use']) { const r = recordStage(dir, s); delete r._nodes; stages[s] = r; }
  const p = resolve(REPO, 'records/runs', `${st.run}.json`); if (existsSync(p)) return null;
  process.env.STORYATOM_NO_AUTOREPORT = '1';
  return writeRunRecord({ run_id: st.run, label: st.name || `${mode} run`, question: 'How much clean, connected graph does this pipeline produce from the raw source, and at what time and cost per stage?',
    change: CHANGE[mode], mode, model: st.agent || null, source: st.source, source_sha256: st.sha256, time_points: st.tps.length, stages }, resolve(REPO, 'records/runs'));
}
/** Rebuild the PDF in a detached process so the service never waits on it. */
export function spawnReport() {
  const c = spawn(process.execPath, ['scripts/report.js'], { cwd: REPO, detached: true, stdio: 'ignore', windowsHide: true }); c.unref(); return c.pid;
}
