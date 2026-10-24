// Chat tool for the fill-media-fields skill: the details a character, place or prop needs before its picture.
// check reads the node (same read as graph_node); explore asks ctx.explore for example images (exploration only, never a reference);
// write sends ONE correction note through ctx.graphNote (the Graph Note path, never a direct form write); receipt reads that note's outcome.
import { FILL_STEPS } from '../skills/fill-media-fields/index.mjs';
import { needProject, obj, sa } from '../tool-helpers.mjs';

const ACTIONS = ['check', 'explore', 'write', 'receipt'];
const OPTIONS_MAX = 4;

// The field set per node type (Morpheus Wire dry-run names). Fields the Story Atom forms do not have yet are written into text fields by the note; see WRITE.
export const FIELDS = {
  cast: ['appearance', 'age', 'wardrobe', 'marks'],
  location: ['description', 'lighting', 'interior_exterior'],
  prop: ['description', 'material', 'details'],
};
// Story Atom kinds (plural, as the graph returns them) and the singular forms, to the field type.
const TYPE_OF_KIND = { characters: 'cast', character: 'cast', cast: 'cast', locations: 'location', location: 'location', props: 'prop', prop: 'prop' };

// Plain words for the tell. Never a field name.
const LABEL = {
  cast: { appearance: 'look', age: 'age', wardrobe: 'outfit', marks: 'any marks' },
  location: { description: 'what it looks like', lighting: 'the lighting', interior_exterior: 'inside or outside' },
  prop: { description: 'what it looks like', material: 'what it is made of', details: 'details' },
};

// Age in the appearance text counts as present ("in her 30s", "34 years old", "age 34", "mid-30s").
const AGE_IN_TEXT = /\b\d{1,3}\s*(?:years?\s*old|yo)\b|\bage[ds]?\s*(?:of\s*)?\d{1,3}\b|\b(?:early|mid|late)?[- ]?\d0s\b/i;
const LIGHT_IN_TEXT = /\b(?:light|lighting|lit|dim|dark|bright|glow|candle|lamp|neon)\b/i;
const INOUT_IN_TEXT = /\b(?:interior|exterior|inside|outside|indoors?|outdoors?)\b/i;

const txt = v => (typeof v === 'string' ? v.trim() : v == null ? '' : Array.isArray(v) ? (v.some(x => String(x ?? '').trim()) ? 'yes' : '') : String(v).trim());

/** Whether one contract field is already set on the node. Text fields count as present when non-empty; age and the location cues also read the text. */
export function present(type, field, node) {
  const f = node.fields ?? {};
  const desc = txt(node.description) || txt(f.description);
  const appearance = txt(f.appearance);
  if (type === 'cast') {
    if (field === 'appearance') return Boolean(appearance);
    if (field === 'age') return Boolean(txt(f.age)) || AGE_IN_TEXT.test(appearance);
    return Boolean(txt(f[field]));
  }
  if (type === 'location') {
    if (field === 'description') return Boolean(desc || appearance);
    const text = [desc, appearance].join(' ');
    if (field === 'lighting') return Boolean(txt(f.lighting)) || LIGHT_IN_TEXT.test(text);
    return Boolean(txt(f.interior_exterior)) || INOUT_IN_TEXT.test(text);
  }
  if (field === 'description') return Boolean(desc);
  if (field === 'details') return Boolean(txt(f.details) || appearance);
  return Boolean(txt(f[field]));
}

/** Upper-case the first letter and end with a full stop. */
function sentence(v) {
  const s = String(v).trim().replace(/\s+/g, ' ');
  return s.charAt(0).toUpperCase() + s.slice(1).replace(/[.!?]?$/, '.');
}

/**
 * The contract mapping: each chosen value becomes a plain sentence about the node. Fields with no form yet go into the text the
 * forms do have (age into the appearance text, lighting and inside/outside into the location text, material and details into the prop text).
 * Sentences use the name, not a pronoun: the graph does not say who a character is.
 */
export const WRITE = {
  cast: {
    appearance: (n, v) => sentence(v),
    age: (n, v) => (/^\d+$/.test(v) ? `${n} is ${v} years old.` : `${n} is ${v}.`),
    wardrobe: (n, v) => `${n} wears ${v.replace(/\.$/, '')}.`,
    marks: (n, v) => `${n} has ${v.replace(/\.$/, '')}.`,
  },
  location: {
    description: (n, v) => sentence(v),
    lighting: (n, v) => `The light is ${v.replace(/\.$/, '')}.`,
    interior_exterior: (n, v) => `${n} is set ${/exterior|outside|outdoor/i.test(v) ? 'outside' : 'inside'}.`,
  },
  prop: {
    description: (n, v) => sentence(v),
    material: (n, v) => `${n} is made of ${v.replace(/\.$/, '')}.`,
    details: (n, v) => sentence(v),
  },
};

/** Joins plain words: "a, b and c". */
function words(list) {
  if (list.length <= 1) return list.join('');
  return `${list.slice(0, -1).join(', ')} and ${list[list.length - 1]}`;
}

/** Reads the node the same way graph_node does (story_atom_node), and returns its type and fields. */
async function readNode(ctx, project, node) {
  const res = await sa(ctx, 'story_atom_node', { project_id: project, node });
  const n = res?.node ?? res ?? {};
  return { ...n, name: n.name ?? node, kind: n.kind ?? n.type, fields: n.fields ?? {} };
}

async function check(ctx, project, a) {
  const node = await readNode(ctx, project, a.node);
  const type = TYPE_OF_KIND[node.kind] ?? null;
  if (!type) return { node_name: node.name, type: null, missing: [], present: [], tell: `${node.name} is not a character, place or prop, so there is nothing to fill for a picture.` };
  const all = FIELDS[type];
  const missing = all.filter(f => !present(type, f, node));
  const have = all.filter(f => !missing.includes(f));
  const tell = missing.length
    ? `${node.name} still needs: ${words(missing.map(f => LABEL[type][f]))}. Let's pick them.`
    : `${node.name} has everything the picture needs.`;
  return { node_name: node.name, type, missing, present: have, steps: FILL_STEPS, tell };
}

async function explore(ctx, a) {
  const options = a.options;
  const labels = options.map(o => o.label);
  let images;
  try {
    const got = await ctx.explore(options);
    images = Array.isArray(got) ? got : got?.explore ?? [];
  } catch (err) {
    const inWords = `Here are the choices in words: ${words(labels)}. Pick one, or tell me what to change.`;
    if (err?.code === 'explore_limit') return { tell: `We have used today's examples. ${inWords}`, options: labels };
    if (err?.code === 'explore_unavailable') return { tell: `I can't make example pictures right now. ${inWords}`, options: labels };
    if (err?.code === 'explore_failed') return { tell: `The example pictures did not come through. ${inWords}`, options: labels };
    throw err;
  }
  return {
    explore: images.map(({ id, url, label }) => ({ id, url, label })),
    tell: 'Here are quick examples. They are only for choosing, not final pictures.',
  };
}

async function write(ctx, project, a) {
  const fields = a.fields && typeof a.fields === 'object' ? a.fields : {};
  const chosen = Object.entries(fields).map(([k, v]) => [k, typeof v === 'string' ? v.trim() : '']).filter(([, v]) => v);
  if (!chosen.length) throw new Error('fields_required: nothing was chosen to write');
  const node = await readNode(ctx, project, a.node);
  const type = TYPE_OF_KIND[node.kind];
  if (!type) throw new Error('not_fillable: only a character, place or prop can take picture details');
  for (const [k] of chosen) if (!FIELDS[type].includes(k)) throw new Error('invalid_field: ' + k);
  const text = chosen.map(([k, v]) => WRITE[type][k](node.name, v)).join(' ');
  // A note waits for a running loop; if none is running, start it first (same as graph_note).
  const before = await ctx.graphNote.status(project);
  if (!before?.running) await ctx.graphNote.start(project);
  const out = await ctx.graphNote.note(project, { text, kind: 'correction' });
  if (!out?.id) return { accepted: false, tell: "That didn't land. Do you want me to send it again?" };
  return { accepted: true, note_id: out.id, tell: "Saved. I'm adding that to the story now." };
}

async function receipt(ctx, project, a) {
  const r = await ctx.graphNote.receipt(project, a.note_id);
  if (!r) throw new Error('not_found');
  const tell = r.status === 'applied' ? 'Added.'
    : r.status === 'failed' ? "That didn't land. Do you want me to send it again?"
    : 'Still working on that.';
  return { note_id: a.note_id, status: r.status, tell };
}

export const TOOLS = [
  {
    name: 'fill_fields',
    description: 'Picture details for a character, place or prop. check: what is missing. explore: example images for options (label, prompt). write: picked details via Graph Note. receipt: outcome.',
    params: obj({
      action: { type: 'string', enum: ACTIONS },
      node: { type: 'string' },
      fields: { type: 'object', additionalProperties: { type: 'string' } },
      options: { type: 'array', maxItems: OPTIONS_MAX, items: { type: 'object' } },
      note_id: { type: 'string' },
    }, ['action']),
    async handler(ctx, a) {
      if (!ACTIONS.includes(a.action)) throw new Error('invalid_action');
      const project = needProject(ctx, a);
      if (a.action === 'check' || a.action === 'write') {
        if (typeof a.node !== 'string' || !a.node.trim()) throw new Error('node_required');
      }
      if (a.action === 'check') return check(ctx, project, a);
      if (a.action === 'write') return write(ctx, project, a);
      if (a.action === 'receipt') {
        if (typeof a.note_id !== 'string' || !/^inbox_\d+$/.test(a.note_id)) throw new Error('invalid_id');
        return receipt(ctx, project, a);
      }
      const options = Array.isArray(a.options) ? a.options : [];
      if (options.length < 1 || options.length > OPTIONS_MAX) throw new Error('options_required: 1 to 4 options');
      if (options.some(o => !o || typeof o.label !== 'string' || typeof o.prompt !== 'string' || !o.label.trim() || !o.prompt.trim())) throw new Error('invalid_options');
      return explore(ctx, { options });
    },
  },
];
