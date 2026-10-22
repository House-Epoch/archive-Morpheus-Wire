// STATE FORM (file 12): id · of_node · differences · time_points[] · confidence(0–1).
// A state is differences only, pinned to time point ids, edited from its own identity/base (never state-from-state).
// Stored in sa_nodes as kind `state`, born_from = [of_node], so a change to the base makes the state stale (rule 11).
// Code builds the id: state_<of_node>_<n>.
import { checkEntry, isEmpty } from './forms.mjs';
import { loadGraph, validateNode, STATE_KIND, STATE_BASE_KINDS } from './validator.mjs';
import { createNode, updateNode } from './nodes.mjs';
import { raiseFlag } from './flags.mjs';
import { stateId } from './ids.mjs';

export const STATE_FIELDS = Object.freeze({
  of_node: { type: 'ref', kinds: STATE_BASE_KINDS, required: true, description: 'The cast member, location, prop or wardrobe this state changes (its base).' },
  differences: { type: 'text', required: true, description: 'Only what differs from the base, in plain words (wet hair, broken arm).' },
  time_points: { type: 'ref[]', kinds: 'time_points', required: true, description: 'Every time point where this state shows.' },
  confidence: { type: 'number', min: 0, max: 1, description: 'How firmly the source supports it, from 0 to 1.' },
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
    how: 'One entry per state. Differences only, from the base node, never from another state. To change a known state, give node + expected_version. Code builds every id.',
  };
}

export async function submitStateForm(store, { project_id, entries, written_by = 'system' }) {
  if (!Array.isArray(entries)) throw new Error('ENTRIES_MUST_BE_A_LIST');
  const graph = await loadGraph(store, project_id);
  const written = [], rejected = [], flags = [];
  const flag = async (kind, node, message) => flags.push((await raiseFlag(store, { project_id, kind, node, message })).id);
  for (const [index, entry] of entries.entries()) {
    const { problems, values } = checkEntry(STATE_KIND, entry, graph, STATE_FIELDS, { nameRequired: false });
    const current = entry?.node !== undefined ? graph.nodes.get(entry.node) : null;
    if (problems.length) {
      await flag('invalid_form', current?.id || null, `state entry ${index + 1}: ${problems.join('; ')}`);
      rejected.push({ index, node: current?.id || null, problems: problems.map(message => ({ kind: 'invalid_form', message })) });
      continue;
    }
    const ofNode = values.of_node ?? current?.fields?.of_node;
    const timePoints = values.time_points ?? current?.time_points ?? [];
    const id = current ? current.id : stateId(ofNode, x => graph.nodes.has(x) || graph.reservedIds?.has(x));
    const v = validateNode({ id, kind: STATE_KIND, born_from: [ofNode], time_points: timePoints }, graph, { pendingAllowed: false });
    if (v.problems.length) {
      for (const p of v.problems) await flag(p.kind, id, p.message);
      rejected.push({ index, node: current ? id : null, problems: v.problems });
      continue;
    }
    const base = graph.nodes.get(ofNode);
    const fields = { of_node: ofNode, differences: values.differences ?? current?.fields?.differences };
    let node, stale = [];
    if (current) {
      const patch = { time_points: timePoints, fields, name: `${base.name}: ${fields.differences}`, level: base.level };
      if ('confidence' in values) patch.confidence = values.confidence;
      const r = await updateNode(store, { project_id, id, expected_version: entry.expected_version, patch, edges: v.edges, written_by });
      if (r.conflict !== undefined) {
        const message = `${id}: write against version ${entry.expected_version} lost; current version is ${r.conflict} (first write wins). Re-read and resubmit.`;
        await flag('write_conflict', id, message);
        rejected.push({ index, node: id, problems: [{ kind: 'write_conflict', message }] });
        continue;
      }
      ({ node, stale } = r);
    } else {
      node = await createNode(store, { project_id, id, kind: STATE_KIND, level: base.level, name: `${base.name}: ${fields.differences}`, fields,
        time_points: timePoints, confidence: values.confidence ?? null, edges: v.edges, written_by });
    }
    graph.nodes.set(id, node); graph.parents.set(id, [ofNode]);
    if (isEmpty(node.confidence)) await flag('empty_optional_field', id, `${id}: optional fields left empty: confidence`);
    written.push({ index, node: id, version: node.version, created: !current, ...(stale.length ? { stale } : {}) });
  }
  return { written, rejected, flags };
}

// time point resolve (04): for an entity at T, the state whose time points include T, else its identity/base
export async function resolveAt(store, project_id, node, time_point) {
  const states = await store.list('sa_nodes', { project_id, kind: STATE_KIND });
  const hit = states.filter(s => s.fields?.of_node === node && (s.time_points || []).includes(time_point)).sort((a, b) => (a.id < b.id ? -1 : 1))[0];
  return hit ? { node, state: hit.id } : { node, state: null };
}
