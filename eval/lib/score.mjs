// SCORE - compares a snapshot (snapshot.mjs) with a hand-written expected file (eval/golden/<case>/expected.json).
// Pure: no I/O, no clock, no model. Nodes are matched by name (name + accept against node name + aka), never by id.
//
//   score(snapshot, expected) -> { case, partial, overall, weights, dimensions: { <name>: { score, passed, total, failures } }, resolved }
//
// Every failure row is { what, expected, got, nodes, quote } (plus a few context keys such as key, checkpoint, time_points).
import { nameKeys, normText, normQuote, looseQuote, spanCovers } from './text.mjs';

export const WEIGHTS = Object.freeze({ cast: 2, personas: 3, checkpoints: 3, not_cast: 1, not_places: 1, places: 1, props: 1, kind_hygiene: 1, value_hygiene: 1 });
// stored values that say "nothing known" instead of leaving the field empty
export const NON_VALUES = new Set(['none', 'none visible', 'not described', 'unknown', 'inferred', 'n/a', 'na', 'not specified', 'unspecified',
  'not stated', 'not mentioned', 'not applicable', 'not given', 'not visible', 'not shown', 'null', 'undefined', 'tbd', 'nil'].map(normText));
// field keys that are bookkeeping or links, not identity or look values
const META_KEYS = new Set(['provenance', 'field_provenance', 'evidence', 'basis', 'quote', 'hybrid_id', 'person_kind', 'people', 'notes', 'worn_by',
  'wardrobe_states', 'spans', 'holds', 'starts_tp', 'of_node', 'parent', 'identity_of', 'persona_of', 'staging', 'aka', 'names', 'confirmed',
  'dropped', 'confidence', 'owner', 'start_time_point']);

const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string' && x);
const uniq = a => [...new Set(a)];
const clip = (s, n = 140) => { const t = String(s ?? '').replace(/\s+/g, ' ').trim(); return t.length > n ? t.slice(0, n - 1) + '…' : t; };
const round = n => Math.round(n * 10000) / 10000;
const newDim = () => ({ score: 1, passed: 0, total: 0, failures: [] });
const fail = (what, expected, got, nodes = [], quote = null, more = {}) => ({ what, expected, got, nodes, quote, ...more });
/** one assertion: ok is true, false, or a partial credit between 0 and 1; a failure row is kept unless it fully passed */
function check(dim, ok, failure) {
  const credit = ok === true ? 1 : typeof ok === 'number' ? ok : 0;
  dim.total += 1;
  dim.passed += credit;
  if (credit < 1 && failure) dim.failures.push(failure);
}
const finish = dim => { dim.passed = round(dim.passed); dim.score = dim.total ? round(dim.passed / dim.total) : 1; return dim; };
const hasAtWordStart = (text, term) => Boolean(term) && (` ${text}`).includes(` ${term}`);

/** [{field, value}] for every stored value under fields: strings, list items, {v} cells and one level of nesting (identity.hair -> hair). */
function leaves(fields, skip = META_KEYS, out = []) {
  for (const [k, v] of Object.entries(fields || {})) {
    if (skip.has(k) || k.startsWith('_')) continue;
    if (typeof v === 'string') out.push({ field: k, value: v });
    else if (Array.isArray(v)) { for (const x of v) if (typeof x === 'string') out.push({ field: k, value: x }); else if (x && typeof x === 'object') leaves(x, skip, out); }
    else if (v && typeof v === 'object') { if (typeof v.v === 'string') out.push({ field: k, value: v.v }); else if (!('v' in v)) leaves(v, skip, out); }
  }
  return out;
}

// ---------------------------------------------------------------------------------------------------------------- index
function indexSnapshot(snapshot) {
  const nodes = Array.isArray(snapshot?.nodes) ? snapshot.nodes : [];
  const byId = new Map(nodes.map(n => [n.id, n]));
  const active = nodes.filter(n => !n.retired);
  const tps = [...(snapshot?.time_points || [])].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  const tpIndex = new Map(tps.map((t, i) => [t.id, i]));

  // same_as (stored relation only) folds a node into its target of the same kind; a loop folds into its smallest id
  const sameAs = n => n?.relations?.find(r => r.relation === 'same_as' && byId.get(r.target)?.kind === n.kind && !byId.get(r.target).retired)?.target ?? null;
  const canonCache = new Map();
  const canonOf = id => {
    if (!byId.has(id)) return id;
    if (canonCache.has(id)) return canonCache.get(id);
    const path = [id];
    let next = sameAs(byId.get(id));
    while (next && !path.includes(next)) { path.push(next); next = sameAs(byId.get(next)); }
    const c = next ? [...path.slice(path.indexOf(next))].sort()[0] : path.at(-1);
    canonCache.set(id, c);
    return c;
  };
  const members = new Map();
  for (const n of active) { const c = canonOf(n.id); if (!members.has(c)) members.set(c, []); members.get(c).push(n); }
  const membersOf = id => members.get(id) || (byId.has(id) ? [byId.get(id)] : []);

  const parentOf = id => {
    for (const n of membersOf(id)) {
      const p = typeof n.fields?.parent === 'string' && n.fields.parent ? n.fields.parent
        : n.relations?.find(r => r.relation === 'born_from' && byId.get(r.target)?.kind === 'locations')?.target;
      if (p && canonOf(p) !== id) return canonOf(p);   // a place stored as its own parent has no parent
    }
    return null;
  };
  const ancestorsOf = id => { const out = []; for (let p = parentOf(id); p && !out.includes(p) && p !== id; p = parentOf(p)) out.push(p); return out; };

  // on-screen presence: the node's own time points, or any time point that lists it
  const listed = new Map();
  const note = (id, tp) => { const c = canonOf(id); if (!listed.has(c)) listed.set(c, new Set()); listed.get(c).add(tp); };
  for (const t of tps) {
    for (const id of t.cast || []) note(id, t.id);
    for (const id of t.frame_manifest?.visible || []) note(typeof id === 'string' ? id : id?.node, t.id);
    if (t.location) note(t.location, t.id);
  }
  const presenceOf = id => { const s = new Set(listed.get(id) || []); for (const n of membersOf(id)) for (const tp of n.time_points || []) s.add(tp); return [...s].sort((a, b) => (tpIndex.get(a) ?? 0) - (tpIndex.get(b) ?? 0)); };
  const tpText = id => clip(tps[tpIndex.get(id)]?.text ?? '');
  return { nodes, active, byId, tps, tpIndex, canonOf, membersOf, parentOf, ancestorsOf, presenceOf, tpText };
}

// -------------------------------------------------------------------------------------------------------------- resolve
/** the name keys of a node by strength: its name, (places) the room part of "Building – Room", then its aka */
function nodeNameTiers(n) {
  const name = nameKeys(n.name);
  const parts = n.kind === 'locations' ? String(n.name ?? '').split(/\s+[‒-―-]\s+/) : [];
  const tail = parts.length > 1 ? parts.slice(1).flatMap((_, i) => nameKeys(parts.slice(i + 1).join(' '))) : [];
  return { name, tail, aka: (n.aka || []).flatMap(nameKeys) };
}
const TIER_RANK = { name: 3, tail: 2, aka: 1 };

function resolveEntry(ix, entry, type, kind) {
  const want = new Set([entry.name, ...(Array.isArray(entry.accept) ? entry.accept : [])].flatMap(nameKeys));
  const tiers = { name: [], tail: [], aka: [] };
  for (const n of ix.active) {
    if (n.kind !== kind) continue;
    const keys = nodeNameTiers(n);
    const tier = ['name', 'tail', 'aka'].find(t => keys[t].some(k => want.has(k)));
    if (tier) tiers[tier].push(n.id);
  }
  const via = ['name', 'tail', 'aka'].find(t => tiers[t].length) ?? null;
  const hits = via ? tiers[via] : [];
  const all = uniq(hits.map(ix.canonOf));
  // one identity nested inside another hit is not a second identity: an age variant of a co-hit, a room inside a co-hit place
  const nested = id => (kind === 'locations' && ix.ancestorsOf(id).some(a => all.includes(a)))
    || (kind === 'characters' && ix.membersOf(id).some(m => typeof m.fields?.identity_of === 'string' && ix.canonOf(m.fields.identity_of) !== id && all.includes(ix.canonOf(m.fields.identity_of))));
  const distinct = all.filter(id => !nested(id));
  const strength = new Map();
  for (const h of hits) { const c = ix.canonOf(h), s = TIER_RANK[via] - (h === c ? 0 : 0.5); strength.set(c, Math.max(strength.get(c) ?? 0, s)); }
  return { key: entry.key, type, kind, entry, want, via, hits, all, distinct, strength, lost: new Map(), own: [...all] };
}

/** two keys of one group that land on the same node: the weaker match (aka, or a folded member) loses the node; a tie loses it for both */
function markOverMerged(entries) {
  const byNode = new Map();
  for (const e of entries) for (const id of e.all) { if (!byNode.has(id)) byNode.set(id, []); byNode.get(id).push(e); }
  for (const [id, es] of byNode) {
    if (es.length < 2) continue;
    const top = Math.max(...es.map(e => e.strength.get(id) ?? 0));
    const winners = es.filter(e => (e.strength.get(id) ?? 0) === top);
    for (const e of es) {
      if (winners.length === 1 && winners[0] === e) continue;
      e.lost.set(id, es.filter(o => o !== e).map(o => o.key));
    }
  }
  for (const e of entries) e.own = e.all.filter(id => !e.lost.has(id));
}

/** found / missing / split / over_merged for one group of entries (cast + personas, places, props) */
function scoreGroup(ix, dim, entries, label) {
  dim.missing = []; dim.split = []; dim.over_merged = [];
  for (const e of entries) {
    const names = id => ix.byId.get(id)?.name ?? id;
    const rows = [];
    if (!e.all.length) {
      dim.missing.push(e.key);
      rows.push(fail('missing', `${label} "${e.entry.name}"`, null, [], null, { key: e.key }));
    }
    if (e.distinct.length > 1) {
      dim.split.push({ key: e.key, nodes: e.distinct });
      rows.push(fail('split', `one ${label} node for "${e.entry.name}"`, e.distinct.map(names).join(' | '), e.distinct, ix.tpText(ix.presenceOf(e.distinct[1])[0]) || null, { key: e.key }));
    }
    for (const [id, others] of e.lost) {
      dim.over_merged.push({ key: e.key, with: others, node: id });
      rows.push(fail('over_merged', `"${e.entry.name}" as its own ${label} node`,
        `${e.via === 'aka' ? 'only an aka of' : ix.canonOf(e.hits[0]) === id && e.hits[0] !== id ? 'folded by same_as into' : 'the same node as'} "${names(id)}" (${others.join(', ')})`, [id], null, { key: e.key }));
    }
    dim.total += 1;
    if (rows.length) dim.failures.push(...rows); else dim.passed += 1;
  }
}

// ------------------------------------------------------------------------------------------------------------- personas
function scorePersonas(ix, dim, personas, keys, locate) {
  for (const p of personas) {
    const e = keys.char(p.key), perf = keys.char(p.performer);
    const own = e?.own ?? [], perfNodes = perf?.all ?? [];
    const distinct = own.length > 0 && !own.some(id => perfNodes.includes(id));
    check(dim, distinct, fail('persona_not_distinct', `"${p.name}" as a node separate from performer "${perf?.entry.name ?? p.performer}"`,
      e?.all.length ? `same node as "${ix.byId.get(e.all[0])?.name ?? e.all[0]}"` : 'no node', e?.all ?? [], null, { key: p.key }));

    const rels = own.flatMap(id => ix.membersOf(id)).flatMap(n => (n.relations || []).filter(r => r.relation === 'persona_of'));
    const link = rels.find(r => perfNodes.includes(ix.canonOf(r.target))) ?? null;
    const reversed = !link && perfNodes.flatMap(id => ix.membersOf(id)).some(n => (n.relations || []).some(r => r.relation === 'persona_of' && own.includes(ix.canonOf(r.target))));
    check(dim, Boolean(distinct && link), fail('persona_unlinked', `persona_of from "${p.name}" to "${perf?.entry.name ?? p.performer}"`,
      !own.length ? 'no persona node' : reversed ? 'persona_of stored the wrong way round' : rels.length ? `persona_of -> ${rels.map(r => r.target).join(', ')}` : 'no persona_of stored',
      uniq([...own, ...perfNodes]), null, { key: p.key }));

    if (p.physical !== undefined && p.physical !== null)
      check(dim, Boolean(link) && link.attrs?.physical === p.physical, fail('persona_physical', p.physical, link ? link.attrs?.physical ?? null : 'no persona_of stored', own, null, { key: p.key }));

    if (typeof p.revealed_quote === 'string' && p.revealed_quote.trim()) {
      const at = locate(p.revealed_quote);
      const got = link?.attrs?.revealed_at ?? null;
      check(dim, Boolean(link && at && at.tps.some(t => t.id === got)),
        fail(at ? 'persona_revealed_at' : 'quote_not_found', at ? at.tps.map(t => t.id).join(' + ') : p.revealed_quote, link ? got : 'no persona_of stored', own, p.revealed_quote, { key: p.key }));
    }
  }
}

// -------------------------------------------------------------------------------------------------------------- hygiene
function scoreKindHygiene(ix, dim) {
  const rows = new Map();
  const ref = (tp, list, id, want) => {
    const n = ix.byId.get(id);
    const got = !n ? 'unknown node' : n.retired ? 'retired node' : n.kind;
    dim.total += 1;
    if (got === want) { dim.passed += 1; return; }
    const what = list === 'props' ? 'props_holds_non_prop' : list === 'cast' ? 'cast_holds_non_character' : 'location_not_a_location';
    const key = `${what}|${id}`;
    if (!rows.has(key)) rows.set(key, fail(what, want, got, [id], clip(tp.text), { time_points: [], count: 0 }));
    const row = rows.get(key);
    row.count += 1;
    if (row.time_points.length < 5) row.time_points.push(tp.id);
  };
  for (const t of ix.tps) {
    for (const id of t.props || []) ref(t, 'props', id, 'props');
    for (const id of t.cast || []) ref(t, 'cast', id, 'characters');
    if (t.location) ref(t, 'location', t.location, 'locations');
  }
  dim.failures.push(...[...rows.values()].sort((a, b) => b.count - a.count));
}

const isNonValue = v => { const raw = String(v ?? '').trim(); if (!raw) return false; const t = normText(raw); return t === '' || NON_VALUES.has(t); };
const baseLeaves = n => [...(n.description ? [{ field: 'description', value: n.description }] : []), ...leaves(n.fields, new Set([...META_KEYS, 'wardrobe']))];

function scoreValueHygiene(ix, dim, castEntries) {
  // one unit per character / wardrobe node: clean, or it stores at least one non-value
  for (const n of ix.active) {
    if (n.kind !== 'characters' && n.kind !== 'wardrobe') continue;
    const seen = new Set(), bad = [];
    for (const { field, value } of leaves(n.fields)) {
      const key = `${field}|${normText(value)}`;
      if (seen.has(key)) continue;
      seen.add(key);
      if (isNonValue(value)) bad.push(`${field}: ${clip(value, 40)}`);
    }
    check(dim, bad.length === 0, fail('non_value', 'a real value, or the field left empty', bad.join('; '), [n.id], null, { fields: bad.length }));
  }
  // one unit per base_not term: a temporary look must not sit in the base identity of that character
  for (const e of castEntries) {
    const terms = Array.isArray(e.entry.base_not) ? e.entry.base_not : [];
    if (!terms.length || !e.all.length) continue;
    const base = e.all.flatMap(id => ix.membersOf(id)).flatMap(n => baseLeaves(n).map(l => ({ ...l, node: n.id, text: normText(l.value) })));
    for (const term of terms) {
      const hit = base.find(l => hasAtWordStart(l.text, normText(term)));
      check(dim, !hit, fail('base_not', `no "${term}" in the base identity of "${e.entry.name}"`, hit ? `${hit.field}: ${clip(hit.value, 90)}` : null, hit ? [hit.node] : [], null, { key: e.key }));
    }
  }
}

// ---------------------------------------------------------------------------------------------------------- checkpoints
function makeLocator(ix) {
  const exact = ix.tps.map(t => normQuote(t.text)), loose = ix.tps.map(t => looseQuote(t.text));
  const search = (texts, q, glue, match) => {
    if (!q) return null;
    const singles = texts.flatMap((t, i) => (t.includes(q) ? [i] : []));
    if (singles.length) return { tps: [ix.tps[singles[0]]], matches: singles.length, match };
    for (const width of [2, 3])
      for (let i = 0; i + width <= texts.length; i++)
        if (texts.slice(i, i + width).join(glue).includes(q)) return { tps: ix.tps.slice(i, i + width), matches: 1, match: `${match}, across ${width} time points` };
    return null;
  };
  return quote => search(exact, normQuote(quote), ' ', 'exact') ?? search(loose, looseQuote(quote), '', 'loose');
}

function scoreCheckpoints(ix, dim, checkpoints, keys, locate) {
  dim.details = []; dim.visible_sources = {};
  const name = id => ix.byId.get(id)?.name ?? id;
  const names = ids => ids.map(name).join(', ') || 'nobody';
  const entryOf = key => keys.any(key);
  const wardrobeNodes = ix.active.filter(n => n.kind === 'wardrobe');
  const stateNodes = ix.active.filter(n => n.kind === 'state' && n.fields?.dropped !== true);
  const wornBy = w => uniq([...asIds(w.fields?.worn_by), ...(w.relations || []).filter(r => r.relation === 'worn_by').map(r => r.target)].map(ix.canonOf));
  const LOOK_SKIP = new Set([...META_KEYS, 'cause']);
  const lookText = n => [n.name, n.description, ...leaves(n.fields, LOOK_SKIP).map(l => l.value)].filter(Boolean).join(' ; ');
  // for "must not wear": only what is worn or changed (pieces, appearance, carried, differences), not labels such as "Apron off"
  const wornText = n => {
    const f = n.fields || {}, worn = ['pieces', 'appearance', 'carried', 'differences', 'look'].filter(k => f[k] !== undefined && f[k] !== null && f[k] !== '');
    return worn.length ? [n.description, ...leaves(Object.fromEntries(worn.map(k => [k, f[k]])), LOOK_SKIP).map(l => l.value)].filter(Boolean).join(' ; ') : lookText(n);
  };

  /** the look of one key at the checkpoint: wardrobe worn there (or the last one put on before it) and the states pinned there */
  const lookAt = (e, nodeIds, T) => {
    const tpIds = new Set(T.map(t => t.id)), first = ix.tpIndex.get(T[0].id);
    if (e.kind !== 'characters') {
      const states = stateNodes.filter(s => nodeIds.includes(ix.canonOf(s.fields?.of_node)) && (s.time_points || []).some(t => tpIds.has(t)));
      const inline = nodeIds.flatMap(id => ix.membersOf(id)).flatMap(n => (Array.isArray(n.fields?.states) ? n.fields.states : []))
        .filter(s => s && typeof s === 'object' && T.some(t => spanCovers(s.spans, t.id))).map(s => leaves(s, new Set(['spans'])).map(l => l.value).join(' ; '));
      return { text: normText([...states.map(lookText), ...inline].join(' ; ')), worn: normText([...states.map(wornText), ...inline].join(' ; ')), nodes: states.map(s => s.id), label: states.map(s => s.name).join(' | ') || inline.join(' | ') || 'no state stored here', source: 'states' };
    }
    const worn = wardrobeNodes.filter(w => wornBy(w).some(c => nodeIds.includes(c)));
    const staged = uniq(T.flatMap(t => Object.entries(t.frame_manifest?.wardrobe || {}).filter(([c]) => nodeIds.includes(ix.canonOf(c))).map(([, w]) => w))).map(id => ix.byId.get(id)).filter(w => w && !w.retired);
    let active = uniq([...staged, ...worn.filter(w => (w.time_points || []).some(t => tpIds.has(t)))]), source = active.length ? 'at_time_point' : 'none';
    if (!active.length) {
      const last = w => Math.max(-1, ...(w.time_points || []).map(t => ix.tpIndex.get(t) ?? -1).filter(i => i <= first));
      const prior = worn.map(w => ({ w, at: last(w) })).filter(x => x.at >= 0).sort((a, b) => b.at - a.at)[0];
      if (prior) { active = [prior.w]; source = 'carried_forward'; }
    }
    const subjects = new Set([...nodeIds, ...active.map(w => ix.canonOf(w.id))]);
    const staged_states = T.flatMap(t => Object.entries(t.frame_manifest?.states || {}).filter(([c]) => nodeIds.includes(ix.canonOf(c))).flatMap(([, s]) => s));
    const states = stateNodes.filter(s => staged_states.includes(s.id) || (subjects.has(ix.canonOf(s.fields?.of_node)) && (s.time_points || []).some(t => tpIds.has(t))));
    return { text: normText([...active, ...states].map(lookText).join(' ; ')), worn: normText([...active, ...states].map(wornText).join(' ; ')), nodes: [...active, ...states].map(n => n.id),
      label: [...active, ...states].map(n => n.name).join(' | ') || 'no wardrobe or state stored', source };
  };

  for (const cp of Array.isArray(checkpoints) ? checkpoints : []) {
    const before = { passed: dim.passed, total: dim.total };
    const ctx = { checkpoint: cp.id };
    const terms = m => Object.values(m || {}).reduce((n, v) => n + asIds(v).length, 0);
    const asserted = (Array.isArray(cp.visible) ? Math.max(cp.visible.length, 1) : 0) + asIds(cp.not_visible).length + (cp.place ? 1 : 0)
      + terms(cp.wardrobe) + terms(cp.wardrobe_not) + terms(cp.state) + terms(cp.holding) + (cp.speaker ? 1 : 0);
    const at = locate(cp.quote);
    if (!at) {
      dim.total += 1 + asserted;
      dim.failures.push(fail('quote_not_found', cp.quote, null, [], cp.quote, { ...ctx, lost_assertions: asserted }));
      dim.details.push({ id: cp.id, time_points: [], match: null, passed: 0, total: 1 + asserted });
      continue;
    }
    check(dim, true);
    const T = at.tps, tpIds = T.map(t => t.id), where = { ...ctx, time_points: tpIds };

    // who is in the picture: the stored or staged frame manifest when there is one, else the time point's cast list
    const sources = uniq(T.map(t => (Array.isArray(t.frame_manifest?.visible) ? t.frame_manifest.source ?? 'agent' : 'time_point')));
    const visible = uniq(T.flatMap(t => (Array.isArray(t.frame_manifest?.visible) ? t.frame_manifest.visible.map(v => (typeof v === 'string' ? v : v?.node)) : t.cast || [])).filter(Boolean).map(ix.canonOf));
    const people = visible.filter(id => ix.byId.get(id)?.kind === 'characters');
    if (Array.isArray(cp.visible) || asIds(cp.not_visible).length) for (const s of sources) dim.visible_sources[s] = (dim.visible_sources[s] || 0) + 1;

    if (Array.isArray(cp.visible) && !cp.visible.length)
      check(dim, people.length === 0, fail('visible_should_be_empty', 'nobody visible', names(people), people, cp.quote, where));
    for (const key of Array.isArray(cp.visible) ? cp.visible : []) {
      const e = keys.char(key);
      const ok = Boolean(e) && e.own.some(id => visible.includes(id));
      const merged = e && !e.own.length && e.all.some(id => visible.includes(id));
      check(dim, ok, fail(!e ? 'unknown_key' : 'visible', `"${e?.entry.name ?? key}" visible`,
        merged ? `only as "${name(e.all[0])}" (not its own node)` : names(people), e?.all.length ? e.all : people, cp.quote, { ...where, key, source: sources.join('+') }));
    }
    for (const key of asIds(cp.not_visible)) {
      const e = keys.char(key);
      const seen = e ? e.all.filter(id => visible.includes(id)) : [];
      check(dim, Boolean(e) && !seen.length, fail(!e ? 'unknown_key' : 'not_visible', `"${e?.entry.name ?? key}" not visible`,
        e && !e.own.length && seen.length ? `"${name(seen[0])}" is visible and carries this identity` : names(seen), seen, cp.quote, { ...where, key, source: sources.join('+') }));
    }

    if (cp.place) {
      const e = keys.place(cp.place);
      const got = uniq(T.map(t => t.frame_manifest?.place ?? t.location).filter(Boolean).map(ix.canonOf));
      const exact = Boolean(e) && got.some(id => e.own.includes(id));
      const near = Boolean(e) && !exact && got.some(id => e.all.includes(id) || e.all.some(x => ix.ancestorsOf(id).includes(x) || ix.ancestorsOf(x).includes(id)));
      check(dim, exact ? true : near ? 0.5 : false, fail(!e ? 'unknown_key' : near ? 'place_partial' : 'place', `"${e?.entry.name ?? cp.place}"`, got.map(name).join(', ') || null, got, cp.quote, { ...where, key: cp.place }));
    }

    for (const [field, negative] of [['wardrobe', false], ['state', false], ['wardrobe_not', true]]) {
      for (const [key, list] of Object.entries(cp[field] || {})) {
        const e = entryOf(key);
        const nodeIds = e ? (negative ? e.all : e.own) : [];
        const look = nodeIds.length ? lookAt(e, nodeIds, T) : null;
        for (const term of asIds(list)) {
          const t = normText(term);
          if (negative) {
            check(dim, Boolean(e) && !(look && hasAtWordStart(look.worn, t)), fail(!e ? 'unknown_key' : field, `no "${term}" on "${e?.entry.name ?? key}"`, look?.label ?? null, look?.nodes ?? [], cp.quote, { ...where, key, look_source: look?.source }));
          } else {
            check(dim, Boolean(look) && look.text.includes(t), fail(!e ? 'unknown_key' : field, `"${term}" on "${e?.entry.name ?? key}"`, look ? look.label : e?.all.length ? 'no node of its own' : 'no node', look?.nodes ?? e?.all ?? [], cp.quote, { ...where, key, look_source: look?.source }));
          }
        }
      }
    }

    for (const [key, list] of Object.entries(cp.holding || {})) {
      const holder = entryOf(key);
      for (const propKey of asIds(list)) {
        const pe = keys.prop(propKey) ?? resolveEntry(ix, { key: propKey, name: propKey, accept: [] }, 'prop', 'props');
        const held = pe.own.flatMap(id => ix.membersOf(id)).flatMap(n => (n.relations || []).filter(r => r.relation === 'held_by' && r.time_points.some(t => tpIds.includes(t))).map(r => ix.canonOf(r.target)));
        check(dim, Boolean(holder) && holder.own.some(id => held.includes(id)), fail(!holder ? 'unknown_key' : 'holding', `"${pe.entry.name}" held by "${holder?.entry.name ?? key}"`,
          !pe.all.length ? 'no such prop node' : !pe.own.length ? 'prop has no node of its own' : held.length ? `held by ${names(uniq(held))}` : 'no held_by at this time point', uniq([...pe.own, ...held]), cp.quote, { ...where, key }));
      }
    }

    if (cp.speaker) {
      const e = keys.char(cp.speaker.who), want = normText(cp.speaker.line), wantLoose = looseQuote(cp.speaker.line);
      const i0 = ix.tpIndex.get(T[0].id), i1 = ix.tpIndex.get(T.at(-1).id);
      const order = [...T, ...[1, 2].flatMap(d => [ix.tps[i0 - d], ix.tps[i1 + d]])].filter(Boolean);
      let row = null, rowTp = null;
      for (const t of order) { row = (t.dialogue || []).find(d => normText(d.line).includes(want) || looseQuote(d.line).includes(wantLoose)); if (row) { rowTp = t.id; break; } }
      const speakerNode = row?.speaker ? ix.canonOf(row.speaker) : null;
      const byName = Boolean(row && !speakerNode && row.speaker_name && e && nameKeys(row.speaker_name).some(k => e.want.has(k)));
      const ok = Boolean(row && e && e.own.length && (speakerNode ? e.own.includes(speakerNode) : byName));
      check(dim, ok, fail(!e ? 'unknown_key' : !row ? 'speaker_line_not_found' : 'speaker', `"${e?.entry.name ?? cp.speaker.who}" says "${clip(cp.speaker.line, 70)}"`,
        !row ? null : speakerNode ? name(speakerNode) : row.speaker_name ?? 'no speaker stored', speakerNode ? [speakerNode] : [], cp.quote, { ...ctx, time_points: rowTp ? [rowTp] : tpIds, key: cp.speaker.who }));
    }

    dim.details.push({ id: cp.id, time_points: tpIds, match: at.match, ...(at.matches > 1 ? { quote_matches: at.matches } : {}), visible_source: sources.join('+'),
      passed: round(dim.passed - before.passed), total: dim.total - before.total });
  }
}

// ------------------------------------------------------------------------------------------------------------------ main
export function score(snapshot, expected) {
  const exp = expected && typeof expected === 'object' ? expected : {};
  const ix = indexSnapshot(snapshot);
  const partial = exp.partial === true;
  const list = k => (Array.isArray(exp[k]) ? exp[k].filter(e => e && typeof e === 'object' && e.key && e.name) : []);

  const cast = list('cast').map(e => resolveEntry(ix, e, 'cast', 'characters'));
  const personas = list('personas').map(e => resolveEntry(ix, e, 'persona', 'characters'));
  const places = list('places').map(e => resolveEntry(ix, e, 'place', 'locations'));
  const props = list('props').map(e => resolveEntry(ix, e, 'prop', 'props'));
  markOverMerged([...cast, ...personas]);
  markOverMerged(places);
  markOverMerged(props);
  const mapOf = es => new Map(es.map(e => [e.key, e]));
  const charKeys = mapOf([...personas, ...cast]), placeKeys = mapOf(places), propKeys = mapOf(props);
  // a key is looked up in the kind the field asks for; wardrobe / state / holder keys may be a character or a prop
  const keys = { char: k => charKeys.get(k) ?? null, place: k => placeKeys.get(k) ?? null, prop: k => propKeys.get(k) ?? null,
    any: k => charKeys.get(k) ?? propKeys.get(k) ?? placeKeys.get(k) ?? null };
  const locate = makeLocator(ix);

  const d = Object.fromEntries(['cast', 'personas', 'not_cast', 'not_places', 'places', 'props', 'kind_hygiene', 'value_hygiene', 'checkpoints', 'extras'].map(k => [k, newDim()]));

  scoreGroup(ix, d.cast, [...cast, ...personas], 'character');
  scorePersonas(ix, d.personas, list('personas'), keys, locate);

  scoreGroup(ix, d.places, places, 'location');
  for (const e of places) {
    if (!('parent' in e.entry)) continue;   // absent: not asserted; null: asserted to be a top-level place
    const want = e.entry.parent === null ? null : keys.place(e.entry.parent);
    const got = uniq(e.distinct.map(id => ix.parentOf(id)));
    const ok = e.distinct.length > 0 && (e.entry.parent === null ? got.every(p => p === null) : Boolean(want) && got.some(p => p && want.all.includes(p)));
    check(d.places, ok, fail('parent', e.entry.parent === null ? 'no parent (top-level place)' : `inside "${want?.entry.name ?? e.entry.parent}"`,
      !e.distinct.length ? 'place missing' : got.map(p => (p ? ix.byId.get(p)?.name ?? p : 'no parent')).join(', '), e.distinct, null, { key: e.key }));
  }
  scoreGroup(ix, d.props, props, 'prop');

  for (const [dim, key, kind] of [[d.not_cast, 'not_cast', 'characters'], [d.not_places, 'not_places', 'locations']]) {
    for (const name of asIds(exp[key])) {
      const want = new Set(nameKeys(name));
      const hits = uniq(ix.active.filter(n => n.kind === kind && Object.values(nodeNameTiers(n)).flat().some(k => want.has(k))).map(n => ix.canonOf(n.id)))
        .map(id => ({ id, at: ix.presenceOf(id) })).filter(h => h.at.length);
      check(dim, !hits.length, fail(key, `no on-screen ${kind === 'characters' ? 'character' : 'location'} "${name}"`,
        hits.map(h => `"${ix.byId.get(h.id)?.name}" at ${h.at.length} time point${h.at.length === 1 ? '' : 's'}`).join('; '), hits.map(h => h.id), hits.length ? ix.tpText(hits[0].at[0]) : null,
        { time_points: hits.flatMap(h => h.at).slice(0, 5) }));
    }
  }

  scoreKindHygiene(ix, d.kind_hygiene);
  scoreValueHygiene(ix, d.value_hygiene, [...cast, ...personas]);
  scoreCheckpoints(ix, d.checkpoints, exp.checkpoints, keys, locate);

  if (partial) d.extras.skipped = 'partial';
  else {
    for (const [kind, entries, forbidden, what] of [['characters', [...cast, ...personas], exp.not_cast, 'extra_cast'], ['locations', places, exp.not_places, 'extra_place']]) {
      const known = new Set(entries.flatMap(e => e.all));
      const banned = new Set(asIds(forbidden).flatMap(nameKeys));
      for (const id of uniq(ix.active.filter(n => n.kind === kind).map(n => ix.canonOf(n.id)))) {
        const at = ix.presenceOf(id), n = ix.byId.get(id);
        if (!at.length || Object.values(nodeNameTiers(n)).flat().some(k => banned.has(k))) continue;   // a not_cast hit is already counted there
        check(d.extras, known.has(id), fail(what, 'no node outside the expected list', `"${n.name}" at ${at.length} time point${at.length === 1 ? '' : 's'}`, [id], ix.tpText(at[0])));
      }
    }
  }

  for (const dim of Object.values(d)) finish(dim);
  let sum = 0, weight = 0;
  for (const [k, w] of Object.entries(WEIGHTS)) if (d[k].total > 0) { sum += d[k].score * w; weight += w; }
  const resolved = [...cast, ...personas, ...places, ...props].map(e => ({ key: e.key, type: e.type, via: e.via, nodes: e.all, own: e.own }));
  return {
    case: exp.case ?? null, partial, project_id: snapshot?.project_id ?? null,
    overall: weight ? round(sum / weight) : null, weights: WEIGHTS,
    graph: { nodes: ix.active.length, time_points: ix.tps.length },
    dimensions: d, resolved,
  };
}
