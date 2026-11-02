// SAME AS - one identity, one record for media. A node whose semantic relations say same_as another node of its kind is that
// node (semantics.mjs: nothing is retired or changed). The graph keeps both; the media reads (required media, board inputs,
// location slices) fold each group into its canonical so a note written on one member reaches the frames that point at
// another, and one place is never billed twice. Read only: rows are copied, never written back.

const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string');
const empty = v => v == null || v === '' || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length);
const targetOf = n => (Array.isArray(n?.fields?._semantic_relations) ? n.fields._semantic_relations : []).find(r => r?.relation === 'same_as' && typeof r.target === 'string')?.target ?? null;

const TITLE_TOKENS = new Set(['mr', 'mrs', 'ms', 'miss', 'dr', 'prof', 'capt', 'captain', 'detective', 'officer', 'sgt', 'lt']);
const NON_SURNAME_TOKENS = new Set([
  'alias', 'young', 'younger', 'old', 'older', 'elder', 'child', 'kid', 'teen', 'teenager', 'adult',
  'baby', 'infant', 'past', 'future', 'present', 'ghost', 'spirit', 'clone', 'double', 'copy', 'voice', 'narrator', 'vo', 'os',
]);
const charTokens = n => {
  const raw = typeof n?.name === 'string' && n.name.trim()
    ? n.name.trim()
    : String(n?.id ?? '').replace(/^(?:character|person|cast)_/i, '');
  const toks = raw.toLowerCase().replace(/[^a-z0-9\s_-]+/g, ' ').split(/[\s_-]+/).filter(Boolean);
  while (toks.length > 1 && TITLE_TOKENS.has(toks[0])) toks.shift();
  return toks;
};

const isVariantOrDerived = n => Boolean(
  n?.fields?.identity_of ||
  (Array.isArray(n?.fields?.born_from) && n.fields.born_from.length) ||
  (typeof n?.fields?.born_from === 'string' && n.fields.born_from)
);

const implicitCharTarget = (n, charNodes) => {
  if (n?.kind !== 'characters' || isVariantOrDerived(n) || targetOf(n)) return null;
  const toks = charTokens(n);
  if (toks.length !== 1) return null;
  const first = toks[0];
  const matches = charNodes.filter(m => m.id !== n.id && !isVariantOrDerived(m) && charTokens(m)[0] === first);
  if (matches.length !== 1) return null;
  const full = matches[0];
  const fullToks = charTokens(full);
  if (fullToks.length < 2 || fullToks.slice(1).some(t => NON_SURNAME_TOKENS.has(t))) return null;
  return targetOf(full) !== n.id ? full.id : null;
};

/** id -> canonical id: follows same_as to a node of the same kind, up to a loop or a missing node. Ids with no group map to themselves. */
export function sameAsCanon(nodes, edges = []) {
  const byId = new Map(nodes.map(n => [n.id, n]));
  const charNodes = nodes.filter(n => n?.kind === 'characters');
  const bornParent = new Map();
  for (const e of edges || []) {
    if (e?.edge_type !== 'born_from') continue;
    const childId = e.child_id ?? e.from_id;
    const parentId = e.parent_id ?? e.to_id;
    const child = byId.get(childId);
    const par = byId.get(parentId);
    if (!child || !par || child.kind !== 'characters' || par.kind !== 'characters') continue;
    if (child.fields?.identity_of) continue;
    bornParent.set(child.id, par.id);
  }
  const fieldBornParent = n => {
    if (n?.kind !== 'characters' || n.fields?.identity_of) return null;
    const bf = asIds(n.fields?.born_from)[0];
    return bf && byId.get(bf)?.kind === 'characters' ? bf : null;
  };
  const nextOf = n => targetOf(n) ?? bornParent.get(n?.id) ?? fieldBornParent(n) ?? implicitCharTarget(n, charNodes);
  const canon = new Map();
  for (const n of nodes) {
    const path = [n.id];
    let next = nextOf(n);
    for (; next && !path.includes(next) && byId.get(next)?.kind === n.kind; next = nextOf(byId.get(next))) path.push(next);
    // a loop folds into its smallest id, whichever member the walk started from
    canon.set(n.id, next && path.includes(next) ? path.slice(path.indexOf(next)).sort()[0] : path.at(-1));
  }
  return id => (id && canon.get(id)) || id;
}

/**
 * The graph as the media reads see it: one node per same_as group, the canonical's own values first and its members' filling
 * what it leaves empty (description, each field), time points and media joined. Ids inside fields (parent, of_node, worn_by,
 * identity_of) and on time points (location, cast, props) point at canonicals. A parent that folds into the node itself is dropped.
 */
export function foldSameAs(nodes, timePoints = [], edges = []) {
  const canonOf = sameAsCanon(nodes, edges);
  const groups = new Map();
  for (const n of nodes) { const c = canonOf(n.id); if (!groups.has(c)) groups.set(c, []); groups.get(c).push(n); }
  const mapIds = v => (Array.isArray(v) ? [...new Set(v.map(x => (typeof x === 'string' ? canonOf(x) : x)))] : typeof v === 'string' ? canonOf(v) : v);
  const folded = [];
  for (const [id, members] of groups) {
    const head = members.find(n => n.id === id);
    const rest = members.filter(n => n !== head);
    const row = { ...head, fields: { ...(head.fields || {}) } };
    for (const m of rest) {
      if (empty(row.description) && !empty(m.description)) row.description = m.description;
      for (const [k, v] of Object.entries(m.fields || {})) {
        if (k === '_semantic_relations') continue;
        if (empty(row.fields[k]) && !empty(v)) row.fields[k] = v;
        else if (k === 'sheet' && row.fields.sheet === 'skip' && !empty(v) && v !== 'skip') row.fields.sheet = v;
      }
    }
    for (const k of ['parent', 'of_node', 'worn_by', 'identity_of']) if (row.fields[k] !== undefined) row.fields[k] = mapIds(row.fields[k]);
    if (row.fields.parent === id) delete row.fields.parent;
    if (rest.length) {
      row.time_points = [...new Set(members.flatMap(n => n.time_points || []))];
      row.media = members.flatMap(n => n.media || []);
      row.same_as_members = rest.map(n => n.id);
      const memberNames = rest.map(n => (typeof n.name === 'string' ? n.name.trim() : '')).filter(nm => nm && nm !== row.name);
      if (memberNames.length) row.folded_names = [...new Set(memberNames)];
    }
    folded.push(row);
  }
  const tps = timePoints.map(t => ({ ...t, location: t.location ? canonOf(t.location) : t.location ?? null, cast: mapIds(asIds(t.cast)), props: mapIds(asIds(t.props)) }));
  return { nodes: folded, timePoints: tps, canonOf };
}

function escapeRegExp(str) {
  return String(str).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export function buildParentAliasMap(nodes = [], edges = []) {
  const { nodes: folded } = foldSameAs(nodes, [], edges);
  const chars = folded.filter(n => n?.kind === 'characters' && n?.name);
  const aliasToParent = new Map();

  for (const c of chars) {
    const parentName = String(c.name).trim();
    for (const alias of c.folded_names || []) {
      const trimmed = String(alias || '').trim();
      if (trimmed && trimmed.toLowerCase() !== parentName.toLowerCase()) {
        aliasToParent.set(trimmed.toLowerCase(), { alias: trimmed, parentName });
      }
    }
    const also = c.fields?.also_known_as;
    const alsoList = Array.isArray(also) ? also : typeof also === 'string' ? [also] : [];
    for (const alias of alsoList) {
      const trimmed = String(alias || '').trim();
      if (trimmed && trimmed.toLowerCase() !== parentName.toLowerCase()) {
        aliasToParent.set(trimmed.toLowerCase(), { alias: trimmed, parentName });
      }
    }
  }

  const tokenCounts = new Map();
  const honorifics = new Set(['mr', 'mrs', 'ms', 'miss', 'dr', 'prof', 'madame', 'madam', 'sir', 'lady', 'lord', 'captain', 'detective', 'officer', 'agent', 'uncle', 'aunt']);
  for (const c of chars) {
    const parentName = String(c.name).trim();
    const parts = parentName.split(/\s+/).filter(Boolean);
    if (parts.length < 2) continue;
    const first = parts[0].replace(/[.,]/g, '');
    const last = parts[parts.length - 1].replace(/[.,]/g, '');
    const candidates = [];
    if (first.length >= 2 && !honorifics.has(first.toLowerCase())) candidates.push(first);
    if (last.length >= 2 && last.toLowerCase() !== first.toLowerCase()) candidates.push(last);
    for (const tok of candidates) {
      const key = tok.toLowerCase();
      const list = tokenCounts.get(key) || [];
      list.push({ alias: tok, parentName });
      tokenCounts.set(key, list);
    }
  }
  for (const [key, list] of tokenCounts.entries()) {
    if (list.length === 1 && !aliasToParent.has(key)) {
      aliasToParent.set(key, list[0]);
    }
  }

  return aliasToParent;
}

/**
 * Rule 2 & Rule 3:
 * - Swaps child/short-name mentions for the canonical parent character name in
 *   unquoted narrative/action text sent to a model.
 * - Never alters text inside double quotes ("..." or “...”) so dialogue stays
 *   word for word.
 */
export function swapMentionsToParent(text, nodes = [], edges = []) {
  if (!text || typeof text !== 'string') return text;
  const aliasMap = buildParentAliasMap(nodes, edges);
  if (!aliasMap.size) return text;

  const entries = Array.from(aliasMap.values()).sort((a, b) => b.alias.length - a.alias.length);
  const parts = text.split(/("[^"]*"|“[^”]*”)/g);
  return parts
    .map((segment, idx) => {
      if (idx % 2 === 1) return segment;
      let out = segment;
      for (const { alias, parentName } of entries) {
        const pParts = parentName.split(/\s+/).filter(Boolean);
        const firstIdx = pParts.findIndex(p => p.replace(/[.,]/g, '').toLowerCase() === alias.toLowerCase());
        const beforeParts = firstIdx > 0 ? pParts.slice(0, firstIdx) : [];
        const afterParts = firstIdx >= 0 ? pParts.slice(firstIdx + 1) : [];
        const negLookbehind = beforeParts.length
          ? `(?<!\\b${beforeParts.map(escapeRegExp).join('\\s+')}\\s+)`
          : '';
        const negLookahead = afterParts.length
          ? `(?!\\s+${afterParts.map(escapeRegExp).join('\\s+')}\\b)`
          : '';
        const re = new RegExp(
          `${negLookbehind}\\b(${escapeRegExp(alias)})('s|’s)?\\b${negLookahead}`,
          'gi'
        );
        out = out.replace(re, (_m, _word, poss) => `${parentName}${poss || ''}`);
      }
      return out;
    })
    .join('');
}

export function canonicalSpeakerName(speaker, nodes = [], edges = []) {
  if (!speaker || typeof speaker !== 'string') return speaker;
  const raw = speaker.trim();
  const suffixMatch = raw.match(/(\s*\((?:V\.O\.|O\.S\.|O\.C\.|CONT'D|off|voiceover)[^)]*\)\s*)$/i);
  const suffix = suffixMatch ? suffixMatch[1] : '';
  const base = suffix ? raw.slice(0, raw.length - suffix.length).trim() : raw;
  const aliasMap = buildParentAliasMap(nodes, edges);
  const hit = aliasMap.get(base.toLowerCase());
  if (hit) return `${hit.parentName}${suffix}`;
  const { nodes: folded } = foldSameAs(nodes, [], edges);
  const exact = folded.find(
    n => n?.kind === 'characters' && String(n.name || '').trim().toLowerCase() === base.toLowerCase()
  );
  if (exact) return `${String(exact.name).trim()}${suffix}`;
  return speaker;
}
