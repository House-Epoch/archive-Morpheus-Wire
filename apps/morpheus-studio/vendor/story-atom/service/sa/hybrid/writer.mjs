// HYBRID WRITER - maps a HybridGraph (service/sa/hybrid/engine.mjs) into the Story Atom store so that Morpheus Wire's read
// tools (story_atom_graph cards, story_atom_node, story_atom_window, story_atom_projects scenes / story_map / readiness,
// story_atom_find) work unchanged. Every mapping is listed in docs/hybrid-wiring.md ("Field mapping").
//
// Rules this file keeps:
//  - Nodes go through createNode / updateNodeMerged (service/sa/nodes.mjs), so sa_node_versions and born_from edges hold.
//  - Code only organizes: it maps names, resolves handles to node ids, indexes time points and composes text from fields the
//    model gave. It never checks, gates or repairs a model answer; a reference that does not resolve stays as the model wrote it.
//  - Provenance (basis evidence|inferred, quote) of every value is kept on the node (fields.field_provenance, provenance, evidence).
//  - Idempotent: every row written here carries fields._hybrid = {key}; a rewrite updates those rows in place (so media links
//    stay), skips unchanged ones, and removes (or, when it holds media, retires) the ones the new graph no longer has.
//    Rows that do not carry _hybrid (user edits that created new nodes, legacy leftovers) are never touched.
import { createNode, updateNodeMerged, isAgentWriter } from '../nodes.mjs';
import { levelOf, kindOf, kindFromId, isAllowedEdge, isKind } from '../level_dag.mjs';
import { nodeId, slug } from '../ids.mjs';
import { stableStringify } from '../cache-assembly.mjs';
import { TIME_OF_DAY } from '../time_points.mjs';
import { raiseFlagOnce } from '../flags.mjs';
import { PERSONA_PHYSICAL } from '../semantics.mjs';

export const HYBRID_WRITER = 'hybrid_build';
const POOL = 8;
const BEARINGS = ['000', '060', '120', '180', '240', '300'];
const PIECES = ['headwear', 'top', 'bottoms', 'footwear'];
const IDENTITY = ['gender', 'age', 'build', 'height', 'face', 'hair', 'skin', 'eyes', 'marks', 'voice'];

const str = v => (typeof v === 'string' ? v.trim() : v == null ? '' : String(v).trim());
const arr = v => (Array.isArray(v) ? v : []);
const uniq = a => [...new Set(a)];
const norm = s => String(s ?? '').normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
const clip = (s, n) => { const t = str(s).replace(/\s+/g, ' '); return t.length > n ? t.slice(0, n - 1).trimEnd() + '…' : t; };
const sl = s => String(s ?? '').normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const isV = v => v && typeof v === 'object' && !Array.isArray(v) && 'v' in v;

/** '0001-0004,0010' (or 'tp0001', '1-3', numbers in free text) -> [1,2,3,4,10]. Indexing only. */
export function expandTimePoints(s) {
  const out = [];
  for (const part of String(s ?? '').split(/[,;]+/)) {
    const m = part.match(/(\d+)\s*(?:-|–|—|to)\s*(?:tp)?(\d+)/i);
    if (m) { const a = +m[1], b = +m[2]; for (let n = Math.min(a, b); n <= Math.max(a, b) && n - Math.min(a, b) < 20000; n++) out.push(n); }
    else for (const d of part.match(/\d+/g) ?? []) out.push(+d);
  }
  return uniq(out).sort((a, b) => a - b);
}

// WP4: a model answer that says there is nothing ("none", "None visible", "not described", "inferred", "unknown") is not a value. It
// is stored as null: the field stays empty and its provenance keeps what was said (field_provenance[k] = {basis, quote, value: null,
// stated}). Commentary a model appends to a value ("(inferred)", "its details are not described") is dropped from the value.
const NON_VALUE = /^(?:none(?: visible| stated| described| given| noted)?|no(?:ne)?\b[^,;]{0,40}\b(?:visible|described|stated|mentioned)|n\/?a|unknown|unspecified|not (?:described|stated|specified|given|mentioned|visible|shown|known)|inferred|-+)[.!]?$/i;
const COMMENTARY = /\s*\((?:inferred|assumed|not (?:described|stated|specified))\)|[;,.]?\s*(?:its|the|their|his|her) details are not (?:described|stated|given)\.?|[;,]?\s*\binferred\b\.?$/gi;
export function scrubValue(x) {
  if (!isV(x)) return { value: x, dropped: null };
  const raw = str(x.v);
  if (!raw) return { value: { ...x, v: '' }, dropped: '' };   // an empty value is no value: null with provenance (stated '')
  if (NON_VALUE.test(raw)) return { value: { ...x, v: '' }, dropped: raw };
  const kept = raw.replace(COMMENTARY, '').trim();
  if (!kept || NON_VALUE.test(kept)) return { value: { ...x, v: '' }, dropped: raw };
  return { value: kept === raw ? x : { ...x, v: kept }, dropped: kept === raw ? null : raw };
}
/** {k: {v,basis,quote}} -> {values (non-values left out), nulls: {k: provenance with value null}} */
function scrubAll(o = {}) {
  const values = {}, nulls = {};
  for (const [k, x] of Object.entries(o ?? {})) {
    const r = scrubValue(x);
    if (r.dropped !== null && isV(r.value) && !str(r.value.v)) { nulls[k] = { basis: x.basis === 'evidence' ? 'evidence' : 'inferred', quote: str(x.quote), value: null, stated: r.dropped }; continue; }
    values[k] = r.value;   // a non-value never stays in the stored identity / look / pieces
  }
  return { values, nulls };
}

/** provenance of a set of {v, basis, quote} values: evidence when every given value is evidence, else inferred. */
function provenanceOf(values) {
  const given = values.filter(x => isV(x) && str(x.v));
  if (!given.length) return {};
  return { provenance: given.every(x => x.basis === 'evidence') ? 'evidence' : 'inferred',
    evidence: given.map(x => str(x.quote)).filter(Boolean).join(' / ') };
}
const fieldProv = o => Object.fromEntries(Object.entries(o).filter(([, x]) => isV(x) && str(x.v)).map(([k, x]) => [k, { basis: x.basis === 'evidence' ? 'evidence' : 'inferred', quote: str(x.quote) }]));
const put = (obj, k, v) => { if (v !== undefined && v !== null && v !== '' && !(Array.isArray(v) && !v.length)) obj[k] = v; };

export async function writeHybridGraph(store, project_id, graph, { input, run = null } = {}) {
  if (!graph || !input?.points?.length) throw new Error('HYBRID_WRITE_INPUT');
  const tpOf = n => input.points[n - 1]?.tp_id ?? null;                       // hybrid time point number -> production id
  const tpIds = ns => uniq(ns.map(tpOf).filter(Boolean));
  const people = arr(graph.people), places = arr(graph.places), gnodes = arr(graph.nodes), tg = arr(graph.tg);
  const NOTE = run ? { run } : {};

  // ------------------------------------------------------------------ the existing hybrid rows (for in-place rewrite)
  const existing = await store.list('sa_nodes', { project_id }, { includeRetired: true });
  const mine = new Map();                                                     // _hybrid.key -> row
  const taken = new Set(existing.map(n => n.id));
  for (const n of existing) if (n.fields?._hybrid?.key) mine.set(n.fields._hybrid.key, n);
  const mineById = new Map([...mine.values()].map(n => [n.id, n]));           // this build's own rows by id (id take-over in reserve)
  // WP5: a row a person or their agent retired (retire, or fold with a replacement) stays retired on a rewrite. Only the build's
  // own retirement (reason 'hybrid rewrite', no written_by) is undone when the graph has the row again. id -> replacement id | null
  const agentRetired = new Map(existing.filter(n => isAgentWriter(n.fields?._retired?.written_by)).map(n => [n.id, typeof n.fields._retired.replacement === 'string' ? n.fields._retired.replacement : null]));
  const lentTps = new Map();                                                  // replacement id -> time points of the folded row
  const edgeRows = await store.list('sa_edges', { project_id });
  const parentsOf = new Map();
  for (const e of edgeRows) { if (!parentsOf.has(e.child_id)) parentsOf.set(e.child_id, []); parentsOf.get(e.child_id).push(e); }

  // ------------------------------------------------------------------ id allocation (stable on rewrite)
  const planned = [];                                                         // {key, hid, kind, id, name, description, fields, tps:[tp ids], refs:Set(hybrid refs), parents:Set(production ids), relations}
  const used = new Set();                                                     // ids of this write
  const idOfKey = new Map();                                                  // key -> production id
  const reserve = (kind, key, name, want = null) => {
    const old = mine.get(key);
    if (old && old.kind === kind && !used.has(old.id)) { used.add(old.id); return old.id; }
    // The key holds the roster handle or slug the model gave (P02, person.L03.customer), and a fresh run can hand the same entity
    // another one. The entity is then still the row this build wrote under the id its kind and name make (character_julie_hart,
    // then _2, _3 for namesakes): that row is taken over and rewritten, instead of a new character_julie_hart_2 beside a removed row
    // (2026-11-09 Julie build: a retry re-minted the ids of 1,062 nodes, which would orphan every media link).
    if (!want && isKind(kind)) {
      const base = nodeId(kind, name || kind);
      for (let i = 1; i <= 50; i++) {
        const cand = i === 1 ? base : `${base}_${i}`, row = mineById.get(cand);
        if (!row) { if (taken.has(cand) || used.has(cand)) continue; break; }
        if (row.kind === kind && !used.has(cand)) { mine.set(key, row); used.add(cand); return cand; }
      }
    }
    const free = id => !taken.has(id) && !used.has(id);
    let id = want && free(want) && (!isKind(kind) || kindFromId(want) === kind) ? want : null;
    if (!id && !isKind(kind)) { id = want; for (let i = 2; !free(id); i++) id = `${want}_${i}`; }
    if (!id) id = nodeId(kind, name || kind, x => !free(x));
    used.add(id); return id;
  };

  // ------------------------------------------------------------------ handle / name resolution
  // WP1: a node's own name (name, names) always beats another node's aka; a name that still points at two nodes resolves to nobody,
  // stays as written (speaker_name, owner_name, ...) and raises one ambiguous_name flag after the write.
  const frontId = new Map();                                                  // any handle, slug or roster id -> graph.people|places id
  const ownNames = new Map(), akaNames = new Map();                           // normalized name -> Set(graph id)
  const note = (m, x, id) => { const k = norm(x); if (k) (m.get(k) ?? m.set(k, new Set()).get(k)).add(id); };
  for (const n of [...people, ...places]) {
    frontId.set(str(n.id), n.id);
    for (const m of arr(n.members)) frontId.set(str(m), n.id);
    for (const x of [n.name, ...arr(n.names)]) note(ownNames, x, n.id);
    for (const x of arr(n.aka)) note(akaNames, x, n.id);
  }
  const propNodes = gnodes.filter(n => n.kind === 'props');
  for (const p of propNodes) { frontId.set(str(p.id), p.id); for (const x of arr(p.fields?.names)) note(ownNames, x, p.id); }
  const ambiguous = new Map();                                                // normalized name -> {name, candidates}
  const byName = r => {
    const k = norm(r); if (!k) return null;
    const hit = ownNames.get(k) ?? akaNames.get(k);
    if (!hit) return null;
    if (hit.size === 1) return [...hit][0];
    if (!ambiguous.has(k)) ambiguous.set(k, { name: str(r), candidates: [...hit] });
    return null;
  };
  // roster handle -> canonical name, for stored text only (ids, keys and relation targets keep the handle)
  const handleName = new Map();
  for (const n of [...people, ...places]) if (ROSTER_HANDLE.test(str(n.id)) && norm(n.name)) handleName.set(str(n.id), n.name);
  for (const n of [...people, ...places]) for (const m of arr(n.members)) if (ROSTER_HANDLE.test(str(m)) && !handleName.has(str(m)) && norm(n.name)) handleName.set(str(m), n.name);
  for (const l of arr(graph.lanes)) if (ROSTER_HANDLE.test(str(l?.h)) && norm(l.name)) handleName.set(str(l.h), str(l.name));
  const swap = v => swapHandles(v, handleName);
  const hid = ref => { const r = str(ref); return !r ? null : frontId.get(r) ?? byName(r) ?? null; };   // -> hybrid graph id | null
  const prodOf = new Map();                                                   // hybrid graph id -> production node id (filled as nodes are allocated)
  const ref = r => { const h = hid(r); return h ? prodOf.get(h) ?? null : null; };
  const nameOfProd = new Map();                                               // production id -> name
  const label = r => { const p = ref(r); return p ? nameOfProd.get(p) ?? str(r) : str(r); };

  // ------------------------------------------------------------------ the Time Graph index (organizing only)
  const placeRef = L => {
    if (!L) return null;
    if (L.handle) return str(L.handle);
    if (L.new_place) { const np = L.new_place, b = str(np.building_handle) || 'newb.' + sl(np.new_building); return `place.${b}.${sl(np.room)}`; }
    return null;
  };
  const TP = new Map();                                                       // n -> {n, tp, answer, place(hybrid id), people:[{h, on_screen, speaks, doing}], props:[{h|null, name, held_by}]}
  for (const { tp, answer: a } of tg) {
    const n = Number(String(tp).replace(/\D/g, ''));
    if (!a) { TP.set(n, { n, tp: tpOf(n), answer: null, place: null, people: [], props: [] }); continue; }
    const pr = placeRef(a.location);
    const seen = new Map();
    for (const c of arr(a.characters)) {
      const h = hid(c.handle) ?? hid(c.new_entry?.slug) ?? hid(c.new_entry?.name);
      if (!h || !(c.on_screen || c.speaks)) continue;
      const e = seen.get(h) ?? { h, on_screen: false, speaks: false, doing: '' };
      e.on_screen ||= !!c.on_screen; e.speaks ||= !!c.speaks; if (str(c.doing) && !e.doing) e.doing = str(c.doing);
      seen.set(h, e);
    }
    TP.set(n, { n, tp: tpOf(n), answer: a, place: pr ? hid(pr) ?? pr : null, people: [...seen.values()],
      props: arr(a.props).map(p => ({ h: hid(p.ref) ?? hid(p.name), name: str(p.name), held_by: p.held_by ? hid(p.held_by) : null })) });
  }
  const tpsWhere = f => [...TP.values()].filter(f).map(t => t.n);

  // ------------------------------------------------------------------ plan the nodes
  const add = ({ kind, hid: h = null, key = null, name, description = null, fields = {}, tps = [], refs = [], parents = [], relations = [], pre = null }) => {
    const k = key ?? `${kind}|${h ?? name}|${norm(name)}`;   // keys come from the raw name, so a rewrite keeps its rows (and ids)
    // WP4: the id and the name are built from the text with roster handles swapped for names; a handle with no roster name is
    // dropped from both (it never enters an id or a name). A row an earlier build wrote keeps its id through its key.
    const text = VERBATIM_NAME_KINDS.has(kind) ? swap(name) : dropHandles(swap(name));            // every stored text value: roster handles -> names
    const id = pre ?? reserve(kind, k, text || kind);
    if (h) prodOf.set(h, id);
    nameOfProd.set(id, text);
    planned.push({ key: k, hid: h, kind, id, name: clip(text, 160) || kind, description: swap(description) || null, fields: { ...swap(fields), _hybrid: { key: k, ...NOTE } },
      tps: uniq(tps).filter(Boolean), refs, parents, relations });
    return id;
  };
  const byKind = k => gnodes.filter(n => n.kind === k);
  const tpsOfNode = n => tpIds(expandTimePoints(n.time_points));

  // --- people -> characters (before everything that points at them)
  const peopleById = new Map(people.map(p => [p.id, p]));
  for (const n of byKind('characters')) {
    const f = n.fields ?? {}, p = peopleById.get(n.id) ?? {}, { values: idt, nulls: idtNull } = scrubAll(f.identity ?? {});
    const out = {};
    put(out, 'hybrid_id', n.id); put(out, 'person_kind', f.person_kind ?? p.kind); put(out, 'aka', arr(f.aka ?? p.aka));
    put(out, 'people', Number.isFinite(f.count) && f.count > 0 ? f.count : undefined);
    if ((f.person_kind ?? p.kind) === 'animal') out.species = 'animal';
    for (const k of ['age', 'build', 'face', 'skin', 'eyes', 'voice', 'gender', 'height']) if (isV(idt[k])) put(out, k, str(idt[k].v));
    if (isV(idt.hair)) { put(out, 'hair_color', str(idt.hair.v)); }
    if (isV(idt.marks) && str(idt.marks.v)) out.marks = [str(idt.marks.v)];
    put(out, 'appearance', [idt.gender, idt.height].filter(isV).map(x => str(x.v)).filter(Boolean).join(', '));
    if (Object.keys(idt).length) { out.identity = idt; out.field_provenance = { ...fieldProv(idt), ...idtNull }; Object.assign(out, provenanceOf(IDENTITY.map(k => idt[k]))); }
    const presence = uniq([...expandTimePoints(n.time_points), ...tpsWhere(t => t.people.some(x => x.h === n.id))]);
    add({ kind: 'characters', hid: n.id, name: f.name ?? p.name ?? n.id, fields: out, tps: tpIds(presence), refs: [] });
    // WP1: persona_of is kept, not dropped as a same-kind parent: resolved after every character has its id (below)
    const persona = str(f.persona_of ?? p.persona_of);
    if (persona) planned.at(-1).persona = { ref: persona, physical: f.persona_physical ?? p.persona_physical ?? null, revealed: f.persona_revealed_tp ?? p.persona_revealed_tp ?? null };
  }
  // persona_of: the relation (physical, revealed_at, the persona's time points) and fields.persona_of; both character nodes stay
  for (const c of planned.filter(x => x.kind === 'characters' && x.persona)) {
    const { ref: r, physical, revealed } = c.persona;
    const target = ref(r);
    if (!target || target === c.id) { c.fields.persona_of_name = swap(r); continue; }
    c.fields.persona_of = target;
    const rn = expandTimePoints(revealed)[0];
    c.relations.push({ relation: 'persona_of', target, time_points: [...c.tps], keep_empty: true,
      ...(PERSONA_PHYSICAL.includes(physical) ? { physical } : {}), revealed_at: rn ? tpOf(rn) : null });
  }
  // --- places -> locations (buildings first so rooms can name their parent)
  const wardrobeOwners = new Map();
  const lf = new Map(byKind('locations').map(n => [n.id, n]));
  const placeOrder = [...places].sort((a, b) => (a.parent ? 1 : 0) - (b.parent ? 1 : 0));
  for (const p of placeOrder) {
    const n = lf.get(p.id), f = n?.fields ?? {};
    const out = { hybrid_id: p.id };
    put(out, 'building', p.building); put(out, 'room', p.room);
    const views = f.views ?? null, ext = f.exterior ?? null;
    put(out, 'walls', f.walls ?? p.walls); put(out, 'views', views); put(out, 'exterior', ext); put(out, 'facing', f.facing);
    if (f.doors?.length) out.doors = f.doors.map(d => ({ ...d, a_node: ref(d.a), b_node: ref(d.b) }));
    const look = BEARINGS.map(b => str((views ?? ext)?.[b])).filter(Boolean).join(' ');
    put(out, 'appearance', look);
    const ie = tpsWhere(t => t.place === p.id).map(n2 => str(TP.get(n2).answer?.location?.int_ext).toUpperCase());
    const inn = ie.filter(x => x === 'INT').length, outt = ie.filter(x => x === 'EXT').length;
    if (inn || outt) out.interior_exterior = inn >= outt ? 'interior' : 'exterior';
    if (p.parent && tpsWhere(t => t.place === p.id).length) out.room_matters = true;
    const presence = uniq([...expandTimePoints(n?.time_points ?? p.tps), ...tpsWhere(t => t.place === p.id)]);
    add({ kind: 'locations', hid: p.id, name: f.name ?? p.name ?? p.id, fields: out, tps: tpIds(presence), refs: [p.parent] });
  }
  for (const pl of planned.filter(x => x.kind === 'locations')) { const p = places.find(x => x.id === pl.hid); if (p?.parent && prodOf.get(p.parent)) pl.fields.parent = prodOf.get(p.parent); }
  // --- props
  for (const n of propNodes) {
    const f0 = n.fields ?? {}, { values: lk, nulls: lkNull } = scrubAll({ look: f0.look }), f = { ...f0, look: lk.look }, out = { hybrid_id: n.id };
    put(out, 'names', arr(f.names)); put(out, 'appearance', isV(f.look) ? str(f.look.v) : '');
    if (isV(f.look) && str(f.look.v)) { out.look = f.look; out.field_provenance = { look: fieldProv({ look: f.look }).look }; Object.assign(out, provenanceOf([f.look])); }
    else if (lkNull.look) out.field_provenance = { look: lkNull.look };
    put(out, 'states', arr(f.states));
    const holders = uniq(tpsWhere(t => t.props.some(p => p.h === n.id && p.held_by)).flatMap(x => TP.get(x).props.filter(p => p.h === n.id && p.held_by).map(p => p.held_by)));
    add({ kind: 'props', hid: n.id, name: arr(f.names)[0] ?? n.id, fields: out, tps: tpsOfNode(n), refs: [f.owner, ...holders], pre: null,
      relations: [] });
    const row = planned.at(-1); row.owner = f.owner ?? null; row.holders = holders;
  }
  // owner after characters exist
  for (const r of planned.filter(x => x.kind === 'props')) {
    const o = ref(r.owner); if (o) r.fields.owner = o; else if (str(r.owner)) r.fields.owner_name = str(r.owner);
    for (const h of r.holders) {
      const target = ref(h); if (!target) continue;
      const own = uniq(tpsWhere(t => t.props.some(p => p.h === r.hid && p.held_by && hid(p.held_by) === hid(h))).map(tpOf)).filter(t => r.tps.includes(t));
      if (own.length) r.relations.push({ relation: 'held_by', target, time_points: own });
    }
  }
  // --- wardrobe states (worn_by, spans)
  const wardrobeAt = new Map();                                               // `${person hid}|${n}` -> wardrobe production id
  for (const n of byKind('wardrobe')) {
    const f = n.fields ?? {}, out = { hybrid_id: n.id };
    const { values: pv, nulls: pieceNull } = scrubAll(Object.fromEntries(PIECES.filter(k => isV(f[k])).map(k => [k, f[k]])));
    const pieces = Object.fromEntries(Object.entries(pv).filter(([, x]) => str(x.v)));
    const who = hid(f.who);
    put(out, 'appearance', PIECES.map(k => str(pieces[k]?.v)).filter(Boolean).join('; '));
    put(out, 'pieces', Object.keys(pieces).length ? pieces : undefined); put(out, 'field_provenance', Object.keys(pieces).length || Object.keys(pieceNull).length ? { ...fieldProv(pieces), ...pieceNull } : undefined);
    Object.assign(out, provenanceOf(PIECES.map(k => pieces[k])));
    for (const k of ['state', 'occasion', 'cause', 'condition', 'starts_tp', 'holds', 'spans']) put(out, k, f[k]);
    put(out, 'carried', arr(f.carried));
    const spans = expandTimePoints(f.spans ?? n.time_points);
    const wname = str(f.state) || str(f.occasion) || n.id;
    add({ kind: 'wardrobe', hid: n.id, name: `${label(f.who)}: ${wname}`, fields: out, tps: tpIds(spans), refs: [f.who] });
    const row = planned.at(-1); row.who = who; row.spans = spans;
    for (const s of spans) if (who) wardrobeAt.set(`${who}|${s}`, row.id);
  }
  for (const r of planned.filter(x => x.kind === 'wardrobe')) { const o = r.who ? prodOf.get(r.who) : null; if (o) r.fields.worn_by = [o]; else if (r.who == null) r.fields.worn_by_name = str(r.refs[0]); }
  // on the character: the ids of its outfit states and the outfits as one line (the card trait "wardrobe: ...")
  for (const c of planned.filter(x => x.kind === 'characters')) {
    const ws = planned.filter(w => w.kind === 'wardrobe' && w.who === c.hid);
    if (!ws.length) continue;
    c.fields.wardrobe_states = ws.map(w => w.id);
    c.fields.wardrobe = clip(ws.map(w => [str(w.fields.state) || str(w.fields.occasion), w.fields.appearance].filter(Boolean).join(': ')).filter(Boolean).join(' | '), 400);
  }

  // --- per time point nodes: camera, action, dialogue, narrative_voice, time_of_day
  const staging = new Map();                                                  // n -> frame (with ids resolved)
  for (const n of byKind('camera')) { const t = n.time_points; const num = expandTimePoints(t)[0]; if (num) staging.set(num, n.fields?.staging ?? null); }
  const frameOf = n => staging.get(n);
  const todEnum = v => { const x = str(v).toLowerCase().replace(/[^a-z]+/g, '_').replace(/^_|_$/g, ''); return TIME_OF_DAY.includes(x) ? x : null; };
  const rowPatch = new Map();                                                 // tp id -> sa_time_points patch
  for (const t of [...TP.values()].sort((a, b) => a.n - b.n)) {
    const a = t.answer; if (!a || !t.tp) continue;
    const tpId = t.tp;
    const place = t.place ? prodOf.get(t.place) ?? null : null;
    const cast = t.people.map(x => prodOf.get(x.h)).filter(Boolean);
    const props = uniq(t.props.map(p => p.h && prodOf.get(p.h)).filter(Boolean));
    const lines = arr(a.dialogue).filter(d => str(d.line));
    const dialogue = lines.map(d => {
      const h = hid(d.speaker), sp = t.people.find(x => x.h === h);
      const e = { line: swap(str(d.line)) };
      const nm = h ? nameOfProd.get(prodOf.get(h)) : swap(str(d.speaker));
      if (nm) e.speaker = nm;
      e.delivery = sp && !sp.on_screen ? 'off_screen' : 'on_camera';
      return e;
    });
    const laneRef = str(a.story_time);
    const laneRow = laneRef ? arr(graph.lanes).find(l => str(l?.h) === laneRef || norm(l?.name) === norm(laneRef)) : null;
    const lane = laneRow ? (swap(str(laneRow.name)) || str(laneRow.kind) || null) : (laneRef ? swap(laneRef) : null);
    rowPatch.set(tpId, { location: place, cast, props, action: swap(str(a.action)) || null, dialogue, time_of_day: todEnum(graph.time_of_day_by_tp?.[t.n]), ...(lane ? { lane } : {}) });

    // camera: the Time Graph's camera plus the staging frame (visible people carry their outfit state)
    const f = frameOf(t.n), cam = a.camera ?? {};
    const camFields = { shot: cam.shot, angle: cam.angle, move: cam.move, subject: cam.subject, time_graph: cam };
    if (f) camFields.staging = stagingOf(f, t);
    add({ kind: 'camera', key: `camera|${tpId}`, name: `camera ${tpId}`, description: [cam.shot, cam.angle, cam.move].filter(Boolean).join(', ') || null,
      fields: { ...clean(camFields), provenance: 'inferred', evidence: '' }, tps: [tpId], pre: tpNodeId('camera', tpId) });
    if (str(a.action)) {
      const doing = t.people.filter(x => x.doing).map(x => ({ who: prodOf.get(x.h) ?? x.h, name: nameOfProd.get(prodOf.get(x.h)) ?? x.h, doing: x.doing }));
      const rel = [];
      for (const x of t.people) { const target = prodOf.get(x.h); if (target) rel.push({ relation: x.doing ? 'done_by' : 'involves', target, time_points: [tpId] }); }
      if (place) rel.push({ relation: 'involves', target: place, time_points: [tpId] });
      for (const p of props) rel.push({ relation: 'involves', target: p, time_points: [tpId] });
      add({ kind: 'action', key: `action|${tpId}`, name: clip(a.action, 110), description: str(a.action),
        fields: clean({ text: str(a.action), doing, provenance: 'inferred', evidence: '' }), tps: [tpId], pre: tpNodeId('action', tpId),
        parents: [...cast, ...(place ? [place] : [])], relations: rel });
    }
    lines.forEach((d, i) => {
      const h = hid(d.speaker), sp = t.people.find(x => x.h === h), spId = h ? prodOf.get(h) : null;
      const fields = { line: str(d.line), start_time_point: tpId, delivery: dialogue[i].delivery, provenance: 'evidence', evidence: str(d.line) };
      if (spId) fields.speaker = spId; else if (str(d.speaker)) fields.speaker_name = str(d.speaker);
      add({ kind: 'dialogue', key: `dialogue|${tpId}|${i + 1}`, name: clip(d.line, 160), description: null, fields, tps: [tpId], pre: tpNodeId('dialogue', tpId, i + 1),
        parents: spId ? [spId] : [], relations: spId ? [{ relation: 'spoken_by', target: spId, time_points: [tpId], ...(sp && !sp.on_screen ? { position: 'off_screen' } : {}) }] : [] });
    });
    if (str(a.narrative_voice)) add({ kind: 'narrative_voice', key: `narrative_voice|${tpId}`, name: clip(a.narrative_voice, 110), description: str(a.narrative_voice),
      fields: { text: str(a.narrative_voice), provenance: 'inferred', evidence: '' }, tps: [tpId], pre: tpNodeId('narrative_voice', tpId) });
  }
  // people's position per place (positioned_at) from the Time Graph
  for (const c of planned.filter(x => x.kind === 'characters')) {
    const at = new Map();
    for (const t of TP.values()) if (t.place && t.tp && t.people.some(x => x.h === c.hid)) at.set(t.place, [...(at.get(t.place) ?? []), t.tp]);
    for (const [pl, tps] of at) { const target = prodOf.get(pl); if (target) c.relations.push({ relation: 'positioned_at', target, time_points: uniq(tps).filter(x => c.tps.includes(x)) }); }
  }
  // prop states -> state nodes (suggested, not confirmed; the person confirms)
  for (const r of planned.filter(x => x.kind === 'props')) {
    arr(r.fields.states).forEach((s, i) => {
      const spans = tpIds(expandTimePoints(s.spans));
      const differences = str(s.look) || str(s.state); if (!differences || !spans.length) return;
      add({ kind: 'state', key: `state|${r.hid}|${i + 1}`, name: `${r.name}: ${clip(differences, 90)}`,
        fields: clean({ of_node: r.id, differences, condition: 'other', cause: str(s.cause), state: str(s.state), provenance: 'inferred', evidence: '' }), tps: spans,
        parents: [r.id], pre: reserve('state', `state|${r.hid}|${i + 1}`, null, `state_${r.id}_${i + 1}`) });
    });
  }

  // staging per board: one information node per 4 time points (the legacy scene staging shape: fields.staging[tp id])
  const boards = new Map();
  for (const [n, f] of staging) { if (!f || !tpOf(n)) continue; const b = Math.floor((n - 1) / 4); (boards.get(b) ?? boards.set(b, []).get(b)).push(n); }
  for (const [, ns] of [...boards].sort((a, b) => a[0] - b[0])) {
    ns.sort((a, b) => a - b);
    const first = tpOf(ns[0]), st = Object.fromEntries(ns.map(n => [tpOf(n), stagingOf(frameOf(n), TP.get(n))]));
    add({ kind: 'information', key: `information|staging|${first}`, name: `scene staging ${first}`, fields: { staging: st, provenance: 'inferred', evidence: '' },
      tps: ns.map(tpOf), pre: reserve('information', `information|staging|${first}`, null, `information_scene_staging_${first}`) });
  }

  // --- every other kind straight from the compiled node (name + description + fields, refs resolved)
  const DONE = new Set(['characters', 'locations', 'props', 'wardrobe', 'camera', 'action', 'dialogue', 'narrative_voice']);
  for (const n of gnodes) {
    if (DONE.has(n.kind) || !isKind(n.kind)) continue;
    const f = n.fields ?? {};
    const nm = itemName(n.kind, f, label) || n.id;
    const out = { ...f, hybrid_id: n.id };
    for (const k of REF_KEYS) if (k in f) { const v = f[k]; const r = Array.isArray(v) ? v.map(ref) : ref(v); if (Array.isArray(r) ? r.some(Boolean) : r) out[k + '_node'] = r; }
    if (!('provenance' in out)) { out.provenance = str(f.quote) ? 'evidence' : 'inferred'; out.evidence = str(f.quote); }
    const refs = REF_KEYS.flatMap(k => (k in f ? arr(Array.isArray(f[k]) ? f[k] : [f[k]]) : []));
    // a person's own interior / narrator role / perspective is a section of that person's character node, not a node of its own.
    // The person is the roster id the item carries (who_id / whose_id); a name is never matched when the id field is there.
    const fold = FOLD[n.kind];
    const personHid = !fold ? null : fold.id in f ? frontId.get(str(f[fold.id])) ?? null : hid(f[fold.by]);
    const person = personHid ? planned.find(c => c.kind === 'characters' && c.hid === personHid) : null;
    if (person) {
      const item = { ...Object.fromEntries(fold.keep.filter(k => str(f[k])).map(k => [k, f[k]])), time_points: tpsOfNode(n), provenance: out.provenance };
      if (str(out.evidence)) item.evidence = out.evidence;
      (person.fields[fold.field] ??= []).push(swap(item));
      continue;
    }
    add({ kind: n.kind, hid: n.id, name: nm, description: itemDesc(n.kind, f), fields: out, tps: tpsOfNode(n), refs });
  }

  // ------------------------------------------------------------------ parents (born_from): DAG-allowed + a reference stated by the model; never same-kind
  const byId = new Map(planned.map(p => [p.id, p]));
  const explicitRefs = p => uniq(p.refs.map(ref).filter(Boolean));
  const mentions = new Map();                                                 // production id -> Set(planned nodes that name it)
  for (const p of planned) for (const r of explicitRefs(p)) { (mentions.get(r) ?? mentions.set(r, new Set()).get(r)).add(p.id); }
  for (const p of planned) {
    const parents = new Set(p.parents);
    for (const r of explicitRefs(p)) { const q = byId.get(r); if (q && q.kind !== p.kind && isAllowedEdge(p.kind, q.kind)) parents.add(r); }
    for (const m of mentions.get(p.id) ?? []) { const q = byId.get(m); if (q && q.kind !== p.kind && isAllowedEdge(p.kind, q.kind)) parents.add(m); }
    p.parents = [...parents].filter(x => x !== p.id && byId.has(x) && byId.get(x).kind !== p.kind && (p.kind === 'state' || isAllowedEdge(p.kind, byId.get(x).kind)));
  }
  // semantic relations must name time points the node holds
  for (const p of planned) {
    const own = new Set(p.tps);
    const rels = p.relations.map(r => ({ ...r, time_points: r.time_points.filter(t => own.has(t)) })).filter(r => (r.time_points.length || r.keep_empty) && byId.has(r.target))
      .map(({ keep_empty, ...r }) => r);
    if (rels.length) p.fields._semantic_relations = rels;
  }

  // ------------------------------------------------------------------ write: parents first (level order), in place when the row exists
  const order = [...planned].sort((a, b) => ((levelOf(a.kind) ?? 4) + (a.kind === 'state' ? 0.5 : 0)) - ((levelOf(b.kind) ?? 4) + (b.kind === 'state' ? 0.5 : 0)));
  const level = p => (p.kind === 'state' ? (levelOf(byId.get(p.parents[0])?.kind) ?? 4) : levelOf(p.kind));
  const rank = p => (level(p) ?? 4) + (p.kind === 'state' ? 0.5 : 0);
  const stats = { nodes: 0, edges: 0, versions: 0, by_kind: {}, created: 0, updated: 0, unchanged: 0, removed: 0, retired: 0 };
  const edgesOf = p => p.parents.map(id => ({ parent_id: id, parent_kind: byId.get(id).kind, status: 'resolved' }));
  const writeOne = async p => {
    if (agentRetired.has(p.id)) {
      const to = agentRetired.get(p.id);
      if (to) lentTps.set(to, [...(lentTps.get(to) ?? []), ...p.tps]);
      stats.retired_kept = (stats.retired_kept ?? 0) + 1; return;
    }
    const old = mine.get(p.key) && mine.get(p.key).id === p.id ? await store.get('sa_nodes', { project_id, id: p.id }, { includeRetired: true }) : null;   // a row this build retired earlier is found again, not re-created (CONFLICT)
    const edges = edgesOf(p);
    stats.nodes++; stats.edges += edges.length; stats.by_kind[p.kind] = (stats.by_kind[p.kind] ?? 0) + 1;
    if (!old) {
      await createNode(store, { project_id, id: p.id, kind: p.kind, level: level(p) ?? null, name: p.name, description: p.description, fields: p.fields, time_points: p.tps, edges, written_by: HYBRID_WRITER });
      stats.created++; stats.versions++; return;
    }
    applyPins(p, old);
    const was =(parentsOf.get(p.id) ?? []).map(e => e.parent_id).sort();
    const same = stableStringify({ n: old.name, d: old.description ?? null, f: comparable(old.fields), t: old.time_points ?? [] }) === stableStringify({ n: p.name, d: p.description, f: comparable(p.fields), t: p.tps })
      && stableStringify(was) === stableStringify([...p.parents].sort()) && !old.fields?._retired;
    if (same) { stats.unchanged++; return; }
    const keep = Object.fromEntries(Object.entries(old.fields ?? {}).filter(([k]) => k.startsWith('_') && !['_hybrid', '_retired', '_semantic_relations'].includes(k)));
    await updateNodeMerged(store, { project_id, id: p.id, written_by: HYBRID_WRITER, reason: 'hybrid rewrite', edges,
      build: () => ({ name: p.name, description: p.description, fields: { ...p.fields, ...keep }, time_points: p.tps }) });
    // a row this build itself retired earlier ('hybrid rewrite') and the graph has again is active again
    if (old.fields?._retired) {
      const cur = await store.get('sa_nodes', { project_id, id: p.id }, { includeRetired: true });
      if (cur?.fields?._retired) { const { _retired, ...rest } = cur.fields; await store.update('sa_nodes', { project_id, id: p.id }, { fields: rest }); }
      stats.revived = (stats.revived ?? 0) + 1;
    }
    stats.updated++; stats.versions++;
  };
  // levels are written one after the other; inside a level the rows are independent
  const levels = [...new Set(order.map(rank))].sort((a, b) => a - b);
  for (const lv of levels) {
    const batch = order.filter(p => rank(p) === lv);
    for (let i = 0; i < batch.length; i += POOL) await Promise.all(batch.slice(i, i + POOL).map(writeOne));
  }

  // ------------------------------------------------------------------ rows of an earlier hybrid write that the graph no longer has
  const keep = new Set(planned.map(p => p.id));
  for (const n of mine.values()) {
    if (keep.has(n.id)) continue;
    if (n.fields?._pinned) { stats.pinned_kept = (stats.pinned_kept ?? 0) + 1; continue; }   // WP5: a node the agent edited is never removed by a rebuild
    if (arr(n.media).length) { await store.update('sa_nodes', { project_id, id: n.id }, { fields: { ...n.fields, _retired: { reason: 'hybrid rewrite', at: new Date().toISOString() } } }); stats.retired++; continue; }
    await store.remove('sa_edges', { project_id, child_id: n.id });
    await store.remove('sa_edges', { project_id, parent_id: n.id });
    await store.remove('sa_node_versions', { project_id, node_id: n.id });
    await store.remove('sa_nodes', { project_id, id: n.id });
    stats.removed++;
  }

  // ------------------------------------------------------------------ the time points (location, cast, props, action, dialogue, time of day)
  // WP5: time points never point at a row the agent retired: a folded row's id becomes its replacement, a retired one drops out;
  // the replacement keeps the folded row's time points.
  if (agentRetired.size) {
    const live = id => (agentRetired.has(id) ? agentRetired.get(id) : id);
    const mapList = v => (Array.isArray(v) ? [...new Set(v.map(live).filter(Boolean))] : v);
    for (const patch of rowPatch.values()) {
      if (Array.isArray(patch.cast)) patch.cast = mapList(patch.cast);
      if (Array.isArray(patch.props)) patch.props = mapList(patch.props);
      if (typeof patch.location === 'string' && agentRetired.has(patch.location)) patch.location = agentRetired.get(patch.location);
    }
    for (const [to, tps] of lentTps) {
      const row = await store.get('sa_nodes', { project_id, id: to });
      if (!row || row.fields?._retired) continue;
      const all = [...new Set([...(row.time_points ?? []), ...tps])];
      if (all.length !== (row.time_points ?? []).length) await store.update('sa_nodes', { project_id, id: to }, { time_points: all });
    }
  }
  for (const [id, patch] of rowPatch) await store.update('sa_time_points', { project_id, id }, patch);
  // ------------------------------------------------------------------ names that point at two nodes: one flag each, nothing guessed
  for (const { name, candidates } of ambiguous.values()) {
    const ids = uniq(candidates.map(h => prodOf.get(h) ?? h));
    await raiseFlagOnce(store, { project_id, kind: 'ambiguous_name', node: null, message: `"${swap(name)}" names more than one node (${ids.join(', ')}); left unresolved. Fix it with story_atom_change (rename or alias).` });
  }

  return { nodes: stats.nodes, edges: stats.edges, versions: stats.versions, by_kind: stats.by_kind,
    created: stats.created, updated: stats.updated, unchanged: stats.unchanged, removed: stats.removed, retired: stats.retired, time_points: rowPatch.size,
    ...(stats.pinned_kept ? { pinned_kept: stats.pinned_kept } : {}),
    ...(ambiguous.size ? { ambiguous_names: [...ambiguous.values()].map(a => a.name) } : {}) };

  // ------------------------------------------------------------------ helpers that need the closure
  function stagingOf(f, t) {
    if (!f) return null;
    const FORE = { fore: 'foreground', mid: 'midground', back: 'background' }, SIDE = { centre: 'center' };
    const speaks = new Set((t?.people ?? []).filter(x => x.speaks).map(x => x.h));
    const visible = arr(f.visible).map(v => {
      const h = hid(v.id), pid = h ? prodOf.get(h) : null;
      const out = { id: pid ?? str(v.id), screen_position: [SIDE[v.screen] ?? v.screen, FORE[v.depth] ?? v.depth].filter(Boolean).join(', '),
        screen: v.screen, depth: v.depth, facing: v.facing, posture: v.posture, lip_sync: !!(h && speaks.has(h)) };
      const w = h && t ? wardrobeAt.get(`${h}|${t.n}`) : null;
      const wear = prodOf.get(v.wearing) ?? w ?? (v.wearing || null);
      if (wear) out.wearing = wear;
      return out;
    });
    const seen = new Set(arr(f.visible).map(v => hid(v.id)).filter(Boolean));
    const referenced = (t?.people ?? []).filter(x => !seen.has(x.h)).map(x => prodOf.get(x.h)).filter(Boolean);
    const wall = f.faces ? declaredWall(f.place, f.faces) : null;
    return clean({ place: f.place ? prodOf.get(hid(f.place)) ?? f.place : null, shot: f.shot, angle: f.angle, wall_faced: f.faces, wall_view: wall, why: f.why,
      visible_cast: visible, referenced_cast: referenced, props: arr(f.props), background: f.background, ambient_sound: f.look?.sound, look: f.look });
  }
  function declaredWall(place, bearing) {
    const h = hid(place); const pl = h ? planned.find(x => x.hid === h) : null;
    const w = pl?.fields?.walls ?? pl?.fields?.views ?? null;
    return w && str(w[bearing]) ? str(w[bearing]) : null;
  }
  function tpNodeId(kind, tpId, n = null) {
    const id = `${kindPrefix(kind)}_${tpId}${n ? '_' + n : ''}`;
    const key = n ? `${kind}|${tpId}|${n}` : `${kind}|${tpId}`;
    return reserve(kind, key, `${kind} ${tpId}${n ? ' ' + n : ''}`, id);
  }
}

const kindPrefix = kind => kindOf(kind).id_prefix;
// WP5 pinned agent edits (nodes.mjs pinsOf): what the person or their agent changed on a row stays as they left it on a rewrite:
// the name, the description, each pinned field, each relation they added (kept) or removed (kept out).
const relKey = r => [r?.relation, r?.target, r?.position || ''].join('|');
function applyPins(p, old) {
  const pin = old?.fields?._pinned;
  if (!pin || typeof pin !== 'object') return;
  if (pin.name) p.name = old.name;
  if (pin.description) p.description = old.description ?? null;
  for (const k of Array.isArray(pin.fields) ? pin.fields : []) { if (old.fields?.[k] === undefined) delete p.fields[k]; else p.fields[k] = old.fields[k]; }
  const removed = new Set(Array.isArray(pin.relations_removed) ? pin.relations_removed : []);
  const added = new Set(Array.isArray(pin.relations) ? pin.relations : []);
  const mineRels = (p.fields._semantic_relations ?? []).filter(r => !removed.has(relKey(r)) && !added.has(relKey(r)));
  const theirs = (Array.isArray(old.fields?._semantic_relations) ? old.fields._semantic_relations : []).filter(r => added.has(relKey(r)));
  const rels = [...mineRels, ...theirs];
  if (rels.length) p.fields._semantic_relations = rels; else delete p.fields._semantic_relations;
  p.fields._pinned = pin;
}
// the part of a row a rewrite compares: user/system underscore fields other than _hybrid and the semantic facts are not ours
function comparable(f) { return Object.fromEntries(Object.entries(f ?? {}).filter(([k]) => !k.startsWith('_') || k === '_hybrid' || k === '_semantic_relations')); }
function clean(o) {
  if (Array.isArray(o)) return o;
  const out = {};
  for (const [k, v] of Object.entries(o ?? {})) if (v !== undefined && v !== null && v !== '' && !(Array.isArray(v) && !v.length)) out[k] = v;
  return out;
}

// roster handles as the Time Graph writes them (P01, L03, S2). Stored text swaps them for the roster name; unknown tokens stay.
const ROSTER_HANDLE = /^(P\d{2,3}|L\d{2,3}|S\d{1,2})$/;
const HANDLE_TOKEN = /\b(P\d{2,3}|L\d{2,3}|S\d{1,2})\b/g;
// identity keys: row ids, internal keys, relation targets and node-id lists are never text and never change. Reference fields
// (involves, members, a, b, place, who, ...) are NOT here: their `<field>_node` ids / relations / edges are resolved from the raw
// values first, then the stored field value is the human-readable text with handles swapped for names.
const NOT_TEXT = new Set(['id', 'key', 'hybrid_id', '_hybrid', '_semantic_relations', '_retired', 'target', 'worn_by',
  'wearing', 'of_node', 'parent', 'wardrobe_states']);
const notText = k => NOT_TEXT.has(k) || /_(node|id)$/.test(k);
/** Deterministic word-boundary swap of roster handles inside every string of a value (strings, arrays, nested objects).
 *  Keys in NOT_TEXT and *_node / *_id keys are returned untouched. A handle without a roster name is left as written. */
/** WP4: a roster handle left after the swap has no roster name: it is removed from names and ids (whitespace tidied). */
// An entity's own name is kept as written ('P38 pistol', 'S10 pickup'): a handle-shaped token is only cleaned out of names the
// build composes from references (goals, conflicts, relationships, ...), where a leftover P13 is an unresolved handle.
const VERBATIM_NAME_KINDS = new Set(['characters', 'locations', 'props', 'wardrobe', 'factions']);
export function dropHandles(s) { return typeof s === 'string' ? s.replace(HANDLE_TOKEN, '').replace(/\s+([,.;:!?)])/g, '$1').replace(/\(\s*\)/g, '').replace(/\s{2,}/g, ' ').trim() : s; }
function swapHandles(v, handleName) {
  if (typeof v === 'string') return v.replace(HANDLE_TOKEN, m => handleName.get(m) ?? m);
  if (Array.isArray(v)) return v.map(x => swapHandles(x, handleName));
  if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, notText(k) ? x : swapHandles(x, handleName)]));
  return v;
}

// fields of the compiled item kinds that name another node (handles, names, slugs): resolved to node ids as `<field>_node`
const REF_KEYS = ['involves', 'members', 'who', 'a', 'b', 'place', 'whose', 'learned_by', 'from', 'owner', 'world', 'persona_of'];
// kinds that fold into the character they are about (field = character field, id = the item field holding the person's roster id,
// by = the item field naming the person, used only by answers written before the id field existed)
const FOLD = {
  character_interior: { field: 'interior', id: 'who_id', by: 'who', keep: ['backstory', 'hides', 'believes', 'fears'] },
  narrator: { field: 'narrator', id: 'who_id', by: 'who', keep: ['mode'] },
  perspective: { field: 'perspective', id: 'whose_id', by: 'whose', keep: ['how'] },
};
const NAMERS = {
  goals: (f, l) => `${l(f.who)}: ${f.want}`,
  conflicts: f => f.over || f.sides,
  arcs: (f, l) => `${l(f.who)}: ${f.start} → ${f.end}`,
  plot: f => f.beat,
  perspective: (f, l) => l(f.whose),
  narrator: (f, l) => l(f.who),
  relationships: (f, l) => `${l(f.a)} / ${l(f.b)}${f.bond ? ': ' + f.bond : ''}`,
  motifs: f => f.what,
  information: f => f.what,
  character_interior: (f, l) => l(f.who),
  color: f => arr(f.palette).join(', ') || f.where,
  sound: f => f.effects || f.music,
  ambience: f => f.place,
  progression: f => f.movement,
  time_of_day: f => f.value,
  media_style: () => 'Media style',
  time: () => 'Time',
};
function itemName(kind, f, label) {
  const named = NAMERS[kind]?.(f, label);
  return clip(named || f.name || f.value || '', 160);
}
const DESC_KEYS = ['description', 'summary', 'want', 'bond', 'meaning', 'aim', 'thread', 'change', 'mode', 'how', 'tone', 'reach', 'unit'];
// kinds whose text lives in fields the generic keys above do not name: the description is those fields laid out in order (labels only, no new words)
const sentence = s => (/[.!?]$/.test(s) ? s : s + '.');
const labelled = (lead, pairs) => [str(lead), ...pairs.map(([k, v]) => (str(v) ? `${k}: ${str(v)}` : ''))].filter(Boolean).map(sentence).join(' ') || null;
const DESCRIBE = {
  character_interior: f => labelled(f.backstory, [['Hides', f.hides], ['Believes', f.believes], ['Fears', f.fears]]),
  arcs: f => [f.start, f.turn, f.end].map(str).filter(Boolean).join(' -> ') || null,
  story_time: f => { const meta = [str(f.kind), Number.isFinite(f.order) ? `order ${f.order}` : ''].filter(Boolean).join(', '); return [str(f.period), meta ? `(${meta})` : ''].filter(Boolean).join(' ') || null; },
  information: f => labelled(f.what, [['Learned by', f.learned_by], ['From', f.from]]),
  conflicts: f => labelled(f.sides, [['Over', f.over]]),
  color: f => labelled(arr(f.palette).map(str).filter(Boolean).join(', '), [['Where', f.where]]),
  sound: f => labelled(f.effects, [['Music', f.music]]),
  time_of_day: f => str(f.value) || null,
};
function itemDesc(kind, f) { if (DESCRIBE[kind]) { const d = DESCRIBE[kind](f); if (d) return d; } for (const k of DESC_KEYS) if (typeof f[k] === 'string' && f[k].trim()) return f[k].trim(); return null; }
