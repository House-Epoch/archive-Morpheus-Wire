// Measure one pipeline run (counts and lookups only; the judgement is written by hand in each ticket REPORT.md).
// node src/score.mjs <run> [word ...]
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, ranges, expandRanges } from './lib.mjs';

const [run, ...words] = process.argv.slice(2);
const dir = path.join(ROOT, 'runs', 'pipeline', run);
const rd = f => (fs.existsSync(path.join(dir, f)) ? JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8')) : null);
const m = rd('metrics.json'), w0 = rd('w0.json'), tg = rd('tg.json'), g = rd('graph.json'), w2 = rd('w2.json'), gr = rd('grouped.json'), cut = rd('cut.json');
const calls = fs.readFileSync(path.join(dir, 'calls.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
const med = a => { const s = [...a].sort((x, y) => x - y); return s.length ? s[s.length >> 1] : null; };
const isHandle = s => /^(P\d{2,3}|L\d{2,3}|S\d{1,2})$/.test(String(s ?? '').trim());
const out = { run, time_points: cut.time_points, cut_token_sizes: cut.token_sizes, front_tokens: cut.front_tokens, snapshot0_tokens: m.snapshot0_tokens };

out.waves = {};
for (const w of [...new Set(calls.map(c => c.wave))]) {
  const cs = calls.filter(c => c.wave === w && c.status === 200);
  out.waves[w] = { calls: cs.length, failed: m.waves[w]?.failed ?? 0, wall_s: m.waves[w]?.wall_ms ? Math.round(m.waves[w].wall_ms / 1000) : null, median_ms: med(cs.map(c => c.ms)), max_ms: Math.max(...cs.map(c => c.ms)),
    prompt_tokens: cs.reduce((a, c) => a + c.prompt_tokens, 0), cached_tokens: cs.reduce((a, c) => a + c.cached_tokens, 0), cache_write_tokens: cs.reduce((a, c) => a + c.cache_write_tokens, 0),
    output_tokens: cs.reduce((a, c) => a + c.completion_tokens, 0), median_cached_share: med(cs.map(c => c.cached_share)), calls_zero_cached: cs.filter(c => c.cached_tokens === 0).length,
    calls_cached_beyond_front: cs.filter(c => c.cached_tokens > cut.front_tokens).length, cost_usd: +(m.waves[w]?.cost_usd ?? 0).toFixed(4) };
}
out.total = m.total;
if (m.w1_wall_ms) out.w1_wall_s = Math.round(m.w1_wall_ms / 1000);

if (w0) {
  const wc = Object.fromEntries(calls.filter(c => c.wave === 'w0').map(c => [c.job, { ms: c.ms, output_tokens: c.completion_tokens }]));
  out.w0 = { wall_s: Math.round(w0.wall_ms / 1000), calls: wc, people: w0.people.length, places: w0.places.length, lanes: w0.lanes.map(l => `${l.h} ${l.name} (${l.kind}, order ${l.order}, from ${l.first_tp})`),
    places_with_walls: w0.places.filter(p => p.walls).length, rooms: w0.places.filter(p => p.room).length, rooms_with_walls: w0.places.filter(p => p.room && p.walls).length,
    people_names: w0.people.map(p => `${p.h} ${p.name}${p.persona_of ? ' [persona of ' + p.persona_of + ']' : ''}`), place_names: w0.places.map(p => `${p.h} ${p.name}`) };
}
if (tg) {
  const A = tg.filter(t => t.answer).map(t => t.answer);
  // handle-form answers (STEER): ref = handle, else the new entry's slug / 'new place'
  const chars = A.flatMap(a => a.characters).map(c => ({ ...c, ref: c.ref ?? c.handle ?? c.new_entry?.slug ?? '' }));
  const locs = A.map(a => a.location).filter(Boolean).map(l => ({ ...l, ref: l.ref ?? l.handle ?? ('new:' + (l.new_place?.building_handle ?? l.new_place?.new_building) + '/' + l.new_place?.room) }));
  const newChars = chars.filter(c => !isHandle(c.ref)), newLocs = locs.filter(l => !isHandle(l.ref));
  out.time_graph = { answered: A.length, of: tg.length, character_mentions: chars.length, character_picks_from_roster: chars.length - newChars.length, character_new_slug_mentions: newChars.length,
    distinct_new_person_slugs: new Set(newChars.map(c => c.ref)).size, exact_slug_merges_people: newChars.length - new Set(newChars.map(c => c.ref)).size,
    location_picks_from_roster: locs.length - newLocs.length, location_new_slug_mentions: newLocs.length, distinct_new_place_slugs: new Set(newLocs.map(l => l.ref)).size, no_location: A.length - locs.length,
    with_camera: A.filter(a => a.camera?.shot).length, camera_shots: A.reduce((o, a) => { o[a.camera?.shot] = (o[a.camera?.shot] ?? 0) + 1; return o; }, {}), with_narrative_voice: A.filter(a => a.narrative_voice).length,
    story_time: A.reduce((o, a) => { o[a.story_time] = (o[a.story_time] ?? 0) + 1; return o; }, {}), slug_shape_ok: newChars.filter(c => /^person\.[^.]+\.[a-z0-9_]+$/.test(c.ref)).length };
}
if (w2) out.w2 = { wall_s: Math.round(w2.wall_ms / 1000), new_entries: w2.new_entries, mopup_calls: w2.mopup_calls, merges: (w2.mopup ?? []).flatMap(r => r?.merges ?? []).map(x => `${x.members.join(' + ')} -> ${x.into}  (${x.why})`), parents: (w2.mopup ?? []).flatMap(r => r?.parents ?? []).map(p => `${p.slug} in ${p.building}`), cultures: (w2.culture?.cultures ?? []).map(c => `${c.name} (world ${c.world}; ${c.members.length} members)`) };
if (gr) out.grouped = { a: Object.fromEntries(Object.entries(gr.a ?? {}).map(([k, v]) => [k, Array.isArray(v) ? v.map(x => x.name) : v?.name])), b: Object.fromEntries(Object.entries(gr.b ?? {}).map(([k, v]) => [k, Array.isArray(v) ? v.map(x => x.name) : v?.name ?? null])), events: (gr.c?.events ?? []).length };
if (g) {
  // place checks (measurement only): name variants, exact duplicates, orphan parents
  const norm = x => String(x).normalize('NFKC').toLowerCase().replace(/[’'`]/g, '').replace(/\b(the|a|an)\b/g, ' ').replace(/[^a-z0-9]+/g, ' ').split(' ').filter(Boolean).map(w => w.replace(/s$/, '')).join(' ');
  const P = g.places, ids = new Set(P.map(p => p.id));
  const byNorm = new Map(); for (const p of P) { const k = norm(p.name); byNorm.set(k, [...(byNorm.get(k) ?? []), p]); }
  const dups = [...byNorm.values()].filter(v => v.length > 1).map(v => v.map(p => `${p.id} ${p.name} (${p.tp_count})`).join(' = '));
  const bnames = [...new Set(P.filter(p => !p.room && !p.parent).map(p => norm(p.name)))];
  const variants = []; for (const a of bnames) for (const b of bnames) if (a < b && (a.startsWith(b + ' ') || b.startsWith(a + ' ') || a.replace(/ /g, '') === b.replace(/ /g, ''))) variants.push(`${a} ~ ${b}`);
  const roomNames = new Map(); for (const p of P.filter(p => p.parent || p.room)) { const k = norm(String(p.name).split('–').pop()); roomNames.set(k, [...(roomNames.get(k) ?? []), p]); }
  const roomTwice = [...roomNames.values()].filter(v => new Set(v.map(p => p.parent ?? p.building)).size > 1).map(v => v.map(p => `${p.id} ${p.name}`).join(' | '));
  const topVsRoom = P.filter(p => !p.parent && !p.room && roomNames.has(norm(p.name))).map(p => `${p.id} ${p.name} vs room ${roomNames.get(norm(p.name)).map(r => r.id).join(',')}`);
  const orphans = P.filter(p => p.parent && !ids.has(p.parent)).map(p => `${p.id} -> ${p.parent}`);
  const pDup = new Map(); for (const p of g.people.filter(p => p.tp_count)) { const k = norm(p.name); pDup.set(k, [...(pDup.get(k) ?? []), p.id]); }
  out.place_checks = { places: P.length, places_with_tps: P.filter(p => p.tp_count).length, new_places: P.filter(p => !p.roster).map(p => `${p.id} ${p.name} parent ${p.parent}`),
    duplicate_names: dups, building_variants: variants, same_room_under_two_buildings: roomTwice, top_level_same_as_a_room: topVsRoom, orphan_parents: orphans,
    people_duplicate_names: [...pDup.entries()].filter(([, v]) => v.length > 1).map(([k, v]) => `${k}: ${v.join(',')}`) };
  out.graph = { people: g.people.length, people_with_tps: g.people.filter(p => p.tp_count).length, places: g.places.length, places_with_tps: g.places.filter(p => p.tp_count).length };
  out.lookups = Object.fromEntries(words.map(w => [w, {
    people: g.people.filter(p => p.names.concat(p.name, p.aka ?? []).some(n => n.toLowerCase().includes(w))).map(p => `${p.id} ${p.name} | ${p.tp_count} tps ${p.tps.slice(0, 80)} | members ${p.members.join(',')}`),
    places: g.places.filter(p => p.names.concat(p.name).some(n => n.toLowerCase().includes(w))).map(p => `${p.id} ${p.name} | ${p.tp_count} tps ${p.tps.slice(0, 60)} | parent ${p.parent ?? p.building ?? '-'} | members ${p.members.join(',')}`),
    mentioned: tg ? [...new Set(tg.filter(t => t.answer).flatMap(t => (t.answer.mentioned ?? []).filter(x => x.name.toLowerCase().includes(w)).map(x => `${x.name} (${x.kind}) tp${t.tp}`)))].slice(0, 15) : [],
  }]));
}
fs.writeFileSync(path.join(dir, 'score.json'), JSON.stringify(out, null, 1));
console.log(JSON.stringify(out, null, 1));
