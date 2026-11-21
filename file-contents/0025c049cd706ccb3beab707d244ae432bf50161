// Measure back runs and build the ticket folders (counts and lookups only; the judgement is written by hand in each REPORT.md).
//   node src-back/measure.mjs <ticket T5|T6|T7> <run> [run ...]     -> runs-back/<ticket>/{calls.jsonl, metrics.json}
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, expandRanges, ranges, PRICE } from './lib.mjs';

const [ticket, ...runs] = process.argv.slice(2);
const WAVES = { T5: ['w3_entity', 'w3_prop', 'w3_building'], T6: ['w4_l5', 'w4b_l6'], T7: ['w5_staging'] }[ticket];
const dir = path.join(ROOT, 'runs-back', ticket); fs.mkdirSync(dir, { recursive: true });
const med = a => { const s = [...a].sort((x, y) => x - y); return s.length ? s[s.length >> 1] : null; };
const words = s => String(s ?? '').trim().split(/\s+/).filter(Boolean).length;
const FILLER = /^\s*$|\b(unknown|not (visually )?(stated|described|specified|given|shown)|unspecified|n\/a)\b/i;
const gap = v => FILLER.test(String(v ?? ''));
const BEAR = ['000', '060', '120', '180', '240', '300'];
const DOORISH = /door|doorway|stair|steps|opening|arch|gate|hatch|entrance|exit|threshold|passage|curtain|airlock|ramp|ladder/i;
const lines = [], out = { ticket, waves: WAVES, price_per_million: PRICE, runs: {} };

for (const run of runs) {
  // "julie-v2+julie": answers from the first folder; a wave the first folder did not run is taken (calls, metrics) from the next one
  const chain = run.split('+'), rd = path.join(ROOT, 'runs-back', 'pipeline', chain[0]);
  const J = f => (fs.existsSync(path.join(rd, f)) ? JSON.parse(fs.readFileSync(path.join(rd, f), 'utf8')) : null);
  const M = chain.map(c => JSON.parse(fs.readFileSync(path.join(ROOT, 'runs-back', 'pipeline', c, 'metrics.json'), 'utf8')));
  const owner = w => chain.findIndex((c, i) => M[i].waves[w]);
  const m = { ...M[0], waves: Object.fromEntries(WAVES.map(w => [w, M[Math.max(0, owner(w))].waves[w]]).filter(([, v]) => v)) };
  const calls = chain.flatMap((c, i) => fs.readFileSync(path.join(ROOT, 'runs-back', 'pipeline', c, 'calls.jsonl'), 'utf8').trim().split('\n').map(JSON.parse)
    .filter(x => WAVES.includes(x.wave) && owner(x.wave) === i).map(x => ({ folder: c, ...x })));
  for (const c of calls) lines.push(JSON.stringify({ run, ...c }));
  const base = path.join(ROOT, 'runs', 'pipeline', m.base);
  const G = JSON.parse(fs.readFileSync(path.join(base, 'graph.json'), 'utf8')), TG = JSON.parse(fs.readFileSync(path.join(base, 'tg.json'), 'utf8'));
  const ok = calls.filter(c => c.status === 200);
  const r = out.runs[run] = { base: m.base, time_points: m.time_points, waves: {} };
  for (const w of WAVES) {
    const cs = ok.filter(c => c.wave === w), mw = m.waves[w] ?? {};
    r.waves[w] = { calls: cs.length, failed: mw.failed ?? 0, wall_s: mw.wall_ms ? Math.round(mw.wall_ms / 1000) : null, median_ms: med(cs.map(c => c.ms)), max_ms: cs.length ? Math.max(...cs.map(c => c.ms)) : null,
      prompt_tokens: mw.prompt_tokens, cached_tokens: mw.cached_tokens, cache_write_tokens: mw.cache_write_tokens, output_tokens: mw.output_tokens, median_cached_share: med(cs.map(c => c.cached_share)), cost_usd: +(mw.cost_usd ?? 0).toFixed(4) };
  }
  r.cost_usd = +Object.values(r.waves).reduce((a, w) => a + w.cost_usd, 0).toFixed(4);
  const w3 = J('w3.json');

  if (ticket === 'T5') {
    const E = w3.entities, P = w3.props, B = w3.buildings;
    const idVals = E.flatMap(e => Object.values(e.answer?.identity ?? {}).map(v => v.v));
    const slots = E.flatMap(e => (e.answer?.wardrobe ?? []).flatMap(w => ['headwear', 'top', 'bottoms', 'footwear'].map(k => w[k]?.v)));
    // wardrobe coverage: on-screen time points (as given to the call) that fall in no state, or in two
    let uncovered = 0, doubled = 0, onScreen = 0; const thin = [];
    let late = 0, changePoints = 0;
    for (const e of E) {
      const on = expandRanges(e.on_screen), cnt = new Map(), ws = e.answer?.wardrobe ?? [];
      if (ws.length && ws[0].starts_tp !== undefined) {
        // change-point shape: the same tiling the pipeline does (a state holds until the next start; the first holds from the start)
        const st = ws.map(w => Number(String(w.starts_tp).match(/\d+/)?.[0] ?? 0)).sort((a, b) => a - b); changePoints += st.length;
        if (on.length && st[0] > on[0]) late++;
        for (const n of on) cnt.set(n, 1);
      } else for (const w of ws) for (const n of expandRanges(w.spans)) cnt.set(n, (cnt.get(n) ?? 0) + 1);
      const miss = on.filter(n => !cnt.get(n)).length; onScreen += on.length; uncovered += miss; doubled += on.filter(n => cnt.get(n) > 1).length;
      if (miss) thin.push(`${e.id} ${miss}/${on.length}`);
    }
    const roomsAsked = B.reduce((a, b) => a + b.rooms.length, 0), roomViews = B.flatMap(b => (b.answer?.rooms ?? []).filter(x => b.rooms.includes(x.id)));
    const missingRooms = B.flatMap(b => b.rooms.filter(id => !(b.answer?.rooms ?? []).some(x => x.id === id)).map(id => `${b.id}/${id}`));
    const views = B.flatMap(b => [...(b.answer?.rooms ?? []).map(x => x.views), b.answer?.main_space, b.answer?.exterior].filter(Boolean).flatMap(v => BEAR.map(k => v[k])));
    // doors: both sides named inside this building (or exterior), and the view at that wall shows an opening
    const doorRows = [];
    for (const b of B) {
      const a = b.answer; if (!a) continue;
      const vOf = id => (id === b.id ? a.main_space ?? a.exterior : (a.rooms ?? []).find(x => x.id === id)?.views);
      for (const d of a.doors ?? []) {
        const va = vOf(d.a)?.[d.a_wall], vb = d.b === 'exterior' ? null : vOf(d.b)?.[d.b_wall];
        doorRows.push({ building: b.id, door: d.name, a: d.a, a_wall: d.a_wall, b: d.b, b_wall: d.b_wall, a_known: !!vOf(d.a), b_known: d.b === 'exterior' || !!vOf(d.b), a_view: va ?? null, b_view: vb ?? null,
          a_view_shows_opening: va ? DOORISH.test(va) : false, b_view_shows_opening: d.b === 'exterior' ? null : vb ? DOORISH.test(vb) : false });
      }
    }
    const inner = doorRows.filter(d => d.b !== 'exterior');
    // reciprocal (v4 slot shape): the space on the other side records the same door pointing back, at the stated wall
    for (const d of inner) d.reciprocal = doorRows.some(e => e.building === d.building && e.a === d.b && e.b === d.a && e.a_wall === d.b_wall && e.b_wall === d.a_wall);
    r.enrich = {
      entities: E.length, entities_answered: E.filter(e => e.answer).length, props: P.length, props_answered: P.filter(p => p.answer).length, buildings: B.length, buildings_answered: B.filter(b => b.answer).length,
      gaps: { identity_fields: idVals.length, identity_gaps: idVals.filter(gap).length, identity_gap_examples: [...new Set(idVals.filter(gap))].slice(0, 8),
        wardrobe_states: E.reduce((a, e) => a + (e.answer?.wardrobe?.length ?? 0), 0), entities_without_wardrobe: E.filter(e => !(e.answer?.wardrobe ?? []).length).map(e => e.id),
        wardrobe_slots: slots.length, wardrobe_slot_gaps: slots.filter(gap).length, wardrobe_slot_gap_examples: [...new Set(slots.filter(gap))].slice(0, 8),
        on_screen_tps: onScreen, change_points: changePoints, first_state_starts_after_first_appearance: late, tps_in_no_wardrobe_state: uncovered, tps_in_two_states: doubled, entities_with_uncovered_tps: thin.slice(0, 20),
        rooms_asked: roomsAsked, rooms_answered: roomViews.length, rooms_missing: missingRooms, wall_views: views.length, wall_view_gaps: views.filter(gap).length,
        prop_look_gaps: P.filter(p => gap(p.answer?.look?.v)).length },
      doors: { total: doorRows.length, between_rooms: inner.length, to_exterior: doorRows.length - inner.length, sides_named_in_building: doorRows.filter(d => d.a_known && d.b_known).length,
        both_views_show_opening: inner.filter(d => d.a_view_shows_opening && d.b_view_shows_opening).length, reciprocal_slots: inner.filter(d => d.reciprocal).length, a_view_shows_opening_all: doorRows.filter(d => d.a_view_shows_opening).length },
      field_length: { identity_median_words: med(idVals.map(words)), identity_median_chars: med(idVals.map(v => String(v).length)), wardrobe_slot_median_words: med(slots.map(words)),
        wall_view_median_words: med(views.map(words)), wall_view_median_chars: med(views.map(v => String(v).length)), prop_look_median_words: med(P.map(p => words(p.answer?.look?.v))) },
      basis_inferred_share: +(E.flatMap(e => Object.values(e.answer?.identity ?? {})).filter(v => v.basis === 'inferred').length / Math.max(1, idVals.length)).toFixed(3),
    };
    // hand-check sample: 10 doors between rooms, spread across buildings
    const pick = []; const seen = new Map();
    for (const d of inner) { if ((seen.get(d.building) ?? 0) < 2 && pick.length < 10) { pick.push(d); seen.set(d.building, (seen.get(d.building) ?? 0) + 1); } }
    for (const d of inner) if (pick.length < 10 && !pick.includes(d)) pick.push(d);
    r.door_sample = pick;
  }

  if (ticket === 'T6') {
    const c = J('compile.json'), w4 = J('w4.json'), w4b = J('w4b.json');
    r.l5_l6 = { calls_answered: { l5_story: !!w4?.l5_story, l5_frame: !!w4?.l5_frame, l5_interior: !!w4?.l5_interior, l6: !!w4b?.l6_pre_storyboard }, compile: c };
  }

  if (ticket === 'T7') {
    const w5 = J('w5.json');
    const nodeOf = new Map(); for (const n of [...G.people, ...G.places]) for (const mm of n.members) nodeOf.set(mm, n.id);
    const decl = new Map(); for (const p of G.places) if (p.walls) decl.set(p.id, p.walls);
    for (const b of w3?.buildings ?? []) { const a = b.answer; if (!a) continue; for (const x of a.rooms ?? []) if (!decl.has(x.id)) decl.set(x.id, x.views); if (!decl.has(b.id) && (a.main_space || a.exterior)) decl.set(b.id, a.main_space ?? a.exterior); }
    const sl = x => String(x ?? '').normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
    const tgPlace = new Map(), tgPeople = new Map();
    for (const { tp, answer: a } of TG) { if (!a) continue; const L = a.location; let pr = null;
      if (L?.handle) pr = L.handle.trim(); else if (L?.new_place) pr = `place.${L.new_place.building_handle?.trim() || 'newb.' + sl(L.new_place.new_building)}.${sl(L.new_place.room)}`;
      tgPlace.set(Number(tp), pr ? nodeOf.get(pr) ?? pr : null);
      tgPeople.set(Number(tp), [...new Set((a.characters ?? []).filter(c => c.on_screen).map(c => c.handle?.trim() || c.new_entry?.slug?.trim()).filter(Boolean).map(x => nodeOf.get(x) ?? x))]); }
    const wards = new Map(); for (const e of w3?.entities ?? []) (e.answer?.wardrobe ?? []).forEach((w, i) => wards.set(`${e.id}.w${i + 1}`, { who: e.id, tps: new Set(expandRanges(w.spans)) }));
    const frames = w5.boards.flatMap(b => (b.answer?.frames ?? []).map(f => ({ ...f, n: Number(String(f.tp).replace(/\D/g, '')), board: b.board })));
    const boardTps = new Set(w5.boards.flatMap(b => expandRanges(b.board)));
    const inBoard = frames.filter(f => boardTps.has(f.n));
    const placeOf = f => nodeOf.get(String(f.place).trim()) ?? String(f.place).trim();
    const faced = inBoard.filter(f => decl.has(placeOf(f)) && decl.get(placeOf(f))[f.faces]);
    const vis = inBoard.flatMap(f => f.visible.map(v => ({ ...v, n: f.n, rid: nodeOf.get(String(v.id).trim()) ?? String(v.id).trim() })));
    let tgOn = 0, tgOnSeen = 0; for (const f of inBoard) { const want = tgPeople.get(f.n) ?? []; const got = new Set(f.visible.map(v => nodeOf.get(String(v.id).trim()) ?? String(v.id).trim())); tgOn += want.length; tgOnSeen += want.filter(x => got.has(x)).length; }
    // final pass: staging no longer picks; the compiled graph attaches the code-tiled active state, so read it from graph-back.json camera nodes
    const tiled = !vis.some(v => v.wearing !== undefined) && J('graph-back.json');
    const gv = tiled ? tiled.nodes.filter(n => n.kind === 'camera').flatMap(n => n.fields.staging?.visible ?? []) : [];
    const enriched = new Set((w3?.entities ?? []).map(e => e.id));
    const persons = tiled ? gv.filter(v => enriched.has(nodeOf.get(String(v.id).trim()) ?? String(v.id).trim())) : vis;
    const wearOk = tiled ? persons.filter(v => v.wearing) : vis.filter(v => { const w = wards.get(String(v.wearing).trim()); return w && w.who === v.rid && w.tps.has(v.n); });
    const offWall = inBoard.filter(f => !faced.includes(f)).map(f => `${f.tp} ${f.place} faces ${f.faces}`);
    r.staging = {
      boards: w5.boards.length, boards_answered: w5.boards.filter(b => b.answer).length, time_points: m.time_points, frames: frames.length, frames_in_their_board: inBoard.length,
      time_points_with_a_frame: new Set(inBoard.map(f => f.n)).size, frames_outside_board: frames.length - inBoard.length,
      frames_facing_a_declared_wall: faced.length, wall_faced_rate: +(faced.length / Math.max(1, inBoard.length)).toFixed(4), not_faced_examples: offWall.slice(0, 15),
      frame_place_equals_time_graph_place: inBoard.filter(f => placeOf(f) === tgPlace.get(f.n)).length,
      visible_entries: vis.length, time_graph_on_screen_people: tgOn, of_them_in_frame: tgOnSeen, on_screen_kept_rate: +(tgOnSeen / Math.max(1, tgOn)).toFixed(4),
      visible_with_wardrobe_id_of_that_person_covering_the_tp: wearOk.length, wardrobe_ok_rate: +(wearOk.length / Math.max(1, persons.length)).toFixed(4),
      faces_spread: inBoard.reduce((o, f) => { o[f.faces] = (o[f.faces] ?? 0) + 1; return o; }, {}), shots: inBoard.reduce((o, f) => { o[f.shot] = (o[f.shot] ?? 0) + 1; return o; }, {}),
    };
  }
}
fs.writeFileSync(path.join(dir, 'calls.jsonl'), lines.join('\n') + '\n');
fs.writeFileSync(path.join(dir, 'metrics.json'), JSON.stringify(out, null, 1));
console.log(JSON.stringify(out, null, 1));
