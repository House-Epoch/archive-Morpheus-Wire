import { FIELD_EXPORT, KINDS, atomClass, bandOf, isKind } from './kinds.js';

// Budgeted walks over one vault snapshot (mwcp_vault_read). A cloud port of the Electron context pack's query.py
// operations (search, node, neighbors, path, subgraph, communities), keyed on level and time instead of waves.
// Budgets are tokens, estimated as characters / 4; a walk stops adding notes when the next one would not fit.
export const DEFAULT_BUDGET = 2000;
const tokens = v => Math.ceil(JSON.stringify(v).length / 4);
const list = v => (Array.isArray(v) ? v : v == null ? [] : [v]).filter(x => typeof x === 'string' && x);

// Edge provenance, as in the Electron pack: EXTRACTED (authored or derived from a stated field), INFERRED (a time
// binding the walk follows), AMBIGUOUS (an edge into an unresolved or stale note).
const provenance = (e, nodes) => nodes.get(e.to)?.fields?.unresolved || nodes.get(e.to)?.is_stale ? 'AMBIGUOUS'
  : e.binding === 'at' || e.binding === 'during' ? 'INFERRED' : 'EXTRACTED';

export function index(vault) {
  const nodes = new Map(vault.nodes.filter(n => n.scope == null || true).map(n => [n.cid, n]));
  const out = new Map(), inn = new Map();
  for (const e of vault.edges) {
    if (!out.has(e.from)) out.set(e.from, []);
    if (!inn.has(e.to)) inn.set(e.to, []);
    out.get(e.from).push(e); inn.get(e.to).push(e);
  }
  // Story order is explicit when present. Legacy ordinals are a deterministic fallback.
  // Never use source_order or delivery_order as the canonical world clock.
  const ordinal = c => { const m = /^(?:time|point|chr)_(\d{1,18})$|^T(\d+)$/.exec(c); return m ? Number(m[1] || m[2]) : Number.POSITIVE_INFINITY; };
  const storyOrder = n => {
    const value = n.fields?.chronology?.story_order;
    return Number.isSafeInteger(value) && value >= 0 ? value : null;
  };
  const rank = c => /^time_\d+$/.test(c) ? 0 : /^T\d+$/.test(c) ? 1 : /^point_\d+$/.test(c) ? 2 : /^chr_\d+$/.test(c) ? 3 : 4;
  const isTimePointNode = n => {
    const cls = atomClass(n.type);
    if (cls === 'point') return true;
    if (cls === 'time' && n.cid !== 'time_root') return true;
    return /^time_\d+$/.test(n.cid) || /^T\d+$/.test(n.cid);
  };
  const points = vault.nodes.filter(n => isTimePointNode(n) && n.scope == null)
    .sort((a, b) => {
      const ao = storyOrder(a), bo = storyOrder(b);
      if (ao !== null && bo !== null && ao !== bo) return ao - bo;
      if ((ao === null) !== (bo === null)) return ao === null ? 1 : -1;
      return rank(a.cid) - rank(b.cid) || ordinal(a.cid) - ordinal(b.cid) || a.cid.localeCompare(b.cid);
    }).map(n => n.cid);
  const spans = vault.nodes.filter(n => atomClass(n.type) === 'span').map(n => n.cid);
  const root = vault.nodes.find(n => atomClass(n.type) === 'span' && n.fields?.root === true)?.cid || null;
  return { vault, nodes, out, inn, points, spans, root };
}

// One note as the model reads it: the envelope back, plus band and staleness.
export function note(n, { body = 600 } = {}) {
  if (!n) return null;
  const f = n.fields || {};
  const { level, at, during, depends_on, relates_to, name, title, unresolved, ...rest } = f;
  return Object.fromEntries(Object.entries({
    id: n.cid, kind: n.type, class: atomClass(n.type) !== n.type ? atomClass(n.type) : undefined, level: level ?? KINDS[atomClass(n.type)]?.level,
    title: name ?? title ?? n.title ?? n.cid, body: typeof n.body === 'string' ? (n.body.length > body ? n.body.slice(0, body) + '…' : n.body) : undefined,
    at: list(at).length ? list(at) : undefined, during: list(during).length ? list(during) : undefined,
    depends_on: list(depends_on).length ? list(depends_on) : undefined, relates_to: list(relates_to).length ? list(relates_to) : undefined,
    unresolved: unresolved || undefined, band: bandOf(n.type) || undefined, version: n.version, stale: n.is_stale ? n.stale_reason || true : undefined,
    fields: Object.keys(rest).length ? rest : undefined, scope: n.scope ?? undefined,
    media: n.media?.length ? n.media.map(m => [m.role, m.plate, m.slug, m.asset_id, m.current === false ? 'STALE' : null].filter(Boolean).join(' ')) : undefined,
  }).filter(([, v]) => v !== undefined));
}

// Fill a budget in order; returns the notes that fit and whether everything did.
function fill(ix, cids, budget, opts) {
  const notes = [];
  let used = 0, complete = true;
  for (const cid of cids) {
    const n = note(ix.nodes.get(cid), opts);
    if (!n) continue;
    const cost = tokens(n);
    if (used + cost > budget && notes.length) { complete = false; break; }
    notes.push(n); used += cost;
  }
  return { notes, budget_used: used, complete };
}

const edgeView = (e, ix) => ({ from: e.from, to: e.to, type: e.type, ...(e.binding ? { binding: e.binding } : {}), provenance: provenance(e, ix.nodes) });

export function search(ix, { query = '', kind, level, at, during, budget = DEFAULT_BUDGET, limit = 40 }) {
  const terms = String(query).toLowerCase().split(/\s+/).filter(Boolean);
  const scored = [];
  for (const n of ix.vault.nodes) {
    const f = n.fields || {};
    if (kind && n.type !== kind && atomClass(n.type) !== kind) continue;
    if (level && (f.level ?? KINDS[atomClass(n.type)]?.level) !== level) continue;
    if (at && !list(f.at).includes(at) && n.cid !== at) continue;
    if (during && !list(f.during).includes(during) && n.cid !== during) continue;
    const hay = [n.cid, f.name, f.title, n.title, n.body].filter(Boolean).join(' ').toLowerCase();
    // ilike-style match: every term must appear; title and id hits rank first.
    if (terms.length && !terms.every(t => hay.includes(t))) continue;
    const head = [n.cid, f.name, f.title, n.title].filter(Boolean).join(' ').toLowerCase();
    scored.push([terms.reduce((s, t) => s + (head.includes(t) ? 3 : 1), 0), n.cid]);
  }
  scored.sort((a, b) => b[0] - a[0] || a[1].localeCompare(b[1]));
  const r = fill(ix, scored.slice(0, limit).map(([, c]) => c), budget, { body: 240 });
  return { ...r, hits: scored.length };
}

export function neighbors(ix, cid, { types, budget = DEFAULT_BUDGET } = {}) {
  if (!ix.nodes.has(cid)) return null;
  const edges = [...(ix.out.get(cid) || []), ...(ix.inn.get(cid) || [])].filter(e => !types || types.includes(e.type));
  const others = [...new Set(edges.map(e => e.from === cid ? e.to : e.from))];
  const r = fill(ix, others, budget, { body: 240 });
  const kept = new Set([cid, ...r.notes.map(n => n.id)]);
  return { node: note(ix.nodes.get(cid)), ...r, edges: edges.filter(e => kept.has(e.from) && kept.has(e.to)).map(e => edgeView(e, ix)) };
}

export function path(ix, from, to, { max_depth = 8, budget = DEFAULT_BUDGET } = {}) {
  if (!ix.nodes.has(from) || !ix.nodes.has(to)) return null;
  const prev = new Map([[from, null]]);
  let frontier = [from];
  for (let d = 0; d < max_depth && frontier.length && !prev.has(to); d++) {
    const next = [];
    for (const c of frontier) for (const e of [...(ix.out.get(c) || []), ...(ix.inn.get(c) || [])]) {
      const o = e.from === c ? e.to : e.from;
      if (!prev.has(o)) { prev.set(o, e); next.push(o); }
    }
    frontier = next;
  }
  if (!prev.has(to)) return { found: false, notes: [], edges: [], complete: true, budget_used: 0 };
  const chain = [], edges = [];
  for (let c = to; c; ) { chain.unshift(c); const e = prev.get(c); if (!e) break; edges.unshift(edgeView(e, ix)); c = e.from === c ? e.to : e.from; }
  return { found: true, length: edges.length, ...fill(ix, chain, budget, { body: 200 }), edges };
}

export function subgraph(ix, seeds, { budget = DEFAULT_BUDGET, depth = 1 } = {}) {
  const order = [], seen = new Set();
  let frontier = seeds.filter(s => ix.nodes.has(s));
  frontier.forEach(s => { seen.add(s); order.push(s); });
  for (let d = 0; d < depth; d++) {
    const next = [];
    for (const c of frontier) for (const e of [...(ix.out.get(c) || []), ...(ix.inn.get(c) || [])]) {
      const o = e.from === c ? e.to : e.from;
      if (!seen.has(o)) { seen.add(o); order.push(o); next.push(o); }
    }
    frontier = next;
  }
  const r = fill(ix, order, budget, { body: 300 });
  const kept = new Set(r.notes.map(n => n.id));
  return { ...r, missing: seeds.filter(s => !ix.nodes.has(s)), edges: ix.vault.edges.filter(e => kept.has(e.from) && kept.has(e.to)).map(e => edgeView(e, ix)) };
}

// Communities: one per span (its points and every note bound during it or at its points), then one per narrative that
// depends on that span (the notes that depend on the narrative). Deterministic, so the same vault gives the same groups.
export function communities(ix, { budget = DEFAULT_BUDGET } = {}) {
  const groups = [];
  for (const span of ix.spans) {
    const pts = ix.points.filter(p => list(ix.nodes.get(p)?.fields?.during).includes(span));
    const members = ix.vault.nodes.filter(n => n.cid === span || pts.includes(n.cid) || list(n.fields?.during).includes(span) || list(n.fields?.at).some(a => pts.includes(a))).map(n => n.cid);
    const narratives = ix.vault.nodes.filter(n => atomClass(n.type) === 'narrative' && (list(n.fields?.depends_on).includes(span) || list(n.fields?.during).includes(span))).map(n => ({
      id: n.cid, title: note(n).title,
      members: ix.vault.nodes.filter(m => list(m.fields?.depends_on).includes(n.cid)).map(m => m.cid),
    }));
    groups.push({ id: 'span:' + span, span, title: note(ix.nodes.get(span)).title, root: span === ix.root, points: pts.length, members, narratives });
  }
  const placed = new Set(groups.flatMap(g => [...g.members, ...g.narratives.flatMap(x => [x.id, ...x.members])]));
  const loose = ix.vault.nodes.filter(n => !placed.has(n.cid)).map(n => n.cid);
  if (loose.length) groups.push({ id: 'untimed', span: null, title: 'Not bound to a span', members: loose, narratives: [] });
  let used = 0, complete = true;
  const out = [];
  for (const g of groups) { const c = tokens(g); if (used + c > budget && out.length) { complete = false; break; } out.push(g); used += c; }
  return { communities: out, total: groups.length, budget_used: used, complete };
}

// Point dissection: the point, every note at it, then the depends_on chain toward earlier levels.
// Span dissection: its points, the narratives depending on it and the notes depending on those narratives.
export function atTime(ix, cid, { entity, budget = DEFAULT_BUDGET } = {}) {
  const n = ix.nodes.get(cid);
  if (!n) return null;
  const cls = atomClass(n.type);
  const order = [cid];
  const push = c => { if (c && ix.nodes.has(c) && !order.includes(c)) order.push(c); };
  if (cls === 'point') {
    for (const s of list(n.fields?.during)) push(s);
    const spans = list(n.fields?.during);
    const active = ix.vault.nodes.filter(m => list(m.fields?.at).includes(cid) || spans.some(s => list(m.fields?.during).includes(s)));
    if (!entity) active.forEach(m => push(m.cid));
    else {
      // Resolve the selected entity's connected appearances, actions and expression at this exact moment.
      // A dialogue speaker and a state-of-state dependency count even when not directly linked to the character.
      const related = new Set([entity]);
      for (let pass = 0; pass < active.length; pass++) {
        let changed = false;
        for (const m of active) if (!related.has(m.cid) && (list(m.fields?.depends_on).some(d => related.has(d)) ||
          list(m.fields?.relates_to).some(d => related.has(d)) || related.has(m.fields?.speaker) || related.has(m.fields?.actor))) { related.add(m.cid); changed = true; }
        if (!changed) break;
      }
      active.filter(m => related.has(m.cid)).forEach(m => push(m.cid));
    }
    // Legacy chr participants.
    for (const e of ix.inn.get(cid) || []) if (e.type === 'participates_in') push(e.from);
  } else if (cls === 'span') {
    ix.points.filter(p => list(ix.nodes.get(p)?.fields?.during).includes(cid)).forEach(push);
    const narratives = ix.vault.nodes.filter(m => atomClass(m.type) === 'narrative' && (list(m.fields?.depends_on).includes(cid) || list(m.fields?.during).includes(cid)));
    narratives.forEach(m => push(m.cid));
    ix.vault.nodes.filter(m => narratives.some(x => list(m.fields?.depends_on).includes(x.cid))).forEach(m => push(m.cid));
    ix.vault.nodes.filter(m => list(m.fields?.during).includes(cid)).forEach(m => push(m.cid));
  } else return { error: 'not_time', kind: n.type };
  // Upward: the depends_on chain of everything gathered so far, toward earlier levels.
  for (let i = 0; i < order.length; i++) for (const d of list(ix.nodes.get(order[i])?.fields?.depends_on)) push(d);
  const related = cls === 'span' ? ix.spans.filter(s => list(ix.nodes.get(s)?.fields?.relates_to).includes(cid) || list(n.fields?.relates_to).includes(s)) : [];
  const r = fill(ix, order, budget, { body: 400 });
  const kept = new Set(r.notes.map(x => x.id));
  // A deterministic, compact view of the canonical actor/time spine.
  // This is a projection of saved facts, never a second canonical registry.
  const spine = cls === 'point' ? (() => {
    const expressions = ix.vault.nodes.filter(m => list(m.fields?.at).includes(cid) &&
      ['dialogue', 'movement'].includes(atomClass(m.type)) &&
      (!entity || m.fields?.speaker === entity || m.fields?.actor === entity ||
        list(m.fields?.depends_on).includes(entity)));
    const ids = new Set(expressions.flatMap(m => [m.fields?.speaker, m.fields?.actor,
      ...list(m.fields?.depends_on)]).filter(id => ix.nodes.has(id) && atomClass(ix.nodes.get(id).type) === 'character'));
    for (const m of ix.vault.nodes) if (atomClass(m.type) === 'character' &&
      (list(m.fields?.at).includes(cid) || (ix.inn.get(cid) || []).some(e => e.from === m.cid && e.type === 'participates_in')))
      ids.add(m.cid);
    const cast = [...ids].filter(id => !entity || id === entity).sort();
    const select = kind => expressions.filter(m => atomClass(m.type) === kind &&
      (!entity || m.fields?.speaker === entity || m.fields?.actor === entity ||
        list(m.fields?.depends_on).includes(entity)))
      .sort((a,b) => (a.fields?.sequence ?? 0) - (b.fields?.sequence ?? 0) || a.cid.localeCompare(b.cid))
      .map(m => ({ id: m.cid, actor: kind === 'dialogue' ? m.fields?.speaker : m.fields?.actor,
        text: m.body ?? '', evidence: m.fields?.evidence ?? [] }));
    return { cast, dialogue: select('dialogue'), movement: select('movement'),
      complete: expressions.every(m => (m.fields?.speaker || m.fields?.actor) && list(m.fields?.at).length === 1) };
  })() : undefined;
  return { time: cid, class: cls, ...r, related_spans: related, ...(spine ? { spine } : {}),
    edges: ix.vault.edges.filter(e => kept.has(e.from) && kept.has(e.to)).map(e => edgeView(e, ix)) };
}

// What a viewer knows at a telling step. Knowledge sits on points (fields.knowledge[holder][fact] = classes).
// Audience knowledge reads along the plot's telling order (the first plot's steps, else time order); a character's reads
// on the world (time) order. The latest entry for a fact at or before the step wins.
export function viewerAt(ix, viewer, step) {
  const plot = ix.vault.nodes.find(n => atomClass(n.type) === 'plot' && Array.isArray(n.fields?.steps) && n.fields.steps.length);
  const order = viewer === 'audience' && plot ? plot.fields.steps.map(s => s.point) : ix.points;
  const upto = step ? order.indexOf(step) : order.length - 1;
  const known = new Map();
  for (let i = 0; i <= (upto < 0 ? order.length - 1 : upto); i++) {
    const k = ix.nodes.get(order[i])?.fields?.knowledge?.[viewer];
    if (k) for (const [fact, classes] of Object.entries(k)) known.set(fact, classes);
  }
  const withheld = [], subjective = [], delivered = [];
  for (const [fact, classes] of known) {
    if (classes.includes('Unknowing') && !classes.includes('Knowing')) withheld.push(fact);
    else { delivered.push(fact); if (classes.includes('Subjective')) subjective.push(fact); }
  }
  return { viewer, step: step || order[order.length - 1] || null, order: viewer === 'audience' && plot ? 'telling' : 'world', withheld, subjective, delivered };
}

// Obsidian vault: one Markdown note per node; frontmatter level, kind, at, during; wikilinks only for depends_on and
// relates_to; and a time index of spans and points.
export function obsidian(ix) {
  const yaml = v => Array.isArray(v) ? '[' + v.map(x => JSON.stringify(x)).join(', ') + ']' : JSON.stringify(v);
  const files = ix.vault.nodes.map(n => {
    const f = n.fields || {}, t = note(n);
    const front = { id: n.cid, level: t.level ?? null, kind: n.type, at: list(f.at), during: list(f.during), ...(n.scope ? { scope: n.scope } : {}) };
    const links = [...list(f.depends_on).map(d => '- depends_on [[' + d + ']]'), ...list(f.relates_to).map(r => '- relates_to [[' + r + ']]')];
    return { path: 'vault/' + (t.level ? 'L' + t.level + '/' : 'other/') + n.cid + '.md',
      content: '---\n' + Object.entries(front).map(([k, v]) => k + ': ' + yaml(v)).join('\n') + '\n---\n\n# ' + t.title + '\n\n' + (n.body || '') + (links.length ? '\n\n## Links\n\n' + links.join('\n') : '') + '\n' };
  });
  const lines = ['# Time index', ''];
  for (const s of ix.spans) {
    const sn = note(ix.nodes.get(s));
    lines.push('## ' + sn.title + (s === ix.root ? ' (root)' : '') + ' — ' + s, '');
    for (const p of ix.points.filter(p => list(ix.nodes.get(p)?.fields?.during).includes(s))) lines.push('- ' + p + ': ' + note(ix.nodes.get(p)).title);
    lines.push('');
  }
  files.unshift({ path: 'vault/Time index.md', content: lines.join('\n') });
  return files;
}

// The desktop's storyatom.graph/v1.5 file, checked by shape only (the desktop has no import path). Prefixes are rewritten
// here and nowhere else; folded ages, places and modes expand into age_ / subloc_ / mode_ nodes; syn_ comes from the root span.
export function electron(ix) {
  const cidOf = n => {
    const cls = atomClass(n.type);
    if (!isKind(n.type)) return n.cid;
    const target = KINDS[cls]?.export;
    if (!target) return null;
    const slug = n.cid.slice(n.type.length + 1);
    if (cls === 'point') { const m = /^(\d+)$/.exec(slug); return 'chr_' + (m ? m[1].padStart(4, '0') : slug); }
    if (cls === 'wardrobe') { const owner = list(n.fields?.depends_on).find(d => atomClass(ix.nodes.get(d)?.type) === 'character'); return 'state_' + (owner ? owner.replace(/^character_/, '') + '_' : '') + slug; }
    return target + '_' + slug;
  };
  const map = new Map(ix.vault.nodes.map(n => [n.cid, cidOf(n)]));
  const nodes = [], edges = [];
  const byCid = new Map();
  for (const n of ix.vault.nodes) {
    const cid = map.get(n.cid);
    if (!cid) continue;
    const { level, at, during, depends_on, relates_to, unresolved, ages, places, modes, ...fields } = n.fields || {};
    const node = { cid, type: isKind(n.type) ? KINDS[atomClass(n.type)].export : n.type, wave: null, authored_by: 'cloud:vault', fields, body: n.body ?? null };
    nodes.push(node); byCid.set(n.cid, node);
    for (const [items, prefix] of [[ages, 'age'], [places, 'subloc'], [modes, 'mode']]) for (const it of Array.isArray(items) ? items : []) {
      if (!it?.slug) continue;
      const child = prefix + '_' + cid.slice(cid.indexOf('_') + 1) + '_' + it.slug;
      nodes.push({ cid: child, type: prefix, wave: null, authored_by: 'cloud:vault', fields: { ...it, parent: cid }, body: null });
      edges.push({ from_cid: cid, to_cid: child, type: 'owns', authored_by: 'cloud:vault' });
    }
    for (const d of list(depends_on)) if (map.get(d)) edges.push({ from_cid: cid, to_cid: map.get(d), type: 'depends_on', authored_by: 'cloud:vault' });
    for (const r of list(relates_to)) if (map.get(r)) edges.push({ from_cid: cid, to_cid: map.get(r), type: 'related_to', authored_by: 'cloud:vault' });
    for (const p of list(at)) if (map.get(p) && atomClass(n.type) !== 'point') edges.push({ from_cid: cid, to_cid: map.get(p), type: 'participates_in', authored_by: 'cloud:vault' });
  }
  // Field-only kinds land on their host node (genre on syn, era and tone on aes, ...).
  const root = ix.root ? ix.nodes.get(ix.root) : null;
  const syn = { cid: 'syn_' + (root ? root.cid.replace(/^span_/, '') : 'story'), type: 'syn', wave: null, authored_by: 'cloud:vault', fields: { name: root ? note(root).title : 'Synopsis' }, body: root?.body ?? null };
  nodes.unshift(syn);
  for (const n of ix.vault.nodes) {
    const host = FIELD_EXPORT[n.type];
    if (!host) continue;
    const target = host === 'syn' ? syn : nodes.find(x => x.type === host) || null;
    const entry = { id: n.cid, title: note(n).title, body: n.body ?? null };
    if (target) (target.fields[n.type] ||= []).push(entry);
    else syn.fields[n.type] = [...(syn.fields[n.type] || []), entry];
  }
  return { schema: 'storyatom.graph/v1.5', exported_from: 'morpheus-cloud-mcp vault-v1', nodes, edges };
}
