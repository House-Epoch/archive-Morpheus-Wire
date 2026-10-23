// The living stage's foundation for the pregraph (pure helpers, no network).
//
// Story Atom's living-stage job hands over every form of every kind (~27k tokens) and answered nothing live. The
// pregraph only needs the L1-L3 foundation every node is born from, so one compact call names the missing kinds
// (time, space, genre, theme, setting, era, principles, tone, story_time, world, culture, advancements) from a bounded
// source opening and the names already in the graph; code wires their born_from from the LEVEL DAG and links them to
// every time point, and the living-stage job is submitted with them. There is no repair step: whatever Story Atom's
// validator still reports afterwards is information, never a reason to loop (Nik, 2026-10-22 20:16).
// The DAG below mirrors Story Atom's config/level_dag.json for L1-L3; a form's own parent_kinds always win.

export const SPINE = Object.freeze({
  time: [], space: [], genre: [], theme: [],
  setting: ['space', 'time'], era: ['time'], principles: ['genre', 'theme'], tone: ['genre', 'theme'], story_time: ['time'],
  world: ['setting', 'era', 'principles'], culture: ['world'], advancements: ['era', 'world'],
});
const SPINE_HINT = {
  time: 'when the story happens overall', space: 'the spatial frame of its places', genre: 'its genre', theme: 'its central theme',
  setting: 'general circumstances and environment', era: 'historical period', principles: 'rules of its reality', tone: 'emotional register',
  story_time: 'order of telling (linear, flashback, voice-over frame)', world: 'the established reality', culture: 'customs and shared practices of its people',
  advancements: 'technology level',
};
// Genre and theme may exist outside time; every other kind links to time points.
const TIMELESS = new Set(['genre', 'theme']);
/** A form field's option ids: inline options or a shared option list (Story Atom's compactJobOptions). */
export function optionsOf(field, optionLists = {}) {
  if (!field) return [];
  if (Array.isArray(field.options)) return field.options;
  if (field.options_ref && Array.isArray(optionLists[field.options_ref])) return optionLists[field.options_ref];
  return [];
}

/** Every known node in a job's forms: id -> {node, kind, name, version}. */
export function nodeIndex(forms = {}) {
  const index = new Map();
  for (const [kind, form] of Object.entries(forms)) for (const n of form?.known_nodes ?? []) index.set(n.node, { ...n, kind });
  return index;
}

/** Whole-story time point ids offered by the forms (every LEVEL form carries the same list). */
export function allTimePoints(forms = {}, optionLists = {}) {
  for (const form of Object.values(forms)) {
    const ids = optionsOf(form?.fields?.time_points, optionLists);
    if (ids.length) return ids;
  }
  return [];
}

export const SPINE_SYSTEM = 'You name the foundation of a story graph from a digest of it. Reply with one JSON object only, keyed by the kinds asked, '
  + 'each {"name": short specific name, "description": one plain sentence}. Use only what the digest supports; no ids.';

/** Spine kinds still missing from the graph (no known node of that kind), in DAG order. */
export function missingSpine(forms = {}) {
  return Object.keys(SPINE).filter(k => forms[k] && !(forms[k].known_nodes ?? []).length);
}

/** The spine digest: a bounded excerpt of the source and the names already in the graph (never the whole script). */
export function spinePrompt(kinds, index, excerpt = '') {
  const byKind = {};
  for (const n of index.values()) (byKind[n.kind] ??= []).push(n.name);
  const names = Object.entries(byKind).filter(([k]) => !SPINE[k] || !kinds.includes(k))
    .map(([k, list]) => `${k}: ${[...new Set(list)].slice(0, 20).join('; ')}`).join('\n');
  return 'KINDS TO NAME\n' + kinds.map(k => `${k}: ${SPINE_HINT[k]}`).join('\n')
    + '\n\nGRAPH SO FAR\n' + (names || '(empty)') + (excerpt ? '\n\nSOURCE OPENING (evidence)\n' + excerpt : '');
}

/**
 * Spine entries for the missing kinds, born_from wired by code: a parent that already exists is referenced by id, a
 * parent written in the same submit by its exact name (Story Atom resolves names of nodes written earlier in a
 * submit; lower levels are written first). Names are made unique across the spine so a name never resolves twice.
 */
export function spineForms(answer, kinds, forms = {}, timePoints = []) {
  const existing = kind => (forms[kind]?.known_nodes ?? [])[0]?.node;
  const names = new Map(), used = new Set();
  const out = {};
  for (const kind of kinds) {
    const a = answer?.[kind];
    let name = String((a && typeof a === 'object' ? a.name : a) || '').trim() || kind.replace('_', ' ') + ' of the story';
    if (used.has(name.toLowerCase())) name = `${name} (${kind.replace('_', ' ')})`;
    used.add(name.toLowerCase()); names.set(kind, name);
  }
  for (const kind of kinds) {
    const parents = (forms[kind]?.fields?.born_from?.parent_kinds ?? SPINE[kind]).map(p => existing(p) ?? names.get(p)).filter(Boolean);
    const a = answer?.[kind];
    out[kind] = [{ name: names.get(kind), ...(a?.description ? { description: String(a.description) } : {}),
      ...(parents.length ? { born_from: parents } : {}), ...(TIMELESS.has(kind) || !timePoints.length ? {} : { time_points: [...timePoints] }) }];
  }
  return out;
}

/** Rejected entries in a submit / change reply: [{kind, node, problems}] plus whole kinds refused. */
export function rejectsOf(reply) {
  const sc = reply?.structuredContent ?? {};
  const r = sc.last_submit ?? sc;
  const list = (Array.isArray(r.rejected) ? r.rejected : []).map(x => ({ kind: x.kind, node: x.node ?? null,
    problems: (x.problems || []).map(p => typeof p === 'string' ? p : p?.message).filter(Boolean) }));
  for (const k of Array.isArray(r.rejected_kinds) ? r.rejected_kinds : []) list.push({ kind: k.kind, node: null, problems: [k.problem] });
  return list;
}
