// MIGRATION (WP1, spec 2026-11-09): the read-time identity heuristics that same-as.mjs used to apply on every media read
// (implicitCharTarget: English title / role word lists; any character-to-character born_from; a character's born_from field)
// live here only. They are run ONCE per existing project to write the folds they produce as explicit same_as relations
// marked basis: migrated_heuristic, so behaviour stays the same and every fold is visible in reads and removable with unalias.
// Nothing here runs on a read path. Not run against any real store by this change: scripts/migrate-same-as-heuristic.mjs runs it.

const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string');
const empty = v => v == null || v === '' || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length);
const targetOf = n => (Array.isArray(n?.fields?._semantic_relations) ? n.fields._semantic_relations : []).find(r => r?.relation === 'same_as' && typeof r.target === 'string')?.target ?? null;

const TITLE_TOKENS = new Set([
  'mr', 'mrs', 'ms', 'miss', 'mx', 'dr', 'doctor', 'prof', 'professor',
  'capt', 'captain', 'commander', 'cmdr', 'general', 'gen', 'major', 'colonel', 'col', 'admiral',
  'detective', 'det', 'officer', 'ofc', 'sgt', 'sergeant', 'lt', 'lieutenant', 'chief',
  'sir', 'madam', 'madame', 'lady', 'lord', 'king', 'queen', 'prince', 'princess', 'uncle', 'aunt',
]);
const NON_SURNAME_TOKENS = new Set([
  'alias', 'young', 'younger', 'old', 'older', 'elder', 'child', 'kid', 'teen', 'teenager', 'adult',
  'baby', 'infant', 'past', 'future', 'present', 'ghost', 'spirit', 'clone', 'double', 'copy', 'voice', 'narrator', 'vo', 'os',
  's', 'mother', 'father', 'sister', 'brother', 'son', 'daughter', 'companion',
]);
const ARTICLES = new Set(['the', 'a', 'an']);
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
const FOLDABLE_OCCUPATION_ROLES = new Set(['stylist', 'barber', 'hairdresser', 'bartender']);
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

function isRoleOrMentionLabel(nameOrNode) {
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

const charTokens = n => {
  const toks = rawNameTokens(n);
  if (toks.length > 1 && DETERMINER_OR_QUANTIFIER_START.has(toks[0])) return toks;
  while (toks.length > 1 && TITLE_TOKENS.has(toks[0])) toks.shift();
  return toks;
};

const isVariantOrDerived = n => Boolean(
  n?.fields?.identity_of ||
  (Array.isArray(n?.fields?.born_from) && n.fields.born_from.length) ||
  (typeof n?.fields?.born_from === 'string' && n.fields.born_from)
);

const isMixedCaseName = name => {
  const s = String(name ?? '').trim();
  return /[A-Z]/.test(s) && /[a-z]/.test(s);
};

const isProperNameNode = n => {
  const name = String(n?.name ?? '').trim();
  if (!name || isRoleOrMentionLabel(name)) return false;
  const rawParts = name.replace(/\([^)]*\)/g, ' ').trim().split(/\s+/).filter(Boolean);
  if (!rawParts.length) return false;
  return rawParts.every(p => {
    const cleanP = p.replace(/^[.,]+|[.,]+$/g, '');
    if (!cleanP) return false;
    const lower = cleanP.toLowerCase();
    if (TITLE_TOKENS.has(lower)) return true;
    return /^[A-Z][a-zA-Z'-]*$/.test(cleanP) && !ROLE_WORDS.has(lower) && !MODIFIER_WORDS.has(lower) && !PREPOSITION_WORDS.has(lower) && !DETERMINER_OR_QUANTIFIER_START.has(lower);
  });
};

const refersToTarget = (n, byId) => {
  if (!isRoleOrMentionLabel(n)) return null;
  const rels = Array.isArray(n?.fields?._semantic_relations) ? n.fields._semantic_relations : [];
  const targets = [...new Set(
    rels
      .filter(r => r?.relation === 'refers_to' && typeof r.target === 'string' && byId.get(r.target)?.kind === n?.kind && !isRoleOrMentionLabel(byId.get(r.target)))
      .map(r => r.target)
  )];
  if (targets.length === 1 && targets[0] !== n.id) return targets[0];
  const possMatch = String(n?.name ?? '').trim().match(/^(.+?)[’']s\s+([a-z\s-]+)$/i);
  if (possMatch && typeof n?.fields?.notes === 'string') {
    const possWords = new Set(possMatch[1].toLowerCase().replace(/[^a-z0-9\s]+/g, ' ').split(/\s+/).filter(Boolean));
    const groupedIds = [...new Set(
      [...n.fields.notes.matchAll(/Binding grouped with [^\n(]*\(([a-z0-9_]+)\)/gi)]
        .map(m => m[1])
        .filter(tid => {
          const tNode = byId.get(tid);
          return tNode && tNode.kind === n.kind && !isRoleOrMentionLabel(tNode) && !rawNameTokens(tNode).some(w => possWords.has(w));
        })
    )];
    if (groupedIds.length === 1 && groupedIds[0] !== n.id) return groupedIds[0];
  }
  return null;
};

const implicitCharTarget = (n, charNodes, byId) => {
  if (n?.kind !== 'characters' || n?.fields?.identity_of || targetOf(n)) return null;
  const refTarget = refersToTarget(n, byId);
  if (refTarget) return refTarget;

  const rawToks = rawNameTokens(n);
  if (!rawToks.length) return null;

  // 1. Exact case-folded token match ("ROSA VEGA" -> "Rosa Vega"): prefer Mixed-Case node, else earlier id
  if (!isRoleOrMentionLabel(n)) {
    const rawKey = rawToks.join(' ');
    const exactSame = charNodes.filter(m => m.id !== n.id && !m.fields?.identity_of && !isRoleOrMentionLabel(m) && rawNameTokens(m).join(' ') === rawKey);
    if (exactSame.length > 0) {
      const pool = [n, ...exactSame].sort((a, b) => {
        const aMixed = isMixedCaseName(a.name) ? 0 : 1;
        const bMixed = isMixedCaseName(b.name) ? 0 : 1;
        if (aMixed !== bMixed) return aMixed - bMixed;
        const aTp = (a.time_points || []).length, bTp = (b.time_points || []).length;
        if (bTp !== aTp) return bTp - aTp;
        return String(a.id).localeCompare(String(b.id));
      });
      if (pool[0].id !== n.id) return pool[0].id;
    }
  }

  // 2. Role/mention fallback ONLY for singular occupational roles ("the stylist" -> "Julie Hart" when explicitly in description/appearance; "MALE OFFICER" -> "Officer Reed")
  if (rawToks.length === 2 && ARTICLES.has(rawToks[0]) && FOLDABLE_OCCUPATION_ROLES.has(rawToks[1])) {
    const roleRe = new RegExp(`\\b${escapeRegExp(rawToks[1])}\\b`, 'i');
    const byDesc = charNodes.filter(m => m.id !== n.id && !isRoleOrMentionLabel(m) && (
      roleRe.test(String(m.description ?? '')) ||
      roleRe.test(String(m.fields?.appearance ?? ''))
    ));
    if (byDesc.length === 1) return byDesc[0].id;
    return null;
  }

  if (rawToks.join(' ') === 'male officer' || rawToks.join(' ') === 'female officer') {
    const officers = charNodes.filter(m => m.id !== n.id && rawNameTokens(m)[0] === 'officer' && rawNameTokens(m).length >= 2);
    if (officers.length === 1) return officers[0].id;
  }

  if (isRoleOrMentionLabel(n) || isVariantOrDerived(n)) return null;
  const toks = charTokens(n);
  if (toks.length !== 1) return null;
  const single = toks[0];
  const hasTitle = rawToks.length > 1 && TITLE_TOKENS.has(rawToks[0]);

  // 3. Match against multi-token proper names (first name, or surname when titled)
  const fullCandidates = charNodes.filter(m => {
    if (m.id === n.id || isVariantOrDerived(m) || !isProperNameNode(m)) return false;
    const mToks = charTokens(m);
    if (mToks.length < 2 || mToks.slice(1).some(t => NON_SURNAME_TOKENS.has(t) || ROLE_WORDS.has(t) || MODIFIER_WORDS.has(t))) return false;
    if (hasTitle) return mToks.at(-1) === single;
    return mToks[0] === single;
  });

  // Deduplicate by case-folded full name so "ROSA VEGA" + "Rosa Vega" count as 1 person
  const distinctFullKeys = new Set(fullCandidates.map(m => charTokens(m).join(' ')));
  if (distinctFullKeys.size === 1 && fullCandidates.length >= 1) {
    const sorted = [...fullCandidates].sort((a, b) => (isMixedCaseName(b.name) ? 1 : 0) - (isMixedCaseName(a.name) ? 1 : 0));
    const full = sorted[0];
    if (targetOf(full) !== n.id) return full.id;
  }

  // 4. Bare surname matching a single titled character ("Reed" -> "Officer Reed")
  if (!hasTitle && distinctFullKeys.size === 0) {
    const titled = charNodes.filter(m => {
      if (m.id === n.id || isVariantOrDerived(m) || isRoleOrMentionLabel(m)) return false;
      const mRaw = rawNameTokens(m);
      return mRaw.length === 2 && TITLE_TOKENS.has(mRaw[0]) && mRaw[1] === single;
    });
    const distinctTitled = new Set(titled.map(m => rawNameTokens(m).join(' ')));
    if (distinctTitled.size === 1 && titled.length >= 1) {
      return titled[0].id;
    }
  }

  return null;
};

/** The canonical id the OLD read path gave each id (stored same_as + born_from character folds + name heuristics). */
export function legacySameAsCanon(nodes, edges = []) {
  const byId = new Map(nodes.map(n => [n.id, n]));
  const charNodes = nodes.filter(n => n?.kind === 'characters');
  const bornParent = new Map();
  for (const e of edges || []) {
    if (e?.edge_type && e.edge_type !== 'born_from') continue;
    if (e?.relation && e.relation !== 'born_from' && e.relation !== 'same_as') continue;
    const childId = e.child_id ?? e.from_id;
    const parentId = e.parent_id ?? e.to_id;
    const child = byId.get(childId);
    const par = byId.get(parentId);
    if (!child || !par || child.kind !== 'characters' || par.kind !== 'characters') continue;
    if (child.fields?.identity_of) continue;
    // Never fold a proper-named character into a role/mention label, and keep role/kinship mentions (like "her mother") separate from polluting canonical proper-name aliases unless explicitly same_as
    if (!isRoleOrMentionLabel(child) && isRoleOrMentionLabel(par)) continue;
    bornParent.set(child.id, par.id);
  }
  const fieldBornParent = n => {
    if (n?.kind !== 'characters' || n.fields?.identity_of) return null;
    const bf = asIds(n.fields?.born_from)[0];
    const par = bf ? byId.get(bf) : null;
    if (!par || par.kind !== 'characters') return null;
    if (!isRoleOrMentionLabel(n) && isRoleOrMentionLabel(par)) return null;
    return bf;
  };
  const nextOf = n => targetOf(n) ?? bornParent.get(n?.id) ?? fieldBornParent(n) ?? implicitCharTarget(n, charNodes, byId);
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

const storedTarget = targetOf;
/**
 * The same_as relations the old heuristics imply and the graph does not store yet: one per node whose legacy canonical differs
 * from what its stored same_as already gives. Each points straight at the legacy canonical, carries the node's own time points
 * and basis: migrated_heuristic. Pure: reads the rows given, writes nothing.
 */
export function planHeuristicSameAs(nodes = [], edges = []) {
  const live = nodes.filter(n => n?.id && !n.fields?._retired);
  const legacy = legacySameAsCanon(live, edges);
  const byId = new Map(live.map(n => [n.id, n]));
  const stored = id => { const seen = new Set([id]); let at = id; for (let t = storedTarget(byId.get(at)); t && !seen.has(t) && byId.get(t)?.kind === byId.get(id)?.kind; t = storedTarget(byId.get(at))) { seen.add(t); at = t; } return at; };
  const plan = [];
  for (const n of live) {
    const want = legacy(n.id);
    if (!want || want === n.id || stored(n.id) === want) continue;
    if (byId.get(want)?.kind !== n.kind) continue;
    plan.push({ node: n.id, operation: 'add', relation: 'same_as', target: want, time_points: [...(n.time_points || [])], basis: 'migrated_heuristic' });
  }
  return plan;
}

/**
 * Writes the planned relations through the normal semantic_relation form (story_atom_change path). dryRun returns the plan only.
 * Idempotent: a second run plans nothing, because the stored same_as now gives the same canonical.
 */
export async function migrateHeuristicSameAs(store, project_id, { dryRun = false, written_by = 'migration_same_as_heuristic', skip = [] } = {}) {
  const [nodes, edges] = await Promise.all([store.list('sa_nodes', { project_id }, { order: 'id.asc' }), store.list('sa_edges', { project_id })]);
  // skip: node ids whose planned fold the owner judged wrong (the old heuristics over-merged, e.g. 'regulars' into a lead). A
  // skipped fold is simply not written: the node stays its own character, and a later run plans it again unless skipped again.
  const left = new Set(skip);
  const plan = planHeuristicSameAs(nodes, edges).filter(p => !left.has(p.node));
  if (dryRun || !plan.length) return { project_id, dry_run: dryRun, planned: plan, written: [] };
  const { submitSemanticForm } = await import('../node-repair.mjs');
  const res = await submitSemanticForm(store, { project_id, entries: plan, written_by });
  return { project_id, dry_run: false, planned: plan, written: res.written };
}

function escapeRegExp(str) {
  return String(str).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}
