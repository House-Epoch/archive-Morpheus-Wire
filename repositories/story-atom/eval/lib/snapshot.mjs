// SNAPSHOT - one normalised picture of a built graph, whatever it was read from. The scorer (score.mjs) only ever sees this shape:
//
//   { project_id,
//     nodes: [{ id, kind, name, aka[], fields, time_points[], retired, relations: [{ relation, target, time_points[], attrs }] }],
//     time_points: [{ id, order, text, location, cast[], props[], dialogue: [{ speaker, speaker_name, line }], frame_manifest }] }
//
// frame_manifest is null when nothing says who is in the picture (only the cast list is known), otherwise
//   { source: 'agent' | 'spatial' | 'staging', visible: [node ids], present_not_visible: [node ids], wardrobe: { character id: wardrobe id },
//     states: { character id: [state ids] }, place: location id | null }
// Nothing is folded, repaired or guessed here: same_as stays a relation, a wrong id stays a wrong id. Read only.
import { normText } from './text.mjs';

const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string' && x);
const uniq = a => [...new Set(a)];
const RELATION_CORE = new Set(['relation', 'target', 'time_points', 'node']);
const AKA_FIELDS = ['aka', 'names', 'aliases', 'alias', 'also_known_as'];

/** The tool result as saved by a client: the object itself, its JSON text, an MCP content array, or {structuredContent}. */
export function unwrapDump(input) {
  let v = input;
  for (let i = 0; i < 4; i++) {
    if (typeof v === 'string') v = JSON.parse(v.replace(/^﻿/, ''));
    else if (Array.isArray(v) && v.length && typeof v[0]?.text === 'string') v = v[0].text;
    else if (v && typeof v === 'object' && v.structuredContent && typeof v.structuredContent === 'object') v = v.structuredContent;
    else if (v && typeof v === 'object' && !Array.isArray(v.nodes) && v.result && typeof v.result === 'object') v = v.result;
    else break;
  }
  if (!v || typeof v !== 'object' || !Array.isArray(v.nodes) || !Array.isArray(v.time_points))
    throw new Error('NOT_A_GRAPH_DUMP: expected the full story_atom_graph read (an object with time_points and nodes)');
  return v;
}

function relationsOf(node, semanticByNode, parents) {
  const out = [], seen = new Set();
  const add = (r, extra = {}) => {
    if (!r || typeof r.relation !== 'string' || typeof r.target !== 'string') return;
    const key = [r.relation, r.target, r.position ?? ''].join('|');
    if (seen.has(key)) return;
    seen.add(key);
    const attrs = { ...Object.fromEntries(Object.entries(r).filter(([k]) => !RELATION_CORE.has(k))), ...extra };
    out.push({ relation: r.relation, target: r.target, time_points: asIds(r.time_points), attrs });
  };
  for (const r of Array.isArray(node.fields?._semantic_relations) ? node.fields._semantic_relations : []) add(r);
  for (const r of semanticByNode.get(node.id) || []) add(r);
  // persona_of may also be stored as a plain field (service/sa/same-as.mjs personaOf reads both)
  if (typeof node.fields?.persona_of === 'string' && node.fields.persona_of && !out.some(r => r.relation === 'persona_of'))
    add({ relation: 'persona_of', target: node.fields.persona_of, time_points: [] }, { stored_as: 'field' });
  for (const p of asIds(parents?.[node.id])) add({ relation: 'born_from', target: p, time_points: [] });
  return out;
}

function parseDialogueRow(row) {
  if (typeof row === 'string') {
    const s = row.trim();
    if (s.startsWith('{')) { try { const o = JSON.parse(s); if (o && typeof o === 'object') return o; } catch { /* a plain line that starts with a brace */ } }
    return { line: row };
  }
  return row && typeof row === 'object' ? row : null;
}

/** Adapter 1: the full graph read (story_atom_graph without mode): {project_id, time_points, nodes, parents, semantic, counts}. */
export function fromGraphDump(input) {
  const dump = unwrapDump(input);
  const kindOf = new Map(dump.nodes.map(n => [n.id, n.kind]));
  const semanticByNode = new Map();
  for (const s of Array.isArray(dump.semantic) ? dump.semantic : []) {
    if (!semanticByNode.has(s.node)) semanticByNode.set(s.node, []);
    semanticByNode.get(s.node).push(s);
  }

  const nodes = dump.nodes.map(n => {
    const fields = Object.fromEntries(Object.entries(n.fields || {}).filter(([k]) => !k.startsWith('_')));
    const aka = uniq(AKA_FIELDS.flatMap(k => asIds(n.fields?.[k])).map(s => s.trim()).filter(s => s && s !== n.name));
    return {
      id: n.id, kind: n.kind, name: typeof n.name === 'string' ? n.name : '', aka,
      ...(n.description ? { description: n.description } : {}),
      fields, time_points: asIds(n.time_points), retired: n.retired === true || Boolean(n.fields?._retired),
      relations: relationsOf(n, semanticByNode, dump.parents),
    };
  });

  // who spoke a line: the dialogue node of that time point (spoken_by, else fields.speaker when it is a character id)
  const spokenAt = new Map();
  // staging per time point: information nodes carry fields.staging[time point] (service/sa/frame-manifest.mjs stagingIndex)
  const staging = new Map();
  for (const n of nodes) {
    if (n.retired) continue;
    if (n.kind === 'dialogue') {
      const rel = n.relations.find(r => r.relation === 'spoken_by');
      const speaker = rel?.target ?? (kindOf.get(n.fields.speaker) === 'characters' ? n.fields.speaker : null);
      const row = { speaker, speaker_name: n.fields.speaker_name ?? (speaker ? null : n.fields.speaker ?? null), line: String(n.fields.line ?? n.name ?? ''), key: normText(n.fields.line ?? n.name) };
      for (const tp of n.time_points) { if (!spokenAt.has(tp)) spokenAt.set(tp, []); spokenAt.get(tp).push(row); }
    }
    if (n.fields.staging && typeof n.fields.staging === 'object')
      for (const [tp, st] of Object.entries(n.fields.staging)) if (st && typeof st === 'object') staging.set(tp, st);
  }

  const time_points = [...dump.time_points].sort((a, b) => (a.order ?? 0) - (b.order ?? 0)).map(t => {
    const cast = asIds(t.cast), fromNodes = spokenAt.get(t.id) || [];
    const dialogue = [];
    for (const raw of Array.isArray(t.dialogue) ? t.dialogue : []) {
      const row = parseDialogueRow(raw);
      if (!row || typeof row.line !== 'string') continue;
      const key = normText(row.line);
      const hit = fromNodes.find(d => d.key === key) ?? fromNodes.find(d => d.key && key && (d.key.includes(key) || key.includes(d.key)));
      const stored = typeof row.speaker === 'string' ? row.speaker : null;
      const speaker = stored && kindOf.get(stored) === 'characters' ? stored : hit?.speaker ?? null;
      dialogue.push({ speaker, speaker_name: stored && stored !== speaker ? stored : hit?.speaker_name ?? null, line: row.line });
    }
    // a line that exists only as a dialogue node (direct authoring) still counts as spoken here
    for (const d of fromNodes) if (!dialogue.some(r => normText(r.line) === d.key)) dialogue.push({ speaker: d.speaker, speaker_name: d.speaker_name, line: d.line });

    let frame_manifest = null;
    const stored = t.frame_manifest && typeof t.frame_manifest === 'object' && Array.isArray(t.frame_manifest.visible) ? t.frame_manifest : null;
    const st = staging.get(t.id);
    if (stored) {
      const rows = stored.visible.map(v => (typeof v === 'string' ? { node: v } : v)).filter(v => v && typeof v.node === 'string');
      frame_manifest = {
        source: ['agent', 'spatial', 'staging'].includes(stored.source) ? stored.source : 'agent',
        visible: uniq(rows.map(v => v.node)),
        present_not_visible: asIds(stored.present_not_visible),
        wardrobe: Object.fromEntries(rows.filter(v => typeof v.wardrobe === 'string' && v.wardrobe).map(v => [v.node, v.wardrobe])),
        states: Object.fromEntries(rows.filter(v => asIds(v.states).length).map(v => [v.node, asIds(v.states)])),
        place: stored.place?.room ?? stored.place?.node ?? (typeof stored.place === 'string' ? stored.place : null),
      };
    } else if (st && Array.isArray(st.visible_cast)) {
      const rows = st.visible_cast.filter(v => v && typeof v.id === 'string');
      const visible = uniq(rows.map(v => v.id));
      frame_manifest = {
        source: 'staging',
        visible,
        present_not_visible: uniq([...cast, ...asIds(st.referenced_cast)]).filter(id => !visible.includes(id)),
        wardrobe: Object.fromEntries(rows.filter(v => typeof v.wearing === 'string' && kindOf.get(v.wearing) === 'wardrobe').map(v => [v.id, v.wearing])),
        states: {},
        place: kindOf.get(st.place) === 'locations' ? st.place : null,
      };
    }
    return { id: t.id, order: t.order ?? null, text: typeof t.text === 'string' ? t.text : '', location: typeof t.location === 'string' && t.location ? t.location : null,
      cast, props: asIds(t.props), dialogue, frame_manifest };
  });

  return { project_id: dump.project_id ?? null, nodes, time_points };
}

/**
 * Adapter 2: straight from a store (service/sa/store: list(table, where, opts)). Reads the three graph tables the way
 * service/sa/validator.mjs loadGraph does, retired nodes included (they are marked, the scorer ignores them). Read only.
 */
export async function fromStore(store, projectId) {
  if (!store || typeof store.list !== 'function') throw new Error('NO_STORE');
  if (!projectId) throw new Error('NO_PROJECT_ID');
  const [nodes, tps, edges] = await Promise.all([
    store.list('sa_nodes', { project_id: projectId }, { order: 'id.asc', includeRetired: true }),
    store.list('sa_time_points', { project_id: projectId }, { order: 'order.asc' }),
    store.list('sa_edges', { project_id: projectId }),
  ]);
  const parents = {};
  for (const e of edges) (parents[e.child_id] ??= []).push(e.parent_id);
  return fromGraphDump({ project_id: projectId, time_points: tps, nodes, parents, semantic: [] });
}
