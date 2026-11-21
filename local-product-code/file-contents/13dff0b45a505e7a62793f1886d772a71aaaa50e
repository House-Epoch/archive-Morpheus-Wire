// EXP-004: deterministic merges run BEFORE the agents (Nik 2026-10-25: "deterministic binding to be the initial operation before
// the agents go through the list ... smaller list and smaller blast radius"). Every rule merges only when the name leaves exactly
// ONE possible target in the whole story; anything with two possible targets is left to the agents. Pure functions, no I/O.
//   C2 surname   - a surname alone ('Shah', 'Reed') or a title + surname ('Mr. Russo', 'Mrs. Bell', 'Dr. Shah', 'Officer Reed') joins the
//                  one full name with that surname ('Ben Russo', 'JUNE BELL', 'DR. LEENA SHAH'), when exactly one full name carries it
//                  and no full name uses that word as a first name.
//   P3 fragment  - a NAMED place (not a vague mention, not a part word) that is the start or the end of exactly one other named place,
//                  word by word: 'THE LAST' and 'The Last Light' in 'The Last Light Bar', 'LIBRARY' in 'PUBLIC LIBRARY', 'CAFE' in
//                  'CAFE FRONT'. A slash or possessive compound ('EVAN'S APARTMENT / LANDING') is a part of a place, never a target.
//   (Measured and dropped on test five: merging vague places by the same word, 'the room' / 'room', joined 7 different rooms,
//   counters and streets of different moments; the mention step resolves those per moment.)
// The agents still see every merged group (shown, never hidden) and may split a member out when the evidence says it is someone or
// somewhere else (binding.mjs: the code merges block of the Round 1 call).

const ARTICLES = new Set(['the', 'a', 'an']);
const TITLES = new Set(['mr', 'mrs', 'ms', 'miss', 'mx', 'dr', 'doctor', 'officer', 'detective', 'sergeant', 'sgt', 'captain', 'lieutenant', 'agent',
  'professor', 'prof', 'sir', 'lady', 'lord', 'judge', 'senator', 'governor', 'chief', 'major', 'colonel', 'inspector', 'constable', 'nurse', 'father', 'sister', 'uncle', 'aunt',
  'mayor', 'president', 'king', 'queen', 'prince', 'princess', 'coach', 'principal', 'reverend', 'rev', 'pastor', 'sheriff', 'deputy', 'commissioner', 'general',
  'admiral', 'marshal', 'madam', 'madame', 'mother', 'brother', 'grandma', 'grandpa', 'granny', 'nana', 'mom', 'dad', 'ma', 'pa']);
const SUFFIX = new Set(['jr', 'sr', 'ii', 'iii', 'iv']);
const OWNER = new Set(['my', 'his', 'her', 'their', 'our', 'your', 'its']);

/** Lower-case words of a name: parentheses (V.O., CONT'D) and punctuation dropped, curly quotes straightened. */
export const wordsOf = name => String(name ?? '').normalize('NFKC').replace(/[‘’]/g, "'").replace(/\([^)]*\)/g, ' ')
  .toLowerCase().split(/[^\p{L}\p{N}']+/u).map(w => w.replace(/^'+|'+$/g, '')).filter(Boolean);

/** A character name's parts: {titles, rest} after an article, with name suffixes dropped; null when it is not a name shape. */
export function nameParts(name) {
  let w = wordsOf(name);
  if (w.length > 1 && ARTICLES.has(w[0])) return null;   // 'the officer', 'a nurse': a role, not a name
  while (w.length > 1 && SUFFIX.has(w.at(-1))) w = w.slice(0, -1);
  let i = 0;
  while (i < w.length && TITLES.has(w[i].replace(/\.$/, ''))) i++;
  return { titles: w.slice(0, i), rest: w.slice(i) };
}

/**
 * C2: surname merges. nodes: [{id, name}] (named characters only). isName(name) -> true for a proper name (names.mjs tier <= 3).
 * Returns [{target, members, rule, why}] where target is the full-name node id.
 */
export function surnameMerges(nodes, isName = () => true) {
  const parts = nodes.map(n => ({ n, p: nameParts(n.name) })).filter(x => x.p && isName(x.n.name));
  const fulls = parts.filter(x => x.p.rest.length >= 2);
  const bySurname = new Map(), firstNames = new Set();
  for (const f of fulls) {
    const s = f.p.rest.at(-1);
    if (!bySurname.has(s)) bySurname.set(s, new Map());
    bySurname.get(s).set(f.p.rest.join(' '), f);   // one entry per distinct full name
    firstNames.add(f.p.rest[0]);
  }
  const out = new Map();
  for (const x of parts) {
    if (x.p.rest.length !== 1) continue;
    const s = x.p.rest[0];
    // a lone first name with no title is the first-name short form (names.mjs); C2 takes surnames only
    if (!x.p.titles.length && firstNames.has(s)) continue;
    const cands = bySurname.get(s);
    let target = null;
    if (cands) {
      if (cands.size !== 1 || firstNames.has(s)) continue;
      [target] = [...cands.values()];
    } else {
      // no full name carries it: a bare surname joins the one titled form of it ('Reed' -> 'Officer Reed')
      if (x.p.titles.length) continue;
      const titled = new Map(parts.filter(y => y.p.titles.length && y.p.rest.length === 1 && y.p.rest[0] === s).map(y => [y.p.titles.join(' '), y]));
      if (titled.size !== 1) continue;
      [target] = [...titled.values()];
    }
    if (target.n.id === x.n.id) continue;
    if (!out.has(target.n.id)) out.set(target.n.id, { target: target.n.id, members: [target.n.id], rule: 'C2 surname', why: [] });
    const m = out.get(target.n.id);
    if (!m.members.includes(x.n.id)) { m.members.push(x.n.id); m.why.push(`'${x.n.name}' is the surname of the only '${target.n.name}' in the story`); }
  }
  return [...out.values()];
}

/** The article-free, owner-free key of a place name ('the boardwalk' -> 'boardwalk'). */
export const placeKey = name => { const w = wordsOf(name).filter(x => !['int', 'ext', 'i/e'].includes(x)); while (w.length > 1 && (ARTICLES.has(w[0]) || OWNER.has(w[0]))) w.shift(); return w.join(' '); };

/**
 * P2 + P3: place merges. nodes: [{id, name}] (every listed place). isVague(name) -> true for a vague mention ('the bar').
 * keyOf(name) -> the code's canonical key (binding.mjs canonicalKey) so scene-heading wording never decides.
 * Returns [{target, members, rule, why}].
 */
export function placeMerges(nodes, { isVague = () => false, isPart = () => false, keyOf = placeKey, vagueKey = false } = {}) {
  const list = nodes.map(n => ({ n, key: placeKey(keyOf(n.name)), vague: isVague(n.name) })).filter(x => x.key);
  const groups = [];
  // P2: vague places with the same article-free key
  const byKey = new Map();
  for (const x of list) if (x.vague) { if (!byKey.has(x.key)) byKey.set(x.key, []); byKey.get(x.key).push(x); }
  if (vagueKey) for (const [key, xs] of byKey) if (xs.length > 1) groups.push({ target: xs[0].n.id, members: xs.map(x => x.n.id), rule: 'P2 vague key', why: [`same place name '${key}' once the article is dropped`] });
  // P3: a name that is the start or end of exactly one other (longer) place name, word by word
  const compound = name => /\//.test(String(name)) || /['\u2019]s\b/i.test(String(name));
  const named = list.filter(x => !x.vague && !isPart(x.n.name));
  const targets = named.filter(x => !compound(x.n.name));
  const keys = new Set(targets.map(x => x.key));
  for (const x of named) {
    if (compound(x.n.name)) continue;
    const w = x.key.split(' ');
    const longer = [...keys].filter(k => k !== x.key).map(k => k.split(' ')).filter(o => o.length > w.length
      && (w.every((t, i) => o[i] === t) || w.every((t, i) => o[o.length - w.length + i] === t)));
    // two or more candidates that are one chain ('last light' inside 'last light bar') are one place: take the longest of the chain
    const chain = longer.length > 1 && longer.every(o => longer.every(p => o === p || (o.length < p.length ? p.join(' ').startsWith(o.join(' ')) || p.join(' ').endsWith(o.join(' '))
      : o.join(' ').startsWith(p.join(' ')) || o.join(' ').endsWith(p.join(' ')))));
    if (longer.length !== 1 && !chain) continue;   // none, or two different possible places: the agents decide
    const pick = longer.length === 1 ? longer[0] : [...longer].sort((a, b) => b.length - a.length)[0];
    const target = targets.find(y => y.key === pick.join(' '));
    if (!target || target.n.id === x.n.id) continue;
    groups.push({ target: target.n.id, members: [target.n.id, x.n.id], rule: 'P3 fragment', why: [`'${x.n.name}' is part of the only place named '${target.n.name}'`] });
  }
  return groups;
}

/** Join merges that share a member (union); the target of a joined group is the first group's target. */
export function joinMerges(groups) {
  const parent = new Map();
  const find = x => { if (!parent.has(x)) parent.set(x, x); while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); } return x; };
  for (const gr of groups) for (const m of gr.members) { const a = find(gr.members[0]), b = find(m); if (a !== b) parent.set(b, a); }
  const out = new Map();
  for (const gr of groups) {
    const r = find(gr.members[0]);
    if (!out.has(r)) out.set(r, { target: gr.target, members: [], rules: [], why: [] });
    const o = out.get(r);
    for (const m of gr.members) if (!o.members.includes(m)) o.members.push(m);
    if (!o.rules.includes(gr.rule)) o.rules.push(gr.rule);
    o.why.push(...gr.why);
  }
  return [...out.values()];
}
