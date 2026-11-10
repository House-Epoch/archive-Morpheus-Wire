// STATE FORM (file 12): id · of_node · differences · time_points[] · confidence(0–1).
// A state is differences only, pinned to time point ids, edited from its own identity/base (never state-from-state).
// Stored in sa_nodes as kind `state`, born_from = [of_node], so a change to the base makes the state stale (rule 11).
// Code builds the id: state_<of_node>_<n>.
import { splitEntry, looseEntry, submitForm, asList, isEmpty, GENERIC_KIND, PROVENANCE_FIELDS } from './forms.mjs';
import { loadGraph, STATE_KIND, STATE_BASE_KINDS } from './validator.mjs';
import { createNode, updateNodeMerged } from './nodes.mjs';
import { NOTES_DESCRIPTION, noteLine, mergeNotes, replaceNotesText } from './notes.mjs';
import { raiseFlag } from './flags.mjs';
import { stateId } from './ids.mjs';
import { assertMature, suggestStates, suggestionView, pickSuggestions, readSuggestions, isTimeOrLightOnly } from './state-suggest.mjs';
import { identityFields } from './media-inputs.mjs';

const LOCATION_KIND = 'locations';
// a location state is a physical change of the place only: time of day and lighting are never a state (MEDIA_LOCKED 4.6, 4.7)
const assertPhysicalLocation = text => { if (isTimeOrLightOnly(text)) throw new Error('LOCATION_STATE_NOT_PHYSICAL'); };

export const STATE_FIELDS = Object.freeze({
  of_node: { type: 'ref', kinds: STATE_BASE_KINDS, required: true, description: 'The cast member, location, prop or wardrobe this state changes (its base).' },
  differences: { type: 'text', required: true, description: 'Only what differs from the base, in plain words (wet hair, broken arm). A location state is a physical change only: time of day or lighting is refused.' },
  time_points: { type: 'ref[]', kinds: 'time_points', required: true, description: 'Every time point where this state shows.' },
  confidence: { type: 'number', min: 0, max: 1, description: 'How firmly the source supports it, from 0 to 1.' },
  notes: { type: 'text', description: NOTES_DESCRIPTION },
  // enrichment fields (skills/sa-enrich): stored as real fields on the state node
  condition: { type: 'enum', enum: ['injury', 'dirt', 'wet', 'exhaustion', 'age', 'other'], enrichment: true, description: 'What kind of continuity condition this is.' },
  ...PROVENANCE_FIELDS,
});
const ENRICH_STATE_KEYS = Object.keys(STATE_FIELDS).filter(k => STATE_FIELDS[k].enrichment);

export function buildStateForm(graph = null) {
  const fields = {};
  for (const [name, f] of Object.entries(STATE_FIELDS)) {
    if (f.enrichment) continue;   // filled by the enrichment run, not asked of the job loop
    const out = { ...f };
    if (name === 'time_points') { delete out.kinds; if (graph) out.options = [...graph.timePoints].sort(); }
    else if (f.kinds && graph) out.options = [...graph.nodes.values()].filter(n => f.kinds.includes(n.kind)).map(n => n.id).sort();
    fields[name] = out;
  }
  return {
    form: 'state_form', kind: STATE_KIND, fields,
    known_nodes: graph ? [...graph.nodes.values()].filter(n => n.kind === STATE_KIND).map(n => ({ node: n.id, of_node: n.fields?.of_node, version: n.version })) : undefined,
    how: 'One entry per state. Differences only, from the base node, never from another state. To change a known state, give node; the change is applied to its current version. The fields guide: anything that does not fit (no base node, unknown time point, extra field) is kept as text in notes, never refused. Code builds every id.',
  };
}

export async function submitStateForm(store, { project_id, entries, written_by = 'system' }) {
  const graph = await loadGraph(store, project_id);
  const written = [], rejected = [], flags = [];
  const flag = async (kind, node, message) => { const f = await raiseFlag(store, { project_id, kind, node, message }); if (f.id) flags.push(f.id); };
  // refused before any write: a location state that says only time of day or lighting (the same check again below, per entry)
  for (const raw of asList(entries)) {
    const { entry: e0, values } = splitEntry(STATE_KIND, raw, graph, STATE_FIELDS);
    const ofNode = values.of_node ?? (typeof e0.node === 'string' ? graph.nodes.get(e0.node)?.fields?.of_node : undefined);
    if (graph.nodes.get(ofNode)?.kind === LOCATION_KIND && typeof values.differences === 'string') assertPhysicalLocation(values.differences);
  }
  for (const [index, raw] of asList(entries).entries()) {
    const { entry: e0, values, lines } = splitEntry(STATE_KIND, raw, graph, STATE_FIELDS);
    let current = typeof e0.node === 'string' ? graph.nodes.get(e0.node) : null;
    if (current && current.kind !== STATE_KIND) current = null;
    if (e0.node !== undefined && !current) lines.push(noteLine('node', e0.node));
    const ofNode = values.of_node ?? current?.fields?.of_node;
    const base = typeof ofNode === 'string' ? graph.nodes.get(ofNode) : null;
    const noteLines = [...(typeof values.notes === 'string' ? [values.notes] : []), ...lines];
    if (base && base.kind === LOCATION_KIND && typeof values.differences === 'string') assertPhysicalLocation(values.differences);
    if (!base || !STATE_BASE_KINDS.includes(base.kind)) {
      // no base to be born from: the state lands as a loose free-text node, every field kept as text
      const loose = looseEntry('state', raw);
      const r = await submitForm(store, { project_id, kind: GENERIC_KIND, entries: [loose.entry], written_by });
      graph.nodes.set(r.written[0].node, await store.get('sa_nodes', { project_id, id: r.written[0].node }));
      flags.push(...r.flags);
      written.push({ ...r.written[0], index, notes_added: loose.lines, created: true });
      continue;
    }
    const extra = Object.fromEntries(ENRICH_STATE_KEYS.filter(k => k in values).map(k => [k, values[k]]));
    const timePoints = values.time_points ?? current?.time_points ?? [];
    const differences = values.differences ?? current?.fields?.differences ?? (noteLines.length ? 'see notes' : 'not stated');
    const id = current ? current.id : stateId(ofNode, x => graph.nodes.has(x) || graph.reservedIds?.has(x));
    const edges = [{ parent_id: ofNode, parent_kind: base.kind, status: 'resolved' }];
    const name = `${base.name}: ${differences}`;
    // opt-in replace (change entries): replace_notes === true with a notes string makes that text the whole notes
    const replace = e0.replace_notes === true && typeof values.notes === 'string';
    let node, stale = [], rebased, created = !current;
    if (current) {
      const r = await updateNodeMerged(store, { project_id, id, written_by, expected_version: e0.expected_version, edges,
        build: cur => {
          const notes = replace ? replaceNotesText(values.notes, lines) : mergeNotes(cur.fields?.notes, noteLines).text;
          const fields = { ...cur.fields, of_node: ofNode, differences, ...extra };
          if (replace) delete fields.notes;
          const patch = { time_points: values.time_points ?? cur.time_points ?? [], name, level: base.level,
            fields: { ...fields, ...(notes ? { notes } : {}) } };
          if ('confidence' in values) patch.confidence = values.confidence;
          return patch;
        } });
      if (r.missing) created = true;
      else ({ node, stale, rebased } = r);
    }
    if (created) {
      const notes = mergeNotes('', noteLines).text;
      node = await createNode(store, { project_id, id, kind: STATE_KIND, level: base.level, name, fields: { of_node: ofNode, differences, ...extra, ...(notes ? { notes } : {}) },
        time_points: timePoints, confidence: values.confidence ?? null, edges, written_by });
    }
    graph.nodes.set(id, node); graph.parents.set(id, [ofNode]);
    if (isEmpty(node.confidence)) await flag('empty_optional_field', id, `${id}: optional fields left empty: confidence`);
    written.push({ index, node: id, version: node.version, created, notes_added: lines, ...(rebased ? { rebased } : {}), ...(stale.length ? { stale } : {}) });
  }
  return { written, rejected, flags };
}

// time point resolve (04): for an entity at T, the state whose time points include T, else its identity/base
export async function resolveAt(store, project_id, node, time_point) {
  const states = await store.list('sa_nodes', { project_id, kind: STATE_KIND });
  const hit = states.filter(s => s.fields?.of_node === node && (s.time_points || []).includes(time_point)).sort((a, b) => (a.id < b.id ? -1 : 1))[0];
  return hit ? { node, state: hit.id } : { node, state: null };
}

// CONFIRM STATES (B2 / F8 / F10): a state is only generated once the person has chosen it. The choice lives in the
// state node's own fields: fields.confirmed (default false) and fields.dropped (a refused state, kept as history).
// Neither is a STATE FORM field, so the job loop cannot confirm anything: an extracted state always starts as a
// suggestion, and a confirm/drop/swap/add comes only from the conversation tool below.
export const stateStatus = n => (n.fields?.dropped === true ? 'dropped' : n.fields?.confirmed === true ? 'confirmed' : 'suggested');
export const stateConfirmed = n => n?.kind === STATE_KIND && n.fields?.confirmed === true && n.fields?.dropped !== true;

const LIST_HOW = 'Read the suggested states out in plain words: "I\'m noticing these changes, I recommend these states". ' +
  'The person confirms, swaps, adds or drops. Never generate a state the person did not choose. Say the cast member\'s name and the change; never read ids aloud.';

export async function listStates(store, project_id) {
  const nodes = await store.list('sa_nodes', { project_id }, { order: 'id.asc' });
  const byId = new Map(nodes.map(n => [n.id, n]));
  const casts = new Map();
  for (const s of nodes.filter(n => n.kind === STATE_KIND)) {
    const of = s.fields?.of_node;
    if (!casts.has(of)) casts.set(of, { of_node: of, name: byId.get(of)?.name ?? null, states: [] });
    casts.get(of).states.push({ state: s.id, status: stateStatus(s), differences: s.fields?.differences ?? null, time_points: s.time_points ?? [] });
  }
  return { project_id, form: 'states_confirm', casts: [...casts.values()], how: LIST_HOW };
}

async function stateNode(store, project_id, id) {
  const n = typeof id === 'string' ? await store.get('sa_nodes', { project_id, id }) : null;
  if (!n || n.kind !== STATE_KIND) throw new Error('NO_SUCH_STATE');
  return n;
}

// the choice is written to the state's own fields without a new version: confirming is not a change of content,
// so it must not mark the state's media stale the way a content write does
export async function setChoice(store, project_id, nodes, choice) {
  for (const n of nodes) await store.update('sa_nodes', { project_id, id: n.id }, { fields: { ...n.fields, ...choice } });
  return nodes.map(n => n.id);
}

// the STATE FORM writes the state (add: a new node; swap: an edit of a known node; accept / decline: a suggestion), then the
// person's choice is recorded: confirmed (generated) or dropped (history, never generated)
async function chooseAfterForm(store, project_id, written_by, entry, status = 'confirmed') {
  const r = await submitStateForm(store, { project_id, entries: [entry], written_by });
  const w = r.written[0];
  if (!w) throw new Error('STATE_NOT_WRITTEN');
  const choice = status === 'dropped' ? { confirmed: false, dropped: true } : { confirmed: true, dropped: false };
  await setChoice(store, project_id, [await stateNode(store, project_id, w.node)], choice);
  return { state: w.node, status, created: w.created, ...(r.flags.length ? { flags: r.flags } : {}) };
}

const SUGGEST_HOW = 'Read these out in plain words, one cast member at a time: the summary, and whether each change is stated or inferred. ' +
  'Say "I\'m noticing these changes, I recommend these states." The person accepts (generated), declines (kept as dropped) or adds. ' +
  'Pick by index or key; never read the index or the key aloud.';
const SUGGEST_FIRST_PASS = 'These suggestions are a first pass: DECIDE did not run (no model client), so they rest on the deterministic read alone. ' +
  'Say that they are a first pass before reading them out. ' + SUGGEST_HOW;
const INFERRED_DIFFERENCES = 'a change the setting suggests (inferred)';
const EXPLORE_HOW = 'This is a draft to talk through, not an image and not a state. Read the draft in plain words and ask what the person wants to change. ' +
  'Only a state the person then confirms (accept, confirm or add) is ever generated.';

// accept / decline: every pick is checked before any write, then each chosen suggestion becomes a state through the STATE FORM,
// pinned to its time point ids. accept confirms it; decline records it as dropped, so the same change is not suggested again.
async function takeSuggestions(store, { project_id, user, picks, decide, callModel, status }) {
  const chosen = pickSuggestions(await readSuggestions(store, project_id, { decide, callModel }), picks);
  const out = [];
  for (const s of chosen) {
    out.push(await chooseAfterForm(store, project_id, user, { of_node: s.cast, differences: s.look ?? INFERRED_DIFFERENCES, time_points: s.time_points }, status));
  }
  return out;
}

// EXPLORE (MEDIA_LOCKED 6.4): the target is one state, or one suggestion (identity included: an age variant can be talked through too).
// Suggestions are read as the chat read them (DECIDE from its cache only, never a model call); the graph is read, never written here.
async function exploreTarget(store, project_id, { state, suggestions, decide }) {
  if (typeof state === 'string' && state) {
    const n = await stateNode(store, project_id, state);
    return { node_id: n.id, key: `state:${n.id}`, cast: n.fields?.of_node ?? null, look: n.fields?.differences ?? null, stated: true,
      time_points: n.time_points ?? [], hints: [] };
  }
  const picks = Array.isArray(suggestions) ? suggestions : [suggestions];
  if (picks.length !== 1 || picks[0] === null || picks[0] === undefined || picks[0] === '') throw new Error('NO_SUGGESTIONS');
  await assertMature(store, project_id);
  const [hit] = pickSuggestions(await readSuggestions(store, project_id, { decide, callModel: null }), picks, ['state', 'identity']);
  return { node_id: hit.cast, key: hit.key, cast: hit.cast, look: hit.look, stated: hit.stated, time_points: hit.time_points, hints: hit.hints };
}

// the draft: a plain description the chat can talk through and refine. Built from the base identity fields and the evidence only.
async function exploreDraft(store, project_id, t) {
  const base = t.cast ? await store.get('sa_nodes', { project_id, id: t.cast }) : null;
  const who = t.cast ? await identityFields(store, project_id, t.cast) : null;
  const name = base?.name ?? who?.character_name ?? 'Unnamed';
  const look = t.look ?? 'a change the setting suggests (inferred)';
  const evidence = [...new Set(t.hints.map(h => h.detail))];
  const parts = [`${name}: ${look}.`];
  if (who?.appearance) parts.push(`Base look: ${who.appearance}.`);
  if (who?.age != null) parts.push(`Age: ${who.age}.`);
  if (who?.wardrobe) parts.push(`Wardrobe: ${who.wardrobe}.`);
  if (who?.notable_mark) parts.push(`Notable marks: ${who.notable_mark}.`);
  if (evidence.length) parts.push(`Evidence: ${evidence.join('; ')}.`);
  const { node: _node, ...identity } = who ?? {};
  return { draft: parts.join(' '), subject: name, look, basis: t.stated ? 'stated' : 'inferred', evidence, time_points: t.time_points,
    ...(who ? { identity } : {}) };
}

// the only write EXPLORE can make: one note in the explore_notes of the node it explored (one note per key, the latest kept).
// Not a content write, so no version and no stale media, the same as a choice.
async function keepExploreNote(store, project_id, t, note) {
  const node = await store.get('sa_nodes', { project_id, id: t.node_id });
  if (!node) throw new Error('NO_SUCH_STATE');
  const kept = (Array.isArray(node.fields?.explore_notes) ? node.fields.explore_notes : []).filter(n => n?.key !== t.key);
  await store.update('sa_nodes', { project_id, id: node.id }, { fields: { ...node.fields, explore_notes: [...kept, { key: t.key, note: note.trim(), at: new Date().toISOString() }] } });
  return true;
}

/**
 * story_atom_states: the CONFIRM STATES gate. list shows each cast's states; confirm / drop take state ids (drop keeps the
 * state as history, never generated); add creates a state from the person's words through the STATE FORM; swap replaces
 * one state's differences through the STATE FORM. suggest reads the flagged possible states (after the pre-graph is complete);
 * accept / decline take suggestion indexes or keys. Every write returns the current list for the chat to read back.
 * With decide on and no callModel, DECIDE is skipped (decide: 'skipped_no_model') and the deterministic suggestions are a first pass.
 */
export async function statesAction(store, { project_id, user, action, states = [], state = null, of_node = null, differences = null, time_points = null,
  suggestions = [], decide = true, callModel = null, explore_note = null }) {
  const ids = Array.isArray(states) ? states : [states];
  let changed = [], view = null, flags = null, skipped = false, explored = null;
  const suggestAgain = async () => {
    const r = await suggestStates(store, project_id, { decide, callModel });
    view = suggestionView(r.suggestions); flags = r.flags; skipped = r.decide === 'skipped_no_model';
  };
  switch (action) {
    case 'list': break;
    case 'confirm':
    case 'drop': {
      if (!ids.length) throw new Error('NO_STATES');
      const nodes = [];
      for (const id of ids) nodes.push(await stateNode(store, project_id, id));   // all named states must exist before any write
      const choice = action === 'confirm' ? { confirmed: true, dropped: false } : { confirmed: false, dropped: true };
      changed = await setChoice(store, project_id, nodes, choice);
      break;
    }
    case 'add': {
      if (typeof differences !== 'string' || !differences.trim()) throw new Error('MISSING_DIFFERENCES');
      if (!Array.isArray(time_points) || !time_points.length) throw new Error('MISSING_TIME_POINTS');
      const base = typeof of_node === 'string' ? await store.get('sa_nodes', { project_id, id: of_node }) : null;
      if (!base || !STATE_BASE_KINDS.includes(base.kind)) throw new Error('NO_BASE_NODE');
      changed = [await chooseAfterForm(store, project_id, user, { of_node, differences, time_points })];
      break;
    }
    case 'swap': {
      if (typeof differences !== 'string' || !differences.trim()) throw new Error('MISSING_DIFFERENCES');
      await stateNode(store, project_id, state);
      changed = [await chooseAfterForm(store, project_id, user, { node: state, differences, ...(Array.isArray(time_points) && time_points.length ? { time_points } : {}) })];
      break;
    }
    case 'suggest': {
      await assertMature(store, project_id);
      await suggestAgain();
      break;
    }
    case 'accept':
    case 'decline': {
      await assertMature(store, project_id);
      const picks = Array.isArray(suggestions) ? suggestions : [suggestions];
      if (!picks.length || picks.some(p => p === null || p === undefined || p === '')) throw new Error('NO_SUGGESTIONS');
      changed = await takeSuggestions(store, { project_id, user, picks, decide, callModel, status: action === 'accept' ? 'confirmed' : 'dropped' });
      await suggestAgain();   // the flag closes for any cast with nothing left to suggest
      break;
    }
    case 'explore': {
      // no callModel here on purpose: EXPLORE never makes a paid call
      const t = await exploreTarget(store, project_id, { state, suggestions, decide });
      const draft = await exploreDraft(store, project_id, t);
      const noted = typeof explore_note === 'string' && explore_note.trim() ? await keepExploreNote(store, project_id, t, explore_note) : false;
      explored = { ...draft, noted };
      break;
    }
    default: throw new Error('UNKNOWN_ACTION');
  }
  const current = await listStates(store, project_id);
  return { project_id, action, changed: changed.map(x => (typeof x === 'string' ? { state: x } : x)), casts: current.casts, how: current.how,
    ...(explored ? { explore: explored, explore_how: EXPLORE_HOW } : {}),
    ...(view ? { suggestions: view, flags, suggest_how: skipped ? SUGGEST_FIRST_PASS : SUGGEST_HOW } : {}),
    ...(view && skipped ? { decide: 'skipped_no_model' } : {}) };
}
