// The REAL pipeline for the app and the testbed: live LAYA calls to Boundless, then alignment.
// No mock data, no heuristics. If the API key is missing or Boundless fails, this throws.
import { readFileSync, existsSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createPreGraph } from '../pregraph/index.js';
import { alignStoryGraph } from '../align/index.js';
import { TIER_A_FLAGS, FLAG_THRESHOLD } from '../pregraph/socratic_classifier.js';

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '../..');

export function boundlessKey() {
  const k = process.env.BOUNDLESS_API_KEY
    || (existsSync(resolve(REPO, '.env')) ? readFileSync(resolve(REPO, '.env'), 'utf8').match(/BOUNDLESS_API_KEY=([^\r\n]+)/)?.[1]?.trim() : null);
  if (!k) throw new Error('BOUNDLESS_API_KEY not set (.env or environment). The pipeline only runs on live calls; there is no offline fallback.');
  return k;
}

const TYPE = { CHAR: 'CAST', LOC: 'LOCATION', LOCATION: 'LOCATION', PROP: 'PROP' };
const nodeType = e => `L${e.level ?? 4}.${TYPE[e.category] ?? e.category ?? 'ENTITY'}`;

// Tier A view: time points + one node per spec flag type (L4.characters, L6.sound...), linked to every time point LAYA flagged.
// These are presence flags, not named entities: naming is open question Q008.
function flagGraph({ railroad, meta, text }) {
  const timepoints = railroad.map((tp, i) => ({ id: tp.tp_id, index: i, label: tp.scene_slugline, start: tp.source_slice?.byte_start, end: tp.source_slice?.byte_end }));
  const nodes = [], edges = [];
  for (const [k, spec] of TIER_A_FLAGS) {
    const id = 'flag_' + k; let hits = 0;
    for (const tp of railroad) { const v = tp.laya_decision?.flags?.[k]; if (typeof v === 'number' && v >= FLAG_THRESHOLD) { edges.push({ source: id, target: tp.tp_id, kind: 'flagged', p: v }); hits++; } }
    nodes.push({ id, type: spec, label: spec.split('.')[1] + ' (flag)', props: { flag: k, threshold: FLAG_THRESHOLD, time_points_flagged: hits } });
  }
  return { project: meta, source: { name: meta.sourceName, text }, timepoints, nodes, edges,
    laya: railroad.map(tp => ({ tp: tp.tp_id, ...tp.laya_decision })) };
}
const toGraph = flagGraph;

export const STAGE_ORDER = ['pregraph', 'adjust', 'use'];
// stages requested -> stages that must run (a later stage needs every earlier one's output)
export function plan(stages = ['pregraph']) {
  if (typeof stages === 'string') stages = stages.replace(/[\[\]"' ]/g, '').split(',').filter(Boolean);
  if (!stages?.length) stages = ['pregraph'];
  const bad = stages.filter(s => !STAGE_ORDER.includes(s)); if (bad.length) throw new Error(`Unknown stage(s): ${bad.join(', ')}`);
  if (stages.includes('use')) throw new Error('Stage 3 (use) is not wired into the live pipeline yet.');
  if (stages.includes('adjust')) throw new Error('Stage 2 (adjust) is blocked: it merges named entities, and LAYA entity naming is not designed yet (open question Q008).');
  const last = Math.max(...stages.map(s => STAGE_ORDER.indexOf(s)));
  return { requested: stages, run: STAGE_ORDER.slice(0, last + 1) };
}
export async function runRealPipeline(text, { id, name, sourceName, onProgress, stages } = {}) {
  const p = plan(stages);
  const apiKey = boundlessKey(), meta = { id, name, sourceName };
  const t0 = Date.now();
  const pre = await createPreGraph(text, { storyId: id, apiKey, onProgress: onProgress && (p => {
    const tps = p.temporalPoints.slice(0, p.done), live = new Set(tps.flatMap(t => t.active_entities ?? []));
    const g = toGraph({ railroad: tps, entities: p.provisionalEntities.filter(e => live.has(e.canonical_id)), meta, text });
    onProgress({ stage: 'pregraph', done: p.done, total: p.total, errors: tps.filter(t => t.laya_decision?.failed).length, graph: { ...g, source: undefined } });
  }) });
  const preMs = Date.now() - t0;
  if (!pre.telemetry?.boundless_calls) throw new Error('Pre-graph made zero Boundless calls. Refusing a result that did not come from a live response.');
  const preGraph = toGraph({ railroad: pre.temporal_railroad, entities: pre.provisional_entities, meta, text });
  if (!p.run.includes('adjust')) return { plan: p, pre, al: null, preGraph, adjGraph: null, preMs, alMs: 0 };
  onProgress?.({ stage: 'adjust', done: 0, total: 1 });
  const t1 = Date.now();
  const al = await alignStoryGraph(pre, { apiKey });
  const alMs = Date.now() - t1;
  const cg = al.canonical_graph;
  // levels come back as arrays or keyed objects; collect every entity record (has canonical_id), whatever the nesting
  const ents = [], seen = new Set();
  const walk = x => { if (!x || typeof x !== 'object') return; if (x.canonical_id && !seen.has(x.canonical_id)) { seen.add(x.canonical_id); ents.push(x); return; } for (const v of Array.isArray(x) ? x : Object.values(x)) walk(v); };
  for (const [k, v] of Object.entries(cg)) if (k !== 'temporal_railroad') walk(v);
  const adjGraph = toGraph({ railroad: cg.temporal_railroad, entities: ents, meta, text });
  return { plan: p, pre, al, preGraph, adjGraph, preMs, alMs };
}

export const countByType = g => g.nodes.reduce((m, n) => ((m[n.type] = (m[n.type] ?? 0) + 1), m), {});
