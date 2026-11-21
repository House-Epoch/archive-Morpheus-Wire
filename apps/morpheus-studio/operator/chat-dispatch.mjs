// Question dispatch (TASK-215, Nik 2026-10-25): a gap question is an investigation, never a bare "which X?" and never invented options.
// EJ loop (goal line, anti-abrasion): the reply reads like a creative partner, not a form. First what the story already states (facts
// only), then one picture drawn from those facts for the person to react to ("I picture ..."), then the two details that matter most
// woven into one sentence, then one closing question that also asks for references. The facet tree below is what the graph needs; the
// rest comes in later turns. The picture is a first guess from the story, never a fact: nothing is saved until the person confirms.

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
export const DISPATCH_MS = process.env.STUDIO_LOCAL === '1' ? (Number(process.env.STUDIO_LOCAL_DISPATCH_MS) || 90000) : 15000;
// The dispatch and the opening message run on the chat's model at a low reasoning effort, so they come back in seconds
// (CHAT_DISPATCH_EFFORT overrides it); the interview itself runs at medium.
export const DISPATCH_EFFORT = 'low';

// The stock gap questions a dispatch replaces (kept as text here so this module has no import cycle with chat.mjs).
const LOOK_Q = 'Shall I sketch a few looks from the world of the story, so you can pick one?';
const PLACE_QS = ['Shall I sketch the main place of the story first?', 'Shall I sketch the place the story keeps returning to?'];
const CAST_Q_RE = /^Shall I sketch how (.+) looks\?$/;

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
export function closingQuestion(kind, name = '', { picture = false } = {}) {
  // With a picture shown the question anchors to it ("Does that feel close"); without one it proposes a first sketch (EJ: never an open
  // "what do you see"), with references as the other way in.
  if (!picture) {
    if (kind === 'cast') return `Shall I sketch a first take on **${name}**'s look, or do you have a photo, an actor or a drawing to start from?`;
    if (kind === 'place') return 'Shall I sketch a first take on these places, or do you have photos or references to start from?';
    return 'Shall I sketch a first take on the look, or do you have films, pictures or artists to start from?';
  }
  if (kind === 'cast') return `Does that feel close to **${name}**'s look, and do you have a photo, an actor or a drawing to start from?`;
  if (kind === 'place') return 'Does that feel close to these places, and do you have photos or references to start from?';
  return 'Does that feel close to the look you want, and do you have films, pictures or artists to start from?';
}
// The sentence that weaves the open details in (two at most): never a numbered list of questions.
const DETAIL_LINE = { cast: name => `To bring **${name}** into focus, tell me about`, place: () => 'To bring the places into focus, tell me about',
  look: () => 'To settle the look of every picture, tell me about' };
/** How many open details one reply weaves in; the rest wait for later turns (anti-abrasion: two details per question at most). */
export const DETAILS_PER_REPLY = 2;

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
    'You are a warm creative partner for the Morpheus Wire Studio, preparing one interview question for a person new to filmmaking. You never invent story facts.',
    `The topic: ${subject}.`,
    `The details the story graph needs: ${fields}.`,
    'Return JSON only, no other text: {"known": [string], "picture": string, "open": [{"field": string, "ask": string}]}',
    '- known: up to 4 short facts the facts below STATE about this topic, each naming where it comes from (a scene, a moment, a line). Only what is written; no guesses, no adjectives of your own. Empty when the story says nothing.',
    '- picture: one sentence starting "I picture", a first guess built only from what the facts say (place, period, weather, light, mood), for the person to react to. No new people, events or names. Empty when the facts give nothing to build on.',
    '- open: the details the facts do not settle, most useful first. ask: a short, specific prompt in plain words (under 14 words) that follows "tell me about" and names the story\'s own people, places or moments, so the person knows exactly what to tell you. No question marks.',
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

/** The story's proper names: capitalized words the facts use mid-sentence (never only after a full stop), e.g. Ada, Tom, Harbour. */
export function namesIn(facts) {
  const names = new Set();
  for (const m of String(facts ?? '').matchAll(/(?<![.!?:\n-]\s*)(?<=[a-z,;]\s+)([A-Z][\w’']*)/g)) names.add(m[1].replace(/['’]s$/, ''));
  return names;
}
// An ask woven mid-sentence after "tell me about": its first letter is lowered ("Hair colour" -> "hair colour") unless it opens with a name.
const midSentence = (ask, names) => {
  const first = ask.split(/\s/)[0].replace(/['’]s$/, '').replace(/\W+$/, '');
  return (names.has(first) || /^I\b/.test(ask) ? ask : ask[0].toLowerCase() + ask.slice(1)).replace(/[.]+$/, '');
};

/**
 * The dispatch reply text from the model's JSON: what the story states (when it states anything), the "I picture" first guess (when the
 * facts give one), the two most useful open details woven into one sentence, then the closing question last. Null when no open detail
 * came back (nothing to ask).
 */
export function renderDispatch(kind, name, data, names = new Set()) {
  const facets = FACETS[kind];
  if (!facets || !data || !Array.isArray(data.open)) return null;
  const labels = new Map(facets);
  const seen = new Set();
  // An ask that already opens with "tell me about" loses it (loop 8: "tell me about tell me about the wooden counter").
  let open = data.open.map(o => ({ field: String(o?.field ?? ''), ask: clean(String(o?.ask ?? '').replace(/^\s*(?:tell me about|tell me)\s+/i, ''), 120) }))
    .filter(o => labels.has(o.field) && o.ask && !seen.has(o.field) && seen.add(o.field));
  if (!open.length) return null;
  // Copies are judged over the whole list the model sent (half of four or more share a run), not the two shown.
  if (open.length >= 4 && repetitive(open, labels)) open = open.map(o => ({ ...o, ask: DEFAULT_ASK[kind]?.[o.field] ?? o.ask }));
  const known = (Array.isArray(data.known) ? data.known : []).map(k => clean(k, 200)).filter(Boolean).slice(0, 4);
  const who = kind === 'cast' ? `**${name}**` : kind === 'place' ? 'the places' : 'the look';
  const lead = known.length
    ? `Here is what the story gives us about ${who}. ${known.map(k => k.replace(/[.]+$/, '') + '.').join(' ')}`
    : `The story leaves ${who} open, so we get to shape it together.`;
  const pic = clean(data.picture, 260).replace(/[.!]+$/, '');
  const picture = /^I picture\b/.test(pic) ? pic + '.' : '';
  const known_names = new Set([...names, ...String(name).split(/\s+/).filter(Boolean)]);
  const asks = open.slice(0, DETAILS_PER_REPLY).map(o => midSentence(o.ask, known_names));
  const details = `${DETAIL_LINE[kind](name)} ${asks.join(' — and ')}.`;
  return [lead, [picture, details].filter(Boolean).join(' '), closingQuestion(kind, name, { picture: Boolean(picture) })].join('\n\n');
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
    const text = renderDispatch(topic.kind, topic.name, parseDispatch(r?.text), namesIn(facts));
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
