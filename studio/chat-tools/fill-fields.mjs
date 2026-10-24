// Chat tool for the fill-media-fields skill: the details a character, place or prop needs before its picture.
// check reads the node (same read as graph_node); explore asks ctx.explore for example images (exploration only, never a reference);
// write sends ONE correction note through ctx.graphNote (the Graph Note path, never a direct form write) with the node's full new text;
// receipt reads that note's outcome and re-reads the node, so it reports only what is in the story.
import { FILL_STEPS } from '../skills/fill-media-fields/index.mjs';
import { needProject, obj, sa } from '../tool-helpers.mjs';

const ACTIONS = ['check', 'explore', 'write', 'receipt'];
const OPTIONS_MAX = 4;
const PENDING_MAX = 200;
const LEAD = 'Correction from the person, this replaces what the story says: ';

// The field set per node type (Morpheus Wire dry-run names). The Story Atom forms have no age, wardrobe, lighting or material field:
// those details are folded into the text the forms do have (see buildCast and buildPlace).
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

// Age in the text: digits ("34 years old", "age 34", "30s", "early 30s") or words ("early thirties", "in his fifties", "thirty-something").
const AGE_RE = /\b\d{1,3}\s*(?:years?\s*old|yo)\b|\bage[ds]?\s*(?:of\s*)?\d{1,3}\b|\b(?:(?:early|mid|late)[- ]?)?(?:\d0s|teens|twenties|thirties|forties|fifties|sixties|seventies|eighties|nineties)\b|\b(?:twenty|thirty|forty|fifty|sixty)[- ]something\b/i;
// Clothing words: an outfit is named in the appearance or description text.
const CLOTHING = 'coat|jacket|dress|shirt|t-shirt|tee|blouse|sweater|jumper|cardigan|hoodie|vest|trousers|pants|jeans|skirt|shorts|suit|uniform|overalls|apron|tunic|robe|gown|cloak|parka|raincoat|scarf|hat|gloves|boots|shoes|sneakers|heels';
const CLOTH_RE = new RegExp(`\\b(?:${CLOTHING})s?\\b`, 'i');
// Up to three words before a clothing word, so "black driver's coat" is one phrase.
const CLOTH_PHRASE_RE = new RegExp(`((?:[A-Za-z'’-]+ ){0,3})(${CLOTHING})s?\\b`, 'i');
const LIGHT_IN_TEXT = /\b(?:light|lighting|lit|dim|dark|bright|glow|candle|lamp|neon)\b/i;
const INOUT_IN_TEXT = /\b(?:interior|exterior|inside|outside|indoors?|outdoors?)\b/i;
// Words that do not carry a detail when matching the value against the story.
const STOP = new Set(['a', 'an', 'the', 'her', 'his', 'their', 'its', 'of', 'in', 'on', 'at', 'to', 'for', 'with', 'and', 'or', 'is', 'are', 'be', 'it', 'he', 'she', 'they', 'wears', 'wearing', 'has', 'have']);
const LEAD_STOP = new Set(['a', 'an', 'the', 'in', 'her', 'his', 'their', 'wearing', 'wears', 'worn', 'with', 'and', 'of']);

const txt = v => (typeof v === 'string' ? v.trim() : v == null ? '' : Array.isArray(v) ? (v.some(x => String(x ?? '').trim()) ? 'yes' : '') : String(v).trim());
/** Lower case, curly quotes to straight, apostrophes dropped (driver's and drivers match). */
const key = s => String(s ?? '').toLowerCase().replace(/[‘’]/g, "'").replace(/'/g, '').replace(/\s+/g, ' ').trim();
const keywords = v => key(v).split(/[^a-z0-9]+/).filter(w => w && !STOP.has(w));
/** True when every key word of the value appears in the text (whole words). */
const hasAll = (text, value) => { const tokens = new Set(key(text).split(/[^a-z0-9]+/)); return keywords(value).every(w => tokens.has(w)); };
const DECADE = { 1: 'teens', 2: 'twenties', 3: 'thirties', 4: 'forties', 5: 'fifties', 6: 'sixties', 7: 'seventies', 8: 'eighties', 9: 'nineties' };
/** The same value in one form: digit decades become word decades ("30s" = "thirties"), articles and separators drop out. */
export function canon(v) {
  const s = key(v).replace(/[-_]/g, ' ').replace(/\b(\d)0s\b/g, (m, d) => DECADE[d] ?? m);
  return s.split(/\s+/).filter(w => w && !['a', 'an', 'the'].includes(w)).join(' ');
}
const DETERMINED = /^(?:this|that|these|those|some|any|no|my|your|his|her|its|our|their|one|two|three|four|five|six|seven|eight|nine|ten|many|several|each|every)$/i;
/** A singular value gets "a" or "an" in front unless it already has a determiner, a number or a possessive, or ends like a plural. */
export function withArticle(v) {
  const s = String(v).trim();
  const words = s.split(/\s+/);
  const first = words[0].toLowerCase();
  if (/^\d/.test(s) || DETERMINED.test(first) || /(?:'|’)s$/.test(first) || /^(?:a|an|the)$/.test(first)) return s;
  if (/s$/i.test(words[words.length - 1]) && !/ss$/i.test(words[words.length - 1])) return s;
  return `${/^[aeiou]/i.test(s) ? 'an' : 'a'} ${s}`;
}

/** The age words or digits the text states, or null. */
export function ageIn(text) {
  const m = AGE_RE.exec(String(text ?? ''));
  return m ? m[0] : null;
}

/** The clothing phrase the text names ("black driver's coat"), or null. Leading articles and "wearing" are dropped. */
export function clothingIn(text) {
  const m = CLOTH_PHRASE_RE.exec(String(text ?? ''));
  if (!m) return null;
  const before = m[1].trim().split(/\s+/).filter(Boolean);
  while (before.length && LEAD_STOP.has(before[0].toLowerCase())) before.shift();
  return [...before, m[2]].join(' ');
}

/** A linked wardrobe node, when the node read lists one among its children (shape assumed; no wardrobe node in the live proof). */
const linkedWardrobe = node => Array.isArray(node.children) && node.children.some(c => /^wardrobe/.test(String(c)));

/** Whether one contract field is already set on the node. Text fields count as present when non-empty; age, outfit and the location cues also read the text. */
export function present(type, field, node) {
  const f = node.fields ?? {};
  const desc = txt(node.description) || txt(f.description);
  const appearance = txt(f.appearance);
  if (type === 'cast') {
    if (field === 'appearance') return Boolean(appearance);
    if (field === 'age') return Boolean(txt(f.age)) || AGE_RE.test(appearance);
    if (field === 'wardrobe') return Boolean(txt(f.wardrobe)) || CLOTH_RE.test(appearance) || CLOTH_RE.test(desc) || linkedWardrobe(node);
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

/** The age and outfit the story already states, as plain phrases. Used for the check's found and for the receipt. */
export function currentPhrases(node) {
  const f = node.fields ?? {};
  const appearance = txt(f.appearance);
  const desc = txt(node.description) || txt(f.description);
  const found = {};
  const age = txt(f.age) || ageIn(appearance);
  if (age) found.age = age;
  const outfit = txt(f.wardrobe) || clothingIn(appearance) || clothingIn(desc);
  if (outfit) found.wardrobe = outfit;
  return found;
}

/** The value the story already holds for one field, or null. */
function presentValue(type, field, node) {
  const f = node.fields ?? {};
  if (type === 'cast') {
    if (field === 'age' || field === 'wardrobe') return currentPhrases(node)[field] ?? null;
    if (field === 'marks') return (Array.isArray(f.marks) ? f.marks.join('; ') : txt(f.marks)) || null;
    return txt(f[field]) || null;
  }
  if (field === 'description') return txt(node.description) || txt(f.description) || null;
  return txt(f[field]) || null;
}

/** Upper-case the first letter and end with a full stop. */
function sentence(v) {
  const s = String(v).trim().replace(/\s+/g, ' ');
  return s.charAt(0).toUpperCase() + s.slice(1).replace(/[.!?]?$/, '.');
}

/** Replaces the first clothing clause (between commas or semicolons) with the new outfit. Null when no clause names clothing. */
export function swapClothing(text, outfit) {
  const parts = String(text).split(/([,;])/);
  for (let i = 0; i < parts.length; i += 2) {
    if (!CLOTH_RE.test(parts[i])) continue;
    const old = clothingIn(parts[i]);
    const lead = parts[i].match(/^\s*/)[0];
    const tail = parts[i].match(/\s*$/)[0];
    parts[i] = lead + withArticle(outfit) + tail;
    return { text: parts.join(''), old };
  }
  return null;
}

/** Adds "wearing <outfit>" to the description part, before any semicolon. */
export function addClothing(text, outfit) {
  const s = String(text).trim();
  const semi = s.indexOf(';');
  const head = (semi >= 0 ? s.slice(0, semi) : s).replace(/\.\s*$/, '').trimEnd();
  if (!head) return sentence(`wearing ${withArticle(outfit)}`);
  const rest = semi >= 0 ? s.slice(semi) : '.';
  return `${head}, wearing ${withArticle(outfit)}${rest}`;
}

/** Sets the age in the text: the stated age is replaced, or "aged <value>" is put in front. */
export function setAge(text, value) {
  const s = String(text).trim();
  const m = AGE_RE.exec(s);
  if (m) return s.slice(0, m.index) + value + s.slice(m.index + m[0].length);
  if (!s) return sentence(`aged ${value}`);
  return `aged ${value}, ${s.charAt(0).toLowerCase()}${s.slice(1)}`;
}

/** Adds a clause to a text, before its full stop. */
function addClause(text, clause) {
  const s = String(text).trim().replace(/\.$/, '');
  if (!s) return sentence(clause);
  return `${s}, ${clause}.`;
}

/** Joins plain words: "a, b and c". */
function words(list) {
  if (list.length <= 1) return list.join('');
  return `${list.slice(0, -1).join(', ')} and ${list[list.length - 1]}`;
}

/**
 * The full new appearance text for a character. Starts from the current text; an outfit replaces the clothing clause (or is added as
 * "wearing ..."), an age replaces the stated age (or is added as "aged ..."). Marks are not folded in: they are written as their own sentence
 * when the text does not already name them.
 */
function buildCast(node, items) {
  const f = node.fields ?? {};
  let text = txt(f.appearance);
  let changed = false;
  for (const it of items) {
    if (it.field === 'appearance') { text = it.value; changed = true; }
  }
  for (const it of items) {
    if (it.field === 'age') { text = setAge(text, it.value); changed = true; }
  }
  for (const it of items) {
    if (it.field !== 'wardrobe') continue;
    const swapped = swapClothing(text, it.value);
    if (swapped) { text = swapped.text; it.old = swapped.old; } else text = addClothing(text, it.value);
    changed = true;
  }
  const marks = items.filter(it => it.field === 'marks' && !hasAll(text, it.value)).map(it => `${node.name} has ${withArticle(it.value)}.`);
  const parts = [];
  if (changed) parts.push(`${node.name}'s appearance is now: "${text}".`);
  parts.push(...marks);
  return parts.join(' ');
}

/** The full new description for a location or prop: the description, then lighting, inside or outside, material and details folded in. */
function buildPlace(type, node, items) {
  const f = node.fields ?? {};
  let text = txt(node.description) || txt(f.description) || txt(f.appearance);
  for (const it of items) {
    if (it.field === 'description') text = sentence(it.value);
  }
  for (const it of items) {
    if (it.field === 'lighting' && !hasAll(text, it.value)) text = addClause(text, `lit by ${it.value}`);
    if (it.field === 'interior_exterior') {
      const side = sideOf(it.value);
      text = INOUT_IN_TEXT.test(text) ? text.replace(INOUT_IN_TEXT, side) : addClause(text, `set ${side}`);
    }
    if (it.field === 'material' && !hasAll(text, it.value)) text = addClause(text, `made of ${it.value}`);
    if (it.field === 'details' && !hasAll(text, it.value)) text = addClause(text, it.value);
  }
  return `${node.name}'s description is now: "${text}".`;
}
const sideOf = v => (/exterior|outside|outdoor/i.test(v) ? 'outside' : 'inside');

/** The note text for a write: the lead line, then the node's full new text. */
function buildNote(type, node, items) {
  if (type === 'cast') return LEAD + buildCast(node, items);
  return LEAD + buildPlace(type, node, items);
}

/** The same detail in words for the receipt tell: "age early 30s", "the outfit (dark green coat)". */
const PHRASE = {
  age: v => `age ${v}`,
  wardrobe: v => `the outfit (${v})`,
  lighting: v => `the lighting (${v})`,
  material: v => `made of ${v}`,
};
const phraseOf = (field, v) => (PHRASE[field] ? PHRASE[field](v) : v);

// Writes made in this process, keyed by project and note id, so receipt can say what landed. Bounded.
const pending = new Map();
function remember(project, noteId, rec) {
  pending.set(`${project}|${noteId}`, rec);
  if (pending.size > PENDING_MAX) pending.delete(pending.keys().next().value);
}

/** A name for matching: lower case, possessive 's and a leading a, an or the dropped. */
export function normName(s) {
  const base = String(s ?? '').replace(/[‘’']s\b/gi, '');
  return key(base).replace(/^(?:a|an|the)\s+/, '').trim();
}

/**
 * The node the name means: a single exact normalised match, else a single node whose normalised name contains the name as whole words.
 * Visual kinds (character, place, prop) are preferred. More than one match is ambiguous; none is not found.
 */
export function pickByName(nodes, name) {
  const q = normName(name);
  const all = Array.isArray(nodes) ? nodes : [];
  const exact = all.filter(x => normName(x.name) === q);
  let pool = exact;
  if (!pool.length && q) {
    const re = new RegExp(`\\b${q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`);
    pool = all.filter(x => re.test(normName(x.name)));
  }
  const visual = pool.filter(x => TYPE_OF_KIND[x.kind]);
  if (visual.length) pool = visual;
  if (pool.length === 0) throw new Error(`node_not_found: no node named ${name}`);
  if (pool.length > 1) throw new Error(`node_ambiguous: more than one node named ${name}`);
  return pool[0];
}

/** Finds the node by its name with story_atom_find (the same search as graph_find). */
async function findByName(ctx, project, name) {
  const res = await sa(ctx, 'story_atom_find', { project_id: project, query: name });
  return pickByName(res?.nodes, name);
}

/** Reads the node the same way graph_node does (story_atom_node). If that read fails, finds the node by name first. */
async function readNode(ctx, project, node) {
  let n = null;
  try {
    const res = await sa(ctx, 'story_atom_node', { project_id: project, node });
    n = res?.node ?? res;
  } catch {
    n = null;
  }
  if (!n || typeof n !== 'object' || !(n.node ?? n.id)) {
    const found = await findByName(ctx, project, node);
    const res = await sa(ctx, 'story_atom_node', { project_id: project, node: found.node });
    n = res?.node ?? res ?? {};
  }
  return { ...n, id: n.node ?? n.id, name: n.name ?? node, kind: n.kind ?? n.type, fields: n.fields ?? {} };
}

async function check(ctx, project, a) {
  const node = await readNode(ctx, project, a.node);
  const type = TYPE_OF_KIND[node.kind] ?? null;
  if (!type) return { node_name: node.name, type: null, missing: [], present: [], tell: `${node.name} is not a character, place or prop, so there is nothing to fill for a picture.` };
  const all = FIELDS[type];
  const missing = all.filter(f => !present(type, f, node));
  const have = all.filter(f => !missing.includes(f));
  const found = type === 'cast' ? currentPhrases(node) : {};
  const stated = [found.age, found.wardrobe].filter(Boolean);
  let tell = missing.length
    ? `${node.name} still needs: ${words(missing.map(f => LABEL[type][f]))}. Let's pick them.`
    : `${node.name} has everything the picture needs.`;
  if (stated.length) tell += ` The story already has ${words(stated)}. Say if you want any changed.`;
  return { node_name: node.name, type, missing, present: have, found, steps: FILL_STEPS, tell };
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
    explore: images.map(({ id, label }) => ({ id, label })),
    tell: 'Here are quick examples. They are only for choosing, not final pictures. The images show on a card by themselves; never write links, image addresses or ids.',
  };
}

/** Whether a chosen value is already in the story (after normalising), so it is not written again. */
function alreadyHeld(type, field, value, node, appearanceNow) {
  if (type === 'cast' && field === 'marks') return hasAll(appearanceNow, value) || Boolean(presentValue(type, field, node) && canon(presentValue(type, field, node)) === canon(value));
  if (type === 'cast' && field === 'appearance') return canon(txt(node.fields?.appearance)) === canon(value);
  if (type === 'location' && field === 'lighting') return hasAll(allText(node), value);
  if (type === 'location' && field === 'interior_exterior') return new RegExp(`\\b${sideOf(value)}\\b`, 'i').test(allText(node));
  if (type === 'prop' && field === 'material') return hasAll(allText(node), value);
  if (type === 'prop' && field === 'details') return hasAll(allText(node), value);
  const held = presentValue(type, field, node);
  return Boolean(held) && canon(held) === canon(value);
}
const appearanceOf = node => txt(node.fields?.appearance);
const allText = node => [node.description, ...Object.values(node.fields ?? {}).map(v => (Array.isArray(v) ? v.join(' ') : v))].join(' ');

async function write(ctx, project, a) {
  const fields = a.fields && typeof a.fields === 'object' ? a.fields : {};
  const chosen = Object.entries(fields).map(([k, v]) => [k, typeof v === 'string' ? v.trim() : '']).filter(([, v]) => v);
  if (!chosen.length) throw new Error('fields_required: nothing was chosen to write');
  const node = await readNode(ctx, project, a.node);
  const type = TYPE_OF_KIND[node.kind];
  if (!type) throw new Error('not_fillable: only a character, place or prop can take picture details');
  for (const [k] of chosen) if (!FIELDS[type].includes(k)) throw new Error('invalid_field: ' + k);
  // A value the story already holds (after normalising) is dropped, not written again.
  const items = chosen
    .filter(([field, value]) => !alreadyHeld(type, field, value, node, appearanceOf(node)))
    .map(([field, value]) => ({ field, value, old: null }));
  if (!items.length) return { accepted: false, already: true, tell: 'That is already in the story.' };
  const text = buildNote(type, node, items);
  // A note waits for a running loop; if none is running, start it first (same as graph_note).
  const before = await ctx.graphNote.status(project);
  if (!before?.running) await ctx.graphNote.start(project);
  const out = await ctx.graphNote.note(project, { text, kind: 'correction' });
  if (!out?.id) return { accepted: false, tell: "That didn't land. Do you want me to send it again?" };
  remember(project, out.id, { node_id: node.id, node_name: node.name, type, items });
  return { accepted: true, note_id: out.id, tell: "Saved. I'm adding that to the story now." };
}

/** Whether one chosen item is in the story now. Age is compared as a value; outfit needs its words and no replaced clothing; the rest need their words. */
function landed(item, type, node) {
  const app = appearanceOf(node);
  const all = allText(node);
  if (type === 'cast') {
    if (item.field === 'age') { const a = ageIn(app); return Boolean(a) && canon(a) === canon(item.value); }
    if (item.field === 'wardrobe') return hasAll(app, item.value) && !(item.old && key(app).includes(key(item.old)));
    if (item.field === 'appearance') return hasAll(app, item.value);
    return hasAll(all, item.value);
  }
  if (item.field === 'interior_exterior') return new RegExp(`\\b${sideOf(item.value)}\\b`, 'i').test(all);
  if (item.field === 'lighting') return hasAll(all, item.value) || hasAll(all, `lit by ${item.value}`);
  return hasAll(all, item.value);
}

async function receipt(ctx, project, a) {
  const r = await ctx.graphNote.receipt(project, a.note_id);
  if (!r) throw new Error('not_found');
  if (r.status !== 'applied') {
    const tell = r.status === 'failed' ? "That didn't land. Do you want me to send it again?" : 'Still working on that.';
    return { note_id: a.note_id, status: r.status, tell };
  }
  const rec = pending.get(`${project}|${a.note_id}`);
  if (!rec) return { note_id: a.note_id, status: r.status, landed: [], not_landed: [], tell: "I don't have the details for that note any more. Tell me what to write." };
  // Re-read the node: the tell reports only what is in the story now.
  const node = await readNode(ctx, project, rec.node_id);
  const ok = [];
  const no = [];
  for (const it of rec.items) (landed(it, rec.type, node) ? ok : no).push(phraseOf(it.field, it.value));
  const parts = [];
  if (ok.length) parts.push(`Saved: ${words(ok)}.`);
  if (no.length) parts.push(`Not in the story yet: ${words(no)}. Want me to send ${no.length > 1 ? 'those' : 'that'} again?`);
  return { note_id: a.note_id, status: r.status, landed: ok, not_landed: no, tell: parts.join(' ') };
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
