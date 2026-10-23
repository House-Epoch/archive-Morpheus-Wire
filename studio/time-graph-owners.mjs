// Time Graph owners: who speaks, does, holds, wears. Story Atom refuses semantic_relation during extract, so the owners
// Stage 1 saw are written here AFTER the extract loop, through story_atom_change. Level updates (wardrobe worn_by) go in
// a separate earlier call, then versions are re-read; semantic entries for one source node share that node's version and
// one call. A failed write is recorded, never thrown.
import { normName } from './windows.mjs';
import { loadDefs, prepareWrite } from './skill/schema.mjs';

const RELS = { spoken_by: 'dialogue', done_by: 'action', held_by: 'props', worn_by: 'wardrobe' };
const CHUNK = 150;
const PRESENCE_KINDS = ['characters', 'locations', 'props', 'wardrobe'];

const text = v => (typeof v === 'string' ? v : v == null ? '' : String(v));
const idOf = v => (typeof v === 'string' ? v : v?.id ?? null);

async function readGraph(client, project) {
  const reply = await client.call('story_atom_graph', { project_id: project });
  return reply?.structuredContent ?? {};
}

function indexOf(graph) {
  const nodes = Array.isArray(graph.nodes) ? graph.nodes : [];
  const byKind = {};
  for (const n of nodes) (byKind[n.kind] ||= []).push(n);
  return { nodes, byKind, byId: new Map(nodes.map(n => [n.id, n])), raw: graph };
}
const at = (n, tp) => Array.isArray(n.time_points) && n.time_points.includes(tp);

function pickCharacter(idx, who, tp) {
  const w = normName(text(who));
  if (!w) return null;
  const named = (idx.byKind.characters || []).filter(n => normName(n.name) === w);
  return named.find(n => at(n, tp)) || named[0] || null;
}

function pickItem(idx, kind, of, tp) {
  const here = (idx.byKind[kind] || []).filter(n => at(n, tp));
  const o = normName(text(of));
  if (o) {
    const exact = here.find(n => normName(n.name) === o);
    if (exact) return exact;
    const part = here.find(n => { const m = normName(n.name); return m && (m.includes(o) || o.includes(m)); });
    if (part) return part;
    // Seen live (Julie): the Time Graph often names an outfit after its wearer ({name: "Milo", appearance: "shirt"}),
    // so the outfit text is in appearance, not in the name.
    const look = here.find(n => { const m = normName(text(n.fields?.appearance)); return m && (m === o || m.includes(o) || o.includes(m)); });
    if (look) return look;
  }
  if ((kind === 'action' || kind === 'wardrobe') && here.length === 1) return here[0];
  return null;
}

// Story Atom's definitions for pre-validation: given, else the cached checkout; null when none is readable.
async function defsOf(given) {
  if (given !== undefined) return given;
  try { return await loadDefs(); } catch { return null; }
}

// One story_atom_change. With defs, the forms are first run through prepareWrite against the graph just read (`read`):
// refused entries are skipped, the rest is sent, and one prevalidate row is recorded. Without defs they are sent as before.
async function change(client, project, forms, ctx = {}) {
  let send = forms;
  let skippedCount = 0;
  const { defs, read, stage, record } = ctx;
  if (stage && record) {
    const row = { kind: 'prevalidate', stage, project };
    if (defs) {
      const p = prepareWrite(defs, read, forms);
      const sent = Object.values(forms).reduce((n, l) => n + l.length, 0), kept = Object.values(p.forms).reduce((n, l) => n + l.length, 0);
      send = p.forms; skippedCount = p.skipped.length;
      Object.assign(row, { sent, kept, skipped: p.skipped.length, reasons: p.reasons, repairs: p.repairs, skipped_sample: p.skipped.slice(0, 8) });
    } else Object.assign(row, { unavailable: true, note: 'Story Atom definitions not loaded; sent without prevalidation' });
    try { await record(row); } catch { /* recording never blocks */ }
  }
  const count = Object.values(send).reduce((n, l) => n + l.length, 0);
  if (!count) return { written: 0, rejected: skippedCount, skipped: skippedCount };
  try {
    const reply = await client.call('story_atom_change', { project_id: project, forms: send });
    const sc = reply?.structuredContent ?? {};
    const rejected = [...(sc.rejected ?? []), ...(sc.rejected_kinds ?? [])].length;
    if (reply?.isError) return { written: 0, rejected: (rejected || count) + skippedCount, skipped: skippedCount, error: text(reply.content?.[0]?.text).slice(0, 600) };
    return { written: sc.written ?? Math.max(0, count - rejected), rejected: rejected + skippedCount, skipped: skippedCount };
  } catch (e) {
    return { written: 0, rejected: count + skippedCount, skipped: skippedCount, error: text(e?.message ?? e).slice(0, 600) };
  }
}

/**
 * Presence: a name Story Atom already holds is only referenced by the extract forms, so the node's own time_points never
 * grew. Here each node (kind + normName(name)) gets the union of its time points and every time point the model's answers
 * listed it at. Story Atom replaces time_points on an update (forms.mjs: values.time_points ?? current), so the union is sent.
 * Bookkeeping of the model's own answer; nothing is filtered. A failed write is recorded, never thrown.
 */
export async function writePresence({ client, project, presence, record = async () => {}, report = () => {}, defs }) {
  const list = Array.isArray(presence) ? presence : [];
  if (!list.length) return { nodes_extended: 0, time_points_added: 0, unresolved: 0, written: 0, rejected: 0 };
  const t0 = Date.now();
  let nodes_extended = 0, time_points_added = 0, unresolved = 0, written = 0, rejected = 0;
  const errors = [];
  const finish = async () => {
    const out = { nodes_extended, time_points_added, unresolved, written, rejected };
    const note = errors.length ? { errors } : {};
    try { await record({ kind: 'time_graph_presence', project, ...out, ...note, ms: Date.now() - t0 }); } catch { /* recording never blocks */ }
    try { report({ type: 'time_graph_presence', ...out, ...note, ms: Date.now() - t0 }); } catch { /* ignore */ }
    return out;
  };
  try {
    const idx = indexOf(await readGraph(client, project));
    const defsLoaded = await defsOf(defs);
    const seen = new Map();   // kind|normName -> Set(time points)
    for (const p of list) {
      const key = p?.kind + '|' + normName(text(p?.name));
      if (!p?.kind || !normName(text(p?.name)) || !p.time_point) continue;
      if (!seen.has(key)) seen.set(key, new Set());
      seen.get(key).add(text(p.time_point));
    }
    const byKey = new Map();
    for (const kind of PRESENCE_KINDS) for (const n of idx.byKind[kind] || []) {
      const k = kind + '|' + normName(n.name);
      if (!byKey.has(k)) byKey.set(k, []);
      byKey.get(k).push(n);
    }
    const updates = [];
    for (const [key, tps] of seen) {
      const nodes = byKey.get(key);
      if (!nodes) { unresolved++; continue; }
      for (const n of nodes) {
        const have = Array.isArray(n.time_points) ? n.time_points : [];
        const fresh = [...tps].filter(t => !have.includes(t));
        if (!fresh.length) continue;
        nodes_extended++; time_points_added += fresh.length;
        updates.push({ kind: n.kind, entry: { node: n.id, expected_version: n.version, time_points: [...have, ...fresh] } });
      }
    }
    for (let i = 0; i < updates.length; i += CHUNK) {
      const forms = {};
      for (const u of updates.slice(i, i + CHUNK)) (forms[u.kind] ||= []).push(u.entry);
      const res = await change(client, project, forms, { defs: defsLoaded, read: idx.raw, stage: 'time_graph_presence', record });
      written += res.written; rejected += res.rejected;
      if (res.error) errors.push(res.error);
    }
  } catch (e) {
    errors.push(text(e?.message ?? e).slice(0, 600));
  }
  return finish();
}

export async function writeOwners({ client, project, owners, record = async () => {}, report = () => {}, defs }) {
  const list = Array.isArray(owners) ? owners : [];
  if (!list.length) return { given: 0, resolved: 0, unresolved: 0, written: 0, rejected: 0, by_relation: {} };
  const t0 = Date.now();
  const by_relation = {};
  let resolved = 0, written = 0, rejected = 0;
  const errors = [];
  const bump = (rel, key, n = 1) => { const r = (by_relation[rel] ||= { given: 0, resolved: 0, written: 0, rejected: 0 }); r[key] += n; };
  const finish = async () => {
    const out = { given: list.length, resolved, unresolved: list.length - resolved, written, rejected, by_relation };
    const note = errors.length ? { errors } : {};
    try { await record({ kind: 'time_graph_owners', project, ...out, ...note, ms: Date.now() - t0 }); } catch { /* recording never blocks */ }
    try { report({ type: 'time_graph_owners', ...out, ...note }); } catch { /* ignore */ }
    return out;
  };

  try {
    let idx = indexOf(await readGraph(client, project));
    const defsLoaded = await defsOf(defs);
    const ctx = () => ({ defs: defsLoaded, read: idx.raw, stage: 'time_graph_owners', record });
    const resolvedItems = [];
    for (const o of list) {
      const rel = o?.rel;
      if (!RELS[rel]) continue;
      bump(rel, 'given');
      const tp = text(o.time_point);
      const owner = pickCharacter(idx, o.who, tp);
      const item = owner && pickItem(idx, RELS[rel], o.of, tp);
      if (!owner || !item) continue;
      resolved++; bump(rel, 'resolved');
      resolvedItems.push({ rel, tp, owner: owner.id, item: item.id });
    }

    // (a) level updates first: wardrobe worn_by
    const worn = new Map();
    for (const r of resolvedItems) if (r.rel === 'worn_by') {
      if (!worn.has(r.item)) worn.set(r.item, { node: idx.byId.get(r.item), ids: new Set() });
      worn.get(r.item).ids.add(r.owner);
    }
    if (worn.size) {
      const entries = [];
      for (const [id, w] of worn) {
        const existing = w.node.fields?.worn_by;
        const ids = new Set((Array.isArray(existing) ? existing : []).map(idOf).filter(Boolean));
        for (const x of w.ids) ids.add(x);
        entries.push({ node: id, expected_version: w.node.version, worn_by: [...ids] });
      }
      const res = await change(client, project, { wardrobe: entries }, ctx());
      written += res.written; rejected += res.rejected;
      bump('worn_by', 'written', res.written); bump('worn_by', 'rejected', res.rejected);
      if (res.error) errors.push(res.error);
      idx = indexOf(await readGraph(client, project)); // (b) versions moved
    }

    // (c) semantic relations, grouped per source node
    const seen = new Set(), groups = new Map();
    for (const r of resolvedItems) {
      if (r.rel === 'worn_by') continue;
      const key = r.item + '|' + r.rel + '|' + r.owner;
      if (seen.has(key)) continue;
      seen.add(key);
      const node = idx.byId.get(r.item);
      if (!node) continue;
      if (!groups.has(r.item)) groups.set(r.item, []);
      groups.get(r.item).push({ rel: r.rel, entry: { node: r.item, expected_version: node.version, operation: 'add', relation: r.rel, target: r.owner, time_points: [r.tp] } });
    }
    const chunks = [];
    let cur = [];
    for (const g of groups.values()) {
      if (cur.length && cur.length + g.length > CHUNK) { chunks.push(cur); cur = []; }
      cur.push(...g);
    }
    if (cur.length) chunks.push(cur);
    for (const c of chunks) {
      const res = await change(client, project, { semantic_relation: c.map(x => x.entry) }, ctx());
      written += res.written; rejected += res.rejected;
      if (res.error) errors.push(res.error);
      // by_relation: a clean call credits every entry; a wholly failed call rejects every entry; a partial call credits written entries in order.
      let left = res.written;
      for (const x of c) { if (left > 0) { bump(x.rel, 'written'); left--; } else bump(x.rel, 'rejected'); }
    }
  } catch (e) {
    errors.push(text(e?.message ?? e).slice(0, 600));
  }
  return finish();
}
