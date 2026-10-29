// sa-graphnote: the exact graph-note schema the calling agent (Studio chat, morpheus-media) sends. Two paths, two tools;
// the caller chooses the path, code never chooses for it:
//   story_atom_graph_note_write  - (a) direct write, for a small/simple note the caller can already put in forms
//   story_atom_graph_note_inbox  - (b) inbox handoff, for a moderate, larger or complex request; Postman routes it
// Published on the board (sa-* skill folders card) for the chat and media lanes. Change it only with a new version.
export const GRAPH_NOTE_SCHEMA_VERSION = 1;

const s = description => ({ type: 'string', description });
const ids = description => ({ type: 'array', items: { type: 'string' }, description });

export const NOTE_ITEM_SCHEMA = {
  type: 'object',
  description: 'One graph note: the person\'s words and what they are about.',
  properties: {
    text: s('The person\'s words, unchanged (no summary, no paraphrase).'),
    kind: { type: 'string', enum: ['note', 'correction'], description: 'correction when the person says the graph is wrong; else note.' },
    about: ids('Optional: existing node ids the note is about (from story_atom_find / story_atom_graph). Empty or left out when unknown.'),
    time_points: ids('Optional: time point ids the note points at.'),
    hint_level: { type: 'integer', minimum: 1, maximum: 6, description: 'Optional (inbox only): the level the caller thinks owns the change. A hint for Postman, not a route.' },
  },
  required: ['text', 'kind'],
};

export const ORIGIN_SCHEMA = {
  type: 'object',
  description: 'Who sends the note, for the receipt and the audit trail.',
  properties: {
    surface: s('The calling surface: studio_chat, morpheus_media, or another named caller.'),
    agent: s('Optional: the agent or skill name that made the call.'),
    request_id: s('Optional: the caller\'s own id for this request (echoed on the receipt).'),
  },
  required: ['surface'],
};

const project = s('Project id (project_...).');

export const GRAPH_NOTE_WRITE_INPUT = {
  type: 'object',
  properties: {
    project_id: project,
    note: NOTE_ITEM_SCHEMA,
    forms: { type: 'object', description: 'Optional: the change as Story Atom forms, same shape as story_atom_change ({<form kind>: [entries]}). Written exactly as given.' },
    origin: ORIGIN_SCHEMA,
  },
  required: ['project_id', 'note', 'origin'],
};

export const GRAPH_NOTE_INBOX_INPUT = {
  type: 'object',
  properties: { project_id: project, item: NOTE_ITEM_SCHEMA, origin: ORIGIN_SCHEMA },
  required: ['project_id', 'item', 'origin'],
};

export const GRAPH_NOTE_INVESTIGATE_INPUT = {
  type: 'object',
  properties: { project_id: project, node: s('The flagged node id the watcher picked (an unresolved mention, a background extra, or a node Story Atom flagged).') },
  required: ['project_id', 'node'],
};

// ---------------------------------------------------------------- model answer forms (strict JSON schema)
const closed = (properties, required = Object.keys(properties)) => ({ type: 'object', properties, required, additionalProperties: false });
const str = description => ({ type: 'string', description });
const strs = description => ({ type: 'array', items: { type: 'string' }, description });
const pairs = description => ({ type: 'array', description, items: closed({ name: str('field name'), value: str('field value as text') }) });

export const POSTMAN_FORMAT = closed({
  deliveries: { type: 'array', items: closed({ item: str('postbox item id'), level: { type: 'integer', description: 'level 1-6' },
    fragment: str('the part of the item for this level, in the item\'s own words'), about: strs('existing node ids'), why: str('one line') }) },
  none: { type: 'array', items: closed({ item: str('postbox item id'), why: str('one line: why no level needs it') }) },
});

export const SPECIALIST_FORMAT = closed({
  add: { type: 'array', items: closed({ kind: str('kind of this level'), name: str('node name as the source writes it'), description: str('what this node is, from the evidence'),
    time_points: strs('time point ids'), born_from: strs('parent node ids'), fields: pairs('own fields of the kind'), inferred: { type: 'boolean' }, based_on: strs('node, time point and item ids'),
    item: str('id of the batch item this entry applies') }) },
  update: { type: 'array', items: closed({ node: str('existing node id'), add_description: str('one line to append; empty for none'), add_born_from: strs('parent node ids to add'),
    fields: pairs('fields to add to'), inferred: { type: 'boolean' }, based_on: strs('node, time point and item ids'), item: str('id of the batch item this entry applies'),
    set_description: { type: ['string', 'null'], description: 'REPLACES the description (the note wins over the script; Story Atom keeps the old version); null to keep it' },
    set_fields: pairs('fields whose value the note REPLACES') }) },
  links: { type: 'array', items: closed({ node: str('source node id'), relation: str('relation name from the schema'), target: str('existing target node id'), time_points: strs('time point ids'),
    position: str('source wording, for positioned_at and spoken_by; empty otherwise'), inferred: { type: 'boolean' }, based_on: strs('node, time point and item ids') }) },
  notes: str('one or two plain lines on what this level still lacks'),
  bounce: { type: 'array', items: closed({ item: str('batch item id'), why: str('one line'), levels: { type: 'array', items: { type: 'integer' } } }) },
  receipts: { type: 'array', items: closed({ item: str('batch item id'), applied: str('one line: what was written for it') }) },
});

export const INVESTIGATOR_FORMAT = closed({
  decision: { type: 'string', enum: ['attach', 'open'] },
  relation: { type: 'string', enum: ['refers_to', 'part_of', 'absorb', 'none'] },
  target_id: str('id of ONE related node the flag is attached to; empty when open'),
  evidence_chain: { type: 'array', items: closed({ time_point: str('time point id'), quote: str('verbatim words from that time point window'), step: str('one line: what this step shows') }) },
  reason: str('one or two lines; always given, on attach and on open'),
});
