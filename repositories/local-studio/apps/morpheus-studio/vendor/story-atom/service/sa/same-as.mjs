import { mentionClass } from '../../pregraph/skill/mentions.mjs';
// SAME AS - one identity, one record for media. A node whose semantic relations say same_as another node of its kind is that
// node (semantics.mjs: nothing is retired or changed). The graph keeps both; the media reads (required media, board inputs,
// location slices) fold each group into its canonical so a note written on one member reaches the frames that point at
// another, and one place is never billed twice. Read only: rows are copied, never written back.

const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string');
const empty = v => v == null || v === '' || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length);
const targetOf = n => (Array.isArray(n?.fields?._semantic_relations) ? n.fields._semantic_relations : []).find(r => r?.relation === 'same_as' && typeof r.target === 'string')?.target ?? null;

const TITLE_TOKENS = new Set([
  'mr', 'mrs', 'ms', 'miss', 'mx', 'dr', 'doctor', 'prof', 'professor',
  'capt', 'captain', 'commander', 'cmdr', 'general', 'gen', 'major', 'colonel', 'col', 'admiral',
  'detective', 'det', 'officer', 'ofc', 'sgt', 'sergeant', 'lt', 'lieutenant', 'chief',
  'sir', 'madam', 'madame', 'lady', 'lord', 'king', 'queen', 'prince', 'princess', 'uncle', 'aunt',
]);
const DETERMINER_OR_QUANTIFIER_START = new Set([
  'the', 'a', 'an', 'her', 'his', 'their', 'my', 'our', 'your', 'its', 'this', 'that', 'these', 'those',
  'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten',
  'several', 'many', 'some', 'both', 'all', 'few', 'other', 'another', 'every', 'each',
]);
const PREPOSITION_WORDS = new Set([
  'from', 'of', 'in', 'at', 'with', 'by', 'on', 'under', 'near', 'without', 'for', 'to', 'into', 'onto', 'across', 'behind', 'beside',
]);
const ROLE_WORDS = new Set([
  'stylist', 'barber', 'hairdresser', 'driver', 'drivers', 'door', 'holder', 'door-holder', 'officer', 'officers',
  'cop', 'cops', 'guard', 'guards', 'soldier', 'soldiers', 'waiter', 'waitress', 'bartender', 'server', 'clerk', 'cashier',
  'doctor', 'nurse', 'patron', 'patrons', 'customer', 'customers', 'stranger', 'strangers',
  'man', 'men', 'woman', 'women', 'boy', 'boys', 'girl', 'girls', 'guy', 'guys', 'person', 'people', 'gentleman',
  'bouncer', 'host', 'hostess', 'courier', 'messenger', 'neighbor', 'neighbors', 'neighbour', 'neighbours',
  'mother', 'father', 'mom', 'dad', 'parent', 'parents', 'sister', 'brother', 'son', 'daughter', 'grandmother', 'grandfather', 'wife', 'husband',
  'child', 'children', 'kid', 'kids', 'baby', 'elder', 'elders', 'crowd', 'crowds',
  'dancer', 'dancers', 'musician', 'musicians', 'cook', 'cooks', 'baker', 'bakers', 'worker', 'workers',
  'hunter', 'hunters', 'companion', 'companions', 'drummer', 'drummers', 'carpenter', 'carpenters',
  'shopkeeper', 'shopkeepers', 'organizer', 'organizers', 'seamstress', 'singer', 'singers',
  'villager', 'villagers', 'family', 'families', 'couple', 'couples', 'guest', 'guests',
  'creature', 'creatures', 'bird', 'birds', 'animal', 'animals',
  // Julie review (2026-11-02): role labels that were read as lead cast
  'staff', 'vendor', 'vendors', 'assistant', 'assistants', 'salesperson', 'salespeople', 'teen', 'teens', 'teenager', 'teenagers',
  'photographer', 'photographers', 'model', 'models', 'attendant', 'attendants',
]);
const MODIFIER_WORDS = new Set([
  'male', 'female', 'adult', 'adults', 'young', 'old', 'older', 'elder', 'tall', 'short', 'tiny', 'winged', 'long', 'tailed', 'long-tailed',
  'first', 'second', 'third', 'bridge', 'festival', 'high', 'forest', '1', '2', '3',
]);
const PRONOUN_WORDS = new Set(['he', 'she', 'they', 'him', 'her', 'them', 'his', 'their', 'it', 'i', 'me', 'we', 'us', 'you']);

const rawNameTokens = n => {
  const raw = typeof n?.name === 'string' && n.name.trim()
    ? n.name.trim()
    : String(n?.id ?? '').replace(/^(?:character|person|cast)_/i, '');
  return raw
    .toLowerCase()
    .replace(/\([^)]*\)/g, ' ')
    .replace(/(?:'s|’s)\b/g, ' ')
    .replace(/[^a-z0-9\s_-]+/g, ' ')
    .split(/[\s_-]+/)
    .filter(Boolean);
};

export function isRoleOrMentionLabel(nameOrNode) {
  const raw = typeof nameOrNode === 'string' ? nameOrNode : (nameOrNode?.name ?? '');
  const trimmed = String(raw || '').trim();
  if (!trimmed) return false;
  if (/(?:'s|’s)\b/i.test(trimmed)) return true;
  const words = trimmed.toLowerCase().replace(/[^a-z0-9\s-]+/g, ' ').split(/\s+/).filter(Boolean);
  if (!words.length) return false;
  if (DETERMINER_OR_QUANTIFIER_START.has(words[0]) || PRONOUN_WORDS.has(words[0])) return true;
  if (words.some(w => PREPOSITION_WORDS.has(w))) return true;
  if (words.every(w => ROLE_WORDS.has(w) || MODIFIER_WORDS.has(w))) return true;
  const lastWord = words[words.length - 1];
  if (ROLE_WORDS.has(lastWord) && !TITLE_TOKENS.has(words[0])) return true;
  if (/^(?:door[- ]holder|driver|male officer|female officer|the stylist|bridge worker)$/i.test(trimmed)) return true;
  return false;
}

const isMixedCaseName = name => {
  const s = String(name ?? '').trim();
  return /[A-Z]/.test(s) && /[a-z]/.test(s);
};

/**
 * id -> canonical id: follows STORED same_as relations to a node of the same kind, up to a loop or a missing node. Ids with no group
 * map to themselves. WP1 (spec 2026-11-09): nothing else folds identity on a read. Name heuristics, character-to-character born_from
 * and the born_from field no longer fold; a project written before this keeps its folds through the one-off migration
 * (migrations/same-as-heuristic.mjs), which stores each as same_as with basis: migrated_heuristic. `edges` is kept for callers.
 */
export function sameAsCanon(nodes, edges = []) {
  const byId = new Map(nodes.map(n => [n.id, n]));
  const nextOf = n => targetOf(n);
  const order = new Map(nodes.map((n, i) => [n.id, i]));
  const canon = new Map();
  for (const n of nodes) {
    const path = [n.id];
    let next = nextOf(n);
    for (; next && !path.includes(next) && byId.get(next)?.kind === n.kind; next = nextOf(byId.get(next))) path.push(next);
    // a loop folds into its earliest-listed member (or Mixed-Case when tokens are identical)
    if (next && path.includes(next)) {
      const cycleIds = path.slice(path.indexOf(next));
      const sameTokens = new Set(cycleIds.map(id => rawNameTokens(byId.get(id)).join(' '))).size === 1;
      cycleIds.sort((a, b) => {
        if (sameTokens) {
          const na = byId.get(a), nb = byId.get(b);
          const am = isMixedCaseName(na?.name) ? 0 : 1;
          const bm = isMixedCaseName(nb?.name) ? 0 : 1;
          if (am !== bm) return am - bm;
        }
        return (order.get(a) ?? 0) - (order.get(b) ?? 0) || String(a).localeCompare(String(b));
      });
      canon.set(n.id, cycleIds[0]);
    } else {
      canon.set(n.id, path.at(-1));
    }
  }
  return id => (id && canon.get(id)) || id;
}

/**
 * Returns synthetic `born_from` / `same_as` parent edges for all folded aliases that didn't already have an explicit `sa_edges` row,
 * so parent-link counts on `readGraph` and `graphReadback` reflect every folded alias (`parent-link count > 0` per folded alias).
 */
export function foldedParentEdges(nodes = [], edges = []) {
  const canonOf = sameAsCanon(nodes, edges);
  const existing = new Set((edges || []).map(e => `${e.child_id ?? e.from_id}|${e.parent_id ?? e.to_id}`));
  const extra = [];
  for (const n of nodes) {
    if (!n?.id) continue;
    const target = canonOf(n.id);
    if (target && target !== n.id && !existing.has(`${n.id}|${target}`)) {
      existing.add(`${n.id}|${target}`);
      extra.push({
        child_id: n.id,
        parent_id: target,
        parent_kind: n.kind,
        edge_type: 'born_from',
        relation: n.kind === 'characters' ? 'born_from' : 'same_as',
        status: 'confirmed',
      });
    }
  }
  return extra;
}

// Two places can each end up inside the other once a member lends its parent, and then neither is a place and neither gets pictures.
// The parent a member lent gives way first; a loop of the nodes' own parents stops at the earliest listed.
function breakParentLoops(rows, lent) {
  const byId = new Map(rows.map(r => [r.id, r]));
  for (const row of rows) {
    const path = [];
    let at = row;
    while (at?.fields?.parent && !path.includes(at)) { path.push(at); at = byId.get(at.fields.parent); }
    if (!path.includes(at)) continue;
    const loop = path.slice(path.indexOf(at));
    delete (loop.find(r => lent.has(r.id)) ?? rows.find(r => loop.includes(r))).fields.parent;
  }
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
  const folded = [], lent = new Set();
  for (const [id, members] of groups) {
    const head = members.find(n => n.id === id) ?? members[0];
    const rest = members.filter(n => n !== head);
    const row = { ...head, fields: { ...(head.fields || {}) } };
    // Prefer Mixed-Case canonical name when head had ALL-CAPS name and a member has Mixed-Case
    if (!isMixedCaseName(row.name)) {
      const mixedMember = rest.find(m => isMixedCaseName(m.name) && rawNameTokens(m).join(' ') === rawNameTokens(row).join(' '));
      if (mixedMember) row.name = mixedMember.name.trim();
    }
    for (const m of rest) {
      if (empty(row.description) && !empty(m.description)) row.description = m.description;
      for (const [k, v] of Object.entries(m.fields || {})) {
        if (k === '_semantic_relations') continue;
        // A vague word for a place ("room", "the bar") was used somewhere; where it was used says nothing of where the place sits.
        if (k === 'parent' && row.kind === 'locations' && m.name && mentionClass(m.name)) continue;
        if (empty(row.fields[k]) && !empty(v)) row.fields[k] = v;
        else if (k === 'sheet' && row.fields.sheet === 'skip' && !empty(v) && v !== 'skip') row.fields.sheet = v;
      }
    }
    for (const k of ['parent', 'of_node', 'worn_by', 'identity_of', 'persona_of']) if (row.fields[k] !== undefined) row.fields[k] = mapIds(row.fields[k]);
    if (row.fields.parent === id) delete row.fields.parent;
    if (row.fields.parent !== undefined && empty(head.fields?.parent)) lent.add(id);
    if (rest.length) {
      const bornEdgeChildIds = new Set(
        (edges || [])
          .filter(e => (!e?.edge_type || e.edge_type === 'born_from') && (!e?.relation || e.relation === 'born_from'))
          .map(e => e.child_id ?? e.from_id)
      );
      row.time_points = [...new Set(members.flatMap(n => n.time_points || []))];
      row.media = [head, ...rest.filter(n => !bornEdgeChildIds.has(n.id) || Boolean(targetOf(n)))].flatMap(n => n.media || []);
      row.same_as_members = rest.map(n => n.id);
      const isNamedCharHead = row.kind === 'characters' && !isRoleOrMentionLabel(row);
      const memberNames = rest
        .map(n => (typeof n.name === 'string' ? n.name.trim() : ''))
        .filter(nm => nm && nm !== row.name && (!isNamedCharHead || !isRoleOrMentionLabel(nm)));
      if (memberNames.length) row.folded_names = [...new Set(memberNames)];
    }
    folded.push(row);
  }
  breakParentLoops(folded, lent);
  const tps = timePoints.map(t => ({ ...t, location: t.location ? canonOf(t.location) : t.location ?? null, cast: mapIds(asIds(t.cast)), props: mapIds(asIds(t.props)) }));
  return { nodes: folded, timePoints: tps, canonOf };
}

/**
 * A speaker cue as the graph names it. Only an exact (case-insensitive) node name counts, and only a STORED same_as moves it to its
 * canonical's name; a first name, surname, title or role word is never swapped for another person's name (WP1). A suffix such as
 * (V.O.) is kept. Anything else is returned as written.
 */
export function canonicalSpeakerName(speaker, nodes = [], edges = []) {
  if (!speaker || typeof speaker !== 'string') return speaker;
  const raw = speaker.trim();
  const suffixMatch = raw.match(/(\s*\((?:V\.O\.|O\.S\.|O\.C\.|CONT'D|off|voiceover)[^)]*\)\s*)$/i);
  const suffix = suffixMatch ? suffixMatch[1] : '';
  const base = suffix ? raw.slice(0, raw.length - suffix.length).trim() : raw;
  const chars = nodes.filter(n => n?.kind === 'characters' && !n.fields?._retired && String(n.name || '').trim().toLowerCase() === base.toLowerCase());
  if (chars.length !== 1) return speaker;
  const canonOf = sameAsCanon(nodes, edges);
  const head = nodes.find(n => n.id === canonOf(chars[0].id)) ?? chars[0];
  return `${String(head.name).trim()}${suffix}`;
}

/**
 * WP1: who plays this on-screen identity. Read from the stored persona_of relation (physical, revealed_at) or, failing that,
 * fields.persona_of. Ids go through canonOf (stored same_as only). Null when the node is not a persona of another character.
 */
export function personaOf(node, canonOf = x => x) {
  if (!node || node.kind !== 'characters') return null;
  const rel = (Array.isArray(node.fields?._semantic_relations) ? node.fields._semantic_relations : []).find(r => r?.relation === 'persona_of' && typeof r.target === 'string');
  const target = rel?.target ?? (typeof node.fields?.persona_of === 'string' && node.fields.persona_of ? node.fields.persona_of : null);
  if (!target) return null;
  const performer = canonOf(target);
  if (!performer || performer === canonOf(node.id)) return null;
  return { performer, physical: rel?.physical ?? null, revealed_at: rel?.revealed_at ?? null };
}
