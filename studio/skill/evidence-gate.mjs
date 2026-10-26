// EXP-019 (EXP-014 into main, on top of the EXP-004 code merges): a pre-binding evidence gate. Pure functions, no I/O.
// A pair of nodes of one kind is SOURCE-PROVEN when the source text itself writes them as one entity AND both names are unique among
// that kind's nodes. A code merge whose members are all joined by source-proven pairs skips the merge-check call; every other merge
// still goes to the agents exactly as before. New source-proven pairs that no name rule found are added as merges, so their members
// also leave the row list. Nothing ambiguous is ever merged here: a shared name, two claimants or no explicit syntax -> the agents.
//   E1 alias      - 'A (B)' or 'B (A)', word-bounded (EXP-014 as frozen).                                   mode '014' and 'wide'
//   E2 naming     - 'A, called B', 'A known as B', 'A, nicknamed B', 'A a.k.a. B' (either order).          mode 'wide'
//   E3 apposition - 'A, the B,' / 'A, her B.' where B is a role written with an article or possessive,
//                   never inside a list ('A, the B, and C').                                                 mode 'wide'
//   E4 heading    - a place named in a scene heading ('INT. A - NIGHT') and 'the <head word of A>' in that
//                   time point or the next one, when no other place in the story ends in that word.         mode 'wide', places only
// The rules were fixed before the EXP-019 sample story was read; no story words are in them.

const ROLE_LEAD = '(?:the|a|an|his|her|their|its|our|my|your)';
const norm = s => String(s ?? '').normalize('NFKC').replace(/[‘’]/g, "'").replace(/\s+/g, ' ').trim().toLowerCase();
const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
// word-bounded: no letter or digit right before or after the phrase
const bounded = body => new RegExp(`(?<![\\p{L}\\p{N}])${body}(?![\\p{L}\\p{N}])`, 'u');

export const GATE_MODES = ['014', 'wide'];
export const gateMode = v => (v === '1' || v === 'true' || v === '014' ? '014' : v === 'wide' ? 'wide' : null);

/** E1: 'A (B)' or 'B (A)' in text (both lower-cased, spaces collapsed). */
export const aliasIn = (t, x, y) => bounded(`${esc(x)} \\(${esc(y)}\\)`).test(t) || bounded(`${esc(y)} \\(${esc(x)}\\)`).test(t);

/** E2: a naming phrase between the two names, either order. */
export function namingIn(t, x, y) {
  const verb = ',? (?:also )?(?:called|known as|named|nicknamed|a\\.?k\\.?a\\.?),? ';
  return bounded(`${esc(x)}${verb}${esc(y)}`).test(t) || bounded(`${esc(y)}${verb}${esc(x)}`).test(t);
}

/** E3: 'A, the B,' where the role side starts with an article or possessive; a following 'and' / 'or' is a list, not an apposition. */
export function appositionIn(t, x, y) {
  const one = (name, role) => new RegExp(`^${ROLE_LEAD} `).test(role)
    && bounded(`${esc(name)}, ${esc(role)}(?=[,.;:!?]|$)(?!, (?:and|or) )`).test(t);
  return one(x, y) || one(y, x);
}

/** E4: the scene heading of time point text t names place x; y is 'the <last word of x>'. */
export function headingIn(t, x, y) {
  const head = x.split(' ').at(-1);
  if (!head || y !== `the ${head}`) return false;
  return new RegExp(`(?:^|[.!?] )(?:int|ext|int\\.?/ext|i/e)\\.? ${esc(x)}(?= ?[-–—.,]|$)`, 'u').test(t);
}

/**
 * Source-proven pairs among one kind's nodes. nodes: [{id, name, time_points}]. textOf(tpId) -> that time point's text.
 * Only time points where BOTH nodes appear are read (E4: the heading's time point and the next one). Names shared by two nodes
 * never pair. Returns [{a, b, rule, time_point, quote}].
 */
export function provenPairs(nodes, textOf, { mode = '014', kind = 'characters', nextTp = () => null } = {}) {
  if (!GATE_MODES.includes(mode)) return [];
  const wide = mode === 'wide';
  const named = nodes.map(n => ({ ...n, key: norm(n.name) })).filter(n => n.key);
  const count = new Map();
  for (const n of named) count.set(n.key, (count.get(n.key) ?? 0) + 1);
  const uniq = named.filter(n => count.get(n.key) === 1);
  // E4 needs the head word to belong to one NAMED place only ('the manor' itself is the mention, not a rival)
  const heads = new Map();
  for (const n of named) if (!new RegExp(`^${ROLE_LEAD} `).test(n.key)) { const h = n.key.split(' ').at(-1); heads.set(h, (heads.get(h) ?? 0) + 1); }
  const out = [];
  for (let i = 0; i < uniq.length; i++) for (let j = i + 1; j < uniq.length; j++) {
    const A = uniq[i], B = uniq[j];
    const shared = (A.time_points ?? []).filter(tp => (B.time_points ?? []).includes(tp));
    let hit = null;
    for (const tp of shared) {
      const t = norm(textOf(tp));
      const rule = aliasIn(t, A.key, B.key) ? 'E1 alias'
        : wide && namingIn(t, A.key, B.key) ? 'E2 naming'
        : wide && appositionIn(t, A.key, B.key) ? 'E3 apposition' : null;
      if (rule) { hit = { rule, time_point: tp, text: textOf(tp) }; break; }
    }
    if (!hit && wide && kind === 'locations') {
      for (const [big, small] of [[A, B], [B, A]]) {
        if (small.key !== `the ${big.key.split(' ').at(-1)}` || heads.get(big.key.split(' ').at(-1)) !== 1 || big.key.split(' ').length < 2) continue;
        for (const tp of big.time_points ?? []) {
          if (!headingIn(norm(textOf(tp)), big.key, small.key)) continue;
          const near = [tp, nextTp(tp)].filter(Boolean).find(x => (small.time_points ?? []).includes(x));
          if (near) { hit = { rule: 'E4 heading', time_point: near, text: `${textOf(tp)} ${near !== tp ? textOf(near) : ''}`.trim() }; break; }
        }
        if (hit) break;
      }
    }
    if (hit) out.push({ a: A.id, b: B.id, rule: hit.rule, time_point: hit.time_point, quote: quoteOf(hit.text, A.name, B.name) });
  }
  return out;
}

/** <= 30 words of text around the first of the two names, for the merge's evidence line. */
function quoteOf(text, a, b) {
  const words = String(text ?? '').replace(/\s+/g, ' ').trim().split(' ');
  const at = Math.max(0, words.findIndex(w => norm(w).includes(norm(a).split(' ')[0]) || norm(w).includes(norm(b).split(' ')[0])));
  const start = Math.max(0, at - 8);
  return (start ? '... ' : '') + words.slice(start, start + 30).join(' ') + (start + 30 < words.length ? ' ...' : '');
}

/**
 * Split joined code merges into AUTO (every member reachable from the others through source-proven pairs) and CHECK (the rest,
 * which go to the merge-check call unchanged). merges: [{members, rules, why}] (joinMerges shape). pairs: provenPairs output.
 */
export function gateMerges(merges, pairs) {
  const edges = new Map();
  for (const p of pairs) for (const [x, y] of [[p.a, p.b], [p.b, p.a]]) { if (!edges.has(x)) edges.set(x, []); edges.get(x).push({ to: y, p }); }
  const auto = [], check = [];
  for (const m of merges) {
    const inside = new Set(m.members), seen = new Set([m.members[0]]), stack = [m.members[0]], used = [];
    while (stack.length) for (const e of edges.get(stack.pop()) ?? []) if (inside.has(e.to) && !seen.has(e.to)) { seen.add(e.to); stack.push(e.to); used.push(e.p); }
    (seen.size === inside.size && inside.size > 1 ? auto : check).push(seen.size === inside.size ? { ...m, proof: used } : m);
  }
  return { auto, check };
}
