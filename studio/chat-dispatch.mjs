// Question dispatch (TASK-215, Nik 2026-10-25): a gap question is an investigation, never a bare "which X?" and never invented options.
// One question carries every sub-question its topic needs (the facet tree below): first what the story already states (facts only),
// then a short prompt for each detail it leaves open, then one closing question that also asks for references. One answer from the
// person then fills many fields of the graph. Nothing is made up here: proposals belong to story-first (a bare idea), with the person.

/** The facet tree: for each question kind, the details the graph needs, as [field, label]. Labels carry the topic words the reply checks read. */
export const FACETS = {
  look: [['medium', 'Medium'], ['touchstones', 'Touchstones'], ['palette', 'Palette'], ['light', 'Light'], ['texture', 'Texture'], ['camera', 'Camera'],
    ['era', 'Era'], ['mood', 'Mood'], ['genre', 'Genre and tone'], ['avoid', 'Avoid']],
  cast: [['age', 'Age'], ['build', 'Build and height'], ['face', 'Face and skin'], ['hair', 'Hair'], ['eyes', 'Eyes'], ['wardrobe', 'Everyday wardrobe'],
    ['key_outfit', 'Key-scene outfit'], ['colour', 'Colour'], ['marks', 'Marks and accessories'], ['presence', 'Posture and movement'], ['era', 'Era fit']],
  place: [['what', 'What it is'], ['era', 'Era'], ['time_of_day', 'Time of day'], ['weather', 'Weather'], ['lighting', 'Lighting'], ['palette', 'Palette'],
    ['materials', 'Materials'], ['scale', 'Scale'], ['sound', 'Sound'], ['landmark', 'Landmark']],
};
// A plain, specific prompt per detail: used when the model's prompts are copies of each other ("What era are the main places…" ten times).
export const DEFAULT_ASK = {
  look: { medium: 'Live action, animation, or a mix', touchstones: 'Films, shows or artists it should feel like', palette: 'The main colours, and any colour to keep out',
    light: 'Soft or hard light, and day or night mostly', texture: 'Clean digital, film grain, painterly or rough', camera: 'Still and composed, or handheld and close',
    era: 'When it is set, and whether the look follows that period', mood: 'The feeling a single frame should give', genre: 'The genre and how serious or playful it is',
    avoid: 'Anything the pictures must never look like' },
  cast: { age: 'How old they are in the story, and at which moments', build: 'Height and body build', face: 'Face shape, skin tone and complexion', hair: 'Hair colour, length and style',
    eyes: 'Eye colour and how they look at people', wardrobe: 'What they wear on an ordinary day', key_outfit: 'What they wear in their most important scene',
    colour: 'A colour that belongs to them', marks: 'Scars, tattoos, jewellery or anything they always carry', presence: 'How they stand, walk and move',
    era: 'How their look fits the time the story is set in' },
  place: { what: 'Which places matter most, and what each one is', era: 'The period each place belongs to', time_of_day: 'The time of day we see each place',
    weather: 'The weather or season there', lighting: 'Where the light comes from: sun, lamps, neon, fire', palette: 'The main colours of each place',
    materials: 'What the walls, floors and surfaces are made of', scale: 'How big each place feels, cramped or vast', sound: 'What you would hear standing there',
    landmark: 'One thing in each place we would recognise at a glance' },
};
// Prompts are copies when one five-word run (label words removed) is in half of them or more.
const runsOf = (ask, label) => {
  const drop = new Set(String(label).toLowerCase().split(/\W+/).filter(Boolean));
  const w = String(ask).toLowerCase().split(/[^a-z0-9']+/).filter(x => x && !drop.has(x));
  return new Set(w.slice(0, Math.max(0, w.length - 4)).map((_, i) => w.slice(i, i + 5).join(' ')));
};
export const repetitive = (open, labels) => {
  const count = new Map();
  for (const o of open) for (const r of runsOf(o.ask, labels.get(o.field))) count.set(r, (count.get(r) || 0) + 1);
  return Math.max(0, ...count.values()) >= Math.ceil(open.length / 2);
};
export const DISPATCH_MS = 15000;
// The dispatch and the opening message run on the chat's model at a low reasoning effort, so they come back in seconds
// (CHAT_DISPATCH_EFFORT overrides it); the interview itself runs at medium.
export const DISPATCH_EFFORT = 'low';

// The stock gap questions a dispatch replaces (kept as text here so this module has no import cycle with chat.mjs).
const LOOK_Q = 'Which look should the pictures have?';
const PLACE_QS = ['Which place should we picture first?', 'Which place matters most to the story?'];
const CAST_Q_RE = /^How does (.+) look\?$/;

/** The dispatch kind of a stock gap question: { kind: 'look' | 'cast' | 'place', name? }, or null for any other question. */
export function dispatchTopic(question) {
  const q = String(question ?? '').trim();
  if (q === LOOK_Q) return { kind: 'look' };
  if (PLACE_QS.includes(q)) return { kind: 'place' };
  const m = CAST_Q_RE.exec(q);
  return m ? { kind: 'cast', name: m[1] } : null;
}

/**
 * The closing question of a dispatch: its last line and the reply's one "?", asking for what the person knows and for references. Worded with
 * the topic words the answered checks read ("look" with the name, "look", "places").
 */
export function closingQuestion(kind, name = '') {
  if (kind === 'cast') return `What can you tell me about **${name}**'s look, and do you have a photo, an actor or a drawing to start from?`;
  if (kind === 'place') return 'What can you tell me about these places, and do you have photos or references to start from?';
  return 'What can you tell me about the look you want, and do you have films, pictures or artists to start from?';
}
const OPEN_LINE = { cast: name => `To picture **${name}**, I still need:`, place: () => 'To picture the places, I still need:', look: () => 'To set the look of every picture, I still need:' };

const SUBJECT = {
  look: 'the overall look and style of every picture in this story',
  cast: name => `how ${name} looks`,
  place: 'the main places of this story and how each one looks',
};

/** The system prompt of a dispatch call: one topic, its facets, JSON only, facts only. */
export function dispatchSystem(kind, name = '') {
  const subject = kind === 'cast' ? SUBJECT.cast(name) : SUBJECT[kind];
  const fields = FACETS[kind].map(([f, label]) => `${f} (${label})`).join(', ');
  return [
    'You are a story investigator for the Morpheus Wire Studio, preparing one interview question like a careful journalist. You never invent.',
    `The topic: ${subject}.`,
    `The details the story graph needs: ${fields}.`,
    'Return JSON only, no other text: {"known": [string], "open": [{"field": string, "ask": string}]}',
    '- known: up to 4 short facts the facts below STATE about this topic, each naming where it comes from (a scene, a moment, a line). Only what is written; no guesses, no adjectives of your own. Empty when the story says nothing.',
    '- open: one entry for every listed detail the facts do not settle, in the order listed. ask: a short, specific prompt in plain words (under 18 words) that names the story\'s own people, places or moments, so the person knows exactly what to tell you. No question marks. Never suggest an answer.',
    kind === 'place' ? '- Places: name the two or three places that matter most in the facts inside the prompts (for example "the bar at closing time").' : '',
    '- Never ask about a detail the person already settled; never repeat a known fact as a prompt.',
    '- Every ask is about its own detail and starts differently; never repeat the topic sentence ("the main places in the film") in each ask.',
    '- Plain words. Never ids, tool names or internal words (graph, node, held, pipeline, time point).',
  ].filter(Boolean).join('\n');
}

// One line of model text: no "?" (the closing question is the reply's only one), no bold marks, clipped at a word boundary.
const clean = (s, max) => {
  const t = String(s ?? '').replace(/[?\r\n]+/g, ' ').replace(/\*\*/g, '').replace(/\s+/g, ' ').trim();
  if (t.length <= max) return t;
  const cut = t.slice(0, max + 1);
  return cut.slice(0, Math.max(cut.lastIndexOf(' '), Math.floor(max / 2))).replace(/[\s,;:.-]+$/, '');
};

/** The first JSON object in a model reply, or null. */
export function parseDispatch(text) {
  const t = String(text ?? '');
  const a = t.indexOf('{'), b = t.lastIndexOf('}');
  if (a < 0 || b <= a) return null;
  try { return JSON.parse(t.slice(a, b + 1)); } catch { return null; }
}

/**
 * The dispatch reply text from the model's JSON: what the story states (when it states anything), one bullet per open detail (its label and
 * the story-specific prompt), then the closing question last. Null when fewer than 4 open details came back (not an investigation).
 */
export function renderDispatch(kind, name, data) {
  const facets = FACETS[kind];
  if (!facets || !data || !Array.isArray(data.open)) return null;
  const labels = new Map(facets);
  const seen = new Set();
  let open = data.open.map(o => ({ field: String(o?.field ?? ''), ask: clean(o?.ask, 140) }))
    .filter(o => labels.has(o.field) && o.ask && !seen.has(o.field) && seen.add(o.field));
  if (open.length < 4) return null;
  if (repetitive(open, labels)) open = open.map(o => ({ ...o, ask: DEFAULT_ASK[kind]?.[o.field] ?? o.ask }));
  const known = (Array.isArray(data.known) ? data.known : []).map(k => clean(k, 200)).filter(Boolean).slice(0, 4);
  const who = kind === 'cast' ? `**${name}**` : kind === 'place' ? 'the places' : 'the look';
  const lead = known.length
    ? `Here is what the story already tells us about ${who}: ${known.map(k => k.replace(/[.]+$/, '')).join('; ')}.`
    : `The story does not describe ${who} yet.`;
  // A numbered list: the sub-questions in order (the reply guards' bullet rules are for dash lists of options, not for these).
  const bullets = open.map((o, i) => `${i + 1}. **${labels.get(o.field)}:** ${o.ask.replace(/[.]+$/, '')}.`);
  return [lead, OPEN_LINE[kind](name), bullets.join('\n'), closingQuestion(kind, name)].join('\n\n');
}

/**
 * The dispatch of a stock gap question: one model call (no tools) by DISPATCH_MS, from the story facts. Returns the dispatch text, or the stock
 * question as it was when it is not a dispatch question, the call fails or times out, or the JSON is not usable.
 */
export async function dispatchQuestion({ question, facts = '', callModel, signal = null, ms = DISPATCH_MS, onDone = () => undefined } = {}) {
  const topic = dispatchTopic(question);
  if (!topic || typeof callModel !== 'function') return question;
  const ctrl = new AbortController();
  const stop = () => ctrl.abort();
  const timer = setTimeout(stop, ms);
  signal?.addEventListener?.('abort', stop, { once: true });
  const started = Date.now();
  try {
    const messages = [
      { role: 'system', content: dispatchSystem(topic.kind, topic.name) },
      { role: 'system', content: 'Facts about this story (the only source; never invent people, places, events or looks):\n' + String(facts ?? '').slice(0, 9000) },
      { role: 'user', content: 'Prepare the question now, as JSON.' },
    ];
    const r = await callModel({ messages, signal: ctrl.signal, onText: () => undefined });
    const text = renderDispatch(topic.kind, topic.name, parseDispatch(r?.text));
    onDone({ ok: Boolean(text), ms: Date.now() - started, usage: r?.usage, kind: topic.kind });
    return text ?? question;
  } catch {
    onDone({ ok: false, ms: Date.now() - started, kind: topic.kind });
    return question;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener?.('abort', stop);
  }
}
