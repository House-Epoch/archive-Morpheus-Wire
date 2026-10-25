// Binding pre-filter (EXP-001): deterministic candidate pools for the Round 1 grouping calls of places and props.
// Today one whole-list call per kind (one long tool loop) decides every node; the places call alone took about 13 of the 19 binding
// minutes on test five. Here the list is split into PARTS that run in parallel, without losing a match across parts:
//   - each node is OWN in exactly one part (story order, at most BLOCK_MAX own nodes): only that part decides its parent;
//   - each part also lists REFERENCE nodes from other parts, the candidate pool its own nodes may be the same as:
//       anchors  - every named place of the story (a proper name, not a vague or part word), when there are at most ANCHOR_CAP;
//       partners - nodes sharing the head word of an own node's name ('picture' / 'old portrait', 'taps' / 'beer taps').
//   - the parts' groups are joined afterwards (a reference node grouped in two parts joins both groups: joinGroups).
// Pure functions, no I/O. Helpers come in through opts so this module has no import cycle with binding.mjs.

export const BLOCK_MAX = 30;      // own nodes per part
export const ANCHOR_CAP = 60;     // named places listed in every part (more than this: partners only)
export const REF_CAP = 30;        // head-word and rare-word partners per part
export const RARE_DF = 4;         // a word in at most this many names is rare enough to make its names partners
export const NEARBY_NEAR = 2;     // time points on each side that count as the same moment for nearby places
export const NEAR_CAP = 25;       // nearby places per part (places only: the possible containers of a part)
export const BLOCK_KINDS = new Set(['locations', 'props']);
// Per kind, from the deterministic sweep on test five's rolled-back Time Graph (prefilter-report.mjs SWEEP=1, 2026-10-25): the full-grounding
// setting with the smallest biggest call. Places: 5 parts, biggest call 86 lines (125 today), 18/18 groups, 31/31 links, 64/64 parents.
// Props: 32 parts, biggest call 45 lines (478 today), 38/38 groups, 56/56 links.
export const KIND_DEFAULTS = {
  locations: { max: 30, refCap: 20, rareDf: 2, nearCap: 10, near: 1 },
  props: { max: 15, refCap: 30, rareDf: 4, nearCap: 0 },
};

// words that never carry identity (scene-heading wording, articles, owner words)
const STOP = new Set(['the', 'a', 'an', 'of', 'and', 'int', 'ext', 'i', 'e', 'day', 'night', 'continuous', 'later', 'morning', 'evening',
  'afternoon', 'dusk', 'dawn', 'v', 'o', 's', 'cont', 'd', 'his', 'her', 'their', 'my', 'your', 'our', 'its', 'this', 'that', 'some']);
/** Lower-case words of a name, possessive 's dropped, stop words and words shorter than `min` left out. */
export const defaultTokens = (name, min = 3) => String(name ?? '').normalize('NFKC').toLowerCase().replace(/['’]s\b/g, '')
  .replace(/\([^)]*\)/g, ' ').split(/[^\p{L}\p{N}]+/u).filter(w => w.length >= min && !STOP.has(w));
/** The head word of a name: its last content word, a plain plural 's' dropped ('beer taps' -> 'tap', 'JULIE'S HOUSE / BEDROOM' -> 'bedroom'). */
export const headWord = name => {
  const w = defaultTokens(name).at(-1) ?? '';
  return w.length > 3 && w.endsWith('s') && !w.endsWith('ss') ? w.slice(0, -1) : w;
};

const firstOf = n => n?.idx?.[0] ?? Infinity;

/**
 * Parts for one Round 1 row. nodes: the listed nodes in the order the call shows them (smallest first for places).
 * opts: {isAnchor(node) -> bool, max, anchorCap, refCap, head(name)}.
 * Returns {parts: [{own: node[], refs: node[]}], stats}. Own nodes keep the input order; references come in story order.
 */
export function planPools(g, nodes, opts = {}) {
  const list = (nodes ?? []).map(n => (typeof n === 'string' ? g.nodes.get(n) : n)).filter(Boolean);
  const max = Math.max(1, Math.floor(Number(opts.max ?? BLOCK_MAX)) || BLOCK_MAX);
  const anchorCap = Math.max(0, Math.floor(Number(opts.anchorCap ?? ANCHOR_CAP)) || 0);
  const refCap = Math.max(0, Math.floor(Number(opts.refCap ?? REF_CAP)) || 0);
  const head = opts.head ?? headWord;
  const posOf = new Map(list.map((n, i) => [n.id, i]));
  const story = [...list].sort((a, b) => firstOf(a) - firstOf(b) || posOf.get(a.id) - posOf.get(b.id));
  const anchors = opts.isAnchor ? story.filter(n => opts.isAnchor(n)) : [];
  const global = anchors.length <= anchorCap ? anchors : [];
  const byHead = new Map();
  for (const n of story) { const h = head(n.name); if (!h) continue; if (!byHead.has(h)) byHead.set(h, []); byHead.get(h).push(n); }
  const rareDf = Math.max(1, Math.floor(Number(opts.rareDf ?? RARE_DF)) || RARE_DF);
  const nearCap = Math.max(0, Math.floor(Number(opts.nearCap ?? 0)) || 0);
  const near = Math.max(0, Math.floor(Number(opts.near ?? NEARBY_NEAR)) || 0);
  const byWord = new Map();
  for (const n of story) for (const t of new Set(defaultTokens(n.name))) { if (!byWord.has(t)) byWord.set(t, []); byWord.get(t).push(n); }

  const parts = [];
  // even parts: 124 nodes at max 30 are 5 parts of 24-25, not four of 30 and one of 4
  const k = Math.ceil(story.length / max);
  for (let p = 0; p < k; p++) {
    const own = story.slice(Math.round((p * story.length) / k), Math.round(((p + 1) * story.length) / k)).sort((a, b) => posOf.get(a.id) - posOf.get(b.id));
    const mine = new Set(own.map(n => n.id));
    const refs = new Map();
    for (const a of global) if (!mine.has(a.id)) refs.set(a.id, a);
    // partners: the same head word, or a rare word anywhere in the name ('1930s', 'jazz'); the rarest shared word first
    const partners = [];
    for (const n of own) {
      for (const p of byHead.get(head(n.name)) ?? []) if (!mine.has(p.id) && !refs.has(p.id)) partners.push({ p, df: byHead.get(head(n.name)).length });
      for (const t of new Set(defaultTokens(n.name))) {
        const hs = byWord.get(t) ?? [];
        if (hs.length <= rareDf) for (const p of hs) if (!mine.has(p.id) && !refs.has(p.id)) partners.push({ p, df: hs.length });
      }
    }
    partners.sort((x, y) => x.df - y.df || firstOf(x.p) - firstOf(y.p));
    let added = 0;
    for (const { p } of partners) { if (added >= refCap) break; if (!refs.has(p.id)) { refs.set(p.id, p); added++; } }
    // nearby (places): nodes present at an own node's moments (+/- near), the possible containers of a part ('sink' -> 'kitchen')
    if (nearCap > 0) {
      const span = new Set();
      for (const n of own) for (const i of n.idx ?? []) for (let k = i - near; k <= i + near; k++) span.add(k);
      const hits = [];
      for (const p of story) { if (mine.has(p.id) || refs.has(p.id)) continue; let k = 0; for (const i of p.idx ?? []) if (span.has(i)) k++; if (k) hits.push({ p, k }); }
      hits.sort((x, y) => y.k - x.k || firstOf(x.p) - firstOf(y.p));
      for (const { p } of hits.slice(0, nearCap)) refs.set(p.id, p);
    }
    parts.push({ own, refs: [...refs.values()].sort((a, b) => firstOf(a) - firstOf(b)) });
  }
  return {
    parts,
    stats: {
      nodes: list.length, parts: parts.length, max, anchors: anchors.length, anchors_in_every_part: global.length,
      own_sizes: parts.map(p => p.own.length), ref_sizes: parts.map(p => p.refs.length),
    },
  };
}

/**
 * Join the groups of all parts: groups that share a member become one group (a reference node grouped in two parts).
 * groups: [{canonical, members, evidence?}]. pick(names) -> the surviving name. Returns [{canonical, members, evidence}].
 */
export function joinGroups(groups, pick = names => names[0]) {
  const parent = new Map();
  const find = x => { if (!parent.has(x)) parent.set(x, x); while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); } return x; };
  for (const gr of groups ?? []) for (let i = 1; i < (gr.members?.length ?? 0); i++) { const a = find(gr.members[0]), b = find(gr.members[i]); if (a !== b) parent.set(b, a); }
  const out = new Map();
  for (const gr of groups ?? []) {
    if (!gr.members?.length) continue;
    const r = find(gr.members[0]);
    if (!out.has(r)) out.set(r, { names: [], members: [], evidence: [] });
    const o = out.get(r);
    o.names.push(gr.canonical);
    for (const m of gr.members) if (!o.members.includes(m)) o.members.push(m);
    for (const e of [gr.evidence ?? []].flat()) if (e && !o.evidence.includes(e)) o.evidence.push(e);
  }
  return [...out.values()].filter(o => o.members.length >= 2).map(o => ({ canonical: pick(o.names, o.members), members: o.members, evidence: o.evidence }));
}

const oneLine = s => String(s ?? '').replace(/\r?\n/g, ' ');

/** The text after a part's own list: which part it is, and its reference nodes (id | name). */
export function partNote(kind, i, total, refs = []) {
  const one = kind === 'locations' ? 'place' : kind === 'props' ? 'object' : 'node';
  const lines = [`PART ${i + 1} OF ${total}: the list above is this part's own ${kind}. Decide every group and parent for these nodes.`];
  if (refs.length) {
    lines.push(`REFERENCE ${kind.toUpperCase()} (${refs.length}, decided in other parts): an own node may be the same ${one} as one of these, or sit inside one of them.`
      + ' Put a reference id in a group or use it as a parent only when the evidence shows it; never group two reference nodes with each other, and give no parent for a reference node.');
    for (const n of refs) lines.push(`${n.id} | ${oneLine(n.name)}`);
  }
  return lines.join('\n');
}
