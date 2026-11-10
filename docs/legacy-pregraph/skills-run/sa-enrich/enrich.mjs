// sa-enrich execution: graph enrichment behind Story Atom's own tool story_atom_enrich_start (skills/sa-enrich/SKILL.md).
// After the pre-graph is built, one background run reads the source in windows, asks the model what each window shows about the
// parent cast and the top-level places, consolidates per target, and writes looks, wardrobe, condition states, place looks and
// motion through changeGraph (written_by 'enrichment').
// Nothing here checks, filters or corrects a model answer (Rule-No-Code-Checks): what the model returns is written as it returns it;
// code only moves the answer into Story Atom's forms and adds the structural links (node, born_from, worn_by, of_node).
import { readFileSync } from 'node:fs';
import { CONFIG, callModel, answerOf, pool } from '../../../pregraph/pregraph.mjs';
import { tieredCall, efficiencyLine, ENRICH_ROOM } from '../../../pregraph/skill/schema.mjs';
import { changeGraph } from '../../../service/sa/pass.mjs';
import { readGraph } from '../../../service/sa/reads.mjs';
import { compileStoryMap, flowOf } from '../../../service/sa/story-map.mjs';
import { startBackgroundRun, isLive } from '../../../service/sa/runs.mjs';
import { setChoice } from '../../../service/sa/states.mjs';
import { createNode } from '../../../service/sa/nodes.mjs';

export const OUTFIT_MIN_TIME_POINTS = 3;
export const ENRICH_KIND = 'enrichment';
export const ENRICH_WRITER = 'enrichment';
export const ENRICH_KINDS = Object.freeze(['characters', 'locations', 'wardrobe', 'state', 'action']);

const prompt = name => readFileSync(new URL(`./prompts/${name}.md`, import.meta.url), 'utf8').replace(/\r\n/g, '\n').trim();
const arr = v => (Array.isArray(v) ? v : []);
const nameKey = s => String(s ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();
const num = (v, d) => { const n = Number(v); return v !== undefined && v !== '' && v !== null && Number.isFinite(n) && n > 0 ? n : d; };

/** The run's settings: the config object first (tests, hosts), then the environment, then the defaults. Read at call time. */
export function enrichSettings(config = CONFIG, env = process.env) {
  return {
    model: config.enrichModel ?? (env.ENRICH_MODEL || config.repairModel),
    effort: config.enrichEffort ?? (env.ENRICH_EFFORT || 'low'),
    parallel: Math.floor(num(config.enrichParallel ?? env.ENRICH_PARALLEL, 16)),
    windowTokens: num(config.enrichWindowTokens ?? env.ENRICH_WINDOW_TOKENS, 2000),
    maxTokens: config.repairMaxTokens,
  };
}

// ---------------------------------------------------------------- windows
/** Approximate tokens of a source slice: 4/3 per word (a ~25-token time point is ~19 words, so ~80 time points fill 2,000). */
export const tokensOf = text => Math.ceil(String(text ?? '').trim().split(/\s+/).filter(Boolean).length * 4 / 3);

/** The time points cut into consecutive windows of about `tokens` tokens (at least one time point each), in story order. */
export function windowsOf(timePoints, tokens = 2000) {
  const out = [];
  let cur = [], used = 0;
  for (const tp of timePoints) {
    const t = tokensOf(tp.text);
    if (cur.length && used + t > tokens) { out.push(cur); cur = []; used = 0; }
    cur.push(tp); used += t;
  }
  if (cur.length) out.push(cur);
  return out;
}

// ---------------------------------------------------------------- targets
/**
 * PARENT targets only: the base cast (no identity_of, not the child of a characters -> characters born_from) and the top-level
 * locations (no parent). Age variants, aliases and nested or embedded places are never targets.
 */
export function targetsOf(graph) {
  const kindOf = new Map(graph.nodes.map(n => [n.id, n.kind]));
  const live = graph.nodes.filter(n => !n.retired);
  const characters = live.filter(n => n.kind === 'characters' && !n.fields?.identity_of
    && !arr(graph.parents?.[n.id]).some(p => kindOf.get(p) === 'characters'));
  const locations = live.filter(n => n.kind === 'locations' && !n.fields?.parent);
  return [...characters, ...locations];
}

const KNOWN = {
  characters: ['species', 'skin', 'hair_color', 'eyes', 'age', 'appearance'],
  locations: ['appearance', 'architecture', 'era', 'interior_exterior', 'lighting', 'weather'],
};
/**
 * Names of every live characters node nested under each character (fields.identity_of, or born_from it in graph.parents),
 * through nested levels, de-duplicated, never the character's own name. Locations get none: nested places are separate.
 */
export function alsoCalledOf(graph) {
  const live = graph.nodes.filter(n => !n.retired && n.kind === 'characters');
  const kids = new Map();
  const add = (parent, child) => { if (!kids.has(parent)) kids.set(parent, new Set()); kids.get(parent).add(child); };
  for (const c of live) {
    if (c.fields?.identity_of) add(c.fields.identity_of, c);
    for (const p of arr(graph.parents?.[c.id])) add(p, c);
  }
  const out = new Map();
  for (const n of live) {
    const names = [], seen = new Set([n.id]);
    const walk = id => { for (const c of kids.get(id) ?? []) {
      if (seen.has(c.id)) continue;
      seen.add(c.id);
      if (c.name && c.name !== n.name && !names.includes(c.name)) names.push(c.name);
      walk(c.id);
    } };
    walk(n.id);
    out.set(n.id, names);
  }
  return out;
}

const targetView = (n, alsoCalled = new Map()) => ({ id: n.id, kind: n.kind, name: n.name, also_called: alsoCalled.get(n.id) ?? [],
  description: n.description ?? '', known: Object.fromEntries(KNOWN[n.kind].filter(k => n.fields?.[k]).map(k => [k, n.fields[k]])) });

export const countsOf = graph => {
  const counts = Object.fromEntries(ENRICH_KINDS.map(k => [k, 0]));
  for (const n of graph.nodes) if (!n.retired && n.kind in counts) counts[n.kind]++;
  return counts;
};

// ---------------------------------------------------------------- model calls
async function ask(config, settings, { callType, cacheType = callType, tier1, tier2 = '', body }) {
  const { out } = await tieredCall(config.callModel ?? callModel, { callType, cacheType, tier1: tier1 + '\n\n' + efficiencyLine(ENRICH_ROOM), tier2, tier3: JSON.stringify(body), format: null, json: true,
    model: settings.model, effort: settings.effort, maxTokens: settings.maxTokens, config });
  if (settings?.usage && out) {
    const input = Number(out.input) || 0;
    const output = Number(out.output) || 0;
    const cached = Number(out.cached) || 0;
    settings.usage.input_tokens += input;
    settings.usage.output_tokens += output;
    settings.usage.cached_tokens += cached;
    const bucket = (settings.usage.by_stage[cacheType] ??= { calls: 0, input_tokens: 0, output_tokens: 0, cached_tokens: 0 });
    bucket.calls += 1;
    bucket.input_tokens += input;
    bucket.output_tokens += output;
    bucket.cached_tokens += cached;
  }
  return answerOf(out.text);
}

const OBSERVATION_LISTS = ['looks', 'wardrobe', 'conditions', 'places', 'motion'];

/** One window: its time points and the parent targets in, the window's observations out (as the model gave them). */
export async function observeWindow({ config, settings, targets, window, index, alsoCalled }) {
  const tier2 = JSON.stringify({ targets: targets.map(t => targetView(t, alsoCalled)) });
  const body = { time_points: window.map(t => ({ id: t.id, text: t.text })) };
  const answer = await ask(config, settings, { callType: `enrich_window_${index + 1}`, cacheType: 'enrich_window', tier1: prompt('enrich_window'), tier2, body });
  return Object.fromEntries(OBSERVATION_LISTS.map(l => [l, arr(answer[l])]));
}

/** The observations that name one target, across windows, in story order. */
export function observationsFor(target, perWindow) {
  const out = [];
  for (const [window, obs] of perWindow.entries()) {
    for (const list of OBSERVATION_LISTS) for (const item of obs ? obs[list] : []) if (item?.target === target.id) out.push({ window: window + 1, list, ...item });
  }
  return out;
}

/** One target across windows: its observations in, its final enrichment out (as the model gave it). */
export async function consolidateTarget({ config, settings, target, observations, alsoCalled, sharedTier2 = '' }) {
  const body = { target: targetView(target, alsoCalled), observations };
  const answer = await ask(config, settings, { callType: `enrich_consolidate_${target.id}`.slice(0, 64), cacheType: 'enrich_consolidate', tier1: prompt('enrich_consolidate'), tier2: sharedTier2, body });
  return { fields: answer.fields && typeof answer.fields === 'object' && !Array.isArray(answer.fields) ? answer.fields : {},
    wardrobe: arr(answer.wardrobe), conditions: arr(answer.conditions), motion: arr(answer.motion) };
}

/** Batch consolidation for minor extras (< 3 time points in large casts) so 25 background extras take 3 calls instead of 25. */
export async function consolidateExtrasBatch({ config, settings, batch, alsoCalled }) {
  const body = {
    targets: batch.map(({ target, observations }) => ({
      target: targetView(target, alsoCalled),
      observations,
    })),
  };
  const answer = await ask(config, settings, {
    callType: 'enrich_consolidate_extras_batch',
    cacheType: 'enrich_consolidate_extras',
    tier1: prompt('enrich_consolidate') + '\n\nWhen `targets` is an array, return a JSON object keyed by each target `id`, mapping to `{ fields, wardrobe, conditions, motion }`.',
    body,
  });
  const out = new Map();
  for (const { target } of batch) {
    const a = answer?.[target.id] ?? {};
    out.set(target.id, {
      fields: a.fields && typeof a.fields === 'object' && !Array.isArray(a.fields) ? a.fields : {},
      wardrobe: arr(a.wardrobe),
      conditions: arr(a.conditions),
      motion: arr(a.motion),
    });
  }
  return out;
}

/** Every time point a person is in: their own node's, their other names', and any time point whose cast lists them, in story order. */
export function timePointsOfPerson(graph, target, alsoCalled = new Map()) {
  const names = new Set(alsoCalled.get(target.id) ?? []);
  const ids = new Set([target.id, ...graph.nodes.filter(n => n.kind === 'characters' && names.has(n.name)).map(n => n.id)]);
  const on = new Set(graph.nodes.filter(n => ids.has(n.id)).flatMap(n => arr(n.time_points)));
  return graph.time_points.filter(t => on.has(t.id) || arr(t.cast).some(c => ids.has(c)));
}

/** One person's outfit timeline: all their time points in, every outfit with its time points out (as the model gave them). */
export async function outfitTimeline({ config, settings, target, graph, alsoCalled }) {
  const known = graph.nodes.filter(n => n.kind === 'wardrobe' && arr(n.fields?.worn_by).includes(target.id)).map(n => n.name);
  const world = worldSlice(graph);
  const sharedIndex = graph.time_points.length >= 16 ? graph.time_points.slice(0, 64).map(t => ({ id: t.id, text: t.text })) : undefined;
  const tier2 = JSON.stringify({ world, ...(sharedIndex ? { source_index: sharedIndex } : {}) });
  const body = { world, person: { id: target.id, name: target.name, also_called: alsoCalled.get(target.id) ?? [] },
    known_outfits: known, time_points: timePointsOfPerson(graph, target, alsoCalled).map(t => ({ id: t.id, text: t.text })) };
  const answer = await ask(config, settings, { callType: `enrich_outfits_${target.id}`.slice(0, 64), cacheType: 'enrich_outfits', tier1: prompt('enrich_outfits'), tier2, body });
  return arr(answer.outfits);
}

const WORLD_KINDS = ['era', 'setting', 'world', 'culture', 'tone', 'genre', 'theme'];
/** The story's roots, as they stand: what every slice after them builds on. */
export const worldSlice = graph => Object.fromEntries(WORLD_KINDS.map(k => [k, graph.nodes.filter(n => n.kind === k && !n.retired).map(n => ({ name: n.name, about: n.description ?? '' }))]).filter(([, v]) => v.length));
const MOMENTS_PER_NODE = 12;
const openingOf = graph => graph.time_points.slice(0, 12).map(t => t.text).join(' ');

/** The casting pass: everyone at once, so looks differ; each person's look fields out (as the model gave them). */
export async function castWhole({ config, settings, graph, people, alsoCalled }) {
  const body = { world: worldSlice(graph), story_opening: openingOf(graph), people: people.map(p => {
    const tps = timePointsOfPerson(graph, p, alsoCalled);
    return { id: p.id, name: p.name, also_called: alsoCalled.get(p.id) ?? [], moments_total: tps.length, known: targetView(p, alsoCalled).known, moments: tps.slice(0, MOMENTS_PER_NODE).map(t => t.text) };
  }) };
  const answer = await ask(config, settings, { callType: 'enrich_casting', cacheType: 'enrich_casting', tier1: prompt('enrich_casting'), body });
  return arr(answer.cast);
}

/** The places pass: every top-level place at once, in one world; era, architecture, look and same_place_as out (as the model gave them). */
export async function placesWhole({ config, settings, graph, places }) {
  const body = { world: worldSlice(graph), story_opening: openingOf(graph), places: places.map(p => {
    const kids = graph.nodes.filter(n => n.kind === 'locations' && n.fields?.parent === p.id).map(n => n.id);
    const own = new Set([...arr(p.time_points), ...graph.nodes.filter(n => kids.includes(n.id)).flatMap(n => arr(n.time_points)), ...graph.time_points.filter(t => t.location === p.id || kids.includes(t.location)).map(t => t.id)]);
    return { id: p.id, name: p.name, known: targetView(p).known, moments: graph.time_points.filter(t => own.has(t.id)).map(t => t.text) };
  }) };
  const answer = await ask(config, settings, { callType: 'enrich_places', cacheType: 'enrich_places', tier1: prompt('enrich_places'), body });
  return arr(answer.places);
}

/** A person's or place's whole-story answer laid over its consolidated fields: the keys it sends win, the id and link keys are not fields. */
export const overlayFields = (fields, { id: _id, inside, ...rest }) => ({ ...fields, ...rest, ...(inside ? { parent: inside } : {}) });

/** Each scene of the story map with its time points, in story order. */
export function scenesOf(storyMap, graph) {
  const at = new Map(graph.time_points.map((t, i) => [t.id, i]));
  return arr(storyMap?.scenes).filter(s => at.has(s.start_time_point) && at.has(s.end_time_point))
    .map(s => ({ scene: s, from: at.get(s.start_time_point), to: at.get(s.end_time_point) }));
}

/**
 * What one scene's staging call sees, assembled by code with no model call: the place and its looks, the people on these time points or
 * just before them, each in the outfit worn here, the story props' looks here, and the moments on either side.
 */
export function sceneBody({ scene, from, to }, graph) {
  const tps = graph.time_points.slice(from, to + 1), ids = new Set(tps.map(t => t.id));
  const touches = n => arr(n.time_points).some(t => ids.has(t));
  const nearby = new Set(graph.time_points.slice(Math.max(0, from - 2), to + 1).flatMap(t => arr(t.cast)));
  const canon = n => (graph.parents?.[n.id] ?? []).find(p => graph.nodes.find(x => x.id === p)?.kind === 'characters') ?? n.id;
  const chars = graph.nodes.filter(n => n.kind === 'characters' && !n.retired && (touches(n) || nearby.has(n.id)));
  const people = [...new Set(chars.map(canon))].map(id => graph.nodes.find(n => n.id === id)).filter(Boolean).map(p => ({ id: p.id, name: p.name, age: p.fields?.age ?? '', look: p.fields?.appearance ?? '',
    outfit: graph.nodes.filter(w => w.kind === 'wardrobe' && arr(w.fields?.worn_by).includes(p.id) && touches(w)).map(w => w.fields?.appearance ?? w.name) }));
  const place = graph.nodes.find(n => n.id === scene.location);
  const story_props = graph.nodes.filter(n => n.kind === 'props' && n.fields?.appearance && touches(n)).map(p => ({ id: p.id, name: p.name, look: p.fields.appearance,
    states: graph.nodes.filter(s => s.kind === 'state' && s.fields?.of_node === p.id && touches(s)).map(s => ({ looks: s.fields.differences, time_points: arr(s.time_points).filter(t => ids.has(t)) })) }));
  const flow = flowOf(graph.nodes);
  return { world: worldSlice(graph), scene: { place: place?.name ?? scene.location_name ?? '', era: place?.fields?.era ?? '', architecture: place?.fields?.architecture ?? '', look: place?.fields?.appearance ?? '', time_of_day: scene.time_of_day ?? '' },
    people, story_props, before: graph.time_points[from - 1]?.text ?? '', after: graph.time_points[to + 1]?.text ?? '', time_points: tps.map(t => ({ id: t.id, text: t.text, ...(flow.get(t.id)?.beat ? { beat: flow.get(t.id).beat } : {}) })) };
}

/** One scene's staging: its moments out, as the model gave them. */
export async function stageScene({ config, settings, part, graph, index }) {
  const body = sceneBody(part, graph);
  const sharedIndex = graph.time_points.length >= 16 ? graph.time_points.slice(0, 64).map(t => ({ id: t.id, text: t.text })) : undefined;
  const tier2 = JSON.stringify({ world: body.world, ...(sharedIndex ? { source_index: sharedIndex } : {}) });
  const answer = await ask(config, settings, { callType: `enrich_scene_${index + 1}`, cacheType: 'enrich_scene', tier1: prompt('enrich_scene'), tier2, body });
  return arr(answer.moments);
}

/** A scene's moments as what gets stored: staging by time point on one node, and the cast the camera sees on each time point. */
export function stagingWrites(moments) {
  const staging = Object.fromEntries(moments.filter(m => m?.time_point).map(({ time_point, ...rest }) => [time_point, rest]));
  const time_point = moments.filter(m => m?.time_point && Array.isArray(m.visible_cast)).map(m => ({ time_point: m.time_point, cast: [...new Set(m.visible_cast.map(v => v?.id).filter(Boolean))] }));
  return { staging, time_point };
}

/** The story props: every prop and the story in, the few props worth a picture out (as the model gave them). All props are optional (Nik 2026-11-03). */
export async function storyProps({ config, settings, graph }) {
  const props = graph.nodes.filter(n => n.kind === 'props' && !n.retired).map(n => ({ id: n.id, name: n.name, time_points: arr(n.time_points) }));
  if (!props.length) return [];
  const body = { world: worldSlice(graph), props, time_points: graph.time_points.map(t => ({ id: t.id, text: t.text })) };
  const answer = await ask(config, settings, { callType: 'enrich_props', cacheType: 'enrich_props', tier1: prompt('enrich_props'), body });
  return arr(answer.props);
}

/** A story prop as Story Atom forms: its look, its states, and its place on every time point it is in; the props already there stay. */
export function propForms(chosen, graph) {
  const onTp = new Map();
  for (const p of chosen) for (const t of arr(p.time_points)) { if (!onTp.has(t)) onTp.set(t, []); onTp.get(t).push(p.node); }
  const time_point = graph.time_points.filter(t => onTp.has(t.id)).map(t => ({ time_point: t.id, props: [...new Set([...arr(t.props), ...onTp.get(t.id)])] }));
  return { props: chosen.map(p => ({ node: p.node, appearance: p.appearance, provenance: p.provenance, evidence: p.evidence })),
    state: chosen.flatMap(p => arr(p.states).map(st => ({ condition: 'other', differences: st.differences, time_points: st.time_points, provenance: st.provenance, evidence: st.evidence, of_node: p.node }))),
    time_point };
}

/** 5-call parallel Macro Compass wave (L1 Roots, L2 Foundations, L3 World, L5 Character Arcs/Goals/Conflicts/Relationships, L5 Plot/Perspective/Motifs). */
export async function runMacroCompassWave({ store, project_id, config, settings, story_map }) {
  const sceneDigest = (story_map.scenes || []).map(s => ({
    scene_id: s.scene_id,
    location: s.location,
    location_name: s.location_name,
    time_of_day: s.time_of_day,
    start_time_point: s.start_time_point,
    end_time_point: s.end_time_point,
    cast: s.cast,
    cast_names: s.cast_names,
    summary: s.summary,
  }));
  const leadCast = (story_map.cast_roster || []).filter(c => !c.is_extra).slice(0, 10).map(c => ({
    id: c.id,
    name: c.name,
    look: c.look,
    scenes: c.scenes,
  }));
  const topLocs = (story_map.location_roster || []).slice(0, 10).map(l => ({
    id: l.id,
    name: l.name,
    look: l.look,
    scenes: l.scenes,
  }));
  const firstTp = story_map.scenes?.[0]?.start_time_point ?? 'time_point_0001';
  const tier2 = JSON.stringify({ scenes: sceneDigest, lead_cast: leadCast, locations: topLocs });

  const specs = [
    {
      callType: 'enrich_macro_l1_roots',
      instructions: 'Synthesize Level 1 Story Roots from the scene digest. For each item include `scenes: [<scene_id>, ...]` and/or `time_points: [<start_time_point>, ...]` where it manifests. Return JSON: { "time": [{"name": "...", "description": "...", "scenes": [], "time_points": []}], "space": [...], "genre": [...], "theme": [...] }.',
      kinds: ['time', 'space', 'genre', 'theme'],
    },
    {
      callType: 'enrich_macro_l2_foundations',
      instructions: 'Synthesize Level 2 Story Foundations from the scene digest. For each item include `scenes: [<scene_id>, ...]` and/or `time_points: [<start_time_point>, ...]` where it manifests. Return JSON: { "setting": [{"name": "...", "description": "...", "scenes": [], "time_points": []}], "era": [...], "tone": [...], "principles": [...] }.',
      kinds: ['setting', 'era', 'tone', 'principles'],
    },
    {
      callType: 'enrich_macro_l3_world',
      instructions: 'Synthesize Level 3 World & Culture from the scene digest. For each item include `scenes: [<scene_id>, ...]` and/or `time_points: [<start_time_point>, ...]` where it manifests. Return JSON: { "world": [{"name": "...", "description": "...", "scenes": [], "time_points": []}], "culture": [...], "events": [...] }.',
      kinds: ['world', 'culture', 'events'],
    },
    {
      callType: 'enrich_macro_l5_character_arcs',
      instructions: 'Synthesize Level 5 Character Goals, Conflicts, Arcs, and Relationships for the lead_cast. For each item include `born_from: [<character_id>]` from lead_cast and `scenes: [<scene_id>, ...]` / `time_points: [<start_time_point>, ...]` where it plays out. Return JSON: { "goals": [...], "conflicts": [...], "arcs": [...], "relationships": [...] }.',
      kinds: ['goals', 'conflicts', 'arcs', 'relationships'],
    },
    {
      callType: 'enrich_macro_l5_plot',
      instructions: 'Synthesize Level 5 Plot Beats, Perspective, and Motifs across the scenes. For each item include `scenes: [<scene_id>, ...]` and `time_points: [<start_time_point>, ...]` for every moment where that beat or motif appears. Return JSON: { "plot": [{"name": "...", "description": "...", "scenes": [], "time_points": []}], "perspective": [...], "motifs": [...] }.',
      kinds: ['plot', 'perspective', 'motifs'],
    },
  ];

  const results = await Promise.all(specs.map(async spec => {
    try {
      const ans = await ask(config, { ...settings, effort: 'low' }, {
        callType: spec.callType,
        cacheType: 'enrich_macro_compass',
        tier1: 'You are Story Atom Macro Compass Synthesizer. Return strict JSON matching the requested keys.',
        tier2,
        body: { task: spec.instructions },
      });
      return { spec, ans };
    } catch {
      return { spec, ans: null };
    }
  }));

  const sceneById = new Map(sceneDigest.map(s => [s.scene_id, s]));
  const resolveMacroTimePoints = x => {
    const out = new Set();
    for (const tp of arr(x?.time_points)) {
      if (typeof tp === 'string' && tp.trim()) out.add(tp.trim());
    }
    for (const scId of arr(x?.scenes)) {
      const sc = sceneById.get(scId);
      if (sc?.start_time_point) out.add(sc.start_time_point);
      if (sc?.end_time_point) out.add(sc.end_time_point);
    }
    if (!out.size && Array.isArray(x?.born_from)) {
      for (const cid of x.born_from) {
        const c = leadCast.find(lc => lc.id === cid);
        for (const scId of arr(c?.scenes)) {
          const sc = sceneById.get(scId);
          if (sc?.start_time_point) out.add(sc.start_time_point);
        }
      }
    }
    return out.size ? [...out] : [firstTp];
  };

  const forms = {};
  for (const { spec, ans } of results) {
    if (!ans || typeof ans !== 'object') continue;
    for (const k of spec.kinds) {
      const items = arr(ans[k]).filter(x => x && typeof x.name === 'string' && x.name.trim());
      if (!items.length) continue;
      forms[k] = items.map(x => ({
        name: x.name.trim(),
        description: String(x.description ?? '').trim(),
        time_points: resolveMacroTimePoints(x),
        ...(Array.isArray(x.born_from) && x.born_from.length ? { born_from: x.born_from } : {}),
      }));
    }
  }
  if (Object.keys(forms).length) {
    await changeGraph(store, { project_id, forms, written_by: ENRICH_WRITER });
  }
  return { calls: specs.length, kinds_written: Object.keys(forms) };
}

// ---------------------------------------------------------------- writes
const withoutTarget = ({ target: _t, window: _w, list: _l, ...rest }) => rest;
const isEvidence = item => item?.provenance === 'evidence';

/** One target's consolidated answer as Story Atom forms. Code adds only the links; every other key is the model's. */
export function formsFor(target, answer, existing = []) {
  const forms = {};
  const same = (kind, test) => existing.find(n => n.kind === kind && test(n))?.id;
  forms[target.kind] = [{ node: target.id, ...withoutTarget(answer.fields) }];
  if (target.kind !== 'characters') return forms;
  forms.wardrobe = arr(answer.wardrobe).map(w => {
    const node = same('wardrobe', n => arr(n.fields?.worn_by).includes(target.id) && nameKey(n.name) === nameKey(w.name));
    return { ...(node ? { node } : {}), ...withoutTarget(w), born_from: [target.id], worn_by: [target.id] };
  });
  forms.state = arr(answer.conditions).map(c => {
    const node = same('state', n => n.fields?.of_node === target.id && nameKey(n.fields?.differences) === nameKey(c.differences));
    return { ...(node ? { node } : {}), ...withoutTarget(c), of_node: target.id };
  });
  forms.action = arr(answer.motion).map(m => {
    const node = same('action', n => nameKey(n.name) === nameKey(m.name) && n.fields?.intensity !== undefined);
    return { ...(node ? { node } : {}), ...withoutTarget(m), born_from: [target.id] };
  });
  for (const k of Object.keys(forms)) if (!forms[k].length) delete forms[k];
  return forms;
}

/** Evidence states are confirmed; inferred states stay suggested. A state the person dropped stays dropped. */
async function confirmEvidenceStates(store, project_id, target, conditions) {
  const evidence = new Set(conditions.filter(isEvidence).map(c => nameKey(c.differences)));
  if (!evidence.size) return 0;
  const states = (await store.list('sa_nodes', { project_id, kind: 'state' }))
    .filter(s => s.fields?.of_node === target.id && evidence.has(nameKey(s.fields?.differences)) && s.fields?.dropped !== true && s.fields?.confirmed !== true);
  await setChoice(store, project_id, states, { confirmed: true, dropped: false });
  return states.length;
}

// ---------------------------------------------------------------- the run
/** The whole enrichment of one project. Returns the run result: {enrichment: {windows, calls, counts_before, counts_after, written, ...}}. */
export async function enrichProject({ store, project_id, config = CONFIG, progress = async () => {} }) {
  const usage = { input_tokens: 0, output_tokens: 0, cached_tokens: 0, by_stage: {} };
  const settings = { ...enrichSettings(config), usage };
  const graph = await readGraph(store, project_id);
  const counts_before = countsOf(graph);
  const targets = targetsOf(graph);
  const alsoCalled = alsoCalledOf(graph);
  const windows = windowsOf(graph.time_points, settings.windowTokens);
  const errors = [];
  let calls = 0;

  // 1. observe: every window in parallel (bounded)
  const perWindow = new Array(windows.length).fill(null);
  await progress(0, 'observe');
  await pool(windows.map((w, i) => [w, i]), settings.parallel, async ([window, i]) => {
    calls++;
    try { perWindow[i] = await observeWindow({ config, settings, targets, window, index: i, alsoCalled }); }
    catch (e) { errors.push({ stage: 'window', window: i + 1, error: String(e?.message ?? e) }); }
  });
  if (windows.length && perWindow.every(w => w === null)) throw new Error('ENRICH_ALL_WINDOWS_FAILED');

  // 2. consolidate: lead targets individually, minor extras batched in chunks of 8 when targets.length > 8
  await progress(1, 'consolidate');
  const consolidated = new Map();
  // Every target is consolidated, with or without observations (Julie 2026-11-02: four cast nodes no window reported on were
  // dropped here and kept no look). With none, the consolidator infers the look from the setting, as its instructions say.
  const withObservations = targets.map(t => ({ target: t, observations: observationsFor(t, perWindow) }));
  const useExtrasBatching = targets.length > 8 && config.batchExtras !== false;
  const leadWithObs = useExtrasBatching
    ? withObservations.filter(x => x.target.kind === 'locations' || (x.target.time_points?.length ?? 0) >= 3)
    : withObservations;
  const extraWithObs = useExtrasBatching
    ? withObservations.filter(x => x.target.kind === 'characters' && (x.target.time_points?.length ?? 0) < 3)
    : [];
  const extraBatches = [];
  for (let i = 0; i < extraWithObs.length; i += 8) extraBatches.push(extraWithObs.slice(i, i + 8));
  const sharedConsolidateTier2 = graph.time_points.length >= 16
    ? JSON.stringify({ world: worldSlice(graph), roster: targets.map(t => targetView(t, alsoCalled)), opening_time_points: graph.time_points.slice(0, 48).map(t => ({ id: t.id, text: t.text })) })
    : '';

  await Promise.all([
    pool(leadWithObs, settings.parallel, async ({ target, observations }) => {
      calls++;
      try { consolidated.set(target.id, await consolidateTarget({ config, settings, target, observations, alsoCalled, sharedTier2: sharedConsolidateTier2 })); }
      catch (e) { errors.push({ stage: 'consolidate', target: target.id, error: String(e?.message ?? e) }); }
    }),
    pool(extraBatches, settings.parallel, async batch => {
      calls++;
      try {
        const batchMap = await consolidateExtrasBatch({ config, settings, batch, alsoCalled });
        for (const [k, v] of batchMap.entries()) consolidated.set(k, v);
      } catch (e) {
        errors.push({ stage: 'consolidate_extras', targets: batch.map(x => x.target.id), error: String(e?.message ?? e) });
      }
    }),
  ]);

  // 2b. outfits: each person in 3 or more time points gets one call over all of them; the timeline is their wardrobe (Nik 2026-11-03)
  const dressed = targets.filter(t => t.kind === 'characters' && timePointsOfPerson(graph, t, alsoCalled).length >= OUTFIT_MIN_TIME_POINTS && consolidated.has(t.id));
  await pool(dressed, settings.parallel, async target => {
    calls++;
    try { consolidated.get(target.id).wardrobe = await outfitTimeline({ config, settings, target, graph, alsoCalled }); }
    catch (e) { errors.push({ stage: 'outfits', target: target.id, error: String(e?.message ?? e) }); }
  });

  // 2c. whole-story passes: everyone cast together, every place in one world. Their answers replace the per-target look fields.
  const overlay = list => { for (const a of list) if (consolidated.has(a?.id)) consolidated.get(a.id).fields = overlayFields(consolidated.get(a.id).fields, a); };
  const people = targets.filter(t => t.kind === 'characters'), places = targets.filter(t => t.kind === 'locations');
  await Promise.all([
    people.length ? (async () => { calls++; try { overlay(await castWhole({ config, settings, graph, people, alsoCalled })); } catch (e) { errors.push({ stage: 'casting', error: String(e?.message ?? e) }); } })() : null,
    places.length ? (async () => { calls++; try { overlay(await placesWhole({ config, settings, graph, places })); } catch (e) { errors.push({ stage: 'places', error: String(e?.message ?? e) }); } })() : null,
  ]);

  // 3. write: one batched changeGraph transaction across all consolidated targets
  await progress(2, 'write');
  const written = Object.fromEntries(ENRICH_KINDS.map(k => [k, 0]));
  const rejected = [];
  const existing = await store.list('sa_nodes', { project_id });
  const batchForms = {};
  for (const target of targets) {
    const answer = consolidated.get(target.id);
    if (!answer) continue;
    const forms = formsFor(target, answer, existing);
    for (const [kind, entries] of Object.entries(forms)) {
      batchForms[kind] = [...(batchForms[kind] || []), ...entries];
      written[kind] += entries.length;
    }
  }
  if (Object.keys(batchForms).length) {
    const result = await changeGraph(store, { project_id, forms: batchForms, written_by: ENRICH_WRITER });
    rejected.push(...result.rejected);
  }
  for (const target of targets) {
    const answer = consolidated.get(target.id);
    if (answer?.conditions?.length) {
      await confirmEvidenceStates(store, project_id, target, answer.conditions);
    }
  }

  // 3b. the story props, after the people and places
  let props_chosen = 0;
  try {
    if (graph.nodes.some(n => n.kind === 'props' && !n.retired)) calls++;
    const chosen = await storyProps({ config, settings, graph });
    props_chosen = chosen.length;
    if (chosen.length) {
      const result = await changeGraph(store, { project_id, forms: propForms(chosen, graph), written_by: ENRICH_WRITER });
      rejected.push(...result.rejected);
      for (const p of chosen) await confirmEvidenceStates(store, project_id, { id: p.node }, arr(p.states));
    }
  } catch (e) { errors.push({ stage: 'props', error: String(e?.message ?? e) }); }

  // The world read, in its place after the writes; the staging layer below reads it.
  if (config.macroCompass === true || (config.macroCompass !== false && graph.time_points.length >= 8)) {
    calls += (await runMacroCompassWave({ store, project_id, config, settings, story_map: await compileStoryMap(store, project_id) })).calls;
  }

  // 3c. scene staging: one short call per scene, all in parallel, with the people, outfits, place and props already written
  let story_map = await compileStoryMap(store, project_id);
  let staged = 0;
  if (config.sceneStaging !== false) {
    const now = await readGraph(store, project_id);
    await progress(2, 'stage');
    await pool(scenesOf(story_map, now).map((part, index) => ({ part, index })), settings.parallel, async ({ part, index }) => {
      calls++;
      try {
        const { staging, time_point } = stagingWrites(await stageScene({ config, settings, part, graph: now, index }));
        if (!Object.keys(staging).length) return;
        const id = `information_scene_staging_${part.scene.start_time_point}`, fields = { staging };
        const had = await store.get('sa_nodes', { project_id, id });
        if (had) await store.update('sa_nodes', { project_id, id }, { fields });
        else await createNode(store, { project_id, id, kind: 'information', name: `scene staging ${part.scene.start_time_point}`, fields, time_points: Object.keys(staging) });
        rejected.push(...(await changeGraph(store, { project_id, forms: { time_point }, written_by: ENRICH_WRITER })).rejected);
        staged += Object.keys(staging).length;
      } catch (e) { errors.push({ stage: 'scene', scene: part.scene.scene_id, error: String(e?.message ?? e) }); }
    });
    story_map = await compileStoryMap(store, project_id);
  }
  try {
    await store.update('sa_projects', { id: project_id }, {
      story_map: {
        spoiler_line: story_map.spoiler_line,
        scenes: story_map.scenes,
        board_candidates: story_map.board_candidates,
        output_guides: story_map.output_guides,
      },
    });
  } catch { /* live DB without story_map column still completes enrichment */ }

  const counts_after = countsOf(await readGraph(store, project_id));
  return { enrichment: { windows: windows.length, calls, targets: targets.length, props_chosen, staged_time_points: staged, counts_before, counts_after, written,
    story_map_scenes: story_map.scenes.length, story_map_boards: story_map.board_candidates.length, usage,
    ...(rejected.length ? { rejected } : {}), ...(errors.length ? { errors } : {}) } };
}

/**
 * story_atom_enrich_start: one live enrichment run per project. A second call while one runs returns that run
 * (already_running); once done it returns the finished run (done) until `force` starts a new one.
 */
export async function startEnrichment(store, { project_id, force = false }, { config = CONFIG } = {}) {
  const runs = (await store.list('sa_runs', { project_id, kind: ENRICH_KIND }, { order: 'created_at.desc' }));
  const live = runs.find(r => r.status === 'running' && isLive(r.id));
  if (live) return { run: live.id, status: 'already_running', done: false };
  if (runs[0]?.status === 'done' && !force) return { run: runs[0].id, status: 'done', done: true };   // the latest run finished: nothing to redo
  const started = await startBackgroundRun(store, { project_id, kind: ENRICH_KIND, jobs: 3,
    work: async ({ progress }) => enrichProject({ store, project_id, config, progress }) });
  return { run: started.run, status: 'running', done: false };
}
