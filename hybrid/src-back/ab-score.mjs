// T9 measurement (counts and lookups only; the five checks are judged by hand in runs-back/T9/REPORT.md).
//   node src-back/ab-score.mjs  -> runs-back/T9/{calls.jsonl, metrics.json}
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, ranges, PRICE } from './lib.mjs';

const T9 = path.join(ROOT, 'runs-back', 'T9');
const W0 = JSON.parse(fs.readFileSync(path.join(ROOT, 'runs', 'pipeline', 'julie-r9', 'w0.json'), 'utf8'));
const sl = x => String(x ?? '').normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const med = a => { const s = [...a].sort((x, y) => x - y); return s.length ? s[s.length >> 1] : null; };
const rname = new Map([...W0.people, ...W0.places].map(p => [p.h, p.name]));
const walls = new Map(W0.places.filter(p => p.walls).map(p => [p.h, p.walls]));
const out = { price_per_million: PRICE, note: 'Both sides: roster julie-r9 w0, src/instructions.md, effort low, no mop-up bind, no enrichment (walls = roster anchors).', sides: {} }, lines = [];

for (const side of ['A', 'B', 'B2', 'B2r2', 'B2r3'].filter(x => fs.existsSync(path.join(T9, x, 'tg.json')))) {
  const dir = path.join(T9, side);
  // B2/calls.jsonl also holds a stray B repeat (cache key hy-T9-B-*, launched by mistake into that folder; its answers are mixed and not scored): keep this side's own calls
  const calls = fs.readFileSync(path.join(dir, 'calls.jsonl'), 'utf8').trim().split('\n').map(JSON.parse).filter(c => c.shard.startsWith(`hy-T9-${side}-`));
  for (const c of calls) lines.push(JSON.stringify({ side, ...c }));
  const timing = JSON.parse(fs.readFileSync(path.join(dir, 'timing.json'), 'utf8'));
  const tg = JSON.parse(fs.readFileSync(path.join(dir, 'tg.json'), 'utf8'));
  const st = JSON.parse(fs.readFileSync(path.join(dir, 'staging.json'), 'utf8'));
  const frames = side === 'A' ? st.boards.flatMap(b => b.answer?.frames ?? []) : st.boards.flatMap(b => b.frames.map(f => ({ ...f.staging, tp: f.tp, place: f.location?.handle ?? null })));
  const tpn = x => Number(String(x).replace(/\D/g, ''));
  const tgPlace = new Map(tg.map(t => [tpn(t.tp), t.answer?.location?.handle ?? (t.answer?.location?.new_place ? 'new' : null)]));
  const ok = calls.filter(c => c.status === 200);
  const waves = {};
  for (const w of [...new Set(calls.map(c => c.wave))]) {
    const cs = ok.filter(c => c.wave === w);
    waves[w] = { calls: cs.length, failed: calls.filter(c => c.wave === w && c.status !== 200).length, median_ms: med(cs.map(c => c.ms)), max_ms: Math.max(...cs.map(c => c.ms)), output_tokens: cs.reduce((a, c) => a + c.completion_tokens, 0),
      cost_usd: +cs.reduce((a, c) => a + ((c.prompt_tokens - c.cached_tokens - c.cache_write_tokens) * PRICE.in + c.cached_tokens * PRICE.cached + c.cache_write_tokens * PRICE.write + c.completion_tokens * PRICE.out) / 1e6, 0).toFixed(4),
      median_cached_share: med(cs.map(c => c.cached_share)) };
  }
  // index the Time Graph answers (exact-slug merge only, as the front does before its mop-up)
  const ent = new Map();
  const add = (ref, kind, name, n) => { const e = ent.get(ref) ?? { ref, kind, names: new Set(), tps: new Set() }; e.names.add(name); e.tps.add(n); ent.set(ref, e); };
  for (const { tp, answer: a } of tg) {
    if (!a) continue; const n = tpn(tp), L = a.location;
    if (L?.handle) add(L.handle.trim(), 'place', rname.get(L.handle.trim()) ?? L.handle, n);
    else if (L?.new_place) { const np = L.new_place, b = np.building_handle?.trim() || 'newb.' + sl(np.new_building); add(`place.${b}.${sl(np.room)}`, 'place', `${rname.get(b) ?? np.new_building} – ${np.room}`, n); }
    for (const c of a.characters ?? []) if (c.on_screen || c.speaks) { const r = c.handle?.trim() || c.new_entry?.slug?.trim(); if (r) add(r, 'person', rname.get(r) ?? c.new_entry?.name ?? r, n); }
  }
  const E = [...ent.values()].map(e => ({ ref: e.ref, kind: e.kind, names: [...e.names].slice(0, 4), tp_count: e.tps.size, tps: ranges([...e.tps]).slice(0, 70) }));
  const look = re => E.filter(e => e.names.some(n => re.test(n)) || re.test(e.ref)).map(e => `${e.ref} | ${e.names.join(' / ')} | ${e.tp_count} tps ${e.tps}`);
  const at = (a, b) => tg.filter(t => tpn(t.tp) >= a && tpn(t.tp) <= b).map(t => `${t.tp} @${t.answer?.location?.handle ?? JSON.stringify(t.answer?.location?.new_place)} : ${(t.answer?.characters ?? []).filter(c => c.on_screen).map(c => c.handle ?? c.new_entry?.slug).join(', ')}`);
  const mentioned = re => [...new Set(tg.flatMap(t => (t.answer?.mentioned ?? []).filter(m => re.test(m.name)).map(m => `${m.name} (${m.kind}) tp${t.tp}`)))].slice(0, 12);
  const placed = frames.filter(f => f.place);
  const faced = placed.filter(f => walls.get(String(f.place).trim())?.[f.faces]);
  out.sides[side] = {
    design: side === 'A' ? 'per-time-point Time Graph (1,188 calls) + separate staging (297 calls)' : 'one 30 s board call per 4 time points (297 calls): Time Graph fields + look (color/sound/ambience) + staging',
    wall_time_s: Math.round(timing.total_ms / 1000), time_graph_s: timing.time_graph_ms ? Math.round(timing.time_graph_ms / 1000) : null, staging_s: timing.staging_ms ? Math.round(timing.staging_ms / 1000) : null,
    cost_usd: +Object.values(waves).reduce((a, w) => a + w.cost_usd, 0).toFixed(4), waves,
    time_points_answered: tg.filter(t => t.answer).length, of: tg.length,
    frames: frames.length, frames_with_a_place: placed.length, frames_with_no_place: frames.length - placed.length,
    frames_facing_a_declared_wall: faced.length, wall_faced_rate_of_placed: +(faced.length / Math.max(1, placed.length)).toFixed(4), wall_faced_rate_all: +(faced.length / Math.max(1, frames.length)).toFixed(4),
    staging_place_equals_time_graph_place: side === 'A' ? frames.filter(f => String(f.place).trim() === tgPlace.get(tpn(f.tp))).length : 'same answer',
    visible_entries: frames.reduce((a, f) => a + (f.visible?.length ?? 0), 0),
    place_checks: { places_used: E.filter(e => e.kind === 'place').length, roster_places_used: E.filter(e => e.kind === 'place' && /^L\d+$/.test(e.ref)).length,
      new_places: E.filter(e => e.kind === 'place' && !/^L\d+$/.test(e.ref)).map(e => `${e.ref} | ${e.names[0]} | ${e.tp_count}`) },
    people: { distinct: E.filter(e => e.kind === 'person').length, new_slugs: E.filter(e => e.kind === 'person' && !/^P\d+$/.test(e.ref)).length },
    checks: {
      customers: look(/customer/i),
      husbands: look(/husband/i), husbands_mentioned: mentioned(/husband/i),
      julie_reed_june: look(/julie|reed|june|bell/i),
      record_shop_scene_0146_0166: at(146, 166),
      bar_places: look(/last light/i),
      record_shop_places: look(/record|second chance/i), record_shop_mentioned_before_0146: mentioned(/record|shop/i).filter(x => tpn(x.split(' tp').pop()) < 146),
    },
  };
}
const S = Object.keys(out.sides), col = f => S.map(s => f(out.sides[s]));
out.side_by_side = { columns: S, wall_time_s: col(x => x.wall_time_s), cost_usd: col(x => x.cost_usd), wall_faced_rate_of_placed: col(x => x.wall_faced_rate_of_placed),
  places_used: col(x => x.place_checks.places_used), new_places: col(x => x.place_checks.new_places.length), new_person_slugs: col(x => x.people.new_slugs) };
fs.writeFileSync(path.join(T9, 'calls.jsonl'), lines.join('\n') + '\n');
fs.writeFileSync(path.join(T9, 'metrics.json'), JSON.stringify(out, null, 1));
console.log(JSON.stringify(out, null, 1));
