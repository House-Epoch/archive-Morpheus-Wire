// Time Graph owners: who speaks, does, holds, wears. Story Atom refuses semantic_relation during extract, so the owners
// Stage 1 saw are written here AFTER the extract loop, through story_atom_change. An owner link that does not resolve is not dropped:
// it is written as `<relation>: <text>` in the notes of the node it belongs to. Level updates (wardrobe worn_by) go in
// a separate earlier call, then versions are re-read; semantic entries for one source node share that node's version and
// one call. A failed write is recorded, never thrown.
import { normName } from './windows.mjs';
import { loadDefs, prepareWrite, sendDeferredNotes, deferredForms } from './skill/schema.mjs';

const RELS = { spoken_by: 'dialogue', done_by: 'action', held_by: 'props', worn_by: 'wardrobe' };
const CHUNK = 150;
const PRESENCE_KINDS = ['characters', 'locations', 'props', 'wardrobe'];

const text = v => (typeof v === 'string' ? v : v == null ? '' : String(v));
const idOf = v => (typeof v === 'string' ? v : v?.id ?? null);
// Time points are their own list in the graph read (not nodes): a note on one is a time_point entry carrying its lines.
const hasTp = (raw, id) => Array.isArray(raw?.time_points) && raw.time_points.some(t => t?.id === id);
const tpNoteEntries = lines => { const by = new Map(); for (const { tp, line } of lines) by.set(tp, [...(by.get(tp) ?? []), line]); return [...by].map(([tp, ls]) => ({ time_point: tp, notes: ls.join('\n') })); };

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

// One story_atom_change. With defs, the forms are first run through prepareWrite against the graph just read (`read`): shape is
// repaired, what does not fit a field is text in notes, EVERYTHING is sent (nothing is skipped), and one prevalidate row is
// recorded. Notes for nodes without an entry in this write follow in their own change. Without defs they are sent as before.
async function change(client, project, forms, ctx = {}) {
  let send = forms;
  let notes = 0, deferred = [];
  const { defs, read, stage, record } = ctx;
  if (stage && record) {
    const row = { kind: 'prevalidate', stage, project };
    if (defs) {
      const p = prepareWrite(defs, read, forms, { label: 'Time Graph' });
      const sent = Object.values(forms).reduce((n, l) => n + l.length, 0), kept = Object.values(p.forms).reduce((n, l) => n + l.length, 0);
      send = p.forms; notes = p.notes_written; deferred = p.deferred;
      Object.assign(row, { sent, kept, skipped: 0, notes_written: notes, reasons: p.reasons, repairs: p.repairs, advisory_count: p.advisory.length, advisory_sample: p.advisory.slice(0, 8),
        ...(p.unattached.length ? { unattached: p.unattached.slice(0, 20) } : {}) });
    } else Object.assign(row, { unavailable: true, note: 'Story Atom definitions not loaded; sent without prevalidation' });
    try { await record(row); } catch { /* recording never blocks */ }
  }
  const count = Object.values(send).reduce((n, l) => n + l.length, 0);
  let res = { written: 0, rejected: 0, skipped: 0, notes_written: notes };
  if (count) {
    try {
      const reply = await client.call('story_atom_change', { project_id: project, forms: send });
      const sc = reply?.structuredContent ?? {};
      const rejected = [...(sc.rejected ?? []), ...(sc.rejected_kinds ?? [])].length;
      if (reply?.isError) res = { ...res, written: 0, rejected: rejected || count, error: text(reply.content?.[0]?.text).slice(0, 600) };
      else res = { ...res, written: sc.written ?? Math.max(0, count - rejected), rejected };
    } catch (e) {
      res = { ...res, written: 0, rejected: count, error: text(e?.message ?? e).slice(0, 600) };
    }
  }
  if (deferred.length) {
    const d = await sendDeferredNotes(client, project, deferred);
    res.written += d.written; res.rejected += d.rejected;
    if (d.error && !res.error) res.error = d.error;
  }
  return res;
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
    const seen = new Map(), label = new Map(), presenceNotes = [];   // kind|normName -> Set(time points); the words as the model gave them
    for (const p of list) {
      const key = p?.kind + '|' + normName(text(p?.name));
      if (!p?.kind || !normName(text(p?.name)) || !p.time_point) {   // nothing to file it under: text on the time point it names, else counted
        const tp = text(p?.time_point);
        if (hasTp(idx.raw, tp)) presenceNotes.push({ tp, line: 'presence (unplaced): ' + [text(p?.kind), text(p?.name)].filter(Boolean).join(' ') });
        else unresolved++;
        continue;
      }
      if (!seen.has(key)) { seen.set(key, new Set()); label.set(key, text(p.kind) + ' ' + text(p.name)); }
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
      if (!nodes) {   // no node of that name yet: the words are text on each time point it names
        for (const t of tps) { if (hasTp(idx.raw, t)) presenceNotes.push({ tp: t, line: 'presence (no node yet): ' + label.get(key) }); else unresolved++; }
        continue;
      }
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
    if (presenceNotes.length) {   // notes on the time points the words name: one notes-only time_point entry each
      const entries = tpNoteEntries(presenceNotes);
      for (let i = 0; i < entries.length; i += CHUNK) {
        const res = await change(client, project, { time_point: entries.slice(i, i + CHUNK) }, { defs: defsLoaded, read: idx.raw, stage: 'time_graph_presence', record });
        written += res.written; rejected += res.rejected;
        if (res.error) errors.push(res.error);
      }
    }
  } catch (e) {
    errors.push(text(e?.message ?? e).slice(0, 600));
  }
  return finish();
}

export async function writeOwners({ client, project, owners, record = async () => {}, report = () => {}, defs }) {
  const list = Array.isArray(owners) ? owners : [];
  if (!list.length) return { given: 0, resolved: 0, unresolved: 0, notes_written: 0, written: 0, rejected: 0, by_relation: {} };
  const t0 = Date.now();
  const by_relation = {};
  // unresolved = owner links with no node at all to carry the text (always 0 in practice); an owner that does not resolve is written as notes (noted)
  let resolved = 0, unresolved = 0, notes_written = 0, written = 0, rejected = 0;
  const errors = [], noteLines = [], tpLines = [];
  const bump = (rel, key, n = 1) => { const r = (by_relation[rel] ||= { given: 0, resolved: 0, noted: 0, written: 0, rejected: 0 }); r[key] += n; };
  const finish = async () => {
    const out = { given: list.length, resolved, unresolved, notes_written, written, rejected, by_relation };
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
      if (!RELS[rel]) {
        // a relation we cannot map to a form kind: text on the owner when that resolves, else there is no node to carry it
        const who = o && typeof o === 'object' ? pickCharacter(idx, o.who, text(o.time_point)) : null;
        if (who) { noteLines.push({ node: who.id, line: `${text(rel) || 'owner'} (inverse): ${text(o?.of)}` }); }
        else { const tp = text(o?.time_point); if (hasTp(idx.raw, tp)) tpLines.push({ tp, line: `${text(rel) || 'owner'} (unplaced): ${text(o?.who)} / ${text(o?.of)}` }); else unresolved++; }   // text on the time point it names
        continue;
      }
      bump(rel, 'given');
      const tp = text(o.time_point);
      const owner = pickCharacter(idx, o.who, tp);
      const item = pickItem(idx, RELS[rel], o.of, tp);
      if (!owner || !item) {
        // not dropped: text on the node the link belongs to (the item), else on the owner
        if (item) { noteLines.push({ node: item.id, line: `${rel}: ${text(o.who)}` }); bump(rel, 'noted'); }
        else if (owner) { noteLines.push({ node: owner.id, line: `${rel} (inverse): ${text(o.of)}` }); bump(rel, 'noted'); }
        else if (hasTp(idx.raw, tp)) { tpLines.push({ tp, line: `${rel} (unplaced): ${text(o.who)} / ${text(o.of)}` }); bump(rel, 'noted'); }   // text on the time point it names
        else unresolved++;
        continue;
      }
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
      written += res.written; rejected += res.rejected; notes_written += res.notes_written ?? 0;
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
      written += res.written; rejected += res.rejected; notes_written += res.notes_written ?? 0;
      if (res.error) errors.push(res.error);
      // by_relation: a clean call credits every entry; a wholly failed call rejects every entry; a partial call credits written entries in order.
      let left = res.written;
      for (const x of c) { if (left > 0) { bump(x.rel, 'written'); left--; } else bump(x.rel, 'rejected'); }
    }

    // (d) owner links that did not resolve: text in notes (a level update, so after the semantic entries moved the versions)
    if (noteLines.length || tpLines.length) {
      idx = indexOf(await readGraph(client, project));
      unresolved += noteLines.filter(x => !idx.byId.has(x.node)).length;   // a node gone from the fresh read: counted, never silent
      const forms = deferredForms(idx.raw, noteLines);
      const tpEntries = tpNoteEntries(tpLines.filter(x => hasTp(idx.raw, x.tp)));
      unresolved += tpLines.length - tpLines.filter(x => hasTp(idx.raw, x.tp)).length;
      if (tpEntries.length) forms.time_point = tpEntries;
      notes_written += noteLines.length + tpLines.length;
      for (const [kind, entries] of Object.entries(forms)) for (let i = 0; i < entries.length; i += CHUNK) {
        const res = await change(client, project, { [kind]: entries.slice(i, i + CHUNK) }, ctx());
        written += res.written; rejected += res.rejected;
        if (res.error) errors.push(res.error);
      }
    }
  } catch (e) {
    errors.push(text(e?.message ?? e).slice(0, 600));
  }
  return finish();
}
