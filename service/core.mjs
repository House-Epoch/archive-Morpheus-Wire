// STORY ATOM CORE — single source of truth. Pass 1 (vertical): agent points at what it sees per window, names as written.
// Then HORIZONTAL SORTERS, one job per level/kind: server gathers every pass-1 name with the source text it points to;
// the agent groups only names the evidence proves are the same; server owns ids and applies only proven groups.
import { readFileSync, writeFileSync, mkdirSync, existsSync, appendFileSync, readdirSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { EventEmitter } from 'node:events';
import * as SM from './schema_mode.mjs';
import { readableUploadError } from './upload.mjs';
import { buildTimePointId } from './level_contract.mjs';
// New authenticated mount uses this storage-only runtime. Synchronous filesystem
// exports below remain solely until the coordinated server/read-tool cutover.
export { createPipelineRuntime } from './pipeline.mjs';
export const PKG = resolve(dirname(fileURLToPath(import.meta.url)), '..');            // the story-atom folder
export const BASE = process.env.SA_BASE_DIR ? resolve(process.env.SA_BASE_DIR) : process.cwd();   // host app root; source_path resolves here
export const REPO = BASE;
export const RUNS = process.env.SA_RUNS_DIR ? resolve(process.env.SA_RUNS_DIR) : resolve(BASE, 'story-atom-data/runs');
export const DATA = process.env.SA_DATA_DIR ? resolve(process.env.SA_DATA_DIR) : resolve(BASE, 'story-atom-data');
const TP_WORDS = 25, WIN_TPS = Number(process.env.SA_WIN_TPS || 40), SNIPS = 4;
const J = p => JSON.parse(readFileSync(p, 'utf8')), W = (p, o) => writeFileSync(p, JSON.stringify(o, null, 1));
export const SKILL = () => readFileSync(process.env.SA_SKILL_PATH ? resolve(process.env.SA_SKILL_PATH) : resolve(PKG, 'skill/SKILL.md'), 'utf8');
export const stageOf = job => /^(A_point|P1_point)$/.test(job) ? 'pregraph' : /^(B_window|P2_canon)$|^S_/.test(job) ? 'adjust' : 'use';
export const bus = new EventEmitter(); bus.setMaxListeners(100);
const KINDS = ['characters','locations','props','dialogue','sound','movement','ambience','wardrobe','camera','character_interior','information','story_time','events'];
const PFX = { characters: 'chr_', locations: 'loc_', props: 'prop_' };
const UI_TYPE = { characters: 'L4.characters', locations: 'L4.locations', props: 'L4.props', dialogue: 'L6.dialogue', sound: 'L6.sound', movement: 'L6.movement', ambience: 'L6.ambience', wardrobe: 'L6.wardrobe', camera: 'L6.camera', character_interior: 'L5.character_interior', information: 'L4.information', story_time: 'L2.story_time', events: 'L3.events' };
const SORTERS = [['characters','L4'],['locations','L4'],['props','L4'],['information','L4'],['dialogue','L6'],['sound','L6'],['movement','L6'],['ambience','L6'],['wardrobe','L6'],['camera','L6']];
const L4_ANCHORS = ['characters', 'locations', 'props'];
const slug = s => String(s).toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const label = f => String(f.written || f.name || f.speaker || f.character || f.cue || f.action || f.fact || f.event || f.lane || f.mood || f.state || f.shot || f.kind).trim();
const isRunId = run => {
  if (typeof run !== 'string') return false;
  const match = /^run_([1-9][0-9]*)_([0-9]{4,})$/.exec(run);
  if (!match) return false;
  const sequence = Number(match[2]);
  return Number.isSafeInteger(Number(match[1])) && Number.isSafeInteger(sequence) && sequence > 0 && String(sequence).padStart(4, '0') === match[2];
};
export const dirOf = run => {
  if (!isRunId(run)) throw new Error('INVALID_RUN_ID');
  const dir = `${RUNS}/${run}`;
  if (!existsSync(`${dir}/state.json`)) throw new Error('no such run: ' + run);
  return dir;
};
const windows = st => Array.from({ length: Math.ceil(st.tps.length / WIN_TPS) }, (_, i) => st.tps.slice(i * WIN_TPS, (i + 1) * WIN_TPS));
export const jobList = st => {
  if (st.source_status && st.source_status !== 'ready') return [];
  if (st.mode === 'schema') {
    // the pregraph queue covers only the original time points; add-source appends its own
    const base = SM.jobsFor({ ...st, tps: st.tps.slice(0, st.preLen ?? st.tps.length) }, WIN_TPS);
    if (st.addsrc?.phase) {
      const ids = new Set(st.addsrc.tp_ids);
      const extract = st.tps.map((t, i) => ({ t, i })).filter(x => ids.has(x.t.id)).map(x => ({ job: 'A_point', from: x.i, to: x.i }));
      return [...base, ...extract, ...(st.addsrc.phase === 'rehydrate' ? [{ job: 'C_rehydrate' }] : [])];
    }
    return base;
  }
  return [...windows(st).map((_, i) => ({ job: 'P1_point', win: i })), ...SORTERS.map(([kind, level]) => ({ job: 'S_' + kind, kind, level }))];
};
// §1 status gate: SATISFIED only when every pregraph job is accepted and no add-source is in flight
const pregraphJobs = st => SM.jobsFor({ ...st, tps: st.tps.slice(0, st.preLen ?? st.tps.length) }, WIN_TPS);
export const satisfiedOf = st => ((!st.source_status || st.source_status === 'ready') && st.cursor >= pregraphJobs(st).length && !st.addsrc) ? 'SATISFIED' : 'UNSATISFIED';
const srcText = tps => tps.map(t => `[${t.id}] ${t.text}`).join('\n');
const log = (dir, o) => appendFileSync(`${dir}/calls.jsonl`, JSON.stringify({ at: new Date().toISOString(), ...o }) + '\n');

// every distinct pass-1 name of a kind, with the time points it points to
function items(g, kind) {
  const m = new Map();
  for (const f of g.finds.filter(f => f.layer === 'p1' && f.kind === kind)) { const n = label(f); if (!n) continue; if (!m.has(n)) m.set(n, new Set()); m.get(n).add(f.tp); }
  return [...m].map(([name, s]) => ({ name, tps: [...s].sort() })).sort((a, b) => b.tps.length - a.tps.length);
}
// L4 anchor name -> group (or raw) for L6 context
function anchorAt(g, tp) {
  const out = [];
  for (const k of L4_ANCHORS) for (const f of g.finds.filter(f => f.layer === 'p1' && f.kind === k && f.tp === tp)) {
    const grp = (g.sorted?.[k] || []).find(x => x.members.includes(label(f))); out.push(grp ? grp.name : label(f)); }
  return [...new Set(out)];
}

export function listRuns() {
  if (!existsSync(RUNS)) return [];
  return readdirSync(RUNS).filter(d => isRunId(d) && existsSync(`${RUNS}/${d}/state.json`)).map(d => status(d)).sort((a, b) => b.started - a.started);
}
export function status(run) {
  const st = J(`${dirOf(run)}/state.json`), jobs = jobList(st);
  const source_status = st.source_status || 'ready';
  return { run, name: st.name, agent: st.agent, source: st.source, started: st.started, paused: !!st.paused, source_status,
    ...(st.source_error ? { source_error: st.source_error } : {}),
    job: Math.min(st.cursor, jobs.length), jobs: jobs.length, done: source_status === 'ready' && st.cursor >= jobs.length, satisfaction: satisfiedOf(st), notes: st.notes || [] };
}

export function startRun({ source_path, text, name, agent, mode = 'schema' }, { loadSource, schedule = setImmediate } = {}) {
  if (!loadSource) {
    if (process.env.SA_TEXT_ONLY === 'true' && source_path) throw new Error('SOURCE_PATH_DISABLED');
    if (typeof text !== 'string' && !source_path) throw new Error('MISSING_SOURCE');
    loadSource = () => {
      if (typeof text === 'string') return { text };
      const path = resolve(REPO, source_path);
      try { return { text: readFileSync(path, 'utf8') }; }
      catch { throw new Error('NO_SUCH_SOURCE'); }
    };
  }
  // Reserve one durable run before any slow download or document conversion.
  // Directory creation is exclusive so concurrent requests cannot share a run.
  mkdirSync(RUNS, { recursive: true });
  const prefix = `run_${Date.now()}`;
  let run, dir;
  for (let sequence = 1; ; sequence++) {
    run = `${prefix}_${String(sequence).padStart(4, '0')}`;
    dir = `${RUNS}/${run}`;
    try { mkdirSync(dir); break; }
    catch (error) { if (error.code !== 'EEXIST') throw error; }
  }
  W(`${dir}/state.json`, { run, name: name || null, source: null, source_status: 'preparing', tps: [], preLen: 0,
    liveGreeted: false, cursor: 0, started: Date.now(), agent: agent || null, notes: [], mode });
  W(`${dir}/graph.json`, { run, finds: [], sorted: {} });
  log(dir, { tool: 'start', agent, source_status: 'preparing' });
  bus.emit('update', { type: 'run-start', ...status(run) });
  schedule(() => {
    Promise.resolve().then(loadSource).then(document => prepareSource(run, document)).catch(error => failSource(run, error));
  });
  return sourcePending(run, J(`${dir}/state.json`));
}

function sourcePending(run, st) {
  return { run, done: false, source_status: st.source_status,
    ...(st.source_error ? { source_error: st.source_error } : {}),
    instructions: st.source_status === 'failed'
      ? 'The source could not be prepared. Read source_error; correct or attach the source again to start a new run.'
      : 'The source is being prepared in the background. Call story_atom_next with this run to check progress; fill and submit each form when it becomes available.' };
}

function prepareSource(run, document) {
  const text = document?.text;
  if (typeof text !== 'string' || !text.trim()) throw new Error('EMPTY_SOURCE');
  const dir = dirOf(run), st = J(`${dir}/state.json`);
  const source = resolve(DATA, 'approved', `source_${run}.txt`);
  mkdirSync(dirname(source), { recursive: true });
  writeFileSync(source, text);
  const words = text.split(/\s+/).filter(Boolean), tps = [];
  for (let i = 0; i < words.length; i += TP_WORDS) tps.push({ id: buildTimePointId(tps.length + 1), text: words.slice(i, i + TP_WORDS).join(' ') });
  Object.assign(st, { source, source_status: 'ready', sha256: createHash('sha256').update(text).digest('hex'), tps, preLen: tps.length });
  if (!st.name && document.name) st.name = document.name;
  W(`${dir}/state.json`, st);
  log(dir, { tool: 'source-ready', time_points: tps.length, windows: windows(st).length });
  bus.emit('update', { type: 'source-ready', ...status(run) });
}

function failSource(run, error) {
  const dir = dirOf(run), st = J(`${dir}/state.json`);
  const code = /^[A-Z][A-Z0-9_]*$/.test(error?.message || '') ? error.message : 'SOURCE_PREPARATION_FAILED';
  st.source_status = 'failed';
  st.source_error = { code, message: readableUploadError(new Error(code)) };
  W(`${dir}/state.json`, st);
  // Never persist raw errors, source paths, signed download URLs or source text in logs.
  log(dir, { tool: 'source-failed', code });
  bus.emit('update', { type: 'source-failed', ...status(run) });
}

export function issue(run) {
  const dir = dirOf(run), st = J(`${dir}/state.json`), jobs = jobList(st);
  if (st.source_status && st.source_status !== 'ready') return sourcePending(run, st);
  if (st.cursor >= jobs.length) { if (!st.recorded) { st.recorded = Date.now(); W(`${dir}/state.json`, st); setImmediate(() => finalize(dir, run)); } return { done: true, run, summary: summary(dir) }; }
  if (st.paused) return { run, paused: true, instructions: 'The operator paused this run. Call story_atom_next with this run in a little while to continue.' };
  const j = jobs[st.cursor], g = J(`${dir}/graph.json`);
  if (st.mode === 'schema') {
    if (j.job === 'C_rehydrate') { st.issued = Date.now(); W(`${dir}/state.json`, st); bus.emit('update', { type: 'job-issued', run, job: j.job });
      return { run, job: j.job, job_index: st.cursor + 1, jobs_total: jobs.length, pass: 'C — rehydrate the whole graph',
        instructions: SM.INSTR_REHYDRATE, time_points: st.addsrc.tp_ids.join(', ') }; }
    const tps = st.tps.slice(j.from, j.to + 1); st.issued = Date.now();
    const notes = (st.notes || []).filter(n => !n.delivered); notes.forEach(n => n.delivered = Date.now()); W(`${dir}/state.json`, st);
    bus.emit('update', { type: 'job-issued', run, job: j.job });
    return { run, job: j.job, job_index: st.cursor + 1, jobs_total: jobs.length, pass: j.job === 'A_point' ? 'A — one time point' : 'B — 1000-word window',
      time_points: `${tps[0].id}..${tps.at(-1).id}`, ...(notes.length ? { operator_notes: notes.map(n => n.text) } : {}),
      ...(j.job === 'B_window' ? { instructions: SM.INSTR_B, graph: SM.bJob(g, st, j) } : { instructions: SM.INSTR, KNOWN_IDS: SM.knownIds(g) }), source: srcText(tps) };
  }
  let its = null;
  if (j.kind) { its = items(g, j.kind); if (!its.length) { log(dir, { tool: 'skip', job: j.job, reason: 'no pass-1 items' }); st.cursor++; W(`${dir}/state.json`, st); return issue(run); } }
  st.issued = Date.now();
  const notes = (st.notes || []).filter(n => !n.delivered); notes.forEach(n => n.delivered = Date.now());
  W(`${dir}/state.json`, st);
  const head = { run, job: j.job, job_index: st.cursor + 1, jobs_total: jobs.length, ...(notes.length ? { operator_notes: notes.map(n => n.text) } : {}) };
  bus.emit('update', { type: 'job-issued', run, job: j.job });
  if (j.job === 'P1_point') { const tps = windows(st)[j.win]; return { ...head, window: j.win + 1, time_points: `${tps[0].id}..${tps.at(-1).id}`,
    instructions: 'Fill FORM 1 (point form) for EVERY time point below, names as written. Then call story_atom_submit with {run, answer: {points: {"<T id>": {characters:[...], locations:[...], ...}}}}. Include every time point id, even if empty. Apply any operator_notes.',
    source: srcText(tps) }; }
  const byId = new Map(st.tps.map(t => [t.id, t.text]));
  const names = its.map(i => { const pick = i.tps.length <= SNIPS ? i.tps : [...i.tps.slice(0, SNIPS - 1), i.tps.at(-1)];
    return { name: i.name, appears_in: i.tps.length, evidence: pick.map(t => `[${t}] ${byId.get(t)}`), ...(j.level === 'L6' ? { with_l4: [...new Set(i.tps.flatMap(t => anchorAt(g, t)))].slice(0, 12) } : {}) }; });
  const l6 = j.level === 'L6';
  return { ...head, level: j.level, kind: j.kind, names_total: names.length,
    instructions: `HORIZONTAL SORTER — ${j.level} ${j.kind}. Below is EVERY ${j.kind} entry pass one found across the whole story, each with the source text it points to. Group entries that the evidence PROVES are the same ${j.kind}. ` +
      `Each group: {name: fullest form as written in the source, members: [exact entry strings from the list], evidence: [time point ids whose text proves they are the same], reason: one sentence${l6 ? ', from: [names from with_l4 this comes from — who/what/where produced it]' : ''}}. ` +
      'Every listed entry must appear in exactly one group. An entry with no proven match is its own group with members:[entry]. Never merge on similarity or shared role/title alone — two people both called "officer" are different unless the text ties them. ' +
      'Call story_atom_submit with {run, answer: {groups: [...]}}. Apply any operator_notes.',
    names };
}

export function submit(run, answer) {
  const dir = dirOf(run), st = J(`${dir}/state.json`), j = jobList(st)[st.cursor];
  if (st.source_status && st.source_status !== 'ready') return sourcePending(run, st);
  if (!j) return { done: true, run };
  const ms = Date.now() - (st.issued || Date.now());
  let ans = answer; if (typeof ans === 'string') { try { ans = JSON.parse(ans); } catch { ans = {}; } }
  const g = J(`${dir}/graph.json`);
  if (st.mode === 'schema') {
    if (j.job === 'C_rehydrate') { log(dir, { tool: 'submit', job: j.job, ms, rejected: 'use story_atom_change' });
      return { rejected: 'The rehydrate job completes with story_atom_change {run, ..., done: true} — not story_atom_submit.', fix: 'Work the graph with the living-stage tools, then call story_atom_change with done: true.' }; }
    const want = st.tps.slice(j.from, j.to + 1).map(t => t.id), r = SM.absorb(g, j, want, ans);
    if (r.rejected) { log(dir, { tool: 'submit', job: j.job, targets: `${want[0]}..${want.at(-1)}`, ms, rejected: r.rejected }); return { rejected: r.rejected, fix: 'Resubmit this job.' }; }
    W(`${dir}/graph.json`, g);
    log(dir, { tool: 'submit', job: j.job, targets: `${want[0]}..${want.at(-1)}`, time_points: want.length, ms, ...r, answer_chars: JSON.stringify(ans).length });
    return advance(dir, st, run, { job: j.job, ms, ...r });
  }
  if (j.job === 'P1_point') {
    const want = windows(st)[j.win].map(t => t.id), pts = ans?.points || {}, missing = want.filter(id => !(id in pts));
    if (missing.length) { log(dir, { tool: 'submit', job: j.job, window: j.win + 1, ms, rejected: `missing ${missing.length} time points` });
      return { rejected: 'missing time points: ' + missing.join(', '), fix: 'Resubmit the whole job with every time point id.' }; }
    g.finds = g.finds.filter(f => !(f.layer === 'p1' && want.includes(f.tp)));
    let finds = 0;
    for (const tp of want) for (const k of KINDS) for (const it of pts[tp]?.[k] || []) {
      const f = { layer: 'p1', tp, kind: k, ...(typeof it === 'string' ? { name: it } : it) }; f.written = label(f); g.finds.push(f); finds++; }
    W(`${dir}/graph.json`, g);
    log(dir, { tool: 'submit', job: j.job, window: j.win + 1, targets: `${want[0]}..${want.at(-1)}`, time_points: want.length, ms, finds, answer_chars: JSON.stringify(ans).length });
    return advance(dir, st, run, { job: j.job, ms, finds });
  }
  // sorter
  const its = items(g, j.kind), tpsOf = new Map(its.map(i => [i.name, new Set(i.tps)])), groups = Array.isArray(ans?.groups) ? ans.groups : [];
  const covered = new Set(groups.flatMap(x => x?.members || [])), missing = its.map(i => i.name).filter(n => !covered.has(n));
  if (missing.length) { log(dir, { tool: 'submit', job: j.job, ms, rejected: `missing ${missing.length} of ${its.length} entries` });
    return { rejected: `${missing.length} entries not placed in any group: ` + missing.slice(0, 40).map(n => JSON.stringify(n)).join(', '), fix: 'Resubmit ALL groups; every entry must be in exactly one group (singletons allowed).' }; }
  const used = new Set(), out = [], ids = new Set(); let merged = 0, unproven = 0;
  const mk = (name, members, evidence, reason, from) => {
    let id = PFX[j.kind] ? PFX[j.kind] + slug(name) : `${j.kind}:${slug(name)}`; while (ids.has(id)) id += '_2'; ids.add(id);
    out.push({ id, name, members, evidence: evidence || [], reason: reason || '', ...(from ? { from } : {}) }); };
  for (const x of groups) {
    const mem = [...new Set((x?.members || []).filter(n => tpsOf.has(n) && !used.has(n)))]; if (!mem.length) continue;
    const from = Array.isArray(x.from) ? x.from.map(String) : undefined;
    if (mem.length > 1) {
      const pool = new Set(mem.flatMap(n => [...tpsOf.get(n)])), ev = (x.evidence || []).filter(t => pool.has(t));
      if (!ev.length || !x.reason) { unproven++; mem.forEach(n => { used.add(n); mk(n, [n], [], '', from); }); continue; }
      merged++; mem.forEach(n => used.add(n)); mk(x.name && String(x.name).trim() ? String(x.name).trim() : mem[0], mem, ev, String(x.reason), from);
    } else { used.add(mem[0]); mk(x.name && String(x.name).trim() ? String(x.name).trim() : mem[0], mem, x.evidence, x.reason, from); }
  }
  (g.sorted ||= {})[j.kind] = out; W(`${dir}/graph.json`, g);
  log(dir, { tool: 'submit', job: j.job, level: j.level, entries: its.length, groups: out.length, merged_groups: merged, unproven_split: unproven, ms, answer_chars: JSON.stringify(ans).length });
  return advance(dir, st, run, { job: j.job, ms, entries: its.length, groups: out.length });
}
function finalize(dir, run) { bus.emit('update', { type: 'run-finished', ...status(run) }); }
function advance(dir, st, run, last) {
  st.cursor++; delete st.issued;
  if (st.addsrc?.phase === 'extract' && st.cursor >= pregraphJobs(st).length + st.addsrc.tp_ids.length) st.addsrc.phase = 'rehydrate'; // all new points absorbed -> stage 2
  W(`${dir}/state.json`, st);
  { const nxt = jobList(st)[st.cursor], was = stageOf(last.job);
    if (nxt && stageOf(nxt.job) !== was) setImmediate(() => bus.emit('update', { type: 'stage-finished', run, stage: was })); }
  bus.emit('update', { type: 'job-done', ...status(run), last }); return issue(run);
}

export function control(run, action, text) {
  const dir = dirOf(run), st = J(`${dir}/state.json`);
  if (action === 'pause') st.paused = true; else if (action === 'resume') st.paused = false;
  else if (action === 'note') (st.notes ||= []).push({ at: Date.now(), text: String(text || '') });
  else throw new Error('unknown action ' + action);
  W(`${dir}/state.json`, st); log(dir, { tool: 'control', action, text });
  bus.emit('update', { type: 'control', action, ...status(run) }); return status(run);
}

function summary(dir) {
  const calls = readFileSync(`${dir}/calls.jsonl`, 'utf8').trim().split('\n').map(l => JSON.parse(l)).filter(c => c.tool === 'submit' && !c.rejected);
  const g = J(`${dir}/graph.json`);
  if (g.layers) return { jobs: calls.length, total_ms: calls.reduce((a, c) => a + c.ms, 0), layers: SM.view(g).counts,
    slowest: [...calls].sort((a, b) => b.ms - a.ms).slice(0, 3).map(c => ({ job: c.job, targets: c.targets, ms: c.ms })) };
  return { jobs: calls.length, total_ms: calls.reduce((a, c) => a + c.ms, 0), finds: g.finds.length,
    sorted: Object.fromEntries(Object.entries(g.sorted || {}).map(([k, v]) => [k, v.length])),
    slowest: [...calls].sort((a, b) => b.ms - a.ms).slice(0, 3).map(c => ({ job: c.job, window: c.window, ms: c.ms })) };
}
export function graphOf(run) { return J(`${dirOf(run)}/graph.json`); }
export const VIEW_HELPERS = { label, slug, PFX, UI_TYPE, L4_ANCHORS };
