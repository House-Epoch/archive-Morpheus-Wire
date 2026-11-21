// Chat tool for the fill-media-fields skill: the details a character, place or prop needs before its picture.
// check reads the node (same read as graph_node); explore asks ctx.explore for example images (exploration only, never a reference);
// write sends ONE correction note through ctx.graphNote (the Graph Note path, never a direct form write) with the node's full new text;
// receipt reads that note's outcome and re-reads the node, so it reports only what is in the story.
export const FILL_STEPS = [
  'How to fill the details a picture needs:',
  '1. Start with check. Its tell says what is missing; say it in plain words.',
  '2. Ask about one missing item at a time. The checklist is a prompt, not a form.',
  '3. Offer 2 or 3 concrete options for it, drawn from the story where you can, plus "something else".',
  '4. To show how they look, call explore for the character, place or prop (1 single preview image titled with its name and Yes / No buttons).',
  '5. The person clicks Yes/No or edits a word. Write only what they chose. Each age is its own entry ("8: ...; 30: ..."), even for one age.',
  '6. Call write once with the chosen details, then call receipt once for the note id.',
  '7. After receipt, repeat only its tell. Never restate the choices from memory. If it did not land, offer to write it again once.',
  '8. Call check again. When nothing is missing, say it is ready for its picture. With has_image true, ask only per-age and state items.',
  'If write says building, do not write again: the detail waits for the build. A look takes style_line, genre and tone.',
  'The images show on a card by themselves; never write links, image addresses or ids.',
  'Never say ids, levels or field names. Background work stays silent.',
].join('\n');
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
  // The cover's look and style: the L6 media style node (Story Atom kind media_style, config/level_dag.json).
  style: ['style_line', 'genre', 'tone'],
};
// What write accepts. Cast also takes two free-text fields (identity: fixed at any age; ages: one entry per age). Check does not list them.
// picture: what the node's own picture shows, in words (create-cover describeOnto); it replaces the earlier picture's words, never the rest.
const WRITE_FIELDS = { cast: [...FIELDS.cast, 'identity', 'ages', 'picture'], location: [...FIELDS.location, 'picture'], prop: [...FIELDS.prop, 'picture'], style: FIELDS.style };
const PICTURE_LEAD = 'From the picture: ';
const PICTURE_SENTENCE_RE = /\s*From the picture: [^.]*\./g;
/** The text with one "From the picture: ..." sentence: the new words in place of any earlier ones. */
function withPicture(text, words) {
  const line = String(words).replace(/\.+\s*/g, ', ').replace(/[,;\s]+$/, '').trim();
  return [String(text).replace(PICTURE_SENTENCE_RE, '').trim(), line ? `${PICTURE_LEAD}${line}.` : ''].filter(Boolean).join(' ');
}
// Story Atom kinds (plural, as the graph returns them) and the singular forms, to the field type.
const TYPE_OF_KIND = { characters: 'cast', character: 'cast', cast: 'cast', locations: 'location', location: 'location', props: 'prop', prop: 'prop', media_style: 'style' };

// Plain words for the tell. Never a field name.
const LABEL = {
  cast: { appearance: 'look', age: 'age', wardrobe: 'outfit', marks: 'any marks' },
  location: { description: 'what it looks like', lighting: 'the lighting', interior_exterior: 'inside or outside' },
  prop: { description: 'what it looks like', material: 'what it is made of', details: 'details' },
  style: { style_line: 'the look in one line', genre: 'the genre', tone: 'the tone' },
};

// Age in the text: digits ("34 years old", "age 34", "30s", "early 30s") or words ("early thirties", "in his fifties", "thirty-something").
// A number in words counts only with "aged" before it or "years old" after it ("aged sixteen", "sixteen-year-old"; loop 7: an age in words
// was asked again as a missing age), never alone ("two people").
const AGE_WORD = '(?:(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)';
const AGE_RE = new RegExp(String.raw`\b\d{1,3}\s*(?:years?\s*old|yo)\b|\bage[ds]?\s*(?:of\s*)?\d{1,3}\b|\b(?:(?:early|mid|late)[- ]?)?(?:\d0s|teens|twenties|thirties|forties|fifties|sixties|seventies|eighties|nineties)\b|\b(?:twenty|thirty|forty|fifty|sixty)[- ]something\b|\baged?\s+${AGE_WORD}\b|\b${AGE_WORD}[- ]years?[- ]old\b`, 'i');
// An age entry written by write: "At 8: ..." (one sentence per age). Not used for setAge, which replaces the stated age only.
const AT_AGE_RE = /\bAt\s+\d{1,3}\s*:/i;
// Clothing words: an outfit is named in the appearance or description text.
const CLOTHING = 'clothes|clothing|outfit|attire|garments|coat|jacket|dress|shirt|t-shirt|tee|blouse|sweater|jumper|cardigan|hoodie|vest|trousers|pants|jeans|skirt|shorts|suit|uniform|overalls|apron|tunic|robe|gown|cloak|parka|raincoat|scarf|hat|gloves|boots|shoes|sneakers|heels';
const CLOTH_RE = new RegExp(`\\b(?:${CLOTHING})s?\\b`, 'i');
// Up to three words before a clothing word, so "black driver's coat" is one phrase.
const CLOTH_PHRASE_RE = new RegExp(`((?:[A-Za-z'’-]+ ){0,3})(${CLOTHING})s?\\b`, 'i');
// The character checklist (returned by check as `checklist`): groups and items with plain labels. An item is missing when the node text has no cue word for it.
// Cues are a prompt for the chat, not required columns. Identity is fixed at any age; per age is each age's own state; states sit on top.
const cue = re => (node, text) => re.test(text);
const CHECKLIST = {
  identity: { label: 'Identity (fixed at any age)', items: [
    ['species', cue(/\b(?:human|elf|elves|dwarf|orc|alien|robot|android|cyborg|animal|dog|cat|horse|bird|fox|wolf|demon|angel|ghost|creature|vampire|witch|fairy|monster|goblin|woman|man|girl|boy|person|child)\b/i)],
    ['skin', cue(/\b(?:skin|complexion|freckles?|tanned|pale|olive|ebony|scaly|fur)\b/i)],
    ['hair colour', cue(/\b(?:black|brown|blond|blonde|red|ginger|auburn|grey|gray|silver|white|golden|platinum|brunette|dark|bald)\b/i)],
    ['eyes', cue(/\b(?:eyes?|eyed|irises|gaze)\b/i)],
    ['notable mark', cue(/\b(?:scars?|tattoos?|birthmarks?|moles?|marks?|burns?|piercings?|bruise|gap teeth)\b/i)],
  ] },
  per_age: { label: 'Per age (each age its own state)', items: [
    ['age', (node, text) => Boolean(txt(node.fields?.age)) || AGE_RE.test(text) || AT_AGE_RE.test(text)],
    ['height', cue(/\b(?:tall|short|petite|towering|slight|height|\d\s?(?:ft|cm|m)\b)/i)],
    ['build', cue(/\b(?:lean|slim|slender|skinny|stocky|muscular|athletic|heavy|plump|broad|burly|wiry|build|frame)\b/i)],
    ['hairstyle and length', cue(/\b(?:hair|bob|braids?|ponytails?|buns?|pinned|cropped|shaved|curls?|curly|fringe|bangs|locks|dreadlocks|mohawk|shoulder-length)\b/i)],
  ] },
  states: { label: 'States (on top)', items: [
    ['clothing', (node, text) => CLOTH_RE.test(text) || Boolean(txt(node.fields?.wardrobe))],
    ['face extras', cue(/\b(?:glasses|spectacles|beard|moustache|mustache|stubble|makeup|lipstick|earrings?|ear cuffs?|necklace|jewellery|jewelry|goggles|mask)\b/i)],
    ['condition', cue(/\b(?:injur\w*|wound\w*|bruis\w*|tired|exhaust\w*|weary|sick|pregnant|hungover|sweat\w*|soaked|dirty|muddy|bleed\w*|limp\w*|crutch\w*|wheelchair|dying|drunk)\b/i)],
  ] },
};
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

/** A linked wardrobe node, when the node read lists one among its children or inbound relations. */
const linkedWardrobe = node => (Array.isArray(node.children) && node.children.some(c => /^wardrobe/.test(String(c?.node ?? c?.id ?? c ?? ''))))
  || (Array.isArray(node.inbound_relations) && node.inbound_relations.some(r => /^wardrobe/.test(String(r?.from ?? r?.node ?? ''))))
  || Boolean(txt(node.fields?.wardrobe_slice) || txt(node.fields?.outfit));

/** Whether one contract field is already set on the node. Text fields count as present when non-empty; age, outfit and the location cues also read the text. */
export function present(type, field, node) {
  const f = node.fields ?? {};
  const desc = txt(node.description) || txt(f.description);
  const appearance = txt(f.appearance);
  if (type === 'cast') {
    // Graph enrichment writes a character's look as species, skin, hair_color and eyes (no appearance text): any of them is a look.
    if (field === 'appearance') return Boolean(appearance || txt(f.species) || txt(f.skin) || txt(f.hair_color) || txt(f.eyes));
    if (field === 'age') return Boolean(txt(f.age)) || AGE_RE.test(appearance) || AT_AGE_RE.test(appearance);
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
  // The identity (fixed at any age) comes first in the text.
  for (const it of items) {
    if (it.field === 'identity') { text = [sentence(it.value), text].filter(Boolean).join(' '); changed = true; }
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
  // Each age gets its own sentence, even when only one age is given.
  for (const it of items) {
    if (it.field !== 'ages') continue;
    for (const e of agesOf(it.value)) text = [text.trim(), `At ${e.age}: ${e.text}.`].filter(Boolean).join(' ');
    changed = true;
  }
  // The person's stated age wins: the picture's estimate ("about 25 years old") is kept only when no age is stated.
  for (const it of items) {
    if (it.field !== 'picture') continue;
    const stated = AGE_RE.test(text.replace(PICTURE_SENTENCE_RE, ''));
    text = withPicture(text, stated ? it.value.replace(/^\s*about \d{1,3} years old[,;]?\s*/i, '') : it.value);
    changed = true;
  }
  // "No marks" is a clause of the look, never "has a no marks" (loop 7).
  const noMarks = it => it.field === 'marks' && /^(?:no|none|nothing|without)\b/i.test(it.value);
  for (const it of items) if (noMarks(it) && !/\bno (?:visible )?marks\b/i.test(text)) { text = addClause(text, 'no visible marks'); changed = true; }
  const marks = items.filter(it => it.field === 'marks' && !noMarks(it) && !hasAll(text, it.value)).map(it => `${node.name} has ${withArticle(it.value)}.`);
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
  for (const it of items) if (it.field === 'picture') text = withPicture(text, it.value);
  return `${node.name}'s description is now: "${text}".`;
}
const sideOf = v => (/exterior|outside|outdoor/i.test(v) ? 'outside' : 'inside');

/** The look and style note for a media style node: the parts given only. */
function buildStyle(items) {
  const pick = field => items.find(it => it.field === field)?.value;
  const parts = [];
  if (pick('style_line')) parts.push(`The story's look and style is now: "${pick('style_line')}".`);
  if (pick('genre')) parts.push(`Genre: ${pick('genre').replace(/\.$/, '')}.`);
  if (pick('tone')) parts.push(`Tone: ${pick('tone').replace(/\.$/, '')}.`);
  return parts.join(' ');
}

/** The ages a write names: "8: small, gap teeth; 30: tall, lean" gives one entry per age. Each entry starts with its age. */
export function agesOf(v) {
  const entries = String(v ?? '').split(/[;\n]+/).map(s => s.trim()).filter(Boolean);
  if (!entries.length) throw new Error('invalid_ages: write each age as "<age>: <details>"');
  return entries.map(e => {
    const m = /^([^:]{1,40}):\s*(.+)$/.exec(e);
    if (!m) throw new Error('invalid_ages: write each age as "<age>: <details>"');
    return { age: m[1].trim(), text: m[2].trim().replace(/[.!?]+$/, '') };
  });
}

/** The note text for a write: the lead line, then the node's full new text. */
function buildNote(type, node, items) {
  if (type === 'cast') return LEAD + buildCast(node, items);
  if (type === 'style') return LEAD + buildStyle(items);
  return LEAD + buildPlace(type, node, items);
}

/** The same detail in words for the receipt tell: "age early 30s", "the outfit (dark green coat)". */
const PHRASE = {
  age: v => `age ${v}`,
  wardrobe: v => `the outfit (${v})`,
  lighting: v => `the lighting (${v})`,
  material: v => `made of ${v}`,
  identity: () => 'the look for every age',
  ages: () => 'the details for each age',
  picture: () => 'what the picture shows',
  style_line: v => `the look (${v})`,
  genre: v => `the genre ${v}`,
  tone: v => `the tone ${v}`,
};
const phraseOf = (field, v) => (PHRASE[field] ? PHRASE[field](v) : v);

// Writes made in this process, keyed by project and note id, so receipt can say what landed. Bounded.
const pending = new Map();
function remember(project, noteId, rec) {
  pending.set(`${project}|${noteId}`, rec);
  if (pending.size > PENDING_MAX) pending.delete(pending.keys().next().value);
}
export function hasRemembered(project, nodeId, field) {
  const prefix = `${project}|`;
  for (const [k, rec] of pending.entries()) {
    if (k.startsWith(prefix) && rec.node_id === nodeId && rec.items?.some(it => it.field === field)) return true;
  }
  return false;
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
  // A name search over the whole story lists actions and lines first (a lead's name is in hundreds of them), so the exact node
  // never came back and a plain first name read as ambiguous. The fillable kinds are searched one by one; the same node once.
  const lists = await Promise.all(FILLABLE_KINDS.map(kind => sa(ctx, 'story_atom_find', { project_id: project, query: name, kind })
    .then(r => (Array.isArray(r?.nodes) ? r.nodes : [])).catch(() => [])));
  const seen = new Set();
  const nodes = lists.flat().filter(x => { const id = x?.node ?? x?.id; return id && !seen.has(id) && seen.add(id); });
  if (nodes.length) return pickByName(nodes, name);
  const res = await sa(ctx, 'story_atom_find', { project_id: project, query: name });
  return pickByName(res?.nodes, name);
}
const FILLABLE_KINDS = ['characters', 'locations', 'props', 'media_style'];

// Everyday words the chat uses for a detail ("hair", "clothing", "scar") to the field it belongs in, per type (live: "hair" was
// refused as invalid_field and the person's words were lost). Values for one field are joined; an unknown word is still refused.
const PLAIN_FIELD = {
  cast: { hair: 'appearance', face: 'appearance', eyes: 'appearance', build: 'appearance', height: 'appearance', skin: 'appearance', body: 'appearance',
    features: 'appearance', look: 'appearance', looks: 'appearance', expression: 'appearance', clothing: 'wardrobe', clothes: 'wardrobe', outfit: 'wardrobe',
    costume: 'wardrobe', dress: 'wardrobe', jacket: 'wardrobe', scar: 'marks', scars: 'marks', tattoo: 'marks', jewelry: 'marks', jewellery: 'marks',
    accessories: 'marks', accessory: 'marks', mark: 'marks', visible_marks: 'marks', distinguishing_marks: 'marks', notable_mark: 'marks',
    notable_marks: 'marks', any_marks: 'marks' },
  location: { look: 'description', appearance: 'description', details: 'description', light: 'lighting', lights: 'lighting', inside: 'interior_exterior',
    outside: 'interior_exterior', setting: 'interior_exterior' },
  prop: { look: 'description', appearance: 'description', made_of: 'material', materials: 'material' },
  style: { style: 'style_line', look: 'style_line', medium: 'style_line', mood: 'tone' },
};
export function plainFields(type, given) {
  const out = new Map();
  for (const [k, v] of given) {
    const key = String(k).trim().toLowerCase().replace(/\s+/g, '_');
    const field = PLAIN_FIELD[type]?.[key] ?? key;
    out.set(field, out.has(field) ? `${out.get(field)}; ${v}` : v);
  }
  return [...out];
}

/** Reads the node the same way graph_node does (story_atom_node). If that read fails, finds the node by name first. */
/**
 * The person's own look picture for the look trial: the look's clean pick, else its style reference, else the picture held for the
 * story look while the story built; { bytes, type } or null. EJ loop 8: the trial's six scenes are drawn in that picture's medium.
 */
function extractAestheticPrompt(summary = '') {
  const s = String(summary ?? '').trim();
  if (!s) return '';
  const m = /(?:aesthetic(?:\s+prompt)?|medium(?:\s+and\s+visual\s+style)?|visual\s+style)\s*:\s*([\s\S]+?)(?:(?:\bsubject\s*:)|$)/i.exec(s);
  if (m?.[1]?.trim()) return m[1].trim().replace(/[.]+$/, '');
  return s.replace(/\s*\(?2\)?\s*subject\s*:[\s\S]*$/i, '').replace(/^\s*\(?1\)?\s*(?:explicit\s+medium[^:]*:\s*)?/i, '').trim();
}

/**
 * Collects the person's given sample image(s) (up to 4) and their analyzed core aesthetic prompt for the style reference bootstrap.
 * On the first style exploration pass, the system practices replicating this core aesthetic prompt on Z-Image (text-to-image).
 * If the prompt pass fails to get close enough, it redoes the look with these sample image(s) as input (Nano Banana 2.1).
 */
export async function lookSamples(ctx, project) {
  const samples = [];
  const seenIds = new Set();
  const addMediaId = async (media_id, vision_summary = '') => {
    if (!media_id || seenIds.has(media_id) || samples.length >= 4) return;
    seenIds.add(media_id);
    const b = typeof ctx.mediaBytes === 'function' ? await ctx.mediaBytes(media_id).catch(() => null) : null;
    if (b?.length) samples.push({ bytes: b, type: pictureType(b), media_id, vision_summary: String(vision_summary || '').trim() });
  };
  if (typeof ctx.store?.readChat === 'function' && ctx.person?.id) {
    const chat = await ctx.store.readChat(ctx.person.id, project).catch(() => []);
    const imgs = [...(chat ?? [])].reverse().flatMap(e => (e?.role === 'user' && Array.isArray(e.files) ? e.files : [])).filter(f => f?.kind === 'image');
    for (const img of imgs) {
      if (samples.length >= 4) break;
      const vs = String(img.vision_summary || '').trim();
      if (img.id && typeof ctx.store?.getAttachment === 'function') {
        const att = await ctx.store.getAttachment(ctx.person.id, project, img.id).catch(() => null);
        if (att?.bytes?.length) {
          if (img.media_id) seenIds.add(img.media_id);
          samples.push({ bytes: att.bytes, type: att.type || pictureType(att.bytes), media_id: img.media_id ?? null, vision_summary: String(att.vision_summary || vs).trim() });
          continue;
        }
      }
      if (img.media_id) await addMediaId(img.media_id, vs);
    }
  }
  const look = await sa(ctx, 'story_atom_find', { project_id: project, kind: 'media_style' }).then(r => (r?.nodes ?? []).find(n => (n.kind ?? n.type) === 'media_style')).catch(() => null);
  const r = look ? await sa(ctx, 'story_atom_node', { project_id: project, node: look.node ?? look.id }).catch(() => null) : null;
  const media = (Array.isArray(r?.media) ? r.media : Array.isArray(r?.node?.media) ? r.node.media : []).filter(m => m && !m.superseded);
  for (const m of [...media.filter(x => x.role === 'reference').reverse(), ...media.filter(x => x.role === 'style_ref').reverse()]) {
    await addMediaId(m.media_id);
  }
  if (typeof ctx.store?.readHeld === 'function') {
    const held = await ctx.store.readHeld(ctx.person?.id, project).catch(() => []);
    for (const h of held ?? []) {
      if (h?.style_ref) await addMediaId(h.style_ref);
      for (const p of h?.pictures ?? []) if (p?.media_id) await addMediaId(p.media_id);
    }
  }
  if (!samples.length) {
    for (const kind of ['characters', 'locations', 'props']) {
      const found = await sa(ctx, 'story_atom_find', { project_id: project, kind }).catch(() => null);
      const nodes = Array.isArray(found?.nodes) ? found.nodes : Array.isArray(found?.items) ? found.items : [];
      for (const n of nodes) {
        const full = await sa(ctx, 'story_atom_node', { project_id: project, node: n.node ?? n.id }).catch(() => null);
        const mList = (Array.isArray(full?.media) ? full.media : Array.isArray(full?.node?.media) ? full.node.media : []).filter(m => m && !m.superseded);
        for (const m of mList.filter(x => x.role === 'reference' || x.role === 'icon').reverse()) {
          await addMediaId(m.media_id);
        }
        if (samples.length >= 4) break;
      }
      if (samples.length) break;
    }
  }
  let aesthetic_prompt = [...new Set(samples.map(s => extractAestheticPrompt(s.vision_summary)).filter(Boolean))].join('; ');
  if (!aesthetic_prompt && samples[0]?.media_id && typeof ctx.describeLook === 'function') {
    aesthetic_prompt = String(await ctx.describeLook(samples[0].media_id).catch(() => '') || '').trim();
  }
  return { samples, aesthetic_prompt };
}

/**
 * The pictures a sketch is drawn from: the look's style reference (the latest current one, else the latest) and the subject's own
 * picture (icon, else reference), as { bytes, type }; read through the Studio's capped picture download. A link a newer one of its
 * role replaced (superseded) is never used (loop 7: a replaced sheet made from a cast portrait was still read as the look).
 */
async function sketchReferences(ctx, project, node) {
  const mediaOf = async id => { const r = await sa(ctx, 'story_atom_node', { project_id: project, node: id }).catch(() => null); return Array.isArray(r?.media) ? r.media : Array.isArray(r?.node?.media) ? r.node.media : []; };
  const latest = (media, roles) => {
    const pool = media.filter(m => m && roles.includes(m.role) && !m.superseded);
    const current = pool.filter(m => !m.stale);
    return (current.length ? current : pool).at(-1)?.media_id ?? null;
  };
  const look = await sa(ctx, 'story_atom_find', { project_id: project, kind: 'media_style' }).then(r => (r?.nodes ?? []).find(n => (n.kind ?? n.type) === 'media_style')).catch(() => null);
  const styleId = look ? latest(await mediaOf(look.node ?? look.id), ['style_ref']) : null;
  const subjectNode = node?.node ?? node?.id;
  let subjectId = subjectNode ? latest(await mediaOf(subjectNode), ['reference', 'icon']) : null;
  // A minor character's own picture is drawn from only when the safety look finds nothing suggestive (loop 8: a suggestive picture
  // linked before the guard existed was copied into every sketch of a sixteen-year-old, over the person's own words).
  if (subjectId) {
    const { minorPictureRefusal } = await import('./create-cover.mjs');
    if (await minorPictureRefusal(ctx, project, node, subjectId).catch(() => true)) subjectId = null;
  }
  const bytesOf = async id => { if (!id) return null; const b = await ctx.mediaBytes(id).catch(() => null); return b?.length ? { bytes: b, type: pictureType(b) } : null; };
  const [style, subject] = await Promise.all([bytesOf(styleId), bytesOf(subjectId)]);
  // The ids too, each with the node it is linked to: a cast edit on Higgsfield takes Morpheus Wire media, and a picture linked in a
  // tag role must name its node (Morpheus Wire input_node_required; live 2026-10-30 09:48 UTC).
  return { style, subject, styleId: style ? styleId : null, styleNode: style ? (look.node ?? look.id) : null,
    subjectId: subject ? subjectId : null, subjectNode: subject ? subjectNode : null };
}

// Nik 2026-10-30 (option A, "1.a."): every edit of a character's picture after the first runs on the person's own Higgsfield account
// (Nano Banana 2.1, 1:1, 1k, high thinking; server.mjs castEdit, Morpheus Wire cast_edit) at 1.5 credits, and the person's "Make this
// change" press on the picture card is the approval. That press is the paid Not this stamp on the person's own message in this turn
// (card-decision.mjs rejectStamp, paid: true) for this character; a turn the Studio started on its own never spends, and one press
// pays for one edit. Returns { change } (what the person asked to change, or the option's description when there is no press).
// Owner decision (2026-11-09): the price is no longer a stop. Without a press the edit still runs (its cost is information, cost_info).
const castFallbackChange = (a, ctx) => String(a?.options?.[0]?.description || a?.options?.[0]?.name || ctx?.message || 'update character picture').trim().slice(0, 500);
export async function castEditApproval(ctx, project, node, a) { if (ctx?.external === true) return { change: castFallbackChange(a, ctx) };
  const said = await paidCastPress(ctx, project);
  if (!said || normName(said.card_decision.name || '') !== normName(node?.name || '')) return { change: castFallbackChange(a, ctx) };
  return { change: String(said.content ?? '').split(/Change:\s*/i)[1]?.trim().slice(0, 500) || castFallbackChange(a, ctx) };
}
/** The person's message in this turn when it carries a paid "Make this change" press (and it is unspent), else null. */
async function paidCastPress(ctx, project) {
  if (ctx?.noticeTurn === true || ctx?.castEditSpent === true || typeof ctx?.store?.readChat !== 'function' || !ctx?.person?.id) return null;
  const entries = await ctx.store.readChat(ctx.person.id, project).catch(() => []);
  const said = [...(entries ?? [])].reverse().find(e => e?.role === 'user' && !e.notice);
  const stamp = said?.card_decision;
  return stamp && stamp.decision === 'reject' && stamp.paid === true ? said : null;
}
// The node name an explore call gives, as a person's name: "character_lin" and "Lin" are both Lin.
const pressName = node => normName(String(node ?? '').trim().replace(/^character_/i, '').replace(/_/g, ' '));
// One character picture edit per turn (idempotency): a second one in the same turn is not made again.
const CAST_EDIT_SPENT = 'Not edited again in this turn: one character picture edit per turn. Show the picture that was made, then ask what to change next.';
// A picture's type from its first bytes (png, jpeg or webp).
const pictureType = b => (b[0] === 0x89 && b[1] === 0x50 ? 'image/png' : b[0] === 0xff && b[1] === 0xd8 ? 'image/jpeg' : String.fromCharCode(...b.subarray(8, 12)) === 'WEBP' ? 'image/webp' : 'image/png');

async function readNode(ctx, project, node) {
  let n = null;
  let res = null;
  try {
    res = await sa(ctx, 'story_atom_node', { project_id: project, node });
    n = res?.node ?? res;
  } catch {
    n = null;
  }
  if (!n || typeof n !== 'object' || !(n.node ?? n.id)) {
    const found = await findByName(ctx, project, node);
    res = await sa(ctx, 'story_atom_node', { project_id: project, node: found.node });
    n = res?.node ?? res ?? {};
  }
  // The media list sits next to the node in the read (undefined when the read has none).
  const media = Array.isArray(res?.media) ? res.media : undefined;
  const children = Array.isArray(n.children) ? n.children : Array.isArray(res?.children) ? res.children : undefined;
  const inbound_relations = Array.isArray(n.inbound_relations) ? n.inbound_relations : Array.isArray(res?.inbound_relations) ? res.inbound_relations : undefined;
  return { ...n, id: n.node ?? n.id, name: n.name ?? node, kind: n.kind ?? n.type, fields: n.fields ?? {}, media, ...(children ? { children } : {}), ...(inbound_relations ? { inbound_relations } : {}) };
}

/** Whether the node already has a reference or icon picture: true or false from its media list; undefined when the read has no list. */
export function imageOf(node) {
  if (!Array.isArray(node.media)) return undefined;
  return node.media.some(m => m?.role === 'reference' || m?.role === 'icon');
}

/** The character checklist: the groups still to ask about. With a picture already, identity is not asked (image beats text). */
export function checklistOf(node, image) {
  const text = allText(node);
  const groups = image === true ? ['per_age', 'states'] : ['identity', 'per_age', 'states'];
  return groups.map(g => ({ group: g, label: CHECKLIST[g].label, missing: CHECKLIST[g].items.filter(([, test]) => !(typeof test === 'function' ? test(node, text) : test.test(text))).map(([item]) => item) }));
}

async function check(ctx, project, a) {
  const node = await readNode(ctx, project, a.node);
  const type = TYPE_OF_KIND[node.kind] ?? null;
  if (!type) return { node_name: node.name, type: null, missing: [], present: [], tell: `${node.name} is not a character, place or prop, so there is nothing to fill for a picture.` };
  const all = FIELDS[type];
  const missing = all.filter(f => !present(type, f, node) && !hasRemembered(project, node.id, f));
  const have = all.filter(f => !missing.includes(f));
  const found = type === 'cast' ? currentPhrases(node) : {};
  const stated = [found.age, found.wardrobe].filter(Boolean);
  let tell = missing.length
    ? `${node.name} still needs: ${words(missing.map(f => LABEL[type][f]))}. Let's pick them.`
    : `${node.name} has everything the picture needs.`;
  if (stated.length) tell += ` The story already has ${words(stated)}. Say if you want any changed.`;
  const image = imageOf(node);
  const out = { node_name: node.name, type, missing, present: have, found, steps: FILL_STEPS, tell };
  if (image !== undefined) out.has_image = image;
  if (type === 'cast') out.checklist = checklistOf(node, image);
  return out;
}

// Character profile pictures (Nik 2026-10-30): a close-up facial portrait or a front-facing full-body shot, on a plain, non-distracting
// background; never an in-scene or environment shot. Fixed on every character picture, the first one and every edit. Always a solo
// subject, said first so the model reads it early (Nik 2026-10-30: "it should be a single person in the shot, so add that to the prefix, solo subject").
export const CAST_FRAMING = Object.freeze({
  face: 'Solo subject: only this one person in the frame, no other people. Character profile picture: close-up facial portrait, head and shoulders, facing the camera, on a plain, neutral, non-distracting background. Never an in-scene, environment or story-moment shot.',
  full: 'Solo subject: only this one person in the frame, no other people. Character profile picture: front-facing full-body shot, head to toe, standing, facing the camera, on a plain, neutral, non-distracting background. Never an in-scene, environment or story-moment shot.',
});
/** The full-body framing when the option asks for the whole figure; the close-up facial portrait otherwise. */
export const castFraming = text => (/\b(full[- ]?(body|figure|length)|head[- ]to[- ](toe|foot)|whole figure|standing)\b/i.test(String(text ?? '')) ? CAST_FRAMING.full : CAST_FRAMING.face);

// Sketch framings per type: each shows only what the story says, framed a different way (Nik 2026-10-25: demonstrate from context).
const FRAMES = {
  cast: [
    ['Portrait', 'single standalone close-up facial portrait of one person only, plain neutral background ? one single frame, never a multi-panel grid, split-screen, collage, or character sheet', '1:1'],
  ],
  location: [
    ['Perspective view', 'single standalone eye-level perspective view inside the space, architectural depth ? one single frame, never a multi-panel grid or collage', '1:1'],
  ],
  prop: [
    ['Hero shot', 'single standalone view of the object alone, clear studio light ? one single frame, never a multi-panel grid or collage', '1:1'],
  ],
  // The style trial: ONE picture testing the locked media style (lighting, color grading, animation/medium) on a scene of the world.
  style: [
    ['Look', 'a wide scene of this world in this look, showing its light, color and texture; not a named place of the story', '16:9'],
  ],
};
const STORY_MAX = 900;
const ERA_CUES_RE = /\b(Ming(?:\s+Dynasty)?|Qing(?:\s+Dynasty)?|Tang(?:\s+Dynasty)?|Song(?:\s+Dynasty)?|Han(?:\s+Dynasty)?|Joseon|Edo(?:\s+period)?|Meiji|Feudal|Medieval|Renaissance|Victorian|Edwardian|Regency|Ancient\s+[A-Z][a-z]+|Imperial\s+[A-Z][a-z]+|1[5-9]\d0s|20\d0s|cyberpunk|steampunk|post-apocalyptic|noir|western)\b/gi;
const SETTING_CUES_RE = /\b(pavilion|canal|courtyard|pagoda|teahouse|lanterns?|silk|hanfu|robes?|tunic|gown|kimono|carriage|horseback|sword|ink-wash|scrolls?|bamboo|lotus|orchid)\b/gi;

/** Extracts a concise era, setting, and world context line from story text, location nodes, and style nodes so sketches never drift into modern anachronisms. */
export function extractStoryWorldSummary({ text = '', locations = [], styleLine = '' } = {}) {
  const src = String(text ?? '').replace(/\s+/g, ' ').trim();
  const eras = [...new Set((src.match(ERA_CUES_RE) || []).map(s => s.trim()))].slice(0, 4);
  const settingCues = [...new Set((src.match(SETTING_CUES_RE) || []).map(s => s.toLowerCase()))].slice(0, 6);
  const locNames = (Array.isArray(locations) ? locations : [])
    .map(l => (typeof l === 'string' ? l : l?.name ?? l?.node ?? ''))
    .map(s => String(s).trim())
    .filter(Boolean)
    .slice(0, 5);
  const parts = [];
  if (eras.length) parts.push(`Era/Period: ${eras.join(', ')} (period-accurate attire and architecture, no modern jeans or contemporary clothing)`);
  else if (settingCues.some(c => ['pavilion', 'hanfu', 'pagoda', 'teahouse', 'scroll', 'scrolls', 'robes', 'robe', 'tunic'].includes(c))) {
    parts.push(`Historical traditional setting (${settingCues.join(', ')}; period-appropriate traditional attire, no modern jeans or contemporary street clothes)`);
  }
  if (locNames.length) parts.push(`Story settings: ${locNames.join(', ')}`);
  else if (settingCues.length) parts.push(`Setting motifs: ${settingCues.join(', ')}`);
  if (styleLine) parts.push(`Visual style: ${String(styleLine).trim()}`);
  if (src && !parts.length) {
    parts.push(`Story premise: ${src.slice(0, 220).replace(/\s+\S*$/, '')}`);
  }
  return parts.join('. ');
}

/** What the story says about the node, as one line for an image prompt (facts only; nothing added). */
// What a sketch is drawn from: the node's description and real fields, never Story Atom's own bookkeeping (its notes log every pronoun
// it absorbed, "... accompany her" under a man, and a man was drawn as a woman: EJ loop 7).
const BOOKKEEPING = /^(notes|identities|time_point_ids|time_points|provenance|evidence|_.*)$/;
// A field value as plain words. Enrichment writes lists of objects (a place's scene_looks, a character's per_time_point): each item
// reads as its text values, never as "[object Object]"; the time point ids inside it are Story Atom's own addresses and are left out.
const TIME_KEY = /^(time_points?|time_point_ids?)$/;
const plainValue = v => {
  if (v == null) return '';
  if (Array.isArray(v)) return v.map(plainValue).filter(Boolean).join('; ');
  if (typeof v === 'object') return Object.entries(v).filter(([k]) => !TIME_KEY.test(k)).map(([, x]) => plainValue(x)).filter(Boolean).join(', ');
  return String(v).trim();
};
const sketchFields = node => Object.entries(node?.fields ?? {}).filter(([k, v]) => !BOOKKEEPING.test(k) && plainValue(v));
export const storyLine = node => {
  const t = [node.description, ...sketchFields(node).map(([, v]) => plainValue(v))].join(' ').replace(/\s+/g, ' ').trim();
  return t.length > STORY_MAX ? t.slice(0, STORY_MAX).replace(/\s+\S*$/, '') : t;
};

// The story's world and chosen look for every sketch (EJ loop, Gate B): a sketch from the node alone drew a modern person in
// jeans for a period story, as a pencil drawing. Read from the built story itself: its setting, world and culture nodes
// (descriptions) and its media style node (style line, genre, tone). Story-agnostic; cached per person and project for WORLD_TTL_MS.
const WORLD_KINDS = ['setting', 'world', 'culture'];
const WORLD_MAX = 700, WORLD_TTL_MS = 2 * 60 * 1000;
const worlds = new Map();
const describe = n => String(n?.description ?? n?.fields?.description ?? '').replace(/\s+/g, ' ').trim();
async function firstNodeOf(ctx, project, kind) {
  const res = await sa(ctx, 'story_atom_find', { project_id: project, kind });
  const hit = (Array.isArray(res?.nodes) ? res.nodes : []).find(x => String(x.kind ?? x.type ?? '') === kind) ?? null;
  if (!hit) return null;
  const read = await sa(ctx, 'story_atom_node', { project_id: project, node: hit.node ?? hit.id });
  return read?.node ?? read ?? null;
}
/** { world, look } for the project's sketches: '' for any part the story does not hold yet (nothing is guessed). */
export async function storyWorld(ctx, project, now = Date.now()) {
  const graph = await graphWorld(ctx, project, now);
  // Before the build the graph holds no world: the turn's world read from the story's own text stands in (chat.mjs sourceWorld).
  const base = graph.world || !ctx?.preWorld ? graph : { ...graph, world: String(ctx.preWorld) };
  if (base.look) return base;
  // Before the build (or before the look is written), a look the person confirmed waits as a held note: it steers the sketch now.
  const heldLook = await heldLookOf(ctx, project).catch(() => '');
  return heldLook ? { ...base, look: heldLook } : base;
}
/** The held story-look note's style line, genre and tone, read fresh (a hold made this turn counts at once); '' when none. */
async function heldLookOf(ctx, project) {
  if (!ctx?.person?.id) return '';
  if (ctx?.store?.readHeld) {
    const notes = await ctx.store.readHeld(ctx.person.id, project).catch(() => []);
    const look = [...notes].reverse().find(n => String(n?.name ?? '').trim().toLowerCase() === 'the story look' || n?.fields?.style_line);
    const f = look?.fields ?? {};
    const fromHeld = [f.style_line, f.genre, f.tone].map(x => String(x ?? '').trim()).filter(Boolean).join('; ');
    if (fromHeld) return fromHeld;
  }
  if (typeof ctx?.store?.getProjects === 'function') {
    const proj = (await ctx.store.getProjects(ctx.person.id).catch(() => ({})))?.[project];
    if (proj?.style_preset_prompt) return String(proj.style_preset_prompt).trim();
  }
  return '';
}
// The cache is per person and project: two people's projects can share an id, and one person's story never reaches another's sketch.
const worldKey = (ctx, project) => `${ctx?.person?.id ?? ''}\u0000${project}`;
async function graphWorld(ctx, project, now) {
  const key = worldKey(ctx, project);
  const held = ctx?.person?.id ? worlds.get(key) : null;
  if (held && now - held.at < WORLD_TTL_MS) return held.value;
  const [setting, world, culture, tone, style] = await Promise.all([...WORLD_KINDS, 'tone', 'media_style'].map(k => firstNodeOf(ctx, project, k).catch(() => null)));
  // The story's tone is often only its name ("Intimate and quietly tense"): its description, else its name.
  const toneText = describe(tone) || String(tone?.name ?? '').trim();
  const worldText = [...new Set([...[setting, world, culture].map(describe), toneText ? `Tone: ${toneText}.` : ''].filter(Boolean))].join(' ');
  const f = style?.fields ?? {};
  const look = [f.style_line, f.genre, f.tone].map(x => String(x ?? '').trim()).filter(Boolean).join('; ');
  const value = { world: worldText.length > WORLD_MAX ? worldText.slice(0, WORLD_MAX).replace(/\s+\S*$/, '') : worldText, look };
  if (ctx?.person?.id) worlds.set(key, { at: now, value });
  return value;
}
/** The person's held notes (mid-build answers) for one name, matched loosely by name; [] without a store. */
async function heldFor(ctx, project, name) {
  if (!ctx?.store?.readHeld || !ctx?.person?.id) return [];
  const key = String(name ?? '').trim().toLowerCase();
  return (await ctx.store.readHeld(ctx.person.id, project)).filter(h => String(h?.name ?? '').trim().toLowerCase() === key);
}

/** Forget a project's world and look (a style write changes the look; the next sketch reads it fresh). */
export const forgetWorld = project => { for (const key of worlds.keys()) if (key.endsWith('\u0000' + project)) worlds.delete(key); };

/**
 * The words every sketch prompt ends with: the story's world, the chosen look (or a color concept frame when none is chosen yet),
 * and the period rule. Nothing here is story-specific; it repeats what the story holds.
 */
export function sketchContext({ world = '', look = '' } = {}) {
  return [
    world ? `The story's world: ${world}.` : '',
    look ? `The chosen look: ${look}.` : 'Render as a clean visual frame in the target medium (live action cinema, 2D/3D animation, Unreal/3D render, or stylistic art — never painterly concept art unless requested), not a pencil drawing.',
    'Keep faces, hair, clothing, buildings and objects true to this world and its period; nothing modern unless the story is set now.',
  ].filter(Boolean).join(' ');
}

// Who a character is, as the story's own words show it: a word in its description or look ("woman", "man", "girl", "boy"), else the
// pronouns its mentions use (Story Atom keeps them in the node's notes as 'absorbs mention "He"'). Loop 7: a man described only by his trade was
// drawn as a woman, though the story calls him "he" throughout. Null when the story does not say.
const HE_RE = /\babsorbs mention "(?:he|him|his|himself)"/gi;
const SHE_RE = /\babsorbs mention "(?:she|her|hers|herself)"/gi;
export function personOf(node) {
  const word = /\b(woman|man|girl|boy)\b/i.exec([node?.description, node?.fields?.appearance].filter(Boolean).join(' '))?.[1]?.toLowerCase();
  if (word) return word;
  const notes = String(node?.fields?.notes ?? '');
  const he = (notes.match(HE_RE) ?? []).length, she = (notes.match(SHE_RE) ?? []).length;
  if (he >= 2 && he >= 2 * she) return 'man';
  if (she >= 2 && she >= 2 * he) return 'woman';
  return null;
}

/** Samples character demographics touched by the graph (adult human, teen human, attire/species cues) so the style reference picture serves as an anthology reference without copying named character identities. */
export async function sampleGraphAnthology(ctx, project) {
  try {
    const res = await sa(ctx, 'story_atom_find', { project_id: project, kind: 'characters' });
    const list = (Array.isArray(res?.nodes) ? res.nodes : []).slice(0, 4);
    if (!list.length) return { adult: '', teen: '', summary: '' };
    const reads = await Promise.all(list.map(c => readNode(ctx, project, c.node ?? c.id).catch(() => null)));
    const adults = [], teens = [];
    for (const n of reads.filter(Boolean)) {
      const who = personOf(n) || 'human';
      const age = txt(n.fields?.age) || ageIn(txt(n.fields?.appearance)) || '';
      const cloth = txt(n.fields?.wardrobe) || clothingIn(txt(n.fields?.appearance)) || clothingIn(txt(n.description)) || '';
      const isTeen = /\b(teen|teenage|teenager|thirteen|fourteen|fifteen|sixteen|seventeen|1[3-7]\b|girl|boy|youth)\b/i.test([age, n.fields?.appearance, n.description].join(' '));
      const desc = [who, age ? `aged ${age}` : '', cloth ? `wearing ${cloth}` : ''].filter(Boolean).join(', ');
      if (isTeen) teens.push(desc);
      else adults.push(desc);
    }
    const adult = adults[0] || '';
    const teen = teens[0] || '';
    const summary = [adult ? `adult human (${adult})` : '', teen ? `teen human (${teen})` : ''].filter(Boolean).join('; ');
    return { adult, teen, summary };
  } catch {
    return { adult: '', teen: '', summary: '' };
  }
}

/** Sketch options for a node from the story alone: one per framing. A node the story says nothing about still gets its name and type. */
export function sketchOptions(node, type, context = {}) {
  const said = storyLine(node);
  const person = type === 'cast' ? personOf(node) : null;
  const what = person ? `a ${person}` : { cast: 'a character', location: 'a place', prop: 'an object', style: 'a visual style' }[type] ?? 'a story element';
  const facts = said ? `The story says: ${said}` : 'The story gives no description yet; keep it plain.';
  // The story's setting (lane-chat D-20261025-017) when the world read gave none, so a sketch is never placed outside its story.
  const setting = !context.world && String(context.setting ?? '').trim() ? ` Story world & setting: ${String(context.setting).trim()}.` : '';
  const candClause = type === 'style' && String(context.candidateStyle ?? '').trim()
    ? ` Candidate media style (scene/shot, lighting, coloring, color grading, animation/medium): ${String(context.candidateStyle).trim()}.`
    : '';
  const anth = context.anthology ?? {};
  return (FRAMES[type] ?? FRAMES.cast).map(([label, frame, size]) => {
    let enrichedFrame = frame;
    if (type === 'style' && label === 'Look' && (anth.adult || anth.teen)) {
      // The one look picture may show people of this world (graph-sampled demographics), never a character of the story.
      const people = [anth.adult ? `an adult human (${anth.adult})` : '', anth.teen ? `a teen human (${anth.teen})` : ''].filter(Boolean).join(' and ');
      enrichedFrame = `${frame}. If people appear, anyone of this world, such as ${people}; not characters of the story`;
    }
    const effectiveLabel = type && type !== 'style' && txt(node?.name) ? txt(node.name) : label;
    return {
      label: effectiveLabel,
      ...(size ? { size } : {}),
      prompt: `${node.name}, ${what}. ${enrichedFrame}. ${facts}${setting}${candClause} ${sketchContext(context)} Show only what the story states; invent no extra traits, logos or text.`,
    };
  });
}

async function resolveExploreWorldContext(ctx, project, node) {
  let worldContext = '';
  if (typeof ctx?.storyContext === 'function') {
    try {
      const info = await ctx.storyContext(project, node);
      if (typeof info === 'string') worldContext = info.trim();
      else if (info && typeof info === 'object') {
        worldContext = String(info.promptContext || info.worldSummary || info.summaryLine || '').trim();
      }
    } catch {}
  }
  if (!worldContext && typeof ctx?.store?.getSource === 'function' && ctx?.person?.id) {
    try {
      const held = await ctx.store.getSource(ctx.person.id, project);
      if (held?.text) worldContext = extractStoryWorldSummary({ text: held.text });
    } catch {}
  }
  return worldContext;
}

async function priorExplorePicture(ctx, project, node, type, a = {}) {
  if (a.fresh === true) return null;
  if (typeof ctx.exploreBytes !== 'function') return null;
  if (typeof a.explore_id === 'string' && /^ex_[0-9a-f]{12}$/i.test(a.explore_id.trim())) {
    const bytes = await ctx.exploreBytes(a.explore_id.trim()).catch(() => null);
    if (bytes?.length) return { bytes, type: 'image/png', id: a.explore_id.trim() };
  }
  if (typeof ctx.store?.readChat !== 'function' || !ctx.person?.id) return null;
  const entries = await ctx.store.readChat(ctx.person.id, project).catch(() => []);
  const targetName = normName(node?.name || '');
  for (let i = entries.length - 1; i >= 0; i--) {
    const e = entries[i];
    if (e?.role === 'user' && !e.notice && /\b(start over|brand new|completely different|scrap that|none of these|hate all|totally different|all wrong|more (styles|looks|options)|other (styles|looks|options)|different (styles|looks|ones)|new (styles|looks|set)|(don't|do not|dont) like)\b/i.test(String(e.content || ''))) {
      return null;
    }
    // A style trial's set is a spread to choose from, not a pick: its first image is not the person's choice (live loop, the
    // orchids gambit: "more styles" redrew edits of the rejected image 1). A picked look comes back only as explore_id, above.
    if (type === 'style') continue;
    if (e?.role === 'tool' && e.name === 'fill_fields' && e.ok && Array.isArray(e.structured?.explore) && e.structured.explore.length) {
      const st = e.structured;
      const sameTarget = type === 'style'
        ? st.type === 'style'
        : (st.type === type && targetName && normName(st.node_name || '') === targetName);
      if (!sameTarget) continue;
      const chosenId = st.explore[0]?.id;
      if (typeof chosenId === 'string' && /^ex_[0-9a-f]{12}$/i.test(chosenId)) {
        const bytes = await ctx.exploreBytes(chosenId).catch(() => null);
        if (bytes?.length) return { bytes, type: 'image/png', id: chosenId };
      }
    }
  }
  return null;
}

async function explore(ctx, project, a) {
  let options = a.options;
  let node = null, type = null;
  // A name about the look itself ("the story look", "style") sketches the look: its media style node when the story has one, else a
  // stand-in; never a character found by a loose name match (live: "the story look" came back as a character's framings).
  const lookName = typeof a.node === 'string' && /\b(look|style)\b/i.test(a.node) && !/^(character|location|prop)_/i.test(a.node.trim());
  if (lookName) {
    type = 'style';
    const style = await sa(ctx, 'story_atom_find', { project_id: project, kind: 'media_style' }).then(r => (r?.nodes ?? []).find(n => (n.kind ?? n.type) === 'media_style')).catch(() => null);
    node = style ? await readNode(ctx, project, style.node ?? style.id).catch(() => null) : null;
    node = node ? { ...node, name: 'the story look' } : { name: 'the story look', description: '', fields: {} };
  } else if (typeof a.node === 'string' && a.node.trim()) {
    try { node = await readNode(ctx, project, a.node); type = TYPE_OF_KIND[node.kind] ?? null; } catch { node = null; }
    if (!node) {
      const raw = a.node.trim();
      const cleanName = raw.replace(/^(character|location|prop|style)_/i, '').replace(/_/g, ' ').trim() || raw;
      // "the story look" (or any name about the look or style) sketches the look itself: key frame, character and place in it.
      type = /^location_/i.test(raw) ? 'location' : /^prop_/i.test(raw) ? 'prop' : /^style_|\b(look|style)\b/i.test(raw) ? 'style' : 'cast';
      node = { name: cleanName, description: '', fields: {} };
    }
  }
  // Resolve any prior existing exploration image when iterating (unless fresh: true was requested after a rejection).
  const isFresh = a.fresh === true;
  const priorPic = await priorExplorePicture(ctx, project, node, type, a).catch(() => null);
  // EJ: nothing but the look trial is drawn before the look's style reference is set; after it, every sketch takes the style reference
  // sheet (and the subject's own picture or prior sketch when iterating) as input pictures.
  let references = [], refNote = '', firstBase = type === 'style', castEdit = null;
  if (type !== 'style' && typeof ctx.mediaBytes === 'function') {
    const refs = await sketchReferences(ctx, project, node);
    if (!refs.style) {
      return { ...(node ? { node_name: node.name, ...(type ? { type } : {}) } : {}), ready: false,
        tell: 'Not yet: characters, places and props are drawn from the look, so the look comes first. Show the look sketches (node "the story look") and let the person pick one.' };
    }
    const subjectRef = isFresh ? null : (refs.subject ?? priorPic);
    firstBase = !subjectRef && a.use_sample_input !== true;
    references = [refs.style, ...(subjectRef ? [{ bytes: subjectRef.bytes, type: subjectRef.type || 'image/png' }] : [])];
    // An edit of a character's own picture runs on Higgsfield, approved by the card's paid press (castEditApproval).
    if (type === 'cast' && subjectRef && typeof ctx.castEdit === 'function') {
      if (ctx.castEditSpent === true) return { node_name: node.name, type, ready: false, tell: CAST_EDIT_SPENT };
      const approval = await castEditApproval(ctx, project, node, a);
      // The sketch the person pressed Not this on (its explore_id) is what they want changed; else their saved picture, else the latest sketch.
      const fromSketch = priorPic?.id && (a.explore_id || !refs.subject);
      castEdit = { change: approval.change, subjectId: fromSketch ? null : refs.subjectId, subjectNode: fromSketch ? null : refs.subjectNode,
        priorExploreId: fromSketch ? priorPic.id : null, styleId: refs.styleId, styleNode: refs.styleNode };
    }
    // Its people are only examples of the look (loop 7: every character came out with the face of the woman in the style picture).
    refNote = ' The first image is the style reference only: match its medium, light, palette and texture exactly; never copy its people, faces, hair, clothes or places, and never draw the sheet, its band or its text.'
      + (subjectRef ? ` The second image is ${node.name}'s own picture: keep that look.` : '');
  } else if (type !== 'style' && priorPic && !isFresh) {
    firstBase = false;
    references = [{ bytes: priorPic.bytes, type: priorPic.type || 'image/png' }];
    refNote = ` The first image is ${node?.name || 'the subject'}'s prior picture: keep that identity and look while applying the requested changes.`;
  } else if (type === 'style' && (typeof ctx.mediaBytes === 'function' || typeof ctx.store?.getAttachment === 'function' || priorPic)) {
    // Style Reference Bootstrap:
    // 1. Analyze any user-given sample image(s) into a core aesthetic prompt (animation type & detail, or film camera/lens/lighting/grading).
    // 2. First pass (!priorPic and !use_sample_input): practice replicating that core aesthetic via prompt alone on Z-Image (firstBase = true).
    // 3. Fallback pass (use_sample_input: true, or iterating after a prior style trial failed to get close enough): redo it on Nano Banana 2.1
    //    passing the given sample image(s) (up to 4) as image inputs to bootstrap the Style Reference picture.
    const { samples, aesthetic_prompt } = isFresh ? { samples: [], aesthetic_prompt: '' } : await lookSamples(ctx, project).catch(() => ({ samples: [], aesthetic_prompt: '' }));
    if (aesthetic_prompt && (!txt(a.candidate_style) || /user'?s provided|reference image|reuse|same style/i.test(txt(a.candidate_style)) || !txt(a.candidate_style).toLowerCase().includes(aesthetic_prompt.slice(0, 20).toLowerCase()))) {
      a = { ...a, candidate_style: [txt(a.candidate_style), aesthetic_prompt].filter(Boolean).join(' — ') };
    }
    let chatAskedFallback = false;
    if (!isFresh && typeof ctx.store?.readChat === 'function' && ctx.person?.id) {
      const entries = await ctx.store.readChat(ctx.person.id, project).catch(() => []);
      const lastUser = [...(entries ?? [])].reverse().find(e => e?.role === 'user' && !e.notice);
      const userTurns = (entries ?? []).filter(e => e?.role === 'user' && !e.notice);
      if ((lastUser && /\b(not close|closer to|doesn['’]?t match|didn['’]?t match|use (?:my|the) (?:image|picture|photo|sample)s? directly|copy (?:the )?style|this is (?:the |my )?style reference|use (?:this|it) as (?:the |my )?style reference|rough|still rough|fallback|fall back)\b/i.test(String(lastUser.content || ''))) || (samples.length > 0 && userTurns.length >= 2 && userTurns.some(u => /\b(style reference|yes|yep|yeah|sure|ok|okay|continue|use (?:it|this))\b/i.test(String(u.content || ''))))) chatAskedFallback = true;
      if (false && lastUser && /\b(not close|closer to|doesn['’]?t match|didn['’]?t match|use (?:my|the) (?:image|picture|photo|sample)s? directly|copy (?:the )?style|fallback|fall back)\b/i.test(String(lastUser.content || ''))) {
        chatAskedFallback = true;
      }
    }
    const useSampleInput = !isFresh && (a.use_sample_input === true || Boolean(a.explore_id) || Boolean(priorPic) || chatAskedFallback);
    if (useSampleInput) {
      const inputRefs = samples.length
        ? samples.map(s => ({ bytes: s.bytes, type: s.type || 'image/png' }))
        : (priorPic ? [{ bytes: priorPic.bytes, type: priorPic.type || 'image/png' }] : []);
      if (inputRefs.length) {
        firstBase = false;
        references = inputRefs.slice(0, 4);
        refNote = ' Image 1 is the style reference: match its exact medium (whether live-action 35mm film photography/cinematography, 2D/3D animation, or illustration), camera/lens aesthetic, lighting, color grading, palette, lens depth of field, grain and surface texture; never copy its people, faces, hair, clothes or text, and never draw a band or text.';
      }
    }
  }
  // Every sketch carries the story's world and chosen look (a failed read leaves them out; the sketch still comes).
  const world = await storyWorld(ctx, project).catch(() => ({}));
  const setting = await resolveExploreWorldContext(ctx, project, node).catch(() => '');
  const anthology = type === 'style' ? await sampleGraphAnthology(ctx, project) : null;
  // Details the person gave while the story was building wait as held notes (cover hold): they belong in the sketch too.
  if (node) {
    const held = await heldFor(ctx, project, node.name).catch(() => []);
    if (held.length) node = { ...node, fields: { ...node.fields, ...Object.assign({}, ...held.map(h => h.fields ?? {})) } };
  }
  const cleanSingleFrameLook = s => String(s ?? '')
    .replace(/^\s*(?:a\s+)?(?:six|6|four|4)[- ](?:panel|cell|frame|part)\s+([^:.]*?)\b(?:style\s+sheet|reference\s+sheet|sheet|grid|collage)\b(?:\s+closely\s+matching\s+[^:]+)?\s*[:,-]?\s*/i, '$1: ')
    .replace(/\b(?:six|6|four|4)[- ](?:panel|cell|frame|part)\s+(?:style\s+|reference\s+|character\s+)?(?:sheet|grid|collage)\b/gi, 'visual style')
    .replace(/\b(?:style|reference|character)\s+sheet\b/gi, 'visual style')
    .replace(/\s*:\s*/g, ': ').replace(/^:\s*/, '')
    .replace(/\s+/g, ' ')
    .trim();
  const sanitizedLook = type === 'style' ? txt(world?.look) : cleanSingleFrameLook(world?.look);
  // Fluid candidate style prompt: logged across the 6 exploration images, never pre-locked until the user confirms.
  const candidateStyle = type === 'style'
    ? (txt(a.candidate_style) || txt(world?.look) || (node ? storyLine(node) : '') || 'Fluid candidate style: cinematic shot framing, cohesive lighting, color palette, color grading, and animation/medium')
    : '';
  const context = { ...world, ...(sanitizedLook ? { look: sanitizedLook } : {}), ...(setting ? { setting } : {}), ...(anthology ? { anthology } : {}), ...(txt(a.candidate_style) ? { candidateStyle: txt(a.candidate_style) } : {}) };
  if (!options.length) {
    if (!node) throw new Error('node_not_found: name a character, place or prop, or give options');
    options = sketchOptions(node, type, context);
  } else {
    // For a named character, place or prop (type !== 'style'), only one single image is shown (never a 4-image grid before approval).
    if (type && type !== 'style') {
      options = options.slice(0, 1).map(o => ({ ...o, label: txt(node?.name) || o.label }));
    }
    // The chat's own options are kept, tied to what the story says and to its world, so the sketch never drifts from it.
    const said = node ? [type === 'cast' && personOf(node) ? `a ${personOf(node)}` : '', storyLine(node)].filter(Boolean).join('; ') : '';
    const place = !context.world && setting ? ` (Story world & setting: ${setting})` : '';
    const candSuffix = type === 'style' && txt(a.candidate_style) ? ` (Candidate media style: ${txt(a.candidate_style)})` : '';
    const singleRule = type && type !== 'style' ? ' Single standalone frame of one subject only ? never a multi-panel grid, split-screen, collage, or character sheet.' : '';
    options = options.map(o => ({ ...o, prompt: `${o.prompt}${said ? ` (${node.name} in the story: ${said})` : ''}${place}${candSuffix} ${sketchContext(context)}${singleRule}` }));
  }
  // One picture per call (Nik 2026-10-29): a character, place or prop card shows one image, so only one is made, one by one.
  if (type !== 'style') options = options.slice(0, 1);
  // A cast edit carries its pictures as Morpheus Wire inputs in its own order (below), not as sketch references.
  if (references.length && !castEdit) {
    const stylePrefix = type === 'style' ? 'Create a new image, copy style from image 1. ' : '';
    options = options.map(o => ({ ...o, prompt: `${stylePrefix}${o.prompt}${refNote}`, references }));
  }
  // MEDIA_STYLE_PREFIX (Nik D-20261028-022): Z-Image takes no image input, so every text-only sketch starts with the story's
  // aesthetic prompt (the locked look line, or the candidate look during the style trial), never a medium the person did not pick.
  const stylePrefix = txt(type === 'style' ? candidateStyle : sanitizedLook);
  if (firstBase) options = options.map(o => ({ ...o, first_base: true, ...(stylePrefix && !/^Fluid candidate style:/i.test(stylePrefix) && !o.prompt.startsWith(stylePrefix) ? { prompt: `${stylePrefix}. ${o.prompt}` } : {}) }));
  // The character profile framing goes last, so nothing before it (the chat's own words, the story's setting) can turn it into a scene.
  if (type === 'cast') options = options.map(o => ({ ...o, prompt: `${o.prompt} ${castFraming(`${o.label} ${o.prompt}`)}` }));
  const labels = options.map(o => o.label);
  const about = node ? { node_name: node.name, ...(type ? { type } : {}) } : {};
  let images;
  // The folder the picture is saved in (local Studio writes it under the project): cast, locations, props, or the look (cover).
  const kind = { cast: 'cast', location: 'locations', prop: 'props', style: 'cover' }[type];
  try {
    if (castEdit) {
      // Image 1 the character's picture, image 2 the style reference sheet (Morpheus Wire cast_edit). One press pays one edit.
      ctx.castEditSpent = true;
      const subject = castEdit.subjectId ?? (castEdit.priorExploreId ? (await ctx.exploreMedia(castEdit.priorExploreId))?.media_id : null);
      if (!subject) throw Object.assign(new Error('The character picture to edit could not be read.'), { code: 'explore_failed' });
      const [first] = options;
      const prompt = [`Edit image 1, ${node.name}'s current picture: keep the same person, face and identity, and change only what is asked.`,
        castEdit.change ? `Requested change: ${castEdit.change}.` : '',
        'Image 2 is the style reference only: match its medium, light, palette and texture; never copy its people, faces, clothes or places, and never draw the sheet, its band or its text.',
        first.prompt].filter(Boolean).join(' ');
      // A saved picture and the style sheet are linked in tag roles, so each names its node; a fresh sketch upload is linked nowhere.
      const inputs = [{ media_id: subject, ...(castEdit.subjectId && castEdit.subjectNode ? { node: castEdit.subjectNode } : {}) },
        ...(castEdit.styleId ? [{ media_id: castEdit.styleId, ...(castEdit.styleNode ? { node: castEdit.styleNode } : {}) }] : [])];
      images = await ctx.castEdit({ prompt, label: first.label, reference_media_ids: inputs });
    } else {
      const got = await ctx.explore(kind ? options.map(o => ({ ...o, kind })) : options);
      images = Array.isArray(got) ? got : got?.explore ?? [];
    }
  } catch (err) {
    if (castEdit) {
      if (err?.code === 'payer_not_connected' || /payer_not_connected/.test(String(err?.message))) {
        return { ...about, tell: 'Not edited: edits run on the person’s own Higgsfield account, which is not connected. Nothing was charged. Ask them to connect Higgsfield.' };
      }
      // Morpheus Wire's own reason rides along (images.mjs keeps it as .code), so a refusal can be traced from the chat record.
      const reason = typeof err?.code === 'string' && err.code && err.code !== err?.message ? ` (${err.code.slice(0, 60)})` : '';
      return { ...about, tell: `The edit did not come through: ${String(err?.message || 'unknown error').slice(0, 200)}${reason}` };
    }
    const inWords = `Here are the choices in words: ${words(labels)}. Pick one, or tell me what to change.`;
    if (err?.code === 'explore_unavailable') return { ...about, tell: `I can't make example pictures right now. ${inWords}`, options: labels };
    if (err?.code === 'explore_failed') return { ...about, tell: `The example pictures did not come through. ${inWords}`, options: labels };
    if (err?.code === 'explore_not_connected') return { ...about, tell: `I can't make pictures until Morpheus is connected. Use Connect Morpheus at the top, then ask again. ${inWords}`, options: labels };
    if (err?.code === 'explore_unreachable') return { ...about, tell: `The Morpheus picture service can't be reached right now. ${inWords} Try again in a moment.`, options: labels };
    throw err;
  }
  // What the sketches were drawn from, so the reply never claims a detail they did not carry (a stated detail that was not saved).
  const savedDetails = node ? sketchFields(node).map(([k]) => k) : [];
  return {
    ...about,
    ...(type === 'style' ? {
      candidate_style: candidateStyle,
      style_locked: false,
      ...(anthology?.summary ? { anthology_demographics: anthology.summary } : {}),
    } : {}),
    explore: images.map(({ id, label }) => ({ id, label })),
    // A character picture edit runs at once; its cost is information only.
    ...(castEdit ? { cost_info: { credits: 1.5, payer: 'higgsfield' } } : {}),
    drawn_from: { story_world: Boolean(context?.world), chosen_look: Boolean(context?.look), saved_details: savedDetails },
    tell: (ctx?.external === true ? (type === 'style' ? 'Here is the style reference picture. Show it inline in chat with its 7-day link (display.markdown) so the person sees it immediately. When the person wants to use this style, lock it with cover (action "style_ref", explore_id).' : 'Here is the picture. Show it inline in chat with its 7-day link (display.markdown) so the person sees it immediately. When the person wants to keep it, link it to its node with media (action "link", explore_id, role "icon").') : type === 'style'
      ? 'Here is the style reference picture. It shows on a Style reference card with Approve and Not this buttons; never write links, image addresses or ids. Ask in one short question if this style works. Approve on the card locks it as the Style Reference by itself; never save it for them. Only if they say yes in words: cover with action "style_ref".'
      : 'Here is one picture. It shows on its card with Approve and Not this buttons; never write links, image addresses or ids. Ask in one short question if it works. Approve on the card saves it on its story card by itself; never link it for them. Only if they say yes in words: media link, explore_id, role icon.')
      // A look is what the person is choosing, so it has nothing to save first; a character or place sketched before its details are
      // saved is told so (to the chat only: the reply talks about the pictures, never about saving).
      + (savedDetails.length || type === 'style' ? '' : ' They carry no saved details for this one yet: save what the person said, then sketch again.'),
  };
}

/** Whether a chosen value is already in the story (after normalising), so it is not written again. */
function alreadyHeld(type, field, value, node, appearanceNow) {
  if (field === 'picture') return hasAll(allText(node), value);
  if (type === 'cast' && field === 'marks') return hasAll(appearanceNow, value) || Boolean(presentValue(type, field, node) && canon(presentValue(type, field, node)) === canon(value));
  if (type === 'cast' && field === 'appearance') return canon(txt(node.fields?.appearance)) === canon(value);
  if (type === 'cast' && (field === 'identity' || field === 'ages')) return hasAll(appearanceNow, value);
  if (type === 'location' && field === 'lighting') return hasAll(allText(node), value);
  if (type === 'location' && field === 'interior_exterior') return new RegExp(`\\b${sideOf(value)}\\b`, 'i').test(allText(node));
  if (type === 'prop' && field === 'material') return hasAll(allText(node), value);
  if (type === 'prop' && field === 'details') return hasAll(allText(node), value);
  const held = presentValue(type, field, node);
  return Boolean(held) && canon(held) === canon(value);
}
const appearanceOf = node => txt(node.fields?.appearance);
const allText = node => [node.description, ...Object.values(node.fields ?? {}).map(plainValue)].join(' ');

const MEDIA_FIELD_KEYS = new Set(['reference_image', 'media_id', 'icon']);
async function saveHeldNote(ctx, project, name, fieldsObj, refMediaId) {
  if (typeof ctx.store?.readHeld !== 'function' || typeof ctx.store?.writeHeld !== 'function' || !ctx.person?.id) return null;
  const held = await ctx.store.readHeld(ctx.person.id, project).catch(() => []);
  if (held.length >= 100) return null;
  const id = `held_${held.reduce((m, n) => Math.max(m, Number(String(n?.id ?? '').slice(5)) || 0), 0) + 1}`;
  const isLook = /^(?:the )?story look$|^style$/i.test(String(name ?? '').trim());
  const note = {
    id,
    name: isLook ? 'the story look' : String(name ?? '').trim(),
    fields: fieldsObj,
    text: '',
    ...(refMediaId ? (isLook ? { style_ref: refMediaId } : { pictures: [{ media_id: refMediaId, role: 'reference' }] }) : {}),
    at: new Date().toISOString(),
  };
  await ctx.store.writeHeld(ctx.person.id, project, [...held, note]);
  return note;
}

async function write(ctx, project, a) {
  const fields = a.fields && typeof a.fields === 'object' ? a.fields : {};
  const given = Object.entries(fields).map(([k, v]) => [k, typeof v === 'string' ? v.trim() : '']).filter(([, v]) => v);
  if (!given.length) throw new Error('fields_required: nothing was chosen to write');
  const mediaPair = given.find(([k, v]) => MEDIA_FIELD_KEYS.has(k.trim().toLowerCase()) && /^media_[A-Za-z0-9_.:-]+$/.test(v));
  const refMediaId = mediaPair ? mediaPair[1] : null;
  const fieldPairs = given.filter(([k]) => !MEDIA_FIELD_KEYS.has(k.trim().toLowerCase()));
  forgetWorld(project); // a written look or place changes what the next sketch must carry
  const building = await ctx.activeBuild?.();
  const isBuilding = Boolean(building && building.project === project && (building.status === 'awaiting_approval' || building.status === 'running'));
  let node = null;
  try {
    node = await readNode(ctx, project, a.node);
  } catch (err) {
    if (String(err?.message || '').startsWith('node_not_found')) {
      const guessType = /^(?:the )?story look$|^style$/i.test(String(a.node ?? '').trim()) ? 'style' : 'cast';
      const mapped = Object.fromEntries(plainFields(guessType, fieldPairs));
      if (isBuilding) {
        await saveHeldNote(ctx, project, a.node, mapped, refMediaId).catch(() => null);
        return { accepted: false, building: true, tell: null, note: 'A build is running: hold this with cover hold; it is written when the build is done.' };
      }
      const saved = await saveHeldNote(ctx, project, a.node, mapped, refMediaId).catch(() => null);
      if (saved) return { accepted: true, held: true, id: saved.id, tell: 'Noted for when your story is ready.' };
    }
    throw err;
  }
  const type = TYPE_OF_KIND[node.kind];
  if (!type) throw new Error('not_fillable: only a character, place or prop can take picture details');
  const chosen = plainFields(type, fieldPairs);
  for (const [k, v] of chosen) {
    if (!WRITE_FIELDS[type].includes(k)) throw new Error('invalid_field: ' + k);
    if (k === 'ages') agesOf(v);
  }
  // A build is running for this project: nothing is written until it is done; the detail is held by the cover hold.
  if (isBuilding) {
    await saveHeldNote(ctx, project, node.name || a.node, Object.fromEntries(chosen), refMediaId).catch(() => null);
    return { accepted: false, building: true, tell: null, note: 'A build is running: hold this with cover hold; it is written when the build is done.' };
  }
  if (refMediaId && typeof ctx.morpheus === 'function') {
    await ctx.morpheus('link_node_media', { project_id: project, node_id: node.id, media_id: refMediaId, role: type === 'style' ? 'style_ref' : 'reference' }).catch(() => null);
  }
  if (!chosen.length && refMediaId) {
    return { accepted: true, tell: `Linked reference image to ${node.name}.` };
  }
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
    description: 'Picture details for a character, place or prop. check: what is missing. explore: sketches of node from the story. write: picked details via Graph Note. receipt: outcome.',
    params: obj({
      action: { type: 'string', enum: ACTIONS },
      node: { type: 'string' },
      fields: { type: 'object', additionalProperties: { type: 'string' } },
      options: { type: 'array', maxItems: 6, items: { type: 'object' } },
      candidate_style: { type: 'string' },
      explore_id: { type: 'string' },
      fresh: { type: 'boolean' },
      use_sample_input: { type: 'boolean' },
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
      // explore: a node alone is enough (the sketches come from what the story says); options, when given, are 1 to 4 (up to 6 for style trial).
      // A candidate is { label, prompt }; { name, description } (how the chat often writes a proposed look) means the same.
      // The person's paid "Make this change" press decides the call: the edit of the card they pressed, for the character on that card,
      // with the change they wrote. The model's node, options, fresh or other card never turn it into another picture (live 2026-10-30
      // 11:44 UTC: after Lin's press the chat sent malformed options, then fresh: true; 14:50 UTC: it named Min Ju twice; no edit ran).
      const press = await paidCastPress(ctx, project);
      if (press && pressName(press.card_decision.name)) {
        const card = String(press.card_decision.card || '').split(',')[0];
        a = { action: a.action, node: press.card_decision.name, ...(/^ex_[0-9a-f]{12}$/.test(card) ? { explore_id: card } : {}) };
      }
      const isStyleExplore = typeof a.node === 'string' && /\b(look|style)\b/i.test(a.node) && !/^(character|location|prop)_/i.test(a.node.trim());
      const maxOpts = isStyleExplore ? 6 : OPTIONS_MAX;
      const options = (Array.isArray(a.options) ? a.options : []).map(o => (o && typeof o === 'object'
        ? { ...o, label: o.label ?? o.name, prompt: o.prompt ?? o.description } : o));
      if (options.length > maxOpts) throw new Error('options_required: 1 to 4 options');
      if (!options.length && (typeof a.node !== 'string' || !a.node.trim())) throw new Error('node_required: name who or what to sketch');
      if (options.some(o => !o || typeof o.label !== 'string' || typeof o.prompt !== 'string' || !o.label.trim() || !o.prompt.trim())) throw new Error('invalid_options');
      return explore(ctx, project, { options, node: a.node, candidate_style: a.candidate_style, explore_id: a.explore_id, fresh: a.fresh, use_sample_input: a.use_sample_input });
    },
  },
];
