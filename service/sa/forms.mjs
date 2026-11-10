// NODE FORMS - contract rule 7: node writes are forms. Flat fields, enums for kinds, one-line glossary
// description per field, one node per entry, batched. CODE BUILDS EVERY ID; the agent fills text and picks
// references from the option lists the form gives. The schema GUIDES; nothing gates: every entry is split into what
// fits a structured field (written as structured data) and what does not (appended to the node's free-text `notes`
// as `<field>: <value>` lines). Nothing is refused, so everything written is stored and can be read back.
import { KINDS, kindOf, allowedParents, needsTimePoints } from './level_dag.mjs';
import { nodeId } from './ids.mjs';
import { validateNode, loadGraph } from './validator.mjs';
import { createNode, updateNodeMerged } from './nodes.mjs';
import { raiseFlagOnce } from './flags.mjs';
import { getProject, bornFromMayBePending } from './projects.mjs';
import { NOTES_DESCRIPTION, asText, noteLine, mergeNotes, replaceNotesText, humanize } from './notes.mjs';

const text = description => ({ type: 'text', description });
const texts = description => ({ type: 'text[]', description });
const ref = (kinds, description) => ({ type: 'ref', kinds, description });
const refs = (kinds, description) => ({ type: 'ref[]', kinds, description });
// object[]: a list of plain objects stored exactly as given (per-scene looks, per-time-point motion); no inner schema is enforced.
const objects = description => ({ type: 'object[]', description });
// ENRICHMENT FIELDS (skills/sa-enrich): real fields on the node, filled by the enrichment run. Marked `enrichment` so the extraction
// schema block does not ask for them and an empty one never raises an empty-optional-field notice.
const enrich = spec => ({ ...spec, enrichment: true });
export const PROVENANCE = Object.freeze(['evidence', 'inferred']);
export const PROVENANCE_FIELDS = {
  provenance: enrich({ type: 'enum', enum: [...PROVENANCE], description: 'evidence when the source text states it; inferred when it is a reading the source only suggests.' }),
  evidence: enrich(text('A short verbatim quote from the source that supports it; empty when inferred.')),
};

// LEVEL FORM fields, shared by every kind
const LEVEL_FIELDS = {
  name: text('Name as written in the source, fullest form. Left out: derived from the entry.'),
  description: text('What the source supports about this node, in plain words.'),
  born_from: { type: 'ref[]', kinds: 'parents', description: 'Only parents the source evidence states (from the LEVEL DAG). Otherwise leave empty; a node without a parent stays as it is.' },
  time_points: { type: 'ref[]', kinds: 'time_points', description: 'Every time point where it appears.' },
  confidence: { type: 'number', min: 0, max: 1, description: 'How firmly the source supports it, from 0 to 1.' },
  notes: text(NOTES_DESCRIPTION),
  ...PROVENANCE_FIELDS,
};
// kind-specific fields from the contract node forms (CAST, LOCATION, PROP, FACTION, WARDROBE, RELATIONSHIP, DIALOGUE)
const KIND_FIELDS = {
  characters: {
    appearance: text('How they look as stated: age, hair, clothing, face, condition, marks.'),
    marks: texts('Lasting marks stated in the source (scar over left eye, tattoo).'),
    identity_of: ref(['characters'], 'The base identity this one is an age variant of; empty if none.'),
    persona_of: enrich(ref(['characters'], 'The performer behind this on-screen identity (a disguise, costume or alter ego is its own node with persona_of = the person who plays it); empty if none. The persona_of semantic relation carries physical and revealed_at.')),
    species: enrich(text('Species or kind of being (human, android, fox spirit).')),
    skin: enrich(text('Skin tone and surface as stated or implied.')),
    hair_color: enrich(text('Hair color and style.')),
    eyes: enrich(text('Eye color and shape.')),
    age: enrich(text('Age as stated or read from the story ("40", "mid-twenties"). Age changes inside the story are state nodes.')),
    // GROUPS (Nik 2026-11-05: one sheet per group): how many people one cast entry is, so a group gets one sheet of all of them.
    people: enrich({ type: 'number', min: 1, description: 'How many people this cast entry is: 1 for one person; for several people the story names together as one (a couple, the three Ghostbusters, a crew), how many.' }),
    // THE SHEET FIELD (EJ 2026-10-26): filled by the system when the cast sheet is made; "skip" only when the person says so.
    sheet: { ...text('The cast sheet: filled by the system when it is made. Write "skip" only when the person says this character needs no sheet; otherwise leave it.'), system: true },
  },
  locations: {
    interior_exterior: { type: 'enum', enum: ['interior', 'exterior'], description: 'Interior or exterior, when the text shows it.' },
    appearance: text('How the place looks as stated.'),
    contents: texts('Fixed things the text says are in this place.'),
    parent: ref(['locations'], 'The location this one sits inside; empty for a top-level place.'),
    architecture: enrich(text('Architecture and build of the place (brutalist concrete block, timber cabin).')),
    era: enrich(text('Era or period the place belongs to.')),
    lighting: enrich(text('Dominant lighting of the place.')),
    weather: enrich(text('Dominant weather at the place; empty for a place without weather.')),
    scene_looks: enrich(objects('How the place looks per scene: a list of {time_points: [ids], lighting, weather, look}.')),
    room_matters: enrich({ type: 'boolean', description: 'True when this room is inside another place yet a scene takes place here and its own interior look matters for media. A scene heading that names this room, or people working in it across moments, is a scene taking place here: the kitchen of Central Perk is true when a scene plays out in it, a booth only glimpsed is false.' }),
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
    cause: enrich(text('Why the outfit starts or changes (changes for the gala, soaked by the storm).')),
  },
  action: {
    intensity: enrich({ type: 'enum', enum: ['still', 'low', 'medium', 'high', 'extreme'], description: 'How physically intense the movement is over this span.' }),
    movement: enrich(text('How the character moves in this span, in plain words.')),
    per_time_point: enrich(objects('Motion per time point: a list of {time_point, intensity, movement}.')),
  },
  dialogue: {
    line: enrich(text('Exact spoken words of the line (updates the dialogue line text).')),
    speaker: enrich(ref(['characters'], 'The cast member who speaks this line.')),
    delivery: enrich({ type: 'enum', enum: ['on_camera', 'voiceover', 'off_screen'], description: 'How the line is delivered: on_camera, voiceover (V.O.), or off_screen (O.S.).' }),
    start_time_point: enrich({ type: 'ref', kinds: 'time_points', description: 'The time point where this spoken line begins (owns the line once).' }),
  },
  // the project STYLE LINE lives here (no field existed before): the style every media prompt carries verbatim
  media_style: {
    style_line: text('The STYLE LINE in plain words: the art style, palette and rendering every image of this style shares. Put verbatim at the start of every media prompt.'),
  },
  relationships: {
    from: ref(['characters'], 'The character the relationship starts from.'),
    to: ref(['characters'], 'The character it points to.'),
    type: text('What the relationship is, in plain words.'),
  },
};
const UPDATE_KEYS = ['node', 'expected_version', 'replace_notes'];   // replace_notes is a control key, never a note line

/** A model answer can carry a boolean as the text "true" or "false": the same value, stored as the field it is. */
export const coerceBoolean = v => (v === 'true' ? true : v === 'false' ? false : v);

export const fieldsOf = kind => ({ ...LEVEL_FIELDS, ...(KIND_FIELDS[kind] || {}) });

// The form handed to the agent: fields, descriptions, enums and option lists. No id field exists to fill.
export function buildForm(kind, graph = null) {
  const k = kindOf(kind); if (!k) throw new Error('UNKNOWN_KIND');
  const byKind = kinds => graph ? [...graph.nodes.values()].filter(n => kinds.includes(n.kind)).map(n => n.id).sort() : undefined;
  const fields = {};
  for (const [name, f] of Object.entries(fieldsOf(kind))) {
    if (f.enrichment) continue;   // filled by the enrichment run (skills/sa-enrich), not asked of the job loop; still accepted and stored as real fields
    const out = { ...f };
    if (name === 'time_points') { out.required = needsTimePoints(kind); delete out.kinds; if (graph) out.options = [...graph.timePoints].sort(); }
    else if (name === 'start_time_point') { delete out.kinds; if (graph) out.options = [...graph.timePoints].sort(); }
    else if (name === 'born_from') { out.parent_kinds = allowedParents(kind); delete out.kinds; if (graph) out.options = byKind(allowedParents(kind)); }
    else if (f.kinds && graph) out.options = byKind(f.kinds);
    fields[name] = out;
  }
  return {
    form: `${kind}_form`, kind, level: k.level, kind_description: k.description, fields,
    known_nodes: graph ? [...graph.nodes.values()].filter(n => n.kind === kind).map(n => ({ node: n.id, name: n.name, version: n.version })) : undefined,
    how: 'One entry per node. Fill text fields; pick references from the options, or give the exact name of a node written earlier in this same submit (lower levels are written first). To change a known node, give node (known_nodes); the change is applied to its current version. The fields guide: anything that does not fit a field (unknown field, wrong type, unresolved reference, disallowed parent) is kept as text in notes, never refused. Put anything else you understand about the node in notes; it is appended to the existing notes. Code builds every id.',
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
    out[key] = f.type === 'ref' ? one(out[key]) : (Array.isArray(out[key]) ? out[key].map(one) : typeof out[key] === 'string' ? one(out[key]) : out[key]);
  }
  return { entry: out, ambiguous };
}

const KIND_FIELD_NAMES = kind => [...Object.keys(KIND_FIELDS[kind] || {}), ...Object.keys(PROVENANCE_FIELDS)];

// The generic free-text kind for anything that fits no other kind (unknown form kinds, loose notes, relations on a
// source that does not exist yet).
export const GENERIC_KIND = kindOf('information') ? 'information' : KINDS[0];
export const asList = entries => (Array.isArray(entries) ? entries : entries === undefined || entries === null ? [] : [entries]);

/** One raw entry as an object. A string becomes {[stringKey]: raw}; any other non-object is kept as an `entry:` note line. */
export function asEntry(raw, stringKey = null) {
  if (raw && typeof raw === 'object' && !Array.isArray(raw)) return { entry: raw, lines: [] };
  if (typeof raw === 'string' && stringKey) return { entry: { [stringKey]: raw }, lines: [] };
  if (raw === undefined || raw === null) return { entry: {}, lines: [] };
  return { entry: {}, lines: [noteLine('entry', raw)] };
}

export const firstText = values => {
  for (const v of Object.values(values)) {
    const s = typeof v === 'string' ? v : Array.isArray(v) ? v.find(x => typeof x === 'string' && x.trim()) : null;
    if (typeof s === 'string' && s.trim()) return s.trim().slice(0, 80);
  }
  return null;
};

/**
 * Split one entry against a form: what fits a structured field goes to `values` exactly as written today; what does
 * not (unknown or code-owned field, wrong type, out-of-range number, enum miss, unresolved or ambiguous reference,
 * reference of the wrong kind, unknown time point) becomes `<field>: <value>` lines for the node's notes.
 * List fields keep their fitting elements and move only the others. Never rejects.
 */
export function splitEntry(kind, rawEntry, graph, fields = fieldsOf(kind), { skip = [] } = {}) {
  const { entry: raw, lines } = asEntry(rawEntry);
  const { entry } = resolveRefs(raw, fields, graph, kind), values = {};
  const refOk = (id, kinds) => {
    if (typeof id !== 'string') return false;
    if (kinds === 'time_points') return graph.timePoints.has(id);
    return graph.nodes.has(id) && Array.isArray(kinds) && kinds.includes(graph.nodes.get(id).kind);
  };
  for (const [key, v] of Object.entries(entry)) {
    if (UPDATE_KEYS.includes(key) || skip.includes(key)) continue;
    const f = fields[key];
    if (!f) { lines.push(noteLine(key, v)); continue; }
    if (isEmpty(v)) { values[key] = v; continue; }
    if (f.type === 'text') { if (typeof v === 'string') values[key] = v; else lines.push(noteLine(key, v)); }
    else if (f.type === 'boolean') { const b = coerceBoolean(v); if (typeof b === 'boolean') values[key] = b; else lines.push(noteLine(key, v)); }
    else if (f.type === 'number') { if (typeof v === 'number' && Number.isFinite(v) && (f.min == null || v >= f.min) && (f.max == null || v <= f.max)) values[key] = v; else lines.push(noteLine(key, v)); }
    else if (f.type === 'enum') { if (f.enum.includes(v)) values[key] = v; else lines.push(noteLine(key, v)); }
    else if (f.type === 'ref') { if (refOk(v, f.kinds)) values[key] = v; else lines.push(noteLine(key, v)); }
    else if (f.type === 'object[]') {
      const isObj = x => x && typeof x === 'object' && !Array.isArray(x);
      const items = Array.isArray(v) ? v : isObj(v) ? [v] : null;
      if (!items) { lines.push(noteLine(key, v)); continue; }
      const ok = items.filter(isObj), bad = items.filter(x => !isObj(x));
      if (ok.length) values[key] = ok;
      if (bad.length) lines.push(noteLine(key, bad));
    }
    else if (f.type === 'text[]' || f.type === 'ref[]') {
      const items = Array.isArray(v) ? v : typeof v === 'string' ? [v] : null;
      if (!items) { lines.push(noteLine(key, v)); continue; }
      const fits = f.type === 'text[]' ? x => typeof x === 'string'
        : f.kinds === 'time_points' ? x => typeof x === 'string' && graph.timePoints.has(x)
        : f.kinds === 'parents' ? x => typeof x === 'string' && x.trim() !== ''
        : x => refOk(x, f.kinds);
      const ok = [...new Set(items.filter(fits))], bad = items.filter(x => !fits(x));
      if (ok.length) values[key] = ok;
      if (bad.length) lines.push(noteLine(key, bad.length === 1 && !Array.isArray(v) ? bad[0] : bad));
    } else lines.push(noteLine(key, v));
  }
  return { entry, values, lines };
}

/** A loose entry for the generic kind: every field of the original becomes a notes line; nothing is lost. */
export function looseEntry(formKind, raw) {
  const { entry, lines: pre } = asEntry(raw, 'name');
  const name = typeof entry.name === 'string' && entry.name.trim() ? entry.name.trim()
    : typeof entry.node === 'string' && entry.node.trim() ? humanize(entry.node) : firstText(entry) || `${formKind} note`;
  const lines = [`form: ${formKind}`, ...pre, ...Object.entries(entry).filter(([k, v]) => !(k === 'name' && typeof v === 'string' && v.trim() === name)).map(([k, v]) => noteLine(k, v))];
  return { entry: { name, notes: lines.join('\n') }, lines };
}

/** An unknown or stage-disallowed form kind: each entry lands as a generic free-text node with all of its fields as notes. */
export async function submitLoose(store, { project_id, kind, entries, written_by = 'system' }) {
  const loose = asList(entries).map(e => looseEntry(kind, e));
  const r = await submitForm(store, { project_id, kind: GENERIC_KIND, entries: loose.map(l => l.entry), written_by });
  return { ...r, written: r.written.map(w => ({ ...w, notes_added: loose[w.index].lines })) };
}

const PARENT_PROBLEMS = ['disallowed_born_from', 'born_from_cycle', 'missing_born_from'];

async function syncDialogueNodeToTimePoints(store, project_id, { prevName, nextName, time_points = [], delivery = null, speakerName = null }) {
  const tps = Array.isArray(time_points) ? time_points : [];
  for (const tpId of tps) {
    const row = await store.get('sa_time_points', { project_id, id: tpId });
    if (!row || !Array.isArray(row.dialogue)) continue;
    let changed = false;
    const updated = row.dialogue.map(item => {
      const itemLine = typeof item === 'string' ? item.trim() : String(item?.line ?? item?.text ?? '').trim();
      const matchesPrev = prevName && itemLine === prevName.trim();
      const matchesNext = nextName && itemLine === nextName.trim();
      if (!matchesPrev && !matchesNext) return item;
      const lineText = nextName ? nextName.trim() : itemLine;
      if (delivery || speakerName || typeof item === 'object') {
        changed = true;
        return {
          ...(typeof item === 'object' ? item : {}),
          line: lineText,
          ...(speakerName ? { speaker: speakerName } : {}),
          ...(delivery ? { delivery } : {}),
        };
      }
      if (lineText !== itemLine) {
        changed = true;
        return lineText;
      }
      return item;
    });
    if (changed) {
      await store.update('sa_time_points', { project_id, id: tpId }, { dialogue: updated });
    }
  }
}

/**
 * Submit a batch of filled entries for one kind. Every entry writes one node: the structured part as data, the rest
 * as notes text. Nothing is refused: `rejected` stays empty. Returns {written, rejected, flags}; each written entry
 * carries `notes_added` (the lines that went to text).
 */
export async function submitForm(store, { project_id, kind, entries, written_by = 'system' }) {
  const list = asList(entries);
  if (!kindOf(kind)) return submitLoose(store, { project_id, kind, entries: list, written_by });
  const project = await getProject(store, project_id), pendingAllowed = bornFromMayBePending(project);
  const graph = await loadGraph(store, project_id);
  const written = [], rejected = [], flags = [];
  const prefix = kindOf(kind).id_prefix;

  for (const [index, raw] of list.entries()) {
    const { entry: e0, values, lines } = splitEntry(kind, raw, graph);
    let current = typeof e0.node === 'string' ? graph.nodes.get(e0.node) : null;
    if (current && current.kind !== kind) current = null;
    if (e0.node !== undefined && !current) lines.push(noteLine('node', e0.node));   // unusable node reference: written as a create
    const givenLine = kind === 'dialogue' && typeof values.line === 'string' && values.line.trim() ? values.line.trim() : null;
    const given = (typeof values.name === 'string' && values.name.trim() ? values.name.trim() : null) || givenLine;
    if (kind === 'dialogue' && given) values.line = given;
    const name = given || (current ? current.name
      : typeof e0.node === 'string' && humanize(e0.node, prefix) ? humanize(e0.node, prefix) : firstText(values) || `${kind} note`);
    const id = current ? current.id : nodeId(kind, name, x => graph.nodes.has(x) || graph.reservedIds?.has(x));
    // born_from: parents the DAG allows stay structured; every other parent (disallowed, retired, missing, self, cycle) goes to text
    let parents = null;
    if (values.born_from !== undefined) {
      const asked = isEmpty(values.born_from) ? [] : values.born_from, bad = [];
      parents = asked.filter(p => {
        const ok = !validateNode({ id, kind, born_from: [p], time_points: [] }, graph, { pendingAllowed }).problems.some(pr => PARENT_PROBLEMS.includes(pr.kind));
        if (!ok) bad.push(p);
        return ok;
      });
      if (bad.length) lines.push(noteLine('born_from', bad));
      if (asked.length && !parents.length) parents = null;   // nothing usable: keep the parents the node already has
    }
    const edges = parents ? validateNode({ id, kind, born_from: parents, time_points: [] }, graph, { pendingAllowed }).edges : [];
    const kindFields = Object.fromEntries(KIND_FIELD_NAMES(kind).filter(f => f in values).map(f => [f, values[f]]));
    const noteLines = [...(typeof values.notes === 'string' ? [values.notes] : []), ...lines];
    // opt-in replace (change entries): replace_notes === true with a notes string makes that text the whole notes;
    // any other replace_notes value falls back to the default merge
    const replace = e0.replace_notes === true && typeof values.notes === 'string';
    let node, stale = [], rebased, created = !current;
    const prevName = current?.name ?? null;
    if (current) {
      const r = await updateNodeMerged(store, { project_id, id, written_by, expected_version: e0.expected_version,
        edges: parents ? edges : undefined,
        build: cur => {
          const notes = replace ? replaceNotesText(values.notes, lines) : mergeNotes(cur.fields?.notes, noteLines).text;
          const fields = { ...cur.fields, ...kindFields };
          if (kind === 'dialogue' && (given || 'delivery' in kindFields || 'speaker' in kindFields)) {
            fields._user_edited = true;
          }
          if (replace) delete fields.notes;
          const patch = { time_points: values.time_points ?? cur.time_points ?? [], fields: { ...fields, ...(notes ? { notes } : {}) } };
          if (given) patch.name = given;
          for (const f of ['description', 'confidence']) if (f in values) patch[f] = values[f];
          return patch;
        } });
      if (r.missing) created = true;
      else ({ node, stale, rebased } = r);
    }
    if (created) {
      const notes = mergeNotes('', noteLines).text;
      node = await createNode(store, { project_id, id, kind, name, description: values.description || null, fields: { ...kindFields, ...(notes ? { notes } : {}) },
        time_points: values.time_points ?? [], confidence: values.confidence ?? null, edges, written_by });
    }
    if (kind === 'dialogue' && node) {
      const spkNode = node.fields?.speaker ? graph.nodes.get(node.fields.speaker) : null;
      await syncDialogueNodeToTimePoints(store, project_id, {
        prevName,
        nextName: node.name,
        time_points: node.time_points,
        delivery: node.fields?.delivery ?? null,
        speakerName: spkNode?.name ?? null,
      });
    }
    graph.nodes.set(id, node);
    if (parents || created) graph.parents.set(id, edges.map(e => e.parent_id));
    // rule 7: empty optional field = notice, never a failed write (born_from is pending, not empty, before the living stage)
    const optional = Object.entries(fieldsOf(kind)).filter(([f, spec]) => !spec.required && !spec.system && !spec.enrichment && kind !== 'dialogue' && f !== 'born_from' && f !== 'notes' && f !== 'name' && !(f === 'time_points' && needsTimePoints(kind))).map(([f]) => f);
    const merged = { ...node.fields, description: node.description, confidence: node.confidence, time_points: node.time_points };
    const empty = optional.filter(f => isEmpty(merged[f]));
    if (empty.length) {
      const notice = { project_id, kind: 'empty_optional_field', node: id, message: `${id}: optional fields left empty: ${empty.join(', ')}` };
      // NO means this exact notice never returns. A changed missing-field set is a new notice;
      // resolved conditions may recur.
      const dismissed = await store.list('sa_flags', { project_id, kind: notice.kind, node: id, status: 'dismissed' });
      if (!dismissed.some(f => f.message === notice.message)) {
        // A node has one current notice: an open notice for an older missing-field set is superseded, not stacked.
        const superseded = (await store.list('sa_flags', { project_id, kind: notice.kind, node: id, status: 'open' })).filter(f => f.message !== notice.message);
        for (const f of superseded) await store.update('sa_flags', { project_id, id: f.id }, { status: 'resolved', resolved_at: new Date().toISOString() }, { status: 'open' });
        flags.push((await raiseFlagOnce(store, notice)).id);
      }
    }
    written.push({ index, node: id, version: node.version, created, pending_born_from: edges.filter(e => e.status === 'pending').map(e => e.parent_id),
      notes_added: lines, ...(rebased ? { rebased } : {}), ...(stale.length ? { stale } : {}) });
  }
  return { written, rejected, flags };
}
