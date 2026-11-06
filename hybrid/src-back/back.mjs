// Hybrid back, Waves 3-5 + compile (PLAN.md v2 steps 6-9), built on a front run folder (read-only). Run:
//   node --env-file=<secrets> src-back/back.mjs --base julie-r9 --run julie-b1 [--waves w3,w4,w4b,w5,compile]
// W3  enrich: one call per whole entity (person/group/animal), per prop, per building (all its rooms), side by side
// W4  L5: l5_story, l5_frame, l5_interior (one shared schema, one cache prefix)
// W4b pre-storyboard L6: l6_pre_storyboard (color, sound, ambience, progression); media_style = style reference placeholder
// W5  staging: one call per 4 time points with one halo time point each side
// compile (code): 40 kinds; time_points and involves on every node from the time point data (indexing only)
// Code chooses inputs, organizes, indexes and measures. It never checks, gates or repairs answers. --limit N = smoke only.
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, cutTimePoints, markedSource, makeRunner, countTokens, ranges, expandRanges, chunk, pad } from './lib.mjs';
import * as SC from './schemas-back.mjs';

const argv = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, all) => (x.startsWith('--') ? [...a, [x.slice(2), all[i + 1]?.startsWith('--') || all[i + 1] === undefined ? '1' : all[i + 1]]] : a), []));
const BASE = path.join(ROOT, 'runs', 'pipeline', argv.base), RUN = argv.run, OUT = path.join(ROOT, 'runs-back', 'pipeline', RUN);
const LIM = argv.limit ? Number(argv.limit) : Infinity;   // smoke runs only
const PARTS = new Set((argv.parts || 'entity,prop,building').split(','));   // W3 re-runs of some parts keep the others' answers
const WAVES = new Set((argv.waves || 'w3,w4,w4b,w5,compile').split(','));
const rdB = f => JSON.parse(fs.readFileSync(path.join(BASE, f), 'utf8'));
const save = (f, v) => fs.writeFileSync(path.join(OUT, f), JSON.stringify(v, null, 1));
const load = f => JSON.parse(fs.readFileSync(path.join(OUT, f), 'utf8'));
const has = f => fs.existsSync(path.join(OUT, f));
fs.mkdirSync(OUT, { recursive: true });
// --from <run>: start from another back run's answers (w3/w4/w4b) so a re-run keeps its own calls.jsonl and metrics
if (argv.from) for (const f of ['w3.json', 'w4.json', 'w4b.json']) { const src = path.join(ROOT, 'runs-back', 'pipeline', argv.from, f); if (fs.existsSync(src) && !fs.existsSync(path.join(OUT, f))) fs.copyFileSync(src, path.join(OUT, f)); }

const CUT = rdB('cut.json'), W0 = rdB('w0.json'), TG = rdB('tg.json'), G = rdB('graph.json'), GR = rdB('grouped.json'), W2 = rdB('w2.json');
const cut = cutTimePoints(fs.readFileSync(path.join(ROOT, 'ref', 'sources', CUT.source), 'utf8'));
const INSTR = fs.readFileSync(path.join(ROOT, 'src-back', 'instructions-back.md'), 'utf8');
const FRONT = INSTR + '\n\nSOURCE (the whole source, cut into time points)\n\n' + markedSource(cut);
const R = makeRunner({ run: RUN, outDir: OUT, front: FRONT });
R.metrics.base = argv.base; R.metrics.source = CUT.source; R.metrics.time_points = TG.length;

// ------------------------------------------------------------------ index the front's time point data (organizing only)
const sl = x => String(x ?? '').normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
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
const lim = a => a.slice(0, LIM);
const placesIndex = new Map(PLACES.map(p => [p.id, p]));
const PROPS = new Map();
for (const t of TP) for (const p of t.props) { const e = PROPS.get(p.id) ?? { id: p.id, names: new Set(), tps: new Set(), held: new Set() }; e.names.add(p.name); e.tps.add(t.n); if (p.held_by) e.held.add(p.held_by); PROPS.set(p.id, e); }
const BUILDINGS = PLACES.filter(p => !p.parent);
const roomsOf = b => PLACES.filter(p => p.parent === b.id);

// ------------------------------------------------------------------ the graph snapshot (cached, same for every Wave 3 call)
const wallsLine = w => (w ? ['000', '060', '120', '180', '240', '300'].map(k => `${k} ${w[k]}`).join('; ') : '-');
const snapG = ['SNAPSHOT', 'PEOPLE (id | name | kind | aka | persona of | on screen)',
  ...PEOPLE.map(p => `${p.id} | ${p.name} | ${p.kind ?? (p.id.split('.')[0])} | ${(p.aka ?? []).join('; ') || '-'} | ${p.persona_of ?? '-'} | ${p.tp_count} tps from ${p.tps.slice(0, 4)}`),
  'PLACES (id | name | top-level scale or "room of" its building | walls 000/060/120/180/240/300, 000 = entrance)',
  ...PLACES.map(p => `${p.id} | ${p.name} | ${p.parent ? 'room of ' + p.parent : (W0.places.find(x => x.h === p.id)?.scale ?? 'building')} | ${wallsLine(p.walls)}`),
  'LANES (id | name | period | order | kind)', ...W0.lanes.map(l => `${l.h} | ${l.name} | ${l.period} | ${l.order} | ${l.kind}`)].join('\n');
R.metrics.snapshot_g_tokens = countTokens(snapG);

// ------------------------------------------------------------------ W3 enrich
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
if (WAVES.has('w3')) {
  const t0 = Date.now();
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
  const prev = has('w3.json') ? load('w3.json') : null, keep = (part, k) => prev?.[k]?.map(x => x.answer) ?? [];
  if (prev) save(`w3.prev-${Date.now()}.json`, prev);
  const [ent, prp, bld] = await Promise.all([
    !PARTS.has('entity') ? keep('entity', 'entities') : R.wave('w3_entity', lim(PEOPLE), (p, i, sh) => R.ask({ wave: 'w3_entity', job: p.id, snapshot: snapG, task: entityTask(p), schema: SC.enrich_entity, shard: sh }), { inFlight: 16 }),
    !PARTS.has('prop') ? keep('prop', 'props') : R.wave('w3_prop', lim(props), (e, i, sh) => R.ask({ wave: 'w3_prop', job: e.id, snapshot: snapG, task: propTask(e), schema: SC.enrich_prop, shard: sh }), { inFlight: 16 }),
    !PARTS.has('building') ? keep('building', 'buildings') : R.wave('w3_building', lim(BUILDINGS), (b, i, sh) => R.ask({ wave: 'w3_building', job: b.id, snapshot: snapG, task: buildingTask(b), schema: SC.enrich_building, shard: sh }), { inFlight: 16 }),
  ]);
  save('w3.json', {
    entities: lim(PEOPLE).map((p, i) => ({ id: p.id, name: p.name, on_screen: ranges(TP.filter(t => t.people.includes(p.id)).map(t => t.n)), answer: ent[i] })),
    props: lim(props).map((e, i) => ({ id: e.id, names: [...e.names], seen: ranges([...e.tps]), answer: prp[i] })),
    buildings: lim(BUILDINGS).map((b, i) => ({ id: b.id, name: b.name, rooms: roomsOf(b).map(r => r.id), answer: flatBuilding(bld[i]), ...(isSlotted(bld[i]) ? { raw: bld[i] } : {}) })),
    wall_ms: Date.now() - t0,
  });
}

// wardrobe (STEER-back final pass): the model declares change points (starts_tp + cause); code tiles each person's timeline (indexing only).
// A state holds until the next change point; the first state also holds before its start. Ids <entity>.w<n> in story order.
const W3 = has('w3.json') ? load('w3.json') : null;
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

// ------------------------------------------------------------------ W4 L5 (+ the L4 kinds no earlier wave gives: factions, narratives, information)
const eventsLine = (GR.c?.events ?? []).map(e => `${e.name} | ${e.time_points} | ${e.summary}`).join('\n');
const snap4 = snapG + '\n\nWORLDS\n' + (GR.b?.world ?? []).map(w => `${w.name} | ${w.description}`).join('\n') + '\n\nCULTURES\n' + (W2.culture?.cultures ?? []).map(c => `${c.name} | world ${c.world}`).join('\n') + '\n\nEVENTS (name | time points | summary)\n' + eventsLine;
if (WAVES.has('w4')) {
  const jobs = ['l5_story', 'l5_frame', 'l5_interior'];
  const res = await R.wave('w4_l5', jobs, (j, i) => R.ask({ wave: 'w4_l5', job: j, snapshot: snap4, task: `TASK ${j}`, schema: SC.single_back, shard: 0 }), { shards: 1 });
  save('w4.json', Object.fromEntries(jobs.map((j, i) => [j, res[i]])));
}
if (WAVES.has('w4b')) {
  const w4 = load('w4.json');
  const s = w4.l5_story ?? {};
  const snap4b = snap4 + '\n\nPLOT\n' + (s.plot ?? []).map(p => `${p.beat} | ${p.spans} | ${p.summary}`).join('\n') + '\n\nARCS\n' + (s.arcs ?? []).map(a => `${a.who} | ${a.start} -> ${a.turn} -> ${a.end}`).join('\n');
  const res = await R.wave('w4b_l6', ['l6_pre_storyboard'], j => R.ask({ wave: 'w4b_l6', job: j, snapshot: snap4b, task: `TASK ${j}`, schema: SC.single_back, shard: 0 }), { shards: 1 });
  save('w4b.json', { l6_pre_storyboard: res[0], media_style: { kind: 'media_style', style_ref: 'media:style_reference (supplied style reference image, role style_ref; not generated here)', text_mirror: null } });
}

// ------------------------------------------------------------------ declared walls per place (roster anchors, else the building enrichment's views)
const declared = new Map();
for (const p of PLACES) if (p.walls) declared.set(p.id, p.walls);
for (const b of W3?.buildings ?? []) {
  const a = b.answer; if (!a) continue;
  for (const r of a.rooms ?? []) if (!declared.has(r.id) && r.views) declared.set(r.id, r.views);
  if (!declared.has(b.id) && (a.main_space || a.exterior)) declared.set(b.id, a.main_space ?? a.exterior);
}
const short = s => String(s ?? '').split(/\s+/).slice(0, 8).join(' ');

// ------------------------------------------------------------------ W5 staging
if (WAVES.has('w5')) {
  const t0 = Date.now();
  const snap5 = ['SNAPSHOT', 'PEOPLE (id | name | kind | persona of)', ...PEOPLE.map(p => `${p.id} | ${p.name} | ${p.kind ?? p.id.split('.')[0]} | ${p.persona_of ?? '-'}`),
    'PLACES (id | name | room of | declared walls, 000 = entrance)', ...PLACES.map(p => `${p.id} | ${p.name} | ${p.parent ?? '-'} | ${declared.has(p.id) ? ['000', '060', '120', '180', '240', '300'].map(k => `${k} ${short(declared.get(p.id)[k])}`).join('; ') : 'none'}`),
    'WARDROBE STATES (id | who | occasion | holds | headwear / top / bottoms / footwear | condition)', ...wardrobeStates.map(w => `${w.id} | ${w.who} | ${w.occasion} | ${w.holds} | ${[w.headwear, w.top, w.bottoms, w.footwear].map(x => short(x?.v)).join(' / ')} | ${short(w.condition)}`)].join('\n');
  R.metrics.snapshot5_tokens = countTokens(snap5);
  // the active wardrobe state per person comes from the code tiling; staging is given it, never asked to pick
  const line = t => t ? `${pad(t.n)} | place ${t.place ?? '-'} ${nameOf.get(t.place) ?? ''} | on screen: ${t.people.map(id => `${id} ${nameOf.get(id) ?? ''} [wearing ${ACTIVE.get(`${id}|${t.n}`) ?? '-'}]`).join(', ') || 'nobody'} | shot ${t.answer?.camera?.shot ?? '-'} | ${String(t.answer?.action ?? '').slice(0, 220)}` : 'none';
  const boards = lim(chunk(ALL_TPS, 4));
  const task = b => `TASK staging\nboard ${ranges(b)}\nhalo before: ${line(byN.get(b[0] - 1))}\n${b.map(n => line(byN.get(n))).join('\n')}\nhalo after: ${line(byN.get(b.at(-1) + 1))}`;
  const res = await R.wave('w5_staging', boards, (b, i, sh) => R.ask({ wave: 'w5_staging', job: ranges(b), snapshot: snap5, task: task(b), schema: SC.staging, shard: sh }));
  save('w5.json', { boards: boards.map((b, i) => ({ board: ranges(b), answer: res[i] })), wall_ms: Date.now() - t0 });
}

// ------------------------------------------------------------------ compile (code): 40 kinds, time_points + involves from the time point data
if (WAVES.has('compile')) {
  const w4 = has('w4.json') ? load('w4.json') : {}, w4b = has('w4b.json') ? load('w4b.json') : {}, w5 = has('w5.json') ? load('w5.json') : { boards: [] };
  const resolve = r => nodeOf.get(String(r).trim()) ?? String(r).trim();
  const presentAt = n => { const t = byN.get(n); return t ? [...t.people, ...(t.place ? [t.place] : []), ...t.props.map(p => p.id), ...(t.answer?.story_time ? [t.answer.story_time.trim()] : [])] : []; };   // entities on screen + the moment's lane
  const nodes = [];
  const add = (kind, id, data, tps, extraInvolves = []) => {
    const ts = [...new Set(tps)].filter(n => byN.has(n)).sort((a, b) => a - b);
    const inv = new Set(extraInvolves.map(resolve).filter(Boolean)); for (const n of ts) for (const x of presentAt(n)) inv.add(x);
    nodes.push({ kind, id, fields: data, time_points: ranges(ts), tp_count: ts.length, involves: [...inv].sort() });
  };
  const items = (kind, list, idf) => (list ?? []).forEach((x, i) => add(kind, `${kind}.${i + 1}`, x, expandRanges(x.spans ?? x.time_points), [...(x.involves ?? []), ...(x.members ?? []), ...[x.who, x.a, x.b, x.place].filter(Boolean)]));
  // L1
  add('time', 'time', { time_points_total: ALL_TPS.length, seconds: ALL_TPS.length * 7.5, unit: '25 tokens = 7.5 s' }, ALL_TPS);
  if (GR.a?.space) add('space', 'space', GR.a.space, ALL_TPS);
  for (const k of ['genre', 'theme']) items(k, GR.a?.[k]);
  // L2
  for (const k of ['setting', 'era', 'principles', 'tone']) items(k, GR.a?.[k]);
  for (const l of W0.lanes) add('story_time', l.h, l, TP.filter(t => t.answer?.story_time?.trim() === l.h).map(t => t.n));
  // time of day: the TASK time_of_day change points (grouped.json tod) tiled onto every time point; a change holds until the next one
  // (same rule as service/sa/hybrid/engine.mjs tileTimeOfDay)
  const todStart = s => Number(String(s ?? '').match(/\d+/)?.[0] ?? 0);
  const todCps = (GR.tod?.time_of_day ?? []).map((c, i) => ({ start: todStart(c?.starts_tp), v: String(c?.time_of_day ?? '').trim().toLowerCase() || null, i })).sort((a, b) => a.start - b.start || a.i - b.i);
  const tod = new Map();
  for (const { n } of TP) { let cur = todCps[0]; for (const c of todCps) { if (c.start > n) break; cur = c; } const v = cur?.v; if (v) tod.set(v, [...(tod.get(v) ?? []), n]); }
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
  for (const p of PEOPLE) add('characters', p.id, { name: p.name, person_kind: p.kind, aka: p.aka, persona_of: p.persona_of, identity: ent.get(p.id)?.identity ?? null, count: ent.get(p.id)?.count ?? null, wardrobe: wardrobeStates.filter(w => w.who === p.id).map(w => w.id) }, onTps(p, TP.filter(t => t.people.includes(p.id)).map(t => t.n)).tps);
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
  const KINDS = ['time', 'space', 'genre', 'theme', 'setting', 'era', 'principles', 'tone', 'story_time', 'time_of_day', 'world', 'culture', 'existence', 'advancements', 'events', 'characters', 'locations', 'props', 'factions', 'narratives', 'information', 'goals', 'conflicts', 'arcs', 'plot', 'perspective', 'narrator', 'relationships', 'motifs', 'character_interior', 'color', 'media_style', 'sound', 'ambience', 'wardrobe', 'camera', 'action', 'dialogue', 'narrative_voice', 'progression'];
  const count = Object.fromEntries(KINDS.map(k => [k, nodes.filter(n => n.kind === k).length]));
  save('graph-back.json', { base: argv.base, kinds: count, nodes });
  save('compile.json', { kinds_present: KINDS.filter(k => count[k] > 0).length, kinds_total: KINDS.length, kinds_missing: KINDS.filter(k => !count[k]), nodes: nodes.length,
    nodes_without_time_points: nodes.filter(n => !n.tp_count).map(n => `${n.kind} ${n.id}`), nodes_without_involves: nodes.filter(n => !n.involves.length).map(n => `${n.kind} ${n.id}`), per_kind: count });
}
await R.close();
console.log(`${RUN}: $${R.spent().toFixed(3)}  ${JSON.stringify(R.metrics.total)}`);
