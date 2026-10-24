// STATE FORM (file 12): id · of_node · differences · time_points[] · confidence(0–1).
// A state is differences only, pinned to time point ids, edited from its own identity/base (never state-from-state).
// Stored in sa_nodes as kind `state`, born_from = [of_node], so a change to the base makes the state stale (rule 11).
// Code builds the id: state_<of_node>_<n>.
import { splitEntry, looseEntry, submitForm, asList, isEmpty, GENERIC_KIND } from './forms.mjs';
import { loadGraph, STATE_KIND, STATE_BASE_KINDS } from './validator.mjs';
import { createNode, updateNodeMerged } from './nodes.mjs';
import { NOTES_DESCRIPTION, noteLine, mergeNotes, replaceNotesText } from './notes.mjs';
import { raiseFlag } from './flags.mjs';
import { stateId } from './ids.mjs';

export const STATE_FIELDS = Object.freeze({
  of_node: { type: 'ref', kinds: STATE_BASE_KINDS, required: true, description: 'The cast member, location, prop or wardrobe this state changes (its base).' },
  differences: { type: 'text', required: true, description: 'Only what differs from the base, in plain words (wet hair, broken arm).' },
  time_points: { type: 'ref[]', kinds: 'time_points', required: true, description: 'Every time point where this state shows.' },
  confidence: { type: 'number', min: 0, max: 1, description: 'How firmly the source supports it, from 0 to 1.' },
  notes: { type: 'text', description: NOTES_DESCRIPTION },
});

export function buildStateForm(graph = null) {
  const fields = {};
  for (const [name, f] of Object.entries(STATE_FIELDS)) {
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
  const flag = async (kind, node, message) => flags.push((await raiseFlag(store, { project_id, kind, node, message })).id);
  for (const [index, raw] of asList(entries).entries()) {
    const { entry: e0, values, lines } = splitEntry(STATE_KIND, raw, graph, STATE_FIELDS);
    let current = typeof e0.node === 'string' ? graph.nodes.get(e0.node) : null;
    if (current && current.kind !== STATE_KIND) current = null;
    if (e0.node !== undefined && !current) lines.push(noteLine('node', e0.node));
    const ofNode = values.of_node ?? current?.fields?.of_node;
    const base = typeof ofNode === 'string' ? graph.nodes.get(ofNode) : null;
    const noteLines = [...(typeof values.notes === 'string' ? [values.notes] : []), ...lines];
    if (!base || !STATE_BASE_KINDS.includes(base.kind)) {
      // no base to be born from: the state lands as a loose free-text node, every field kept as text
      const loose = looseEntry('state', raw);
      const r = await submitForm(store, { project_id, kind: GENERIC_KIND, entries: [loose.entry], written_by });
      graph.nodes.set(r.written[0].node, await store.get('sa_nodes', { project_id, id: r.written[0].node }));
      flags.push(...r.flags);
      written.push({ ...r.written[0], index, notes_added: loose.lines, created: true });
      continue;
    }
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
          const fields = { ...cur.fields, of_node: ofNode, differences };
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
      node = await createNode(store, { project_id, id, kind: STATE_KIND, level: base.level, name, fields: { of_node: ofNode, differences, ...(notes ? { notes } : {}) },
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
