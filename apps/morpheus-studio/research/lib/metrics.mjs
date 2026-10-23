// Metrics for one finished run. Read-only measurement of the graph and the call log; nothing here writes, blocks or
// fixes anything (13d). The gold file is for scoring only and is never shown to a model.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { readStore } from './store.mjs';

const GOLD_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'gold');
// Story Atom levels (config/level_dag.json), for counting what each level gained
const LEVELS = Object.fromEntries([[1, 'time space genre theme'], [2, 'setting era principles tone story_time time_of_day'], [3, 'world culture existence advancements events'], [4, 'characters locations props factions narratives information'],
  [5, 'goals conflicts arcs plot perspective narrator relationships motifs character_interior'], [6, 'color media_style sound ambience wardrobe camera action dialogue narrative_voice progression']].flatMap(([l, ks]) => ks.split(' ').map(k => [k, l])));
const isGroupNode = n => /^(kind:\s*)?group\b/i.test(String(n.description || '').trim()) || /\bkind:\s*group\b/i.test(String(n.description || ''));
const pairKey = (a, b) => (a < b ? a + '|' + b : b + '|' + a);
const ws = s => String(s).replace(/\s+/g, ' ').trim();

/**
 * Identity clusters over character->character born_from edges and identity_of fields. An identity is a ROOT (a
 * character others point at that points at no character itself); its members are every character below it. A node with
 * two identity parents (e.g. "A couple" under both partners) belongs to both identities without fusing them.
 */
export function identityClusters(tables) {
  const nodes = tables.sa_nodes.filter(n => !n.fields?._retired);
  const chars = new Map(nodes.filter(n => n.kind === 'characters').map(n => [n.id, n]));
  const links = [];
  for (const e of tables.sa_edges || []) if (chars.has(e.child_id) && chars.has(e.parent_id)) links.push([e.child_id, e.parent_id, 'born_from']);
  for (const c of chars.values()) if (c.fields?.identity_of && chars.has(c.fields.identity_of) && c.fields.identity_of !== c.id) links.push([c.id, c.fields.identity_of, 'identity_of']);
  const kids = new Map(), hasParent = new Set();
  for (const [c, p] of links) { if (!kids.has(p)) kids.set(p, new Set()); kids.get(p).add(c); hasParent.add(c); }
  const roots = [...kids.keys()].filter(p => !hasParent.has(p));
  const below = root => { const seen = new Set(), stack = [...kids.get(root)]; while (stack.length) { const x = stack.pop(); if (seen.has(x) || x === root) continue; seen.add(x); stack.push(...(kids.get(x) || [])); } return [...seen]; };
  const clusters = roots.map(head => { const m = below(head).sort(); return { identity: head, name: chars.get(head).name, members: m, member_names: m.map(x => chars.get(x).name) }; })
    .sort((a, b) => b.members.length - a.members.length);
  return { chars, links, clusters };
}

export function scoreGold(clusters, chars, gold, baselineIds = null) {
  const goldOf = new Map();
  for (const [name, ids] of Object.entries(gold.identities)) for (const id of ids) goldOf.set(id, name);
  const neutral = new Set(gold.neutral || []);
  // a node created in Stage 2 (a new canonical identity node) is not a source reference: it links its members but is not scored itself
  const scored = id => chars.has(id) && !neutral.has(id) && !isGroupNode(chars.get(id)) && (!baselineIds || baselineIds.has(id));
  const goldPairs = new Set();
  for (const ids of Object.values(gold.identities)) { const p = ids.filter(scored); for (let i = 0; i < p.length; i++) for (let j = i + 1; j < p.length; j++) goldPairs.add(pairKey(p[i], p[j])); }
  const pred = new Set();
  for (const c of clusters) { const m = [c.identity, ...c.members].filter(scored); for (let i = 0; i < m.length; i++) for (let j = i + 1; j < m.length; j++) pred.add(pairKey(m[i], m[j])); }
  let tp = 0; for (const p of pred) if (goldPairs.has(p)) tp++;
  const precision = pred.size ? tp / pred.size : (goldPairs.size ? 0 : 1);
  const recall = goldPairs.size ? tp / goldPairs.size : 1;
  const f1 = precision + recall ? (2 * precision * recall) / (precision + recall) : 0;
  const wrong = [...pred].filter(p => !goldPairs.has(p)).slice(0, 20);
  // gold identities fully gathered (every scored member in one cluster)
  const clusterOf = new Map(); clusters.forEach((c, i) => [c.identity, ...c.members].forEach(id => clusterOf.set(id, i)));
  let complete = 0;
  for (const ids of Object.values(gold.identities)) { const p = ids.filter(scored); const k = new Set(p.map(id => clusterOf.get(id) ?? 'none:' + id)); if (k.size === 1 && !String([...k][0]).startsWith('none')) complete++; }
  return { gold_pairs: goldPairs.size, predicted_pairs: pred.size, correct_pairs: tp, precision: +precision.toFixed(3), recall: +recall.toFixed(3), f1: +f1.toFixed(3),
    gold_identities: Object.keys(gold.identities).length, gold_identities_complete: complete, wrong_pairs: wrong, pairs: [...pred].sort() };
}

function callStats(file) {
  const by = {}; let total = { calls: 0, failed: 0, input: 0, cached: 0, output: 0, ms: 0 };
  if (!fs.existsSync(file)) return { by_stage: by, total };
  for (const line of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
    if (!line) continue; const c = JSON.parse(line);
    const s = (by[c.stage] ??= { calls: 0, failed: 0, input: 0, cached: 0, output: 0, ms: 0 });
    for (const t of [s, total]) { t.calls++; if (!c.ok) t.failed++; t.input += c.input || 0; t.cached += c.cached || 0; t.output += c.output || 0; t.ms += c.ms || 0; }
  }
  return { by_stage: by, total };
}

function applyStats(file) {
  const by = {};
  if (!fs.existsSync(file)) return by;
  for (const line of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
    if (!line) continue; const a = JSON.parse(line);
    const s = (by[a.stage] ??= { jobs: 0, written: 0, rejected: 0, empty_jobs: 0 });
    s.jobs++; s.written += a.written || 0; s.rejected += a.rejected || 0; if (a.empty) s.empty_jobs++;
  }
  return by;
}

/** All metrics for a run dir ({store/, calls.jsonl, applies.jsonl, run.json}). baselineDir = the Stage 1 store the run started from. */
export function measure(runDir, { baselineDir, goldFile, sourceIds } = {}) {
  const t = readStore(path.join(runDir, 'store'));
  const base = baselineDir ? readStore(baselineDir) : null;
  const active = t.sa_nodes.filter(n => !n.fields?._retired);
  const byId = new Map(active.map(n => [n.id, n]));
  const kinds = {}; for (const n of active) kinds[n.kind] = (kinds[n.kind] || 0) + 1;
  const { chars, clusters } = identityClusters(t);
  const inCluster = new Set(clusters.flatMap(c => [c.identity, ...c.members]));
  // floating: an active node with no born_from edge in or out (no parent, no child)
  const touched = new Set(); for (const e of t.sa_edges || []) { if (byId.has(e.child_id) && byId.has(e.parent_id)) { touched.add(e.child_id); touched.add(e.parent_id); } }
  const floating = active.filter(n => !touched.has(n.id));
  const floatingByKind = {}; for (const n of floating) floatingByKind[n.kind] = (floatingByKind[n.kind] || 0) + 1;
  const semantic = {}; let semanticTotal = 0;
  for (const n of active) for (const r of n.fields?._semantic_relations || []) { semantic[r.relation] = (semantic[r.relation] || 0) + 1; semanticTotal++; }
  const dialogue = active.filter(n => n.kind === 'dialogue');
  const spoken = dialogue.filter(n => (n.fields?._semantic_relations || []).some(r => r.relation === 'spoken_by')).length;
  // dialogue byte-exact: the dialogue text occurs exactly in the source text (and whitespace-normalised); and unchanged from Stage 1
  const src = (t.sa_sources || []).map(s => s.text || '').join('\n'), srcWs = ws(src);
  const exact = dialogue.filter(d => src.includes(d.name)).length, exactWs = dialogue.filter(d => srcWs.includes(ws(d.name))).length;
  let changed = null, removedFromSource = null;
  if (base) {
    const bd = new Map(base.sa_nodes.filter(n => n.kind === 'dialogue').map(n => [n.id, n.name]));
    changed = dialogue.filter(d => bd.has(d.id) && bd.get(d.id) !== d.name).length;
    const ids = new Set(base.sa_nodes.map(n => n.id));
    removedFromSource = t.sa_nodes.filter(n => ids.has(n.id) && n.fields?._retired).length;
  }
  const retired = t.sa_nodes.length - active.length;
  const out = {
    nodes: active.length, nodes_by_kind: kinds, born_from_edges: (t.sa_edges || []).length,
    identity: { characters: chars.size, groups: clusters.length, grouped_nodes: clusters.reduce((n, c) => n + c.members.length, 0),
      floating_characters: [...chars.keys()].filter(id => !inCluster.has(id) && !touched.has(id)).length,
      ungrouped_characters: chars.size - inCluster.size, clusters: clusters.map(c => ({ identity: c.name, members: c.member_names })) },
    floating: { total: floating.length, by_kind: floatingByKind },
    relationships: { relationship_nodes: kinds.relationships || 0, semantic_facts: semanticTotal, by_relation: semantic, dialogue_with_speaker: spoken },
    dialogue: { total: dialogue.length, byte_exact: exact, byte_exact_pct: dialogue.length ? +(100 * exact / dialogue.length).toFixed(1) : null,
      ws_exact: exactWs, changed_since_stage1: changed },
    retired, retired_source_nodes: removedFromSource,
    speaker_cues: speakerCueAgreement(t, active),
    stage1: stage1Metrics(t, active),
    extra: { l1_l3_nodes: active.filter(n => (LEVELS[n.kind] ?? 9) <= 3 && n.kind !== 'time_of_day').length, l5_nodes: active.filter(n => LEVELS[n.kind] === 5).length,
      locations_nested: active.filter(n => n.kind === 'locations' && n.fields?.parent).length, props_owned: active.filter(n => n.kind === 'props' && n.fields?.owner).length,
      location_parent_loops: (() => { const par = new Map(active.filter(n => n.kind === 'locations' && n.fields?.parent).map(n => [n.id, n.fields.parent])); let loops = 0; for (const start of par.keys()) { const seen = new Set([start]); let x = par.get(start); while (x && par.has(x) && !seen.has(x)) { seen.add(x); x = par.get(x); } if (x === start) loops++; } return loops; })(),   // locations on a parent loop (A inside B inside A)
      wardrobe_worn: active.filter(n => n.kind === 'wardrobe' && n.fields?.worn_by?.length).length },
    calls: callStats(path.join(runDir, 'calls.jsonl')), applies: applyStats(path.join(runDir, 'applies.jsonl')),
  };
  if (goldFile) {
    const gold = JSON.parse(fs.readFileSync(path.join(GOLD_DIR, goldFile), 'utf8'));
    const { clusters: cl, chars: ch } = identityClusters(t);
    // scored nodes: the hand-checked baseline cast; for runs that start before Stage 1, only those of its nodes that this run's Stage 1 also wrote (new ids the gold never saw are not scored, and are counted below)
    const baseIds = base ? new Set(base.sa_nodes.map(n => n.id)) : null;
    // a Stage 1 id is scored when the baseline has it or the gold names it (gold ids are each read from the source)
    const goldIds = new Set([...Object.values(gold.identities).flat(), ...(gold.neutral || [])]);
    const scoredIds = sourceIds ? new Set(sourceIds.filter(id => !baseIds || baseIds.has(id) || goldIds.has(id))) : baseIds;
    out.gold = scoreGold(cl, ch, gold, scoredIds);
    if (sourceIds) out.gold.unscored_grouped = cl.flatMap(c => [c.identity, ...c.members]).filter(id => !scoredIds.has(id) && sourceIds.includes(id)).length;
  }
  return out;
}

/** Score an existing project store (e.g. the earlier Opus run) the same way, for reference rows. */
export function measureStore(storeDir, goldFile, baselineDir = null) {
  const t = readStore(storeDir);
  const baseIds = baselineDir ? new Set(readStore(baselineDir).sa_nodes.map(n => n.id)) : null;
  const { clusters, chars } = identityClusters(t);
  const gold = goldFile ? scoreGold(clusters, chars, JSON.parse(fs.readFileSync(path.join(GOLD_DIR, goldFile), 'utf8')), baseIds) : null;
  return { groups: clusters.length, grouped_nodes: clusters.reduce((n, c) => n + c.members.length, 0), gold, clusters: clusters.map(c => ({ identity: c.name, members: c.member_names })) };
}

/** Stage 1 measures (read-only): fragment names = a character name with a word that never occurs as a whole word in the source (a split cue such as "OMMY"). */
export function stage1Metrics(t, active) {
  const src = (t.sa_sources || []).map(s => s.text || '').join('\n');
  const words = new Set(src.toLowerCase().match(/[\p{L}\p{N}']+/gu) || []);
  const chars = active.filter(n => n.kind === 'characters');
  const fragments = chars.filter(c => (String(c.name).toLowerCase().match(/[\p{L}\p{N}']+/gu) || []).some(w => !words.has(w) && w !== 'unnamed'));   // 'unnamed' is the model's own label, not a source word
  const tps = new Set(); for (const n of active) for (const x of n.time_points || []) tps.add(x);
  // dialogue tagged right: its text (whitespace-normalised) occurs in the text of its own time points, each widened by one
  // neighbour on either side (a line may cross a time-point edge). Measures time-point attribution when one job covers several points.
  const tpRows = [...(t.sa_time_points || [])].sort((a, b) => a.order - b.order), at = new Map(tpRows.map((r, i) => [r.id, i]));
  const dlg = active.filter(n => n.kind === 'dialogue');
  const tagOk = dlg.filter(d => (d.time_points || []).some(id => at.has(id) && ws(tpRows.slice(Math.max(0, at.get(id) - 1), at.get(id) + 2).map(r => r.text || '').join(' ')).includes(ws(d.name)))).length;
  return { dialogue: dlg.length, dialogue_chars: dlg.reduce((n, d) => n + ws(d.name).length, 0), dialogue_tag_ok_pct: dlg.length ? +(100 * tagOk / dlg.length).toFixed(1) : null,
    nodes: active.length, characters: chars.length, fragment_characters: fragments.length, fragment_pct: chars.length ? +(100 * fragments.length / chars.length).toFixed(1) : null,
    fragment_names: fragments.map(c => c.name).slice(0, 40), time_points_covered: tps.size, nodes_per_time_point: tps.size ? +(active.length / tps.size).toFixed(2) : null };
}


/**
 * Speaker estimate (read-only, screenplays): for each spoken_by fact, the nearest cue line (short, all caps, not a scene
 * heading) above the line's first occurrence in the source, against the target's name, its identity parents and its
 * members. A heuristic: lines under 12 characters (they can match elsewhere in the source) and lines with no cue found
 * are not counted.
 */
export function speakerCueAgreement(t, active) {
  const src = (t.sa_sources || []).map(s => s.text || '').join('\n');
  const byId = new Map(active.map(n => [n.id, n]));
  const par = new Map(), kid = new Map();
  for (const e of t.sa_edges || []) { (par.get(e.child_id) ?? par.set(e.child_id, []).get(e.child_id)).push(e.parent_id); (kid.get(e.parent_id) ?? kid.set(e.parent_id, []).get(e.parent_id)).push(e.child_id); }
  const norm = s => String(s).toUpperCase().replace(/\(.*?\)/g, '').replace(/[^A-Z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
  let agree = 0, differ = 0, noCue = 0;
  for (const d of active) {
    if (d.kind !== 'dialogue') continue;
    const f = (d.fields?._semantic_relations || []).find(r => r.relation === 'spoken_by'); if (!f) continue;
    const at = src.indexOf(d.name); if (at < 0 || String(d.name).trim().length < 12) { noCue++; continue; }
    const cue = src.slice(Math.max(0, at - 400), at).split('\n').reverse().map(l => l.trim()).filter(Boolean)
      .find(l => /^[A-Z0-9 .'\-]+(\s*\(.*\))?$/.test(l) && /[A-Z]{2}/.test(l) && !/^(INT|EXT)\b/.test(l) && l.length < 40);
    if (!cue) { noCue++; continue; }
    const c = norm(cue), names = [f.target, ...(par.get(f.target) || []), ...(kid.get(f.target) || [])].map(id => byId.get(id)).filter(Boolean).map(n => norm(n.name));
    if (names.some(n => n && (n === c || n.split(' ').includes(c) || c.split(' ').every(w => n.split(' ').includes(w))))) agree++; else differ++;
  }
  return { checked: agree + differ, agree, differ, no_cue: noCue, agree_pct: agree + differ ? +(100 * agree / (agree + differ)).toFixed(1) : null };
}
