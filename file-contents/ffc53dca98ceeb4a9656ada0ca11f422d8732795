// Hybrid front, Waves 0-2 (PLAN.md v2 steps 0-5). Run:
//   node --env-file=<secrets> src/pipeline.mjs --source julie|exodus --run <name> [--limit N] [--waves w0,w1,w2]
// W0  roster_people + roster_places (wall anchors) + lane_pool, parallel, empty snapshot
// W1  time_graph one call per time point + grouped_a/b/c, all off the snapshot (roster + lanes)
// W2  culture (under the worlds) + mopup_bind of new entries only, off snapshot + worlds
// Code chooses inputs, indexes (handles, exact-slug merge, applying the model's merges) and measures. It never checks answers.
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, cutTimePoints, markedSource, makeRunner, countTokens, ranges, chunk } from './lib.mjs';
import * as SC from './schemas.mjs';

const argv = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, all) => (x.startsWith('--') ? [...a, [x.slice(2), all[i + 1]?.startsWith('--') || all[i + 1] === undefined ? '1' : all[i + 1]]] : a), []));
const RUN = argv.run, OUT = path.join(ROOT, 'runs', 'pipeline', RUN);
const WAVES = new Set((argv.waves || 'w0,w1,w2').split(','));
const SRC_FILE = { julie: 'julie_pdf.txt', exodus: 'exodus.txt' }[argv.source] ?? argv.source;
const cut = cutTimePoints(fs.readFileSync(path.join(ROOT, 'ref', 'sources', SRC_FILE), 'utf8'));
const TPS = cut.points.slice(0, argv.limit ? Number(argv.limit) : Infinity);
const INSTR = fs.readFileSync(path.join(ROOT, 'src', 'instructions.md'), 'utf8');
const FRONT = INSTR + '\n\nSOURCE (the whole source, cut into time points)\n\n' + markedSource(cut);
fs.mkdirSync(OUT, { recursive: true });
const save = (f, v) => fs.writeFileSync(path.join(OUT, f), JSON.stringify(v, null, 1));
const load = f => JSON.parse(fs.readFileSync(path.join(OUT, f), 'utf8'));
save('cut.json', { source: SRC_FILE, time_points: cut.points.length, tokens: cut.points.reduce((a, p) => a + p.tokens, 0), token_sizes: cut.points.reduce((a, p) => { a[p.tokens] = (a[p.tokens] ?? 0) + 1; return a; }, {}), front_tokens: countTokens(FRONT) });

const R = makeRunner({ run: RUN, outDir: OUT, front: FRONT });
R.metrics.source = SRC_FILE; R.metrics.time_points = TPS.length;
const isHandle = s => /^(P\d{2,3}|L\d{2,3}|S\d{1,2})$/.test(String(s ?? '').trim());

// ------------------------------------------------------------------ W0
if (WAVES.has('w0')) {
  const t0 = Date.now();
  const jobs = ['roster_people', 'roster_places', 'lane_pool'];
  const res = await R.wave('w0', jobs, task => R.ask({ wave: 'w0', job: task, task: `TASK ${task}`, schema: SC.single, shard: 0, effort: 'medium' }), { shards: 1 });
  const [pp, pl, ln] = res;
  const people = (pp?.people ?? []).map((p, i) => ({ h: 'P' + String(i + 1).padStart(2, '0'), ...p }));
  // flatten buildings -> places (indexing): the building's own main space, then "Building – room" per room
  const places = []; const hOf = () => 'L' + String(places.length + 1).padStart(2, '0');
  for (const b of pl?.buildings ?? []) {
    const bh = hOf(); places.push({ h: bh, name: b.building, building: b.building, room: null, parent: null, scale: b.scale, int_ext: b.int_ext, first_tp: b.first_tp, walls: b.walls });
    for (const r of b.rooms) places.push({ h: hOf(), name: `${b.building} – ${r.room}`, building: b.building, room: r.room, parent: bh, scale: 'room', int_ext: r.int_ext, first_tp: r.first_tp, walls: r.walls });
  }
  const lanes = (ln?.lanes ?? []).map((l, i) => ({ h: 'S' + (i + 1), ...l }));
  save('w0.json', { people, places, lanes, wall_ms: Date.now() - t0 });
}
const W0 = load('w0.json');
const snapshot0 = ['SNAPSHOT', 'ROSTER PEOPLE (handle | name | kind | aka | persona of)',
  ...W0.people.map(p => `${p.h} | ${p.name} | ${p.kind} | ${p.aka.join('; ') || '-'} | ${p.persona_of ?? '-'}`),
  'ROSTER PLACES (handle | name | scale, or "room of" its building handle | walls 000/060/120/180/240/300, 000 = entrance)',
  ...W0.places.map(p => `${p.h} | ${p.name} | ${p.parent ? 'room of ' + p.parent : p.scale} | ${p.walls ? Object.entries(p.walls).map(([k, v]) => k + ' ' + v).join('; ') : '-'}`),
  'LANES (handle | name | period | order | kind)', ...W0.lanes.map(l => `${l.h} | ${l.name} | ${l.period} | ${l.order} | ${l.kind}`)].join('\n');
R.metrics.snapshot0_tokens = countTokens(snapshot0);

// ------------------------------------------------------------------ W1
if (WAVES.has('w1')) {
  const t0 = Date.now();
  const grouped = [['grouped_a', SC.single], ['grouped_b', SC.single], ['grouped_c', SC.single], ['time_of_day', SC.single]];
  // one wave, same snapshot: the grouped calls go out right after the Time Graph warm-ups, on the warmed shard keys
  const nShards = Math.min(24, Math.ceil(TPS.length / 30));
  const jobs = [...TPS.slice(0, nShards).map(tp => ({ tp })), ...grouped.map(([task, schema]) => ({ task, schema })), ...TPS.slice(nShards).map(tp => ({ tp }))];
  const res = await R.wave('w1', jobs, (j, i, sh) => j.tp
    ? R.ask({ wave: 'w1_time_graph', cacheWave: 'w1', job: j.tp.id, snapshot: snapshot0, task: `TASK time_graph
time point: ${j.tp.id}`, schema: SC.time_graph, shard: j.tp.n - 1 })
    : R.ask({ wave: 'w1_grouped', cacheWave: 'w1_grouped', job: j.task, snapshot: snapshot0, task: `TASK ${j.task}`, schema: j.schema, shard: i }), { shards: nShards });
  const tg = TPS.map(tp => res[jobs.findIndex(j => j.tp === tp)]);
  const gr = grouped.map(([task]) => res[jobs.findIndex(j => j.task === task)]);
  save('tg.json', TPS.map((tp, i) => ({ tp: tp.id, answer: tg[i] })));
  save('grouped.json', { a: gr[0], b: gr[1], c: gr[2], tod: gr[3] });
  R.metrics.w1_wall_ms = Date.now() - t0;
}

// ------------------------------------------------------------------ index the Time Graph (exact-slug merge = same ref string)
const newParent = new Map();
const rosterNameOf = h => [...W0.people, ...W0.places].find(p => p.h === h)?.name;
const sl = x => String(x ?? '').normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
function indexTimeGraph() {
  const tg = load('tg.json');
  const ent = new Map();   // ref -> {ref, kind, names:Set, tps:Set, at:Set}
  const add = (ref, kind, name, n, at) => { const k = String(ref).trim(); const e = ent.get(k) ?? { ref: k, kind, names: new Set(), tps: new Set(), at: new Set() }; e.names.add(name); e.tps.add(n); if (at) e.at.add(at); ent.set(k, e); };
  for (const { tp, answer: a } of tg) {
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
}

// ------------------------------------------------------------------ W2
if (WAVES.has('w2')) {
  const t0 = Date.now();
  const gr = load('grouped.json');
  const snapshot2 = snapshot0 + '\n\nWORLDS\n' + (gr.b?.world ?? []).map(w => `${w.name} | ${w.description}`).join('\n');
  const entries = indexTimeGraph().filter(e => !isHandle(e.ref)).sort((a, b) => a.kind.localeCompare(b.kind) || a.ref.localeCompare(b.ref));
  const line = e => `${e.ref} | ${e.names.slice(0, 3).join(' / ')} | ${e.kind} | tps ${ranges(e.tps)}${e.at.length ? ' | at ' + e.at.slice(0, 4).join(', ') : ''}`;
  const nameKey = x => sl(String(x).split('–').pop());
  const used = new Map(indexTimeGraph().filter(e => isHandle(e.ref)).map(e => [e.ref, e.tps]));
  const sameName = Object.values(W0.places.filter(p => p.parent).reduce((a, p) => { (a[nameKey(p.room)] ??= []).push(p); return a; }, {}))
    .filter(v => new Set(v.map(p => p.parent)).size > 1);
  const sameLines = sameName.map(v => v.map(p => `${p.h} ${p.name} (room of ${p.parent}; tps ${ranges(used.get(p.h) ?? [])})`).join('  |  '));
  const packs = chunk(entries, 80); if (!packs.length && sameLines.length) packs.push([]);
  const jobs = [{ task: 'culture', schema: SC.culture, text: 'TASK culture' }, ...packs.map((p, i) => ({ task: 'mopup_bind_' + (i + 1), schema: SC.mopup_bind, text: 'TASK mopup_bind\nnew entries (slug | names | kind | time points | where):\n' + p.map(line).join('\n') + (i === 0 && sameLines.length ? '\n\nroster rooms with the same name under different buildings (decide from the scene headings whether each set is one room; merge into the right handle):\n' + sameLines.join('\n') : '') }))];
  const res = await R.wave('w2', jobs, (j, i, sh) => R.ask({ wave: 'w2', job: j.task, snapshot: snapshot2, task: j.text, schema: j.schema, shard: sh }), { shards: 1 });
  save('w2.json', { same_name_rooms: sameLines, culture: res[0], mopup: res.slice(1), new_entries: entries.length, mopup_calls: packs.length, snapshot2_tokens: countTokens(snapshot2), wall_ms: Date.now() - t0 });
}

// ------------------------------------------------------------------ compile: apply exact-slug merges and the model's merges (organizing)
if (fs.existsSync(path.join(OUT, 'tg.json'))) {
  const ents = indexTimeGraph();
  const w2 = fs.existsSync(path.join(OUT, 'w2.json')) ? load('w2.json') : { mopup: [] };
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
    else graph.people.push({ ...out, kind: W0.people.find(p => p.h === n.id)?.kind ?? null, aka: W0.people.find(p => p.h === n.id)?.aka ?? [], persona_of: W0.people.find(p => p.h === n.id)?.persona_of ?? null });
  }
  save('graph.json', graph);
}
await R.close();
console.log(`${RUN}: $${R.spent().toFixed(3)}  ${JSON.stringify(R.metrics.total)}`);
