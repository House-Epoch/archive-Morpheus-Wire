// Hybrid run engine: a faithful port of hybrid/src/pipeline.mjs (W0, W1, W2, front compile) and hybrid/src-back/back.mjs
// (W3, W4, W4b, W5, compile) as functions over in-memory state instead of run folders. Same prompts, schemas, task texts,
// snapshots, sharding, effort, wave order and compile; hybrid/ is frozen and only read. Code chooses inputs, organizes,
// indexes and measures; it never checks, gates or repairs a model answer.
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import * as SC from './schemas.mjs';
import * as SB from './schemas-back.mjs';

const read = rel => fs.readFileSync(fileURLToPath(new URL('./' + rel, import.meta.url)), 'utf8');
/** The version stamped on every hybrid run result, so a built graph can be tied to the prompts that built it. Bump on any instruction/schema change. */
export const HYBRID_PROMPT_VERSION = 'hybrid-2';
/** Time points answered per W1 time_graph call: four moments share one cached front instead of re-sending it per moment. */
export const W1_TP_BATCH = 4;
const SOURCE_HEAD = '\n\nSOURCE (the whole source, cut into time points)\n\n';
/** The two fixed system fronts (W0-W2 and W3-W5): their instructions + the whole marked source. */
export const hybridFronts = input => ({ front: read('instructions.md') + SOURCE_HEAD + input.marked, back: read('instructions-back.md') + SOURCE_HEAD + input.marked });

export const WAVES = ['w0', 'w1', 'w2', 'w3', 'w4', 'w4b', 'w5', 'compile'];
export const KINDS = ['time', 'space', 'genre', 'theme', 'setting', 'era', 'principles', 'tone', 'story_time', 'time_of_day', 'world', 'culture', 'existence', 'advancements', 'events', 'characters', 'locations', 'props', 'factions', 'narratives', 'information', 'goals', 'conflicts', 'arcs', 'plot', 'perspective', 'narrator', 'relationships', 'motifs', 'character_interior', 'color', 'media_style', 'sound', 'ambience', 'wardrobe', 'camera', 'action', 'dialogue', 'narrative_voice', 'progression'];

// small helpers (copied from hybrid/src/lib.mjs, which needs a tokenizer and writes run folders)
const pad = n => String(n).padStart(4, '0');
const chunk = (a, n) => Array.from({ length: Math.ceil(a.length / n) }, (_, i) => a.slice(i * n, i * n + n));
const ranges = nums => { const s = [...new Set(nums)].sort((a, b) => a - b), out = []; for (const n of s) { const r = out.at(-1); if (r && n === r[1] + 1) r[1] = n; else out.push([n, n]); } return out.map(([a, b]) => (a === b ? pad(a) : pad(a) + '-' + pad(b))).join(','); };
/** "0001-0040,0050" -> [1..40, 50]; unreadable parts are skipped (indexing, not checking). Ranges stop at MAX_TP so a
 *  typo like "0001-9999999999" cannot spin the loop; callers keep only real time points anyway. */
const MAX_TP = 100000;
function expandRanges(spec) {
  const out = new Set();
  for (const part of String(spec ?? '').split(',')) {
    const m = part.trim().replace(/^tp/i, '').match(/^(\d+)(?:\s*-\s*(?:tp)?(\d+))?$/i); if (!m) continue;
    for (let n = Number(m[1]), end = Math.min(MAX_TP, Number(m[2] ?? m[1])); n <= end; n++) out.add(n);
  }
  return [...out].sort((x, y) => x - y);
}
const sl = x => String(x ?? '').normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const isHandle = s => /^(P\d{2,3}|L\d{2,3}|S\d{1,2})$/.test(String(s ?? '').trim());
/** Time of day (TASK time_of_day) is declared once as change points; code tiles every time point from them (indexing only).
 *  A change point holds until the next one, and the first one also holds before its start. Returns { [n]: value | null }. */
const tpOfStart = s => Number(String(s ?? '').match(/\d+/)?.[0] ?? 0);
export function tileTimeOfDay(changes, nums) {
  const cps = (Array.isArray(changes) ? changes : []).map((c, i) => ({ start: tpOfStart(c?.starts_tp), v: String(c?.time_of_day ?? '').trim().toLowerCase() || null, i }))
    .sort((a, b) => a.start - b.start || a.i - b.i);
  const out = {};
  for (const n of nums) { let cur = cps[0]; for (const c of cps) { if (c.start > n) break; cur = c; } out[n] = cur?.v ?? null; }
  return out;
}

// ------------------------------------------------------------------ front: W0, W1, W2, compile
async function runFront({ R, FRONT, TPS, waves, state }) {
  const has = w => waves.has(w);
  if (has('w0')) {
    const jobs = ['roster_people', 'roster_places', 'lane_pool'];
    const res = await R.wave('w0', jobs, task => R.ask({ wave: 'w0', front: FRONT, job: task, task: `TASK ${task}`, schema: SC.single, shard: 0, effort: 'medium' }), { shards: 1 });
    const [pp, pl, ln] = res;
    const people = (pp?.people ?? []).map((p, i) => ({ h: 'P' + String(i + 1).padStart(2, '0'), ...p }));
    // flatten buildings -> places (indexing): the building's own main space, then "Building – room" per room
    const places = []; const hOf = () => 'L' + String(places.length + 1).padStart(2, '0');
    for (const b of pl?.buildings ?? []) {
      const bh = hOf(); places.push({ h: bh, name: b.building, building: b.building, room: null, parent: null, scale: b.scale, int_ext: b.int_ext, first_tp: b.first_tp, walls: b.walls });
      for (const r of b.rooms) places.push({ h: hOf(), name: `${b.building} – ${r.room}`, building: b.building, room: r.room, parent: bh, scale: 'room', int_ext: r.int_ext, first_tp: r.first_tp, walls: r.walls });
    }
    const lanes = (ln?.lanes ?? []).map((l, i) => ({ h: 'S' + (i + 1), ...l }));
    state.W0 = { people, places, lanes };
  }
  const W0 = state.W0;
  if (!W0) return;
  const snapshot0 = ['SNAPSHOT', 'ROSTER PEOPLE (handle | name | kind | aka | persona of)',
    ...W0.people.map(p => `${p.h} | ${p.name} | ${p.kind} | ${p.aka.join('; ') || '-'} | ${p.persona_of ?? '-'}`),
    'ROSTER PLACES (handle | name | scale, or "room of" its building handle | walls 000/060/120/180/240/300, 000 = entrance)',
    ...W0.places.map(p => `${p.h} | ${p.name} | ${p.parent ? 'room of ' + p.parent : p.scale} | ${p.walls ? Object.entries(p.walls).map(([k, v]) => k + ' ' + v).join('; ') : '-'}`),
    'LANES (handle | name | period | order | kind)', ...W0.lanes.map(l => `${l.h} | ${l.name} | ${l.period} | ${l.order} | ${l.kind}`)].join('\n');

  if (has('w1')) {
    const grouped = [['grouped_a', SC.single], ['grouped_b', SC.single], ['grouped_c', SC.single], ['time_of_day', SC.single]];
    // Batched time points (audit #7): W1_TP_BATCH moments per call share the one cached front; a failed batch
    // answers none of its moments and the next start retries that batch from its ledger receipts.
    const batches = chunk(TPS, W1_TP_BATCH).map(tps => ({ tps }));
    // one wave, same snapshot: the grouped calls go out right after the Time Graph warm-ups, on the warmed shard keys
    const nShards = Math.min(24, Math.ceil(TPS.length / 30));
    const jobs = [...batches.slice(0, nShards), ...grouped.map(([task, schema]) => ({ task, schema })), ...batches.slice(nShards)];
    const res = await R.wave('w1', jobs, (j, i) => j.tps
      ? R.ask({ wave: 'w1_time_graph', front: FRONT, cacheWave: 'w1', job: j.tps.length > 1 ? `${j.tps[0].id}-${j.tps.at(-1).id}` : j.tps[0].id, snapshot: snapshot0, task: `TASK time_graph\ntime points: ${j.tps.map(tp => tp.id).join(', ')}`, schema: SC.time_graph_batch, shard: j.tps[0].n - 1, effort: 'low' })
      : R.ask({ wave: 'w1_grouped', front: FRONT, cacheWave: 'w1_grouped', job: j.task, snapshot: snapshot0, task: `TASK ${j.task}`, schema: j.schema, shard: i }), { shards: nShards });
    const byTp = new Map(), byTask = new Map();
    jobs.forEach((j, i) => {
      if (j.tps) for (const a of res[i]?.answers ?? []) { byTp.set(String(a.tp), a); byTp.set(pad(Number(a.tp)), a); }
      else byTask.set(j.task, res[i]);
    });
    state.tg = TPS.map(tp => ({ tp: tp.id, answer: byTp.get(tp.id) ?? null }));
    state.grouped = { a: byTask.get('grouped_a') ?? null, b: byTask.get('grouped_b') ?? null, c: byTask.get('grouped_c') ?? null, tod: byTask.get('time_of_day') ?? null };
  }

  // index the Time Graph (exact-slug merge = same ref string); `newParent` collects the building of each new room
  const newParent = new Map();
  const rosterNameOf = h => [...W0.people, ...W0.places].find(p => p.h === h)?.name;
  const indexTimeGraph = () => {
    const ent = new Map();   // ref -> {ref, kind, names:Set, tps:Set, at:Set}
    const add = (ref, kind, name, n, at) => { const k = String(ref).trim(); const e = ent.get(k) ?? { ref: k, kind, names: new Set(), tps: new Set(), at: new Set() }; e.names.add(name); e.tps.add(n); if (at) e.at.add(at); ent.set(k, e); };
    for (const { tp, answer: a } of state.tg ?? []) {
      if (!a) continue; const n = Number(tp), L = a.location; let at = null;
      if (L?.handle) { at = L.handle.trim(); add(at, 'place', rosterNameOf(at) ?? at, n, null); }
      else if (L?.new_place) {   // id built from the answer's own fields (indexing): building handle or new building, then room
        const np = L.new_place, b = np.building_handle?.trim() || 'newb.' + sl(np.new_building);
        at = `place.${b}.${sl(np.room)}`; add(at, 'place', `${rosterNameOf(b) ?? np.new_building} – ${np.room}`, n, null); newParent.set(at, b);
        if (!np.building_handle && np.new_building) add(b, 'place', np.new_building, n, null);
      }
      for (const c of a.characters ?? []) if (c.on_screen || c.speaks) { const r = c.handle?.trim() || c.new_entry?.slug?.trim(); if (r) add(r, 'person', rosterNameOf(r) ?? c.new_entry?.name ?? r, n, at); }
    }
    return [...ent.values()].map(e => ({ ...e, names: [...e.names], tps: [...e.tps].sort((x, y) => x - y), at: [...e.at] }));
  };

  if (has('w2')) {
    const gr = state.grouped;
    const snapshot2 = snapshot0 + '\n\nWORLDS\n' + (gr?.b?.world ?? []).map(w => `${w.name} | ${w.description}`).join('\n');
    const all = indexTimeGraph();
    const entries = all.filter(e => !isHandle(e.ref)).sort((a, b) => a.kind.localeCompare(b.kind) || a.ref.localeCompare(b.ref));
    const line = e => `${e.ref} | ${e.names.slice(0, 3).join(' / ')} | ${e.kind} | tps ${ranges(e.tps)}${e.at.length ? ' | at ' + e.at.slice(0, 4).join(', ') : ''}`;
    const nameKey = x => sl(String(x).split('–').pop());
    const used = new Map(all.filter(e => isHandle(e.ref)).map(e => [e.ref, e.tps]));
    const sameName = Object.values(W0.places.filter(p => p.parent).reduce((a, p) => { (a[nameKey(p.room)] ??= []).push(p); return a; }, {}))
      .filter(v => new Set(v.map(p => p.parent)).size > 1);
    const sameLines = sameName.map(v => v.map(p => `${p.h} ${p.name} (room of ${p.parent}; tps ${ranges(used.get(p.h) ?? [])})`).join('  |  '));
    const packs = chunk(entries, 80); if (!packs.length && sameLines.length) packs.push([]);
    const jobs = [{ task: 'culture', schema: SC.culture, text: 'TASK culture' }, ...packs.map((p, i) => ({ task: 'mopup_bind_' + (i + 1), schema: SC.mopup_bind, text: 'TASK mopup_bind\nnew entries (slug | names | kind | time points | where):\n' + p.map(line).join('\n') + (i === 0 && sameLines.length ? '\n\nroster rooms with the same name under different buildings (decide from the scene headings whether each set is one room; merge into the right handle):\n' + sameLines.join('\n') : '') }))];
    const res = await R.wave('w2', jobs, (j, i, sh) => R.ask({ wave: 'w2', front: FRONT, job: j.task, snapshot: snapshot2, task: j.text, schema: j.schema, shard: sh, effort: j.task.startsWith('mopup_bind') ? 'medium' : 'low' }), { shards: 1 });
    state.w2 = { same_name_rooms: sameLines, culture: res[0], mopup: res.slice(1), new_entries: entries.length, mopup_calls: packs.length };
  }

  // compile: apply exact-slug merges and the model's merges (organizing)
  if (state.tg && (has('w0') || has('w1') || has('w2') || !state.graph)) {
    const ents = indexTimeGraph();
    const w2 = state.w2 ?? { mopup: [] };
    const parent = new Map(); const find = x => { while (parent.has(x) && parent.get(x) !== x) x = parent.get(x); return x; };
    const union = (into, m) => { const a = find(into), b = find(m); if (a !== b) parent.set(b, a); };
    for (const r of w2.mopup ?? []) for (const g of r?.merges ?? []) for (const m of g.members ?? []) if (m !== g.into) union(g.into.trim(), m.trim());
    const roomOf = new Map(newParent); for (const r of w2.mopup ?? []) for (const p of r?.parents ?? []) roomOf.set(p.slug.trim(), p.building.trim());
    const nodes = new Map();
    const rosterName = new Map([...W0.people.map(p => [p.h, p.name]), ...W0.places.map(p => [p.h, p.name])]);
    for (const e of ents) {
      const root = find(e.ref);
      const n = nodes.get(root) ?? { id: root, kind: e.kind, roster: isHandle(root), name: rosterName.get(root) ?? e.names[0], members: [], names: new Set(), tps: new Set() };
      n.members.push(e.ref); e.names.forEach(x => n.names.add(x)); e.tps.forEach(x => n.tps.add(x)); nodes.set(root, n);
    }
    // roster entries never used still exist as nodes
    for (const p of [...W0.people.map(x => ({ ...x, kind: 'person' })), ...W0.places.map(x => ({ ...x, kind: 'place' }))]) if (!nodes.has(p.h)) nodes.set(p.h, { id: p.h, kind: p.kind, roster: true, name: p.name, members: [p.h], names: new Set([p.name]), tps: new Set() });
    const graph = { people: [], places: [] };
    for (const n of nodes.values()) {
      const rp = W0.places.find(p => p.h === n.id);
      const out = { id: n.id, name: n.name, roster: n.roster, members: n.members, names: [...n.names], tps: ranges([...n.tps]), tp_count: n.tps.size };
      if (n.kind === 'place') graph.places.push({ ...out, building: rp?.building ?? null, room: rp?.room ?? null, parent: rp ? rp.parent : roomOf.get(n.id) ?? null, walls: rp?.walls ?? null });
      else { const rp = W0.people.find(p => p.h === n.id); graph.people.push({ ...out, kind: rp?.kind ?? null, aka: rp?.aka ?? [], persona_of: rp?.persona_of ?? null, persona_physical: rp?.persona_physical ?? null, persona_revealed_tp: rp?.persona_revealed_tp ?? null }); }
    }
    state.graph = graph;
  }
}

// ------------------------------------------------------------------ back: W3, W4, W4b, W5, compile
// v4 building answers carry a door slot on every wall; organize them into the flat shape the later waves read
// (views = bearing -> line) plus a doors list with one row per door slot as written (pairing is measured, never repaired).
const isSlotted = a => !!a && [a.main_space, ...(a.rooms ?? []).map(r => r.views)].some(v => v && typeof Object.values(v)[0] === 'object');
function flatBuilding(a) {
  if (!isSlotted(a)) return a;
  const flat = v => (v ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x.view])) : null), doors = [];
  const slots = (id, v) => { for (const [k, x] of Object.entries(v ?? {})) if (x.door) doors.push({ name: x.door.name, a: id, a_wall: k, b: x.door.to, b_wall: x.door.to_wall, look: x.view }); };
  slots(a.id, a.main_space); for (const r of a.rooms ?? []) slots(r.id, r.views);
  return { id: a.id, facing: a.facing, ...(a.door_plan ? { door_plan: a.door_plan } : {}), exterior: a.exterior, main_space: flat(a.main_space), rooms: (a.rooms ?? []).map(r => ({ id: r.id, views: flat(r.views) })), doors };
}

async function runBack({ R, FRONT, waves, state, back }) {
  const has = w => waves.has(w);
  const { W0, tg: TG, graph: G, grouped: GR, w2: W2 = {} } = state;
  if (!W0 || !TG || !G || !GR) throw new Error('HYBRID_FRONT_MISSING: the back waves need the front state (W0, tg, grouped, graph)');
  const nodeOf = new Map();   // any member ref (handle or slug) -> graph node id
  for (const n of [...G.people, ...G.places]) for (const m of n.members) nodeOf.set(m, n.id);
  const nameOf = new Map([...G.people, ...G.places].map(n => [n.id, n.name]));
  const placeRef = L => {
    if (!L) return null;
    if (L.handle) return L.handle.trim();
    if (L.new_place) { const np = L.new_place, b = np.building_handle?.trim() || 'newb.' + sl(np.new_building); return `place.${b}.${sl(np.room)}`; }
    return null;
  };
  const TP = TG.map(({ tp, answer: a }) => {
    const n = Number(tp);
    if (!a) return { n, id: tp, place: null, people: [], props: [], wardrobe: [], answer: null };
    const pr = placeRef(a.location), place = pr ? nodeOf.get(pr) ?? pr : null;
    const people = [...new Set((a.characters ?? []).filter(c => c.on_screen || c.speaks).map(c => c.handle?.trim() || c.new_entry?.slug?.trim()).filter(Boolean).map(r => nodeOf.get(r) ?? r))];
    const props = (a.props ?? []).map(p => ({ id: 'prop.' + sl(p.name), name: p.name, held_by: p.held_by ? nodeOf.get(p.held_by.trim()) ?? p.held_by.trim() : null })).filter(p => p.id !== 'prop.');
    const wardrobe = (a.wardrobe ?? []).map(w => ({ who: nodeOf.get(String(w.who).trim()) ?? String(w.who).trim(), wearing: w.wearing }));
    return { n, id: tp, place, people, props, wardrobe, answer: a };
  });
  const byN = new Map(TP.map(t => [t.n, t]));
  const ALL_TPS = TP.map(t => t.n);
  const PEOPLE = G.people.filter(p => p.tp_count), PLACES = G.places;
  const PROPS = new Map();
  for (const t of TP) for (const p of t.props) { const e = PROPS.get(p.id) ?? { id: p.id, names: new Set(), tps: new Set(), held: new Set() }; e.names.add(p.name); e.tps.add(t.n); if (p.held_by) e.held.add(p.held_by); PROPS.set(p.id, e); }
  const BUILDINGS = PLACES.filter(p => !p.parent);
  const roomsOf = b => PLACES.filter(p => p.parent === b.id);

  // the graph snapshot (cached, same for every Wave 3 call)
  const wallsLine = w => (w ? ['000', '060', '120', '180', '240', '300'].map(k => `${k} ${w[k]}`).join('; ') : '-');
  const snapG = ['SNAPSHOT', 'PEOPLE (id | name | kind | aka | persona of | on screen)',
    ...PEOPLE.map(p => `${p.id} | ${p.name} | ${p.kind ?? (p.id.split('.')[0])} | ${(p.aka ?? []).join('; ') || '-'} | ${p.persona_of ?? '-'} | ${p.tp_count} tps from ${p.tps.slice(0, 4)}`),
    'PLACES (id | name | top-level scale or "room of" its building | walls 000/060/120/180/240/300, 000 = entrance)',
    ...PLACES.map(p => `${p.id} | ${p.name} | ${p.parent ? 'room of ' + p.parent : (W0.places.find(x => x.h === p.id)?.scale ?? 'building')} | ${wallsLine(p.walls)}`),
    'LANES (id | name | period | order | kind)', ...W0.lanes.map(l => `${l.h} | ${l.name} | ${l.period} | ${l.order} | ${l.kind}`)].join('\n');

  // W3 enrich
  if (has('w3')) {
    const entityTask = p => {
      const tps = TP.filter(t => t.people.includes(p.id));
      const byPlace = new Map(); for (const t of tps) byPlace.set(t.place ?? '-', [...(byPlace.get(t.place ?? '-') ?? []), t.n]);
      const ward = []; let last = '';
      for (const t of tps) for (const w of t.wardrobe) if (w.who === p.id && w.wearing.toLowerCase() !== last) { last = w.wearing.toLowerCase(); ward.push(`${pad(t.n)} ${w.wearing}`); }
      return `TASK enrich_entity\nid: ${p.id} | ${p.name} | ${p.kind ?? p.id.split('.')[0]}\non screen (place: time points):\n${[...byPlace].map(([pl, ns]) => `${pl} ${nameOf.get(pl) ?? ''}: ${ranges(ns)}`).join('\n')}\nwardrobe lines from the Time Graph:\n${ward.join('\n') || '-'}`;
    };
    const propTask = e => `TASK enrich_prop\nid: ${e.id} | names: ${[...e.names].slice(0, 5).join(' / ')}\nseen: ${ranges([...e.tps])}\nheld by: ${[...e.held].join(', ') || '-'}`;
    const buildingTask = b => `TASK enrich_building\nbuilding: ${b.id} | ${b.name} | walls ${wallsLine(b.walls)} | scenes ${b.tps || '-'}\nrooms (id | name | walls | scenes):\n${roomsOf(b).map(r => `${r.id} | ${r.name} | ${wallsLine(r.walls)} | ${r.tps || '-'}`).join('\n') || '-'}`;
    const props = [...PROPS.values()];
    // three sub-waves side by side, 16 in flight each (48 total)
    const [ent, prp, bld] = await Promise.all([
      R.wave('w3_entity', PEOPLE, (p, i, sh) => R.ask({ wave: 'w3_entity', front: FRONT, job: p.id, snapshot: snapG, task: entityTask(p), schema: SB.enrich_entity, shard: sh, effort: 'medium' }), { inFlight: 16 }),
      R.wave('w3_prop', props, (e, i, sh) => R.ask({ wave: 'w3_prop', front: FRONT, job: e.id, snapshot: snapG, task: propTask(e), schema: SB.enrich_prop, shard: sh, effort: 'medium' }), { inFlight: 16 }),
      R.wave('w3_building', BUILDINGS, (b, i, sh) => R.ask({ wave: 'w3_building', front: FRONT, job: b.id, snapshot: snapG, task: buildingTask(b), schema: SB.enrich_building, shard: sh, effort: 'medium' }), { inFlight: 16 }),
    ]);
    back.w3 = {
      entities: PEOPLE.map((p, i) => ({ id: p.id, name: p.name, on_screen: ranges(TP.filter(t => t.people.includes(p.id)).map(t => t.n)), answer: ent[i] })),
      props: props.map((e, i) => ({ id: e.id, names: [...e.names], seen: ranges([...e.tps]), answer: prp[i] })),
      buildings: BUILDINGS.map((b, i) => ({ id: b.id, name: b.name, rooms: roomsOf(b).map(r => r.id), answer: flatBuilding(bld[i]), ...(isSlotted(bld[i]) ? { raw: bld[i] } : {}) })),
    };
  }

  // wardrobe: the model declares change points (starts_tp + cause); code tiles each person's timeline (indexing only).
  // A state holds until the next change point; the first state also holds before its start. Ids <entity>.w<n> in story order.
  const W3 = back.w3 ?? null;
  const tpNum = s => Number(String(s ?? '').match(/\d+/)?.[0] ?? 0);
  const wardrobeStates = [], WIN = new Map();   // who -> [{id, from, end}]: a state's holding window
  const ACTIVE = { get: k => { const [who, n] = k.split('|'); return WIN.get(who)?.find(w => +n >= w.from && +n <= w.end)?.id; } };   // `${who}|${n}` -> state id
  for (const e of W3?.entities ?? []) {
    const ws = (e.answer?.wardrobe ?? []).map(w => ({ ...w, start: tpNum(w.starts_tp ?? w.spans) })).sort((a, b) => a.start - b.start);
    const on = TP.filter(t => t.people.includes(e.id)).map(t => t.n);
    ws.forEach((w, i) => {
      const from = i === 0 ? 1 : w.start, end = i + 1 < ws.length ? ws[i + 1].start - 1 : ALL_TPS.at(-1), id = `${e.id}.w${i + 1}`;
      const tps = on.filter(n => n >= from && n <= end);
      wardrobeStates.push({ id, who: e.id, ...w, holds: `${pad(Math.max(from, on[0] ?? from))}-${pad(end)}`, spans: ranges(tps) });
      WIN.set(e.id, [...(WIN.get(e.id) ?? []), { id, from, end }]);
    });
  }

  // W4 L5 (+ the L4 kinds no earlier wave gives: factions, narratives, information)
  const eventsLine = (GR.c?.events ?? []).map(e => `${e.name} | ${e.time_points} | ${e.summary}`).join('\n');
  const snap4 = snapG + '\n\nWORLDS\n' + (GR.b?.world ?? []).map(w => `${w.name} | ${w.description}`).join('\n') + '\n\nCULTURES\n' + (W2.culture?.cultures ?? []).map(c => `${c.name} | world ${c.world}`).join('\n') + '\n\nEVENTS (name | time points | summary)\n' + eventsLine;
  if (has('w4')) {
    const jobs = ['l5_story', 'l5_frame', 'l5_interior'];
    const res = await R.wave('w4_l5', jobs, j => R.ask({ wave: 'w4_l5', front: FRONT, job: j, snapshot: snap4, task: `TASK ${j}`, schema: SB.single_back, shard: 0, effort: 'medium' }), { shards: 1 });
    back.w4 = Object.fromEntries(jobs.map((j, i) => [j, res[i]]));
  }
  if (has('w4b')) {
    const s = back.w4?.l5_story ?? {};
    const snap4b = snap4 + '\n\nPLOT\n' + (s.plot ?? []).map(p => `${p.beat} | ${p.spans} | ${p.summary}`).join('\n') + '\n\nARCS\n' + (s.arcs ?? []).map(a => `${a.who} | ${a.start} -> ${a.turn} -> ${a.end}`).join('\n');
    const res = await R.wave('w4b_l6', ['l6_pre_storyboard'], j => R.ask({ wave: 'w4b_l6', front: FRONT, job: j, snapshot: snap4b, task: `TASK ${j}`, schema: SB.single_back, shard: 0, effort: 'medium' }), { shards: 1 });
    back.w4b = { l6_pre_storyboard: res[0], media_style: { kind: 'media_style', style_ref: 'media:style_reference (supplied style reference image, role style_ref; not generated here)', text_mirror: null } };
  }

  // declared walls per place (roster anchors, else the building enrichment's views)
  const declared = new Map();
  for (const p of PLACES) if (p.walls) declared.set(p.id, p.walls);
  for (const b of W3?.buildings ?? []) {
    const a = b.answer; if (!a) continue;
    for (const r of a.rooms ?? []) if (!declared.has(r.id) && r.views) declared.set(r.id, r.views);
    if (!declared.has(b.id) && (a.main_space || a.exterior)) declared.set(b.id, a.main_space ?? a.exterior);
  }
  const short = s => String(s ?? '').split(/\s+/).slice(0, 8).join(' ');

  // W5 staging
  if (has('w5')) {
    const snap5 = ['SNAPSHOT', 'PEOPLE (id | name | kind | persona of)', ...PEOPLE.map(p => `${p.id} | ${p.name} | ${p.kind ?? p.id.split('.')[0]} | ${p.persona_of ?? '-'}`),
      'PLACES (id | name | room of | declared walls, 000 = entrance)', ...PLACES.map(p => `${p.id} | ${p.name} | ${p.parent ?? '-'} | ${declared.has(p.id) ? ['000', '060', '120', '180', '240', '300'].map(k => `${k} ${short(declared.get(p.id)[k])}`).join('; ') : 'none'}`),
      'WARDROBE STATES (id | who | occasion | holds | headwear / top / bottoms / footwear | condition)', ...wardrobeStates.map(w => `${w.id} | ${w.who} | ${w.occasion} | ${w.holds} | ${[w.headwear, w.top, w.bottoms, w.footwear].map(x => short(x?.v)).join(' / ')} | ${short(w.condition)}`)].join('\n');
    // the active wardrobe state per person comes from the code tiling; staging is given it, never asked to pick
    const line = t => t ? `${pad(t.n)} | place ${t.place ?? '-'} ${nameOf.get(t.place) ?? ''} | on screen: ${t.people.map(id => `${id} ${nameOf.get(id) ?? ''} [wearing ${ACTIVE.get(`${id}|${t.n}`) ?? '-'}]`).join(', ') || 'nobody'} | shot ${t.answer?.camera?.shot ?? '-'} | ${String(t.answer?.action ?? '').slice(0, 220)}` : 'none';
    const boards = chunk(ALL_TPS, 4);
    const task = b => `TASK staging\nboard ${ranges(b)}\nhalo before: ${line(byN.get(b[0] - 1))}\n${b.map(n => line(byN.get(n))).join('\n')}\nhalo after: ${line(byN.get(b.at(-1) + 1))}`;
    const res = await R.wave('w5_staging', boards, (b, i, sh) => R.ask({ wave: 'w5_staging', front: FRONT, job: ranges(b), snapshot: snap5, task: task(b), schema: SB.staging, shard: sh }));
    back.w5 = { boards: boards.map((b, i) => ({ board: ranges(b), answer: res[i] })) };
  }

  // compile (code): 40 kinds, time_points + involves from the time point data
  const nodes = []; let kinds = {};
  if (has('compile')) {
    const w4 = back.w4 ?? {}, w4b = back.w4b ?? {}, w5 = back.w5 ?? { boards: [] };
    const resolve = r => nodeOf.get(String(r).trim()) ?? String(r).trim();
    const presentAt = n => { const t = byN.get(n); return t ? [...t.people, ...(t.place ? [t.place] : []), ...t.props.map(p => p.id), ...(t.answer?.story_time ? [t.answer.story_time.trim()] : [])] : []; };   // entities on screen + the moment's lane
    const add = (kind, id, data, tps, extraInvolves = []) => {
      const ts = [...new Set(tps)].filter(n => byN.has(n)).sort((a, b) => a - b);
      const inv = new Set(extraInvolves.map(resolve).filter(Boolean)); for (const n of ts) for (const x of presentAt(n)) inv.add(x);
      nodes.push({ kind, id, fields: data, time_points: ranges(ts), tp_count: ts.length, involves: [...inv].sort() });
    };
    const items = (kind, list) => (list ?? []).forEach((x, i) => add(kind, `${kind}.${i + 1}`, x, expandRanges(x.spans ?? x.time_points), [...(x.involves ?? []), ...(x.members ?? []), ...[x.who, x.a, x.b, x.place].filter(Boolean)]));
    // L1
    add('time', 'time', { time_points_total: ALL_TPS.length, seconds: ALL_TPS.length * 7.5, unit: '25 tokens = 7.5 s' }, ALL_TPS);
    if (GR.a?.space) add('space', 'space', GR.a.space, ALL_TPS);
    for (const k of ['genre', 'theme']) items(k, GR.a?.[k]);
    // L2
    for (const k of ['setting', 'era', 'principles', 'tone']) items(k, GR.a?.[k]);
    for (const l of W0.lanes) add('story_time', l.h, l, TP.filter(t => t.answer?.story_time?.trim() === l.h).map(t => t.n));
    const todByN = tileTimeOfDay(GR.tod?.time_of_day, ALL_TPS);
    const tod = new Map(); for (const n of ALL_TPS) { const v = todByN[n]; if (v) tod.set(v, [...(tod.get(v) ?? []), n]); }
    for (const [v, ns] of tod) add('time_of_day', 'time_of_day.' + sl(v), { value: v }, ns);
    // L3
    for (const k of ['world', 'existence', 'advancements']) items(k, GR.b?.[k]);
    items('culture', W2.culture?.cultures);
    items('events', GR.c?.events);
    // L4
    const ent = new Map((W3?.entities ?? []).map(e => [e.id, e.answer]));
    // on-screen time points: the front graph's own index plus this Time Graph pass; a roster entry the Time Graph never used keeps the roster's first_tp (flagged)
    const rosterFirst = id => { const r = [...W0.people, ...W0.places].find(x => x.h === id); return r?.first_tp ? [Number(String(r.first_tp).replace(/\D/g, ''))] : []; };
    const onTps = (p, own) => { const t = [...new Set([...expandRanges(p.tps), ...own])]; return t.length ? { tps: t, from: 'time graph' } : { tps: rosterFirst(p.id), from: 'roster first_tp' }; };
    for (const p of PEOPLE) add('characters', p.id, { name: p.name, person_kind: p.kind, aka: p.aka, persona_of: p.persona_of, persona_physical: p.persona_physical ?? null, persona_revealed_tp: p.persona_revealed_tp ?? null, identity: ent.get(p.id)?.identity ?? null, count: ent.get(p.id)?.count ?? null, wardrobe: wardrobeStates.filter(w => w.who === p.id).map(w => w.id) }, onTps(p, TP.filter(t => t.people.includes(p.id)).map(t => t.n)).tps);
    const bAns = new Map((W3?.buildings ?? []).map(b => [b.id, b.answer]));
    const roomAns = new Map(); for (const a of bAns.values()) for (const r of a?.rooms ?? []) roomAns.set(r.id, r.views);
    for (const p of PLACES) { const a = bAns.get(p.id), o = onTps(p, [...TP.filter(t => t.place === p.id).map(t => t.n), ...roomsOf(p).flatMap(r => [...expandRanges(r.tps), ...TP.filter(t => t.place === r.id).map(t => t.n)])]);
      add('locations', p.id, { name: p.name, parent: p.parent, walls: p.walls, views: roomAns.get(p.id) ?? a?.main_space ?? null, exterior: a?.exterior ?? null, facing: a?.facing ?? null, doors: a?.doors ?? undefined, time_points_from: o.from }, o.tps); }
    const pAns = new Map((W3?.props ?? []).map(e => [e.id, e.answer]));
    for (const e of PROPS.values()) add('props', e.id, { names: [...e.names], look: pAns.get(e.id)?.look ?? null, owner: pAns.get(e.id)?.owner ?? null, states: pAns.get(e.id)?.states ?? [] }, [...e.tps], [...e.held]);
    for (const k of ['factions', 'narratives', 'information']) items(k, w4.l5_frame?.[k]);
    // L5
    for (const k of ['goals', 'conflicts', 'arcs', 'plot']) items(k, w4.l5_story?.[k]);
    for (const k of ['perspective', 'narrator', 'relationships', 'motifs']) items(k, w4.l5_frame?.[k]);
    items('character_interior', w4.l5_interior?.character_interior);
    // L6
    for (const k of ['color', 'sound', 'ambience', 'progression']) items(k, w4b.l6_pre_storyboard?.[k]);
    if (w4b.media_style) add('media_style', 'media_style', w4b.media_style, ALL_TPS);
    for (const w of wardrobeStates) add('wardrobe', w.id, w, expandRanges(w.spans), [w.who]);
    const frames = new Map(); for (const b of w5.boards) for (const f of b.answer?.frames ?? []) frames.set(Number(String(f.tp).replace(/\D/g, '')), f);
    for (const t of TP) {
      const a = t.answer; if (!a) continue;
      const f = frames.get(t.n);   // the frame's wardrobe is the code-tiled active state (indexing), never a staging pick
      add('camera', 'camera.' + t.id, { time_graph: a.camera, staging: f ? { ...f, visible: (f.visible ?? []).map(v => ({ ...v, wearing: ACTIVE.get(`${resolve(v.id)}|${t.n}`) ?? null })) } : null }, [t.n]);
      if (a.action) add('action', 'action.' + t.id, { text: a.action }, [t.n]);
      if (a.dialogue?.length) add('dialogue', 'dialogue.' + t.id, { lines: a.dialogue }, [t.n]);
      if (a.narrative_voice) add('narrative_voice', 'narrative_voice.' + t.id, { text: a.narrative_voice }, [t.n]);
    }
    kinds = Object.fromEntries(KINDS.map(k => [k, nodes.filter(n => n.kind === k).length]));
  }
  return { nodes, kinds, wardrobe_states: wardrobeStates };
}

/**
 * runHybrid({ input, runner, waves, from }) -> HybridGraph
 *   input  = { points: [{n, id, tp_id, text}], marked }  (service/sa/hybrid/input.mjs)
 *   waves  = subset of WAVES (default all)
 *   from   = a previous result's `front` (W0, tg, grouped, w2, graph), optionally with that result's `back` merged in
 *            ({ ...front, back }), so an enrichment rerun runs only w3..compile. The result's `front` and `back` are
 *            plain JSON state a caller can store and pass back.
 */
export async function runHybrid({ input, runner, waves = WAVES, from = null }) {
  const set = new Set(waves), { front, back: backFront } = hybridFronts(input);
  const TPS = input.points.map((p, i) => ({ n: p.n ?? i + 1, id: p.id ?? pad(p.n ?? i + 1), text: p.text }));
  const state = { W0: from?.W0 ?? null, tg: from?.tg ?? null, grouped: from?.grouped ?? null, w2: from?.w2 ?? null, graph: from?.graph ?? null };
  const back = { ...(from?.back ?? {}) };
  await runFront({ R: runner, FRONT: front, TPS, waves: set, state });
  const out = ['w3', 'w4', 'w4b', 'w5', 'compile'].some(w => set.has(w))
    ? await runBack({ R: runner, FRONT: backFront, waves: set, state, back })
    : { nodes: [], kinds: {}, wardrobe_states: [] };
  runner.save?.();
  return {
    time_points: TPS.length,
    people: state.graph?.people ?? [], places: state.graph?.places ?? [], lanes: state.W0?.lanes ?? [],
    nodes: out.nodes, kinds: out.kinds,
    tg: state.tg ?? [], wardrobe_states: out.wardrobe_states,
    time_of_day_by_tp: tileTimeOfDay(state.grouped?.tod?.time_of_day, TPS.map(t => t.n)),
    metrics: runner.metrics,
    front: { W0: state.W0, tg: state.tg, grouped: state.grouped, w2: state.w2, graph: state.graph },
    back,
  };
}
