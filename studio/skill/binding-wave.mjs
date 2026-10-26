// EXP-022: Graph Binding over ONE frozen, cached prompt prefix (config.bindingMode / BINDING_MODE).
//   'lenses' (arm E, PLAN-007): the Story Atom Treatment's Level 4/5/6 "Correct & Create" lens prompts, one standalone call per item,
//            over Prefix C0 = the frozen Time Graph. Wave 3 (characters, locations, props) -> Prefix C3 = C0 + wave 3 outputs ->
//            wave 4 (wardrobe, dialogue). The natural outputs are recorded whole; what fits a Story Atom form is written as given.
//   'wave'   (arm D): see runWaveBinding.
// The prefix is byte-identical for every call that reads it (fixed order and formatting, no timestamps or per-call values), and every
// call that reads it sends the same response_format (the API puts the schema in front of the system message, so a different schema
// is a different prefix). A small warm-up call writes the cache before each wave; then the whole wave goes out at once.
import { readFileSync } from 'node:fs';
import {
  readGraph, writeCharacterGroups, writeFacts, writeNotes, send, newTally, recordWrite, guard, chunkOf, uniq,
  sameAsFacts, pickCanonical, writeLocationParents, normName,
} from './binding.mjs';
import { answerOf } from '../pregraph.mjs';
import { responseFormat, hash } from './schema.mjs';
import { normName as mentionKeyName } from '../windows.mjs';

/** The slice id of a time point mention: the same key mentions.mjs (tpMentions) gives it, so an answer that names it resolves it. */
const tpMentionId = (tp, text) => `mention:${tp}:${mentionKeyName(text)}`;

const LENS_DIR = new URL('./prompts/lenses/', import.meta.url);
const lensText = name => readFileSync(new URL(`${name}.md`, LENS_DIR), 'utf8').replace(/\r\n/g, '\n').trim();
const oneLine = s => String(s ?? '').replace(/\s+/g, ' ').trim();

// ---------------------------------------------------------------- the frozen Time Graph (part b of the prefix)
const INDEX_KINDS = ['characters', 'locations', 'props', 'wardrobe', 'time_of_day'];
const TP_KINDS = [['locations', 'places'], ['characters', 'cast'], ['props', 'props'], ['wardrobe', 'wardrobe'], ['time_of_day', 'time of day'], ['dialogue', 'dialogue'], ['action', 'action']];
const TP_NOTES = /^(time_point_\d+) notes$/;
const fieldText = v => (Array.isArray(v) ? v.map(x => (typeof x === 'string' ? x : x?.id ?? JSON.stringify(x))).join(', ') : typeof v === 'object' && v ? JSON.stringify(v) : String(v));

/**
 * The whole graph as text: a node index (characters, locations, props, wardrobe, time of day: id | name | fields | born_from | notes),
 * then every time point in story order with its verbatim text, the nodes at it by kind, the time point mentions with their slice ids
 * (mention:<time point>:<words>) and every relation whose source sits there. Pure and deterministic: the same graph gives the same bytes.
 */
export function renderTimeGraph(g) {
  const out = ['TIME-POINT GRAPH (every time point in story order with its verbatim text and the nodes written at it; point at a node by its id)'];
  const rels = new Map();
  for (const s of [...g.semantic].sort((a, b) => `${a.node}|${a.relation}|${a.target}`.localeCompare(`${b.node}|${b.relation}|${b.target}`))) {
    if (!rels.has(s.node)) rels.set(s.node, []);
    rels.get(s.node).push(`${s.relation} ${s.target}${s.position ? ` (${s.position})` : ''}`);
  }
  out.push('NODE INDEX');
  for (const kind of INDEX_KINDS) {
    const list = [...g.nodes.values()].filter(n => n.kind === kind).sort((a, b) => a.id.localeCompare(b.id));
    if (!list.length) continue;
    out.push(`[${kind}]`);
    for (const n of list) {
      const parts = [n.id, oneLine(n.name)];
      if (n.description) parts.push('description: ' + oneLine(n.description));
      for (const k of Object.keys(n.fields ?? {}).sort()) {
        const v = n.fields[k];
        if (k === 'notes' || v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length)) continue;
        parts.push(`${k}: ${oneLine(fieldText(v))}`);
      }
      const born = [...(g.parents[n.id] ?? [])].sort();
      if (born.length) parts.push('born_from: ' + born.join(', '));
      if (rels.has(n.id)) parts.push(rels.get(n.id).join('; '));
      const notes = oneLine(n.fields?.notes ?? '');
      if (notes) parts.push('notes: ' + notes);
      out.push(parts.join(' | '));
    }
  }
  const at = new Map(g.tps.map(t => [t.id, []]));
  for (const n of [...g.nodes.values()].sort((a, b) => a.id.localeCompare(b.id))) for (const t of n.time_points ?? []) at.get(t)?.push(n);
  out.push('TIME POINTS');
  for (const t of g.tps) {
    out.push(`[${t.id}] ${oneLine(t.text)}`);
    const here = at.get(t.id) ?? [];
    for (const [kind, label] of TP_KINDS) {
      const ids = here.filter(n => n.kind === kind).map(n => n.id);
      if (ids.length) out.push(`  ${label}: ${ids.join(', ')}`);
    }
    // relations of the dialogue and action nodes, on the time point they start at
    for (const n of here.filter(x => (x.kind === 'dialogue' || x.kind === 'action') && x.time_points[0] === t.id)) {
      const extra = [...(rels.get(n.id) ?? []), ...(oneLine(n.fields?.notes) ? ['notes: ' + oneLine(n.fields.notes)] : [])];
      if (extra.length) out.push(`  ${n.id}: ${extra.join('; ')}`);
    }
    for (const n of here.filter(x => x.kind === 'information' && TP_NOTES.exec(String(x.name ?? ''))?.[1] === t.id)) {
      for (const line of String(n.fields?.notes ?? '').split('\n').map(oneLine).filter(Boolean)) {
        const m = /^mentions: (.*)$/.exec(line);
        if (!m) { out.push(`  notes: ${line}`); continue; }
        let list; try { list = [].concat(JSON.parse(m[1])); } catch { list = [m[1]]; }
        out.push('  mentions: ' + list.filter(x => typeof x === 'string').map(x => `${tpMentionId(t.id, x)} ("${x}")`).join(', '));
      }
    }
  }
  return out.join('\n');
}

// ---------------------------------------------------------------- one call over the frozen prefix
const sum = (rows, k) => rows.reduce((n, r) => n + (Number(r?.[k]) || 0), 0);
/** The build's prompt_cache_key: one per build (project + prefix hash), so every call of a wave lands on the same cache. */
export const buildKey = (project, prefix) => `binding_${hash(project).slice(0, 8)}_${hash(prefix).slice(0, 12)}`;

/**
 * One direct call: system = the frozen prefix, user = the call's own text (procedure + list). format = the wave's one response
 * format (or null). Up to `attempts` tries while the answer does not parse. Records one 'model' row (tokens, cached tokens, cache hit
 * rate, rate-limit waits, ms) and returns {decision, text, row}.
 */
export async function prefixCall(ctx, { callType, round, job, prefix, user, format = null, key, effort, maxTokens, attempts = 2, parse = true }) {
  const { config, ask, record, project, signal } = ctx;
  const t0 = Date.now(), started = new Date();
  const tries = [];
  let decision = null, text = '', outcome = 'unparsed';
  for (let i = 0; i < attempts && !signal?.aborted; i++) {
    let out;
    try {
      out = await ask({ callType, model: config.repairModel, messages: [{ role: 'system', content: prefix }, { role: 'user', content: user }],
        responseFormat: format ? responseFormat('binding_answer', format) : undefined, cacheKey: key, effort: effort ?? config.bindingEffort ?? 'high',
        maxTokens: maxTokens ?? config.repairMaxTokens, signal, config });
    } catch (e) { outcome = 'failed'; tries.push({ error: String(e?.message ?? e).slice(0, 300) }); continue; }
    tries.push({ input: out?.input, cached: out?.cached, output: out?.output, reasoning: out?.reasoning, rate_limited: out?.rate_limited ?? 0, rate_wait_ms: out?.rate_wait_ms ?? 0 });
    text = String(out?.text ?? '');
    if (!parse) { outcome = 'answered'; break; }
    try {
      const d = answerOf(text);
      if (d && typeof d === 'object' && !Array.isArray(d)) { decision = d; outcome = 'answered'; break; }
    } catch { /* not JSON: tried again */ }
    outcome = 'unparsed';
  }
  const input = sum(tries, 'input'), cached = sum(tries, 'cached');
  const row = {
    kind: 'model', stage: `binding_${round}_${callType.replace(/^binding_/, '')}`, mode: 'binding', binding_mode: config.bindingMode, round, job, call_type: callType,
    provider: config.provider, model: config.repairModel, effort: effort ?? config.bindingEffort ?? 'high', project,
    input_tokens: input, output_tokens: sum(tries, 'output'), reasoning_tokens: sum(tries, 'reasoning'), total_tokens: input + sum(tries, 'output'),
    cached_tokens: cached, uncached_tokens: input - cached, cache_hit: input ? +(cached / input).toFixed(3) : 0, cache_key: key, prefix_hash: hash(prefix),
    prefix_chars: prefix.length, user_chars: user.length, response_format: format ? 'json_schema' : 'none',
    rate_limited: sum(tries, 'rate_limited'), rate_wait_ms: sum(tries, 'rate_wait_ms'),
    ms: Date.now() - t0, attempts: tries.length, outcome, raw: text.slice(0, 4000), decision,
    started_at: started.toISOString(), ended_at: new Date().toISOString(),
  };
  await record(row);
  return { decision, text, row };
}

/** The warm-up: a tiny call on the same prefix, format and key, so the cache holds the prefix before the wave goes out. */
export async function warmUp(ctx, { round, prefix, format = null, key, effort }) {
  return prefixCall(ctx, { callType: 'binding_warmup', round, job: `warmup_${round}`, prefix, user: 'Cache warm-up. Reply with the smallest valid answer: an empty JSON object, or the answer form with every list empty.', format, key, effort, maxTokens: 4000, attempts: 1, parse: false });
}

// ---------------------------------------------------------------- arm E: PLAN-007 lenses
export const LENSES = {
  wave3: [{ id: '8A_characters', item: 'characters', file: '13_l4_characters' }, { id: '8B_locations', item: 'locations', file: '14_l4_locations' }, { id: '8C_props', item: 'props', file: '15_l4_props' }],
  wave4: [{ id: '10C_wardrobe', item: 'wardrobe', file: '18_l5_wardrobe' }, { id: '14F_dialogue', item: 'dialogue', file: '30_l6_dialogue' }],
};
const LENS_ASK = 'Emit the JSON object of section EMIT STRUCTURE for this one item only, covering the whole story: one JSON object, nothing else.';
/** Prefix C0 of arm E: the constitutional framing, this build's C0 note, the frozen Time Graph. */
export const lensPrefixC0 = g => [lensText('_system_framing'), lensText('_c0_environment'), '# PREFIX C0', renderTimeGraph(g)].join('\n\n');
/** Prefix C3 = C0 + the wave 3 outputs as emitted (fixed lens order). */
export const lensPrefixC3 = (c0, outputs) => [c0, '# PREFIX C3 (wave 3 outputs: Level 4 entity reconciliation, as emitted)',
  ...LENSES.wave3.map(l => `## ${l.id} (${l.item})\n${JSON.stringify(outputs[l.id] ?? null)}`)].join('\n\n');

const arr = v => (Array.isArray(v) ? v : []);
const str = v => (typeof v === 'string' ? v.trim() : '');
const lensMaxTokens = config => Number(config.bindingLensMaxTokens) || 100000;

async function lensWave(ctx, round, prefix, lenses) {
  const key = buildKey(ctx.project, prefix);
  const effort = ctx.config.bindingEffort ?? 'high';
  await warmUp(ctx, { round, prefix, key, effort });
  const res = await Promise.all(lenses.map(l => prefixCall(ctx, {
    callType: `binding_lens_${l.item}`, round, job: l.id, prefix, user: `${lensText(l.file)}\n\n${LENS_ASK}`, key, effort, maxTokens: lensMaxTokens(ctx.config),
  })));
  const outputs = {};
  lenses.forEach((l, i) => { outputs[l.id] = res[i].decision ?? { raw_semantic_output: res[i].text }; });
  for (const l of lenses) await ctx.record({ kind: 'lens_output', round, lens: l.id, item: l.item, output: outputs[l.id] });
  return outputs;
}

/**
 * Arm E. Waves: C0 -> (characters, locations, props) -> C3 -> (wardrobe, dialogue). Then the writes, in order: character groups,
 * place merges, place parents (and fixtures named in a room's contents), mentions, prop merges, wardrobe owners, speakers.
 * Each answer is written on the node it names; ids the graph does not hold are written as text. Returns the counts.
 */
export async function runLensBinding(ctx) {
  const t0 = Date.now();
  const M = await import('./mentions.mjs');
  const g0 = await readGraph(ctx);
  await M.emitLoop(ctx, { loop: 'R0', round: 0, label: 'before Binding (Time Graph output)' });
  const c0 = lensPrefixC0(g0);
  const w3 = await lensWave(ctx, 3, c0, LENSES.wave3);
  const c3 = lensPrefixC3(c0, w3);
  const w4 = await lensWave(ctx, 4, c3, LENSES.wave4);
  const waves_ms = Date.now() - t0;
  const stats = await guard(ctx, 'lens writes', () => writeLenses(ctx, g0, { ...w3, ...w4 }), { error: true });
  await M.emitLoop(ctx, { loop: 'R1', round: 1, label: 'PLAN-007 lenses (one pass)', wall_ms: Date.now() - t0, extra: { waves_ms, stats } });
  const mvg = { ms_round1: waves_ms, ms_round2: Date.now() - t0 - waves_ms, ms_total: Date.now() - t0 };
  ctx.report?.({ type: 'mvg', project: ctx.project, ...mvg });
  await ctx.record({ kind: 'mvg', project: ctx.project, ...mvg });
  return { round1: stats, round2: null, mvg_ms: mvg.ms_total };
}

/** The ids of an answer list that are nodes of the kind (in order, once). */
const nodesOf = (g, ids, kind) => uniq(arr(ids).map(str).filter(id => g.nodes.get(id)?.kind === kind));

async function writeLenses(ctx, g0, out) {
  const M = await import('./mentions.mjs');
  const stats = {};
  const chars = arr(out['8A_characters']?.characters), locs = arr(out['8B_locations']?.locations), props = arr(out['8C_props']?.props);
  const ward = arr(out['10C_wardrobe']?.wardrobe), dlg = arr(out['14F_dialogue']?.dialogue);
  const tpIds = new Set(g0.tps.map(t => t.id));
  const tpsOf = list => uniq(arr(list).map(str).filter(t => tpIds.has(t)));

  // 1. characters: one identity per lens character; mention nodes and time point mentions it absorbs become mention resolutions
  const ms = M.mentionState(g0, 'characters');
  const mentionByKey = new Map(ms.mentions.map(m => [`${m.node}|${m.time_point}`, m]));
  const tpMentionKeys = new Map(ms.mentions.filter(m => m.text).map(m => [m.node, m]));
  const groups = [], fresh = [], resolutions = [];
  const lensChar = new Map();   // lens character id -> {members, name}
  for (const c of chars) {
    const ids = uniq([str(c.id), ...arr(c.replaces_c0_character_ids).map(str)]);
    const named = ids.filter(id => g0.nodes.get(id)?.kind === 'characters' && !M.mentionClass(g0.nodes.get(id).name));
    const mentionNodes = ids.filter(id => g0.nodes.get(id)?.kind === 'characters' && M.mentionClass(g0.nodes.get(id).name));
    lensChar.set(str(c.id), { members: named, name: str(c.name) || str(c.id) });
    if (named.length >= 2) groups.push({ canonical: str(c.name) || g0.nodes.get(named[0]).name, members: named, evidence: 'PLAN-007 characters lens' });
    else if (!named.length && str(c.name) && !mentionNodes.length) fresh.push(c);
    const target = named.includes(str(c.id)) ? str(c.id) : named[0];
    if (!target) continue;
    const ev = `PLAN-007 characters lens: ${str(c.name)} absorbs it`;
    for (const id of mentionNodes) for (const t of g0.nodes.get(id).time_points) if (mentionByKey.has(`${id}|${t}`)) resolutions.push({ node: id, time_point: t, refers_to: target, evidence: ev, status: 'resolved' });
    for (const id of ids) if (tpMentionKeys.has(id)) { const m = tpMentionKeys.get(id); resolutions.push({ node: m.node, time_point: m.time_point, refers_to: target, evidence: ev, status: 'resolved' }); }
  }
  let t = newTally('binding_1_characters');
  await writeCharacterGroups(ctx, t, groups);
  if (fresh.length) await send(ctx, t, { characters: fresh.map(c => ({ name: str(c.name), description: str(c.role_in_story) || null, time_points: tpsOf(c.time_points) })).filter(f => f.time_points.length) });
  await recordWrite(ctx, 1, 'characters', t, { groups: groups.map(({ canonical, members }) => ({ canonical, members })), new_characters: fresh.length });
  stats.characters = { lens: chars.length, groups: groups.length, new: fresh.length, written: t.written, rejected: t.rejected };

  // the node each lens character now names: its own id when it is a node, else the identity parent written for its group, else its one member
  let g = await readGraph(ctx);
  const charNode = id => {
    const k = str(id);
    if (g.nodes.get(k)?.kind === 'characters') return k;
    const lc = lensChar.get(k);
    if (!lc) return null;
    const parent = lc.members.map(m => (g.parents[m] ?? []).find(p => g.nodes.get(p)?.kind === 'characters' && normName(g.nodes.get(p).name) === normName(lc.name))).find(Boolean);
    return parent ?? lc.members[0] ?? [...g.nodes.values()].find(n => n.kind === 'characters' && normName(n.name) === normName(lc.name))?.id ?? null;
  };

  // populated detail on the node each lens entry names (appearance, description, marks / contents)
  const levelUpdates = { characters: [], locations: [], props: [] };
  for (const c of chars) {
    const id = charNode(c.id); if (!id) continue;
    const marks = arr(c.age_stages).map(a => str(a?.permanent_marks)).filter(Boolean);
    levelUpdates.characters.push({ node: id, appearance: str(c.permanent_appearance) || null, ...(marks.length ? { marks } : {}),
      notes: `PLAN-007 characters lens: ${oneLine([c.cast_tier, c.voice_and_speech_manner, c.temperament_and_bearing, c.role_in_story].filter(Boolean).join(' / ')).slice(0, 600)}` });
  }

  // 2. places: merges, then parents (the lens parent, and every place named as a fixture in a room's contents)
  const lensLoc = new Map();
  const locGroups = [];
  // a C0 place the lens lists as a fixture in a room's contents[] is nested under that room, never merged into it (EJ: a fixture
  // absorbed into a room is a part of it). Story Atom holds a part as a child place, so the fixture keeps its node and gets the room as parent.
  const fixtureIds = new Set(locs.flatMap(l => arr(l.contents).map(f => str(f?.absorbed_from_c0_prop_id))).filter(id => g0.nodes.get(id)?.kind === 'locations'));
  for (const l of locs) {
    const members = nodesOf(g0, [str(l.id), ...arr(l.replaces_c0_location_ids)], 'locations').filter(id => !fixtureIds.has(id) || id === str(l.id));
    lensLoc.set(str(l.id), { entry: l, members, node: members.length ? pickCanonical({ canonical: str(l.name), members }, g0.nodes) : null });
    if (members.length >= 2) locGroups.push({ canonical: str(l.name) || g0.nodes.get(members[0]).name, members, evidence: 'PLAN-007 locations lens' });
  }
  t = newTally('binding_1_locations');
  await writeFacts(ctx, t, gg => sameAsFacts(gg, locGroups));
  await recordWrite(ctx, 1, 'locations', t, { groups: locGroups.map(({ canonical, members }) => ({ canonical, members })) });
  stats.locations = { lens: locs.length, groups: locGroups.length, written: t.written, rejected: t.rejected };
  const placeRef = id => { const k = str(id); const ll = lensLoc.get(k); if (ll) return ll.node ?? (str(ll.entry.name) || k); return g0.nodes.get(k)?.kind === 'locations' ? k : null; };
  const cands = [], fixtureNotes = new Map();
  for (const [lid, ll] of lensLoc) {
    if (!ll.node) continue;
    const parent = str(ll.entry.parent_location_id) ? placeRef(ll.entry.parent_location_id) : null;
    if (parent && parent !== ll.node) cands.push({ node: ll.node, parent, evidence: `PLAN-007 locations lens: ${lid} in ${str(ll.entry.parent_location_id)}`, time_point: tpsOf(ll.entry.time_points)[0] ?? '' });
    for (const f of arr(ll.entry.contents)) {
      const src = str(f?.absorbed_from_c0_prop_id);
      if (g0.nodes.get(src)?.kind === 'locations' && src !== ll.node) cands.push({ node: src, parent: ll.node, evidence: `PLAN-007 locations lens: fixture ${str(f.name)} in ${lid}`, time_point: '' });
      else if (g0.nodes.get(src)?.kind === 'props') { if (!fixtureNotes.has(src)) fixtureNotes.set(src, []); fixtureNotes.get(src).push(`fixture of ${g0.nodes.get(ll.node)?.name ?? ll.node} (${ll.node}) (PLAN-007 locations lens)`); }
    }
    const walls = ll.entry.directional_walls && typeof ll.entry.directional_walls === 'object' ? Object.entries(ll.entry.directional_walls).map(([k, v]) => `${k}: ${str(v)}`).join('; ') : '';
    levelUpdates.locations.push({ node: ll.node, appearance: oneLine([ll.entry.architectural_style, arr(ll.entry.primary_materials).join(', '), arr(ll.entry.lighting_sources).join(', '), walls].filter(Boolean).join(' / ')) || null,
      contents: arr(ll.entry.contents).map(f => str(f?.name)).filter(Boolean) });
  }
  stats.parents = await writeLocationParents(ctx, cands);

  // 3. mentions the characters lens absorbed
  stats.mentions = await M.writeMentions(ctx, 'characters', { mentions: ms.mentions, decisions: [{ mentions: resolutions }], calls: 1 }, { asNamed: true });

  // 4. props: merges, re-homed fixtures and garments as text
  const propGroups = [];
  const propNotes = new Map(fixtureNotes);
  for (const p of props) {
    const members = nodesOf(g0, [str(p.id), ...arr(p.replaces_c0_prop_ids)], 'props');
    if (members.length >= 2) propGroups.push({ canonical: str(p.name) || g0.nodes.get(members[0]).name, members, evidence: 'PLAN-007 props lens' });
    const node = members.length ? pickCanonical({ canonical: str(p.name), members }, g0.nodes) : null;
    if (node) levelUpdates.props.push({ node, appearance: oneLine([p.material_and_finish, p.scale_and_weight, p.wear_and_identifying_marks].filter(Boolean).join(' / ')) || null });
  }
  for (const [key, label] of [['rehomed_to_location_fixtures', 'fixture'], ['rehomed_to_wardrobe', 'garment']]) {
    for (const r of arr(out['8C_props']?.[key])) {
      const id = str(r?.c0_slice_id); if (!g0.nodes.has(id)) continue;
      if (!propNotes.has(id)) propNotes.set(id, []);
      propNotes.get(id).push(`re-homed as ${label} (PLAN-007 props lens): ${oneLine(r.reason).slice(0, 200)}`);
    }
  }
  t = newTally('binding_1_props');
  await writeFacts(ctx, t, gg => sameAsFacts(gg, propGroups));
  await writeNotes(ctx, t, propNotes);
  await recordWrite(ctx, 1, 'props', t, { groups: propGroups.length, notes: propNotes.size });
  stats.props = { lens: props.length, groups: propGroups.length, rehomed_notes: propNotes.size, written: t.written };

  // 5. populated detail (level updates) on the named nodes
  t = newTally('binding_1_populate');
  g = await readGraph(ctx);
  for (const [kind, list] of Object.entries(levelUpdates)) {
    const byNode = new Map();
    for (const u of list) if (g.nodes.has(u.node) && !byNode.has(u.node)) byNode.set(u.node, u);
    const entries = [...byNode.values()].map(u => {
      const n = g.nodes.get(u.node);
      const e = { node: u.node, expected_version: n.version };
      if (u.appearance) e.appearance = u.appearance.slice(0, 2000);
      if (u.marks?.length) e.marks = u.marks;
      if (u.contents?.length) e.contents = uniq([...arr(n.fields?.contents), ...u.contents]);
      if (u.notes) e.notes = u.notes;
      return e;
    }).filter(e => Object.keys(e).length > 2);
    for (const part of chunkOf(entries, 150)) await send(ctx, t, { [kind]: part }, { sc: g.raw });
  }
  await recordWrite(ctx, 1, 'populate', t, {});
  stats.populate = { written: t.written, rejected: t.rejected };

  // 6. wardrobe owners (the wardrobe lens binds outfits to the characters; an outfit with no C0 fragment is a new wardrobe node)
  g = await readGraph(ctx);
  const wornAdd = new Map(), newWard = [], textOwners = new Map();
  for (const w of ward) {
    const owners = uniq([...arr(w.worn_by), str(w.character_id)].map(charNode).filter(Boolean));
    const rawOwners = uniq([...arr(w.worn_by), str(w.character_id)].map(str).filter(Boolean));
    const frags = nodesOf(g, [str(w.id), ...arr(w.replaces_c0_garment_fragments)], 'wardrobe');
    const slots = w.garment_slots && typeof w.garment_slots === 'object' ? Object.values(w.garment_slots).map(str).filter(Boolean).join('; ') : '';
    if (!frags.length) { newWard.push({ name: str(w.occasion_or_state_name) || str(w.id), appearance: slots || null, worn_by: owners, time_points: tpsOf(w.time_points) }); continue; }
    for (const f of frags) {
      if (!wornAdd.has(f)) wornAdd.set(f, new Set());
      owners.forEach(o => wornAdd.get(f).add(o));
      for (const r of rawOwners) if (!charNode(r)) { if (!textOwners.has(f)) textOwners.set(f, []); textOwners.get(f).push(`worn_by: ${r}`); }
    }
  }
  t = newTally('binding_2_levels');
  const wEntries = [...wornAdd].map(([id, set]) => { const n = g.nodes.get(id), cur = arr(n.fields?.worn_by).map(x => (typeof x === 'string' ? x : x?.id)).filter(Boolean); return { node: id, expected_version: n.version, worn_by: uniq([...cur, ...set]) }; });
  for (const part of chunkOf(wEntries, 150)) await send(ctx, t, { wardrobe: part }, { sc: g.raw });
  const creatable = newWard.filter(w => w.time_points.length);
  if (creatable.length) await send(ctx, t, { wardrobe: creatable });
  await writeNotes(ctx, t, textOwners);
  await recordWrite(ctx, 2, 'levels', t, { worn_by: wEntries.length, new_wardrobe: creatable.length });
  stats.wardrobe = { lens: ward.length, owned_fragments: wEntries.length, new: creatable.length, written: t.written, rejected: t.rejected };

  // 7. speakers and split lines (the dialogue lens)
  t = newTally('binding_2_semantic');
  const dlgStats = { lens: dlg.length, lines: 0, speakers: 0, text_only: 0, continuations: 0 };
  await writeFacts(ctx, t, gg => {
    const facts = new Map();
    const add = (id, f) => { if (!facts.has(id)) facts.set(id, []); facts.get(id).push(f); };
    for (const d of dlg) {
      const lines = nodesOf(gg, [...arr(d.replaces_c0_dialogue_ids), str(d.id)], 'dialogue');
      if (!lines.length) continue;
      dlgStats.lines += lines.length;
      const off = /mediated|internal/i.test(str(d.delivery_mode)) ? { position: 'off_screen' } : {};
      for (const s of arr(d.spoken_by).map(str).filter(Boolean)) {
        const who = charNode(s);
        for (const line of lines) {
          if (who) { add(line, { relation: 'spoken_by', target: who, ...off }); dlgStats.speakers++; }
          else { add(line, { relation: 'spoken_by', text_only: s }); dlgStats.text_only++; }
        }
      }
      for (const line of lines.slice(1)) { add(line, { relation: 'same_as', target: lines[0] }); dlgStats.continuations++; }
    }
    return facts;
  });
  await recordWrite(ctx, 2, 'semantic', t, { dialogue: dlgStats });
  stats.dialogue = { ...dlgStats, written: t.written, rejected: t.rejected };
  stats.marked = await M.markUnresolved(ctx);
  return stats;
}

// arm D (one cached wave, one pass) is binding.mjs runWaveBinding: it reuses the round rows and writes there.
export { runWaveBinding } from './binding.mjs';
