// Name hierarchy for Story Atom binding.
// The surviving name of an identity is the STRONGEST name, never the longest string.
// Tier 1 is the strongest. Pure functions, no I/O.

const ARTICLES = new Set(['the', 'a', 'an']);

const TITLES = new Set([
  'mr', 'mrs', 'ms', 'miss', 'mx', 'dr', 'doctor', 'officer', 'detective', 'sergeant', 'captain',
  'lieutenant', 'agent', 'professor', 'sir', 'lady', 'lord', 'king', 'queen', 'prince', 'princess',
  'emperor', 'commander', 'general', 'marshal', 'master', 'madame', 'judge', 'senator', 'governor',
  'president', 'chief', 'major', 'colonel', 'admiral', 'inspector', 'constable', 'warden', 'father',
  'mother', 'uncle', 'aunt', 'rev', 'saint',
]);

// Name particles that may sit inside a proper name (Ludwig van Beethoven).
const PARTICLES = new Set(['van', 'von', 'de', 'da', 'di', 'del', 'der', 'la', 'le', 'al', 'bin', 'ibn', 'du', 'st']);

// Short role words: a role alone is tier 4, never a name.
const ROLE_WORDS = new Set([
  'bartender', 'vendor', 'neighbor', 'neighbour', 'waiter', 'waitress', 'guard', 'cop', 'driver',
  'clerk', 'shopkeeper', 'owner', 'stranger', 'customer', 'passenger', 'pilot', 'nurse', 'soldier',
  'boss', 'teacher', 'cashier', 'receptionist', 'mechanic', 'barista', 'bouncer', 'doorman',
  'janitor', 'cook', 'chef', 'host', 'hostess', 'child', 'kid', 'baby', 'student', 'patient',
]);

// Bare generic person words: tier 5 with an article ('the man', 'a woman').
const GENERIC_PERSON = new Set(['man', 'men', 'woman', 'women', 'boy', 'girl', 'guy', 'person', 'people']);

// Pronouns and pointers: tier 5.
const PRONOUNS = new Set([
  'he', 'him', 'his', 'she', 'her', 'hers', 'they', 'them', 'their', 'theirs', 'it', 'its', 'i', 'me',
  'my', 'we', 'us', 'our', 'you', 'your', 'someone', 'somebody', 'something', 'anyone', 'anybody',
  'everyone', 'everybody', 'nobody',
]);

// Words that open a clause: tier 6 (a description).
const CLAUSE_WORDS = new Set(['who', 'which', 'that', 'as', 'when', 'while', 'with']);

const ORDINAL_SUFFIX = 'first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth';
// Trailing suffixes: "Jr.", "Sr.", "II", "III", "IV", "the Fourth", ", son of Arathorn".
const SUFFIX_RE = new RegExp(
  `(?:,?\\s+son of\\s+\\S+|\\s+the\\s+(?:${ORDINAL_SUFFIX})|\\s+(?:jr|sr|ii|iii|iv|v|vi)\\.?)$`,
  'i',
);

// Scene heading wrapping: a leading INT./EXT. (or I/E) and a trailing time of day after a dash.
const SCENE_PREFIX_RE = /^(?:INT|EXT|INT\/EXT|I\/E)\.?\s+/i;
const SCENE_SUFFIX_RE = /\s+-\s+(?:DAY|NIGHT|MORNING|AFTERNOON|EVENING|DUSK|DAWN|CONTINUOUS|LATER)$/i;

function clean(raw) {
  return String(raw ?? '')
    .replace(/\([^)]*\)/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function norm(word) {
  return word.replace(/\.$/, '').toLowerCase();
}

function isCapWord(word) {
  return /^[A-Z]/.test(word);
}

/**
 * Tier of one name, 1 (full proper name) to 6 (descriptive clause).
 * @param {string} name
 * @returns {1|2|3|4|5|6}
 */
export function nameTier(name) {
  // a scene heading wrapped around a place ('INT. JULIE APARTMENT - NIGHT') is the place's name, not a description
  let s = clean(name).replace(SCENE_PREFIX_RE, '').replace(SCENE_SUFFIX_RE, '').trim();
  if (!s) return 6;
  if (PRONOUNS.has(s.toLowerCase())) return 5;

  let sonOf = false;
  for (;;) {
    const m = s.match(SUFFIX_RE);
    if (!m || m.index === 0) break;
    if (/son of/i.test(m[0])) sonOf = true;
    s = s.slice(0, m.index).trim();
  }
  // A comma followed by a description is a description ("Evan, soaked through").
  if (s.includes(',')) return 6;

  const words = s.split(' ');
  if (words.some((w) => CLAUSE_WORDS.has(norm(w)))) return 6;

  let i = 0;
  const article = words.length > 1 && ARTICLES.has(norm(words[0]));
  if (article) i = 1;
  let titles = 0;
  while (i < words.length && TITLES.has(norm(words[i]))) {
    titles += 1;
    i += 1;
  }
  const rest = words.slice(i);
  // A title alone ("the King", "Mr.") is a role: tier 4.
  if (rest.length === 0) return 4;

  if (rest.length === 1 && titles === 0 && !sonOf) {
    const w = norm(rest[0]);
    if (article && GENERIC_PERSON.has(w)) return 5;
    if (ROLE_WORDS.has(w)) return 4;
    if (isCapWord(rest[0])) return 3;
    return 4; // a lowercase single word after an article: a role ("the wizard")
  }

  // Lowercase words that are not name particles make it a description.
  const hasDescriptive = rest.some((w) => !isCapWord(w) && !PARTICLES.has(norm(w)));
  if (hasDescriptive) return 6;

  const nameCount = rest.length + (sonOf ? 1 : 0);
  if (nameCount >= 2) return 1;
  return titles > 0 ? 2 : 3;
}

function countOf(counts, name) {
  if (!counts) return 0;
  if (counts instanceof Map) return Number(counts.get(name)) || 0;
  if (Object.prototype.hasOwnProperty.call(counts, name)) return Number(counts[name]) || 0;
  return 0;
}

// Order: lower tier, then higher count, then fuller form (more words, so
// "Captain Jack Sparrow" beats "Jack Sparrow"), then earliest in the list.
function better(a, b) {
  if (a.tier !== b.tier) return a.tier < b.tier;
  if (a.count !== b.count) return a.count > b.count;
  if (a.words !== b.words) return a.words > b.words;
  return a.index < b.index;
}

/**
 * The surviving name of an identity: the strongest name in the hierarchy.
 * @param {string[]} names
 * @param {Map<string, number>|Record<string, number>|null} [counts] uses per name
 * @returns {string} the winning name, or '' when there is none
 */
export function bestName(names, counts = null) {
  let best = null;
  (names ?? []).forEach((name, index) => {
    const text = clean(name);
    if (!text) return;
    const cand = {
      name,
      tier: nameTier(text),
      count: countOf(counts, name),
      words: text.split(' ').length,
      index,
    };
    if (!best || better(cand, best)) best = cand;
  });
  return best ? best.name : '';
}

/**
 * The surviving member of a node group, by the same hierarchy.
 * @param {string[]} ids
 * @param {(id: string) => string} nameOf
 * @param {(id: string) => number} [countOf]
 * @returns {string|null} the winning id, or null when no member has a name
 */
export function bestMember(ids, nameOf, countOf = () => 0) {
  let best = null;
  (ids ?? []).forEach((id, index) => {
    const text = clean(nameOf(id));
    if (!text) return;
    const cand = {
      name: id,
      tier: nameTier(text),
      count: Number(countOf(id)) || 0,
      words: text.split(' ').length,
      index,
    };
    if (!best || better(cand, best)) best = cand;
  });
  return best ? best.name : null;
}

// Short forms: a name word alone ('Tony', 'Stark'), a title plus one word ('Mr. Stark', 'OFFICER REED'), or a bare title ('OFFICER').
const SUFFIX_TOKENS = new Set(['jr', 'sr', 'ii', 'iii', 'iv', 'v', 'vi']);

// The parts of a name: leading titles and the name words after them (upper case, no dots, no suffix). Null when an article opens it.
function partsOf(name) {
  let words = clean(name).split(' ').map(w => w.replace(/\.$/, ''));
  if (words.length > 1 && ARTICLES.has(norm(words[0]))) return null;
  while (words.length > 1 && SUFFIX_TOKENS.has(norm(words[words.length - 1]))) words = words.slice(0, -1);
  let i = 0;
  while (i < words.length && TITLES.has(norm(words[i]))) i += 1;
  return { titles: words.slice(0, i).map(norm), rest: words.slice(i).map(w => w.toUpperCase()) };
}

// The shape of a name that can take part in a short-form group, or null (pronouns, descriptions, roles, places).
function shapeOf(name) {
  const tier = nameTier(name);
  const parts = partsOf(name);
  if (!parts) return null;
  const { titles, rest } = parts;
  const title = titles[0] ?? '';
  if (tier === 1 && rest.length >= 2) return { kind: 'full', title, first: rest[0], last: rest[rest.length - 1] };
  if (tier === 3 && titles.length === 0 && rest.length === 1) return { kind: 'single', word: rest[0] };
  if (tier === 2 && titles.length >= 1 && rest.length === 1) return { kind: 'titled', title, word: rest[0] };
  if (tier === 4 && titles.length >= 1 && rest.length === 0) return { kind: 'title', title };
  return null;
}

/**
 * Short-form groups (code, no model call): a short name joins its one full form when that form is unique in the list.
 * - a name word alone: the one full name starting or ending with it ('Tony', 'Stark' -> 'Tony Stark'); if none, the one 'title + name' with it
 * - a title plus one word: the one full name ending with that word ('Mr. Stark', 'OFFICER REED' -> 'Tony Stark')
 * - a bare title: the one 'title + name' node with that title ('OFFICER' -> 'OFFICER BARBRADY')
 * Two different full names claiming the same short form leave it alone. Pronouns are never grouped.
 * @param {{id: string, name: string}[]} nodes
 * @returns {string[][]} groups of node ids (size >= 2), in list order
 */
export function shortFormGroups(nodes) {
  const shaped = (nodes ?? []).map(n => ({ id: n.id, key: clean(n.name).replace(/\./g, '').toUpperCase(), shape: shapeOf(n.name) })).filter(x => x.shape);
  const fulls = shaped.filter(x => x.shape.kind === 'full');
  const titled = shaped.filter(x => x.shape.kind === 'titled');
  const withTitle = shaped.filter(x => x.shape.kind === 'full' || x.shape.kind === 'titled');
  // the one target: every candidate carries one name, else no target (a claim by two names is never a merge)
  const pick = list => {
    const byKey = new Map();
    for (const x of list) if (!byKey.has(x.key)) byKey.set(x.key, x);
    return byKey.size === 1 ? [...byKey.values()][0] : null;
  };
  const parent = new Map(shaped.map(x => [x.id, x.id]));
  const find = x => { while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); } return x; };
  for (const x of shaped) {
    const s = x.shape;
    let target = null;
    if (s.kind === 'single') {
      const hits = fulls.filter(f => f.shape.first === s.word || f.shape.last === s.word);
      target = hits.length ? pick(hits) : pick(titled.filter(f => f.shape.word === s.word));
    } else if (s.kind === 'titled') {
      target = pick(fulls.filter(f => f.shape.last === s.word));
    } else if (s.kind === 'title') {
      target = pick(withTitle.filter(f => f.shape.title === s.title));
    }
    if (target && target.id !== x.id) parent.set(find(x.id), find(target.id));
  }
  const comps = new Map();
  for (const x of shaped) {
    const r = find(x.id);
    if (!comps.has(r)) comps.set(r, []);
    comps.get(r).push(x);
  }
  return [...comps.values()]
    .filter(c => c.length >= 2 && new Set(c.filter(x => x.shape.kind === 'full').map(x => x.key)).size <= 1)
    .map(c => c.map(x => x.id));
}
