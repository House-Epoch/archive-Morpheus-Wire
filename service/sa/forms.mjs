// NODE FORMS - contract rule 7: node writes are forms. Flat fields, enums for kinds, one-line glossary
// description per field, one node per entry, batched. CODE BUILDS EVERY ID; the agent fills text and picks
// references from the option lists the form gives. Code validates and rejects mismatches (rejection = flag);
// an empty optional field is a flag, never a failed write.
import { KINDS, kindOf, allowedParents, needsTimePoints } from './level_dag.mjs';
import { nodeId } from './ids.mjs';
import { validateNode, loadGraph } from './validator.mjs';
import { createNode, updateNode } from './nodes.mjs';
import { raiseFlag, raiseFlagOnce } from './flags.mjs';
import { getProject, bornFromMayBePending } from './projects.mjs';

const text = description => ({ type: 'text', description });
const texts = description => ({ type: 'text[]', description });
const ref = (kinds, description) => ({ type: 'ref', kinds, description });
const refs = (kinds, description) => ({ type: 'ref[]', kinds, description });

// LEVEL FORM fields, shared by every kind
const LEVEL_FIELDS = {
  name: { ...text('Name as written in the source, fullest form.'), required: true },
  description: text('What the source supports about this node, in plain words.'),
  born_from: { type: 'ref[]', kinds: 'parents', description: 'Only parents the source evidence states (from the LEVEL DAG). Otherwise leave empty; a node without a parent stays as it is.' },
  time_points: { type: 'ref[]', kinds: 'time_points', description: 'Every time point where it appears.' },
  confidence: { type: 'number', min: 0, max: 1, description: 'How firmly the source supports it, from 0 to 1.' },
};
// kind-specific fields from the contract node forms (CAST, LOCATION, PROP, FACTION, WARDROBE, RELATIONSHIP)
const KIND_FIELDS = {
  characters: {
    appearance: text('How they look as stated: age, hair, clothing, face, condition, marks.'),
    marks: texts('Lasting marks stated in the source (scar over left eye, tattoo).'),
    identity_of: ref(['characters'], 'The base identity this one is an age variant of; empty if none.'),
  },
  locations: {
    interior_exterior: { type: 'enum', enum: ['interior', 'exterior'], description: 'Interior or exterior, when the text shows it.' },
    appearance: text('How the place looks as stated.'),
    contents: texts('Fixed things the text says are in this place.'),
    parent: ref(['locations'], 'The location this one sits inside; empty for a top-level place.'),
  },
  props: {
    appearance: text('How the object looks as stated.'),
    owner: ref(['characters'], 'The character it belongs to; empty if unknown.'),
  },
  factions: {
    members: refs(['characters'], 'Characters who belong to it.'),
    basis: { type: 'enum', enum: ['workplace', 'uniform', 'allegiance', 'family', 'other'], description: 'What binds the members.' },
  },
  wardrobe: {
    appearance: text('The outfit as stated.'),
    worn_by: refs(['characters'], 'Cast members wearing it; same outfit on two people = two links, one node.'),
  },
  relationships: {
    from: ref(['characters'], 'The character the relationship starts from.'),
    to: ref(['characters'], 'The character it points to.'),
    type: text('What the relationship is, in plain words.'),
  },
};
const UPDATE_KEYS = ['node', 'expected_version'];
// fields code owns: an entry that sends one is rejected with this reason
export const CODE_OWNED = { id: 'id is built by code; leave it out', billing: 'billing is counted by code; leave it out',
  order: 'order is set by code', source_span: 'source_span is set by code' };

export const fieldsOf = kind => ({ ...LEVEL_FIELDS, ...(KIND_FIELDS[kind] || {}) });

// The form handed to the agent: fields, descriptions, enums and option lists. No id field exists to fill.
export function buildForm(kind, graph = null) {
  const k = kindOf(kind); if (!k) throw new Error('UNKNOWN_KIND');
  const byKind = kinds => graph ? [...graph.nodes.values()].filter(n => kinds.includes(n.kind)).map(n => n.id).sort() : undefined;
  const fields = {};
  for (const [name, f] of Object.entries(fieldsOf(kind))) {
    const out = { ...f };
    if (name === 'time_points') { out.required = needsTimePoints(kind); delete out.kinds; if (graph) out.options = [...graph.timePoints].sort(); }
    else if (name === 'born_from') { out.parent_kinds = allowedParents(kind); delete out.kinds; if (graph) out.options = byKind(allowedParents(kind)); }
    else if (f.kinds && graph) out.options = byKind(f.kinds);
    fields[name] = out;
  }
  return {
    form: `${kind}_form`, kind, level: k.level, kind_description: k.description, fields,
    known_nodes: graph ? [...graph.nodes.values()].filter(n => n.kind === kind).map(n => ({ node: n.id, name: n.name, version: n.version })) : undefined,
    how: 'One entry per node. Fill text fields; pick references from the options, or give the exact name of a node written earlier in this same submit (lower levels are written first). To change a known node, give node + expected_version from known_nodes. Code builds every id. If this source node also needs semantic_relation changes, write its LEVEL fields first, then read story_atom_node and submit semantic facts in a separate call using the returned current version.',
  };
}
export const allForms = graph => Object.fromEntries(KINDS.map(k => [k, buildForm(k, graph)]));

export const isEmpty = v => v === undefined || v === null || v === '' || (Array.isArray(v) && v.length === 0);

// A reference may be an existing id OR the exact name of one node of the allowed kinds. Nodes written earlier in
// the same submit already exist (lower levels are written first), but their code-built ids are unknown to the agent
// until the next job, so a name is the only way to reference them in the same call. Ambiguous names never resolve.
const nameKey = s => String(s ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();
export function resolveRef(value, kinds, graph) {
  if (typeof value !== 'string' || !Array.isArray(kinds)) return { id: value };
  if (graph.nodes.has(value)) return { id: value };
  const want = nameKey(value);
  if (!want) return { id: value };
  const matches = [...graph.nodes.values()].filter(n => kinds.includes(n.kind) && nameKey(n.name) === want);
  if (matches.length === 1) return { id: matches[0].id, resolved: true };
  if (matches.length > 1) return { id: value, ambiguous: matches.map(n => n.id).sort() };
  return { id: value };
}
function resolveRefs(entry, fields, graph, kind) {
  const out = { ...entry }, ambiguous = [];
  for (const [key, f] of Object.entries(fields)) {
    const kinds = f.kinds === 'parents' ? (kindOf(kind) ? allowedParents(kind) : null) : f.kinds;
    if (!(key in out) || isEmpty(out[key]) || !(f.type === 'ref' || f.type === 'ref[]') || !Array.isArray(kinds)) continue;
    const one = v => { const r = resolveRef(v, kinds, graph); if (r.ambiguous) ambiguous.push(`${key} "${v}" matches several nodes (${r.ambiguous.join(', ')}); pick one id`); return r.id; };
    out[key] = f.type === 'ref' ? one(out[key]) : (Array.isArray(out[key]) ? out[key].map(one) : out[key]);
  }
  return { entry: out, ambiguous };
}

// shape check of one entry against its form; references must exist with the right kind (by id, or by exact name)
export function checkEntry(kind, rawEntry, graph, fields = fieldsOf(kind), { nameRequired = true } = {}) {
  let entry = rawEntry, nameProblems = [];
  if (rawEntry && typeof rawEntry === 'object' && !Array.isArray(rawEntry)) ({ entry, ambiguous: nameProblems } = resolveRefs(rawEntry, fields, graph, kind));
  const problems = [...nameProblems], values = {};
  if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return { problems: ['entry must be an object of form fields'], values };
  for (const [key, v] of Object.entries(entry)) {
    if (UPDATE_KEYS.includes(key)) continue;
    const f = fields[key];
    if (!f) { problems.push(CODE_OWNED[key] || `unknown field ${key}`); continue; }
    if (isEmpty(v)) { values[key] = v; continue; }
    const refOk = (id, kinds) => typeof id === 'string' && graph.nodes.has(id) && kinds.includes(graph.nodes.get(id).kind);
    if (f.type === 'text' && typeof v !== 'string') problems.push(`${key} must be text`);
    else if (f.type === 'text[]' && !(Array.isArray(v) && v.every(s => typeof s === 'string'))) problems.push(`${key} must be a list of text`);
    else if (f.type === 'number' && !(typeof v === 'number' && v >= f.min && v <= f.max)) problems.push(`${key} must be a number from ${f.min} to ${f.max}`);
    else if (f.type === 'enum' && !f.enum.includes(v)) problems.push(`${key} must be one of ${f.enum.join(', ')}`);
    else if (key === 'born_from' || key === 'time_points') { if (!(Array.isArray(v) && v.every(s => typeof s === 'string'))) problems.push(`${key} must be a list picked from the options`); }
    else if (f.type === 'ref' && !refOk(v, f.kinds)) { if (!nameProblems.some(p => p.startsWith(key + ' '))) problems.push(`${key} must be an existing ${f.kinds.join('/')} node (an id from the options, or the exact name of a node written in this submit)`); }
    else if (f.type === 'ref[]' && !(Array.isArray(v) && v.every(id => refOk(id, f.kinds)))) { if (!nameProblems.some(p => p.startsWith(key + ' '))) problems.push(`${key} must list existing ${f.kinds.join('/')} nodes (ids from the options, or exact names of nodes written in this submit)`); }
    values[key] = v;
  }
  if (nameRequired && entry.node === undefined && (typeof entry.name !== 'string' || !entry.name.trim())) problems.push('name is required');
  for (const [key, f] of Object.entries(fields)) if (f.required && key !== 'name' && entry.node === undefined && isEmpty(entry[key])) problems.push(`${key} is required`);
  if (entry.node !== undefined && !(typeof entry.node === 'string' && graph.nodes.has(entry.node))) problems.push(`node ${entry.node} does not exist; pick from known_nodes`);
  else if (entry.node !== undefined && graph.nodes.get(entry.node).kind !== kind) problems.push(`node ${entry.node} is not a ${kind} node`);
  if (entry.node !== undefined && !Number.isInteger(entry.expected_version)) problems.push('expected_version is required to change a node');
  return { problems, values };
}

const KIND_FIELD_NAMES = kind => Object.keys(KIND_FIELDS[kind] || {});

/**
 * Submit a batch of filled entries for one kind. Each entry writes one node or is rejected; every rejection and
 * every empty optional condition is reported unless already dismissed. Open notices are reused.
 * Returns {written, rejected, flags}.
 */
export async function submitForm(store, { project_id, kind, entries, written_by = 'system' }) {
  if (!kindOf(kind)) throw new Error('UNKNOWN_KIND');
  if (!Array.isArray(entries)) throw new Error('ENTRIES_MUST_BE_A_LIST');
  const project = await getProject(store, project_id), pendingAllowed = bornFromMayBePending(project);
  const graph = await loadGraph(store, project_id);
  const written = [], rejected = [], flags = [];
  const flag = async (kindOfFlag, node, message) => flags.push((await raiseFlag(store, { project_id, kind: kindOfFlag, node, message })).id);

  for (const [index, entry] of entries.entries()) {
    const { problems, values } = checkEntry(kind, entry, graph);
    const current = entry?.node !== undefined ? graph.nodes.get(entry.node) : null;
    const target = current?.id || null;
    if (problems.length) {
      await flag('invalid_form', target, `${kind} entry ${index + 1}: ${problems.join('; ')}`);
      rejected.push({ index, node: target, problems: problems.map(message => ({ kind: 'invalid_form', message })) });
      continue;
    }
    const id = current ? current.id : nodeId(kind, values.name, x => graph.nodes.has(x) || graph.reservedIds?.has(x));
    const bornFrom = values.born_from ?? (current ? graph.parents.get(id) || [] : []);
    const timePoints = values.time_points ?? (current ? current.time_points : []);
    const v = validateNode({ id, kind, born_from: bornFrom, time_points: timePoints }, graph, { pendingAllowed });
    if (v.problems.length) {
      for (const p of v.problems) await flag(p.kind, id, p.message);
      rejected.push({ index, node: current ? id : null, problems: v.problems });
      continue;
    }
    const kindFields = Object.fromEntries(KIND_FIELD_NAMES(kind).filter(f => f in values).map(f => [f, values[f]]));
    let node, stale = [];
    if (current) {
      const patch = { time_points: timePoints, fields: { ...current.fields, ...kindFields } };
      for (const f of ['name', 'description', 'confidence']) if (f in values) patch[f] = values[f];
      const r = await updateNode(store, { project_id, id, expected_version: entry.expected_version, patch, edges: values.born_from ? v.edges : undefined, written_by });
      if (r.conflict !== undefined) {
        const message = `${id}: write against version ${entry.expected_version} lost; current version is ${r.conflict} (first write wins). Re-read and resubmit.`;
        await flag('write_conflict', id, message);
        rejected.push({ index, node: id, problems: [{ kind: 'write_conflict', message }] });
        continue;
      }
      ({ node, stale } = r);
    } else {
      node = await createNode(store, { project_id, id, kind, name: values.name.trim(), description: values.description || null, fields: kindFields,
        time_points: timePoints, confidence: values.confidence ?? null, edges: v.edges, written_by });
    }
    graph.nodes.set(id, node);
    if (values.born_from || !current) graph.parents.set(id, v.edges.map(e => e.parent_id));
    // rule 7: empty optional field = flag, never a failed write (born_from is pending, not empty, before the living stage)
    const optional = Object.entries(fieldsOf(kind)).filter(([f, spec]) => !spec.required && f !== 'born_from' && !(f === 'time_points' && needsTimePoints(kind))).map(([f]) => f);
    const merged = { ...node.fields, description: node.description, confidence: node.confidence, time_points: node.time_points };
    const empty = optional.filter(f => isEmpty(merged[f]));
    if (empty.length) {
      const notice = { project_id, kind: 'empty_optional_field', node: id, message: `${id}: optional fields left empty: ${empty.join(', ')}` };
      // NO means this exact notice never returns. A changed missing-field set is a new notice;
      // resolved conditions may recur. Rejection flags above still record every failed write.
      const dismissed = await store.list('sa_flags', { project_id, kind: notice.kind, node: id, status: 'dismissed' });
      if (!dismissed.some(f => f.message === notice.message)) {
        // A node has one current notice: an open notice for an older missing-field set is superseded, not stacked.
        const superseded = (await store.list('sa_flags', { project_id, kind: notice.kind, node: id, status: 'open' })).filter(f => f.message !== notice.message);
        for (const f of superseded) await store.update('sa_flags', { project_id, id: f.id }, { status: 'resolved', resolved_at: new Date().toISOString() }, { status: 'open' });
        flags.push((await raiseFlagOnce(store, notice)).id);
      }
    }
    written.push({ index, node: id, version: node.version, created: !current, pending_born_from: v.edges.filter(e => e.status === 'pending').map(e => e.parent_id), ...(stale.length ? { stale } : {}) });
  }
  return { written, rejected, flags };
}
