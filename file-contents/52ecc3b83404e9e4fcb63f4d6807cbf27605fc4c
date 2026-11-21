// T9 A/B on Julie, both sides on the same Wave 0 roster (runs/pipeline/<base>/w0.json, read-only) and today's front instructions (src/instructions.md, read-only):
//   A = per-time-point Time Graph (front task time_graph, one call per time point) + separate staging (one call per 4 tps, halo 1 each side)
//   B = one 30 s board call per 4 tps (Time Graph fields + per-moment L6 + staging together), halo 1 each side
// Neither side gets enrichment (the board would run in Wave 1, before it): walls = the roster's anchors, wardrobe = free text.
//   node --env-file=<secrets> src-back/ab.mjs --base julie-r9 --side A|B [--limit N]
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, cutTimePoints, markedSource, makeRunner, countTokens, chunk, pad, ranges } from './lib.mjs';
import * as FS from '../src/schemas.mjs';
import * as SC from './schemas-back.mjs';

const argv = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, all) => (x.startsWith('--') ? [...a, [x.slice(2), all[i + 1]?.startsWith('--') || all[i + 1] === undefined ? '1' : all[i + 1]]] : a), []));
const SIDE = argv.side, BASE = path.join(ROOT, 'runs', 'pipeline', argv.base), OUT = path.join(ROOT, 'runs-back', 'T9', SIDE + (argv.rep ?? ''));   // --rep r2: repeat into its own folder
const LIM = argv.limit ? Number(argv.limit) : Infinity;
fs.mkdirSync(OUT, { recursive: true });
const save = (f, v) => fs.writeFileSync(path.join(OUT, f), JSON.stringify(v, null, 1));
const CUT = JSON.parse(fs.readFileSync(path.join(BASE, 'cut.json'), 'utf8')), W0 = JSON.parse(fs.readFileSync(path.join(BASE, 'w0.json'), 'utf8'));
const cut = cutTimePoints(fs.readFileSync(path.join(ROOT, 'ref', 'sources', CUT.source), 'utf8'));
const NTP = cut.points.length;
const FRONT_INSTR = fs.readFileSync(path.join(ROOT, 'src', 'instructions.md'), 'utf8');
const BACK_INSTR = fs.readFileSync(path.join(ROOT, 'src-back', 'instructions-back.md'), 'utf8');
const BOARD_TASK = `
## TASK board
Input: one board of 4 consecutive time point ids, plus one halo time point before and one after (read them for continuity only; do not answer them). Answer one frame per board time point, in order. Each frame carries everything TASK time_graph asks for that time point, by the same rules (location by roster handle or new_place; characters by roster handle or new_entry by the SLUG RULE; mentioned; props; wardrobe; dialogue; action; camera; narrative_voice; story_time; time_of_day), plus:
- staging: faces = the wall bearing the camera looks toward (000 = the entrance wall, clockwise), a wall the location declares in the snapshot; why (one short line); visible = EVERY person or group in frame with screen position, depth, facing (camera, left, right, away, or the handle they look at), posture, and what they wear right now (one short line); background (one line).
- look: color (the moment's palette), sound (effects and music), ambience (room tone): one short line each.
The four frames read as one 30-second board: keep screen direction, wardrobe and place continuous with the halo moments unless the story cuts.`;
// B2 = B plus one walk-on line (the fix for B's two customer absorbs); A is unchanged
const WALK_ON = `
- Walk-ons across boards: an unnamed person or group in a new scene (a new evening, a new place, after a cut in time) is a NEW entry with its own slug, unless the source shows they are the same people. Never reuse an earlier scene's walk-on handle or slug (a customer, a lingering group) for people the source does not identify as them; give the new slug the word that sets this scene's people apart.`;
// the roster snapshot, built exactly as src/pipeline.mjs builds snapshot0
const snapshot0 = ['SNAPSHOT', 'ROSTER PEOPLE (handle | name | kind | aka | persona of)',
  ...W0.people.map(p => `${p.h} | ${p.name} | ${p.kind} | ${p.aka.join('; ') || '-'} | ${p.persona_of ?? '-'}`),
  'ROSTER PLACES (handle | name | scale, or "room of" its building handle | walls 000/060/120/180/240/300, 000 = entrance)',
  ...W0.places.map(p => `${p.h} | ${p.name} | ${p.parent ? 'room of ' + p.parent : p.scale} | ${p.walls ? Object.entries(p.walls).map(([k, v]) => k + ' ' + v).join('; ') : '-'}`),
  'LANES (handle | name | period | order | kind)', ...W0.lanes.map(l => `${l.h} | ${l.name} | ${l.period} | ${l.order} | ${l.kind}`)].join('\n');

const tgProps = FS.time_graph.schema.properties;
const boardSchema = { name: 'board', schema: { type: 'object', additionalProperties: false, required: ['frames'], properties: { frames: { type: 'array', items: {
  type: 'object', additionalProperties: false, required: [...Object.keys(tgProps), 'staging', 'look'],
  properties: { ...tgProps,
    staging: { type: 'object', additionalProperties: false, required: ['faces', 'why', 'visible', 'background'], properties: {
      faces: SC.frame.properties.faces, why: { type: 'string' }, background: { type: 'string' },
      visible: { type: 'array', items: { ...SC.visible, properties: { ...SC.visible.properties } } } } },
    look: { type: 'object', additionalProperties: false, required: ['color', 'sound', 'ambience'], properties: { color: { type: 'string' }, sound: { type: 'string' }, ambience: { type: 'string' } } } } } } } } };

const t0 = Date.now();
if (SIDE === 'A') {
  // A1: the front's Time Graph, one call per time point (same front, snapshot, task text and schema as src/pipeline.mjs W1)
  const FRONT = FRONT_INSTR + '\n\nSOURCE (the whole source, cut into time points)\n\n' + markedSource(cut);
  const R = makeRunner({ run: 'T9-A', outDir: OUT, front: FRONT });
  const tps = cut.points.slice(0, LIM === Infinity ? Infinity : LIM * 4);
  const tg = await R.wave('A_time_graph', tps, (tp, i, sh) => R.ask({ wave: 'A_time_graph', job: tp.id, snapshot: snapshot0, task: `TASK time_graph\ntime point: ${tp.id}`, schema: FS.time_graph, shard: sh }), { shards: Math.min(24, Math.ceil(tps.length / 30)) });
  save('tg.json', tps.map((tp, i) => ({ tp: tp.id, answer: tg[i] })));
  const tgMs = Date.now() - t0;
  await R.close();
  // A2: separate staging on the back front (back instructions + source + roster snapshot), Time Graph lines in the user message
  const FRONT2 = BACK_INSTR + '\n\nSOURCE (the whole source, cut into time points)\n\n' + markedSource(cut);
  const R2 = makeRunner({ run: 'T9-A-staging', outDir: OUT, front: FRONT2 });
  const byN = new Map(tps.map((tp, i) => [tp.n, tg[i]]));
  const pname = new Map([...W0.people, ...W0.places].map(p => [p.h, p.name]));
  const snap = ['SNAPSHOT', 'PEOPLE (id | name | kind | persona of)', ...W0.people.map(p => `${p.h} | ${p.name} | ${p.kind} | ${p.persona_of ?? '-'}`),
    'PLACES AND THEIR DECLARED WALLS (id | name | room of | 000/060/120/180/240/300, 000 = entrance)', ...W0.places.map(p => `${p.h} | ${p.name} | ${p.parent ?? '-'} | ${p.walls ? Object.entries(p.walls).map(([k, v]) => k + ' ' + v).join('; ') : 'no walls declared'}`),
    'WARDROBE STATES', 'none yet: write "wearing" as one short line of what the person wears now'].join('\n');
  const line = n => { const a = byN.get(n); if (!a) return 'none'; const L = a.location; const pl = L?.handle ?? (L?.new_place ? `new place ${L.new_place.room} in ${L.new_place.building_handle ?? L.new_place.new_building}` : '-');
    return `${pad(n)} | place ${pl} ${pname.get(pl) ?? ''} | on screen: ${(a.characters ?? []).filter(c => c.on_screen).map(c => c.handle ? `${c.handle} ${pname.get(c.handle) ?? ''}` : c.new_entry?.slug).join(', ') || 'nobody'} | shot ${a.camera?.shot ?? '-'} | ${String(a.action ?? '').slice(0, 220)}`; };
  const boards = chunk(tps.map(t => t.n), 4);
  const task = b => `TASK staging\nboard ${pad(b[0])}-${pad(b.at(-1))}\nhalo before: ${b[0] > 1 ? line(b[0] - 1) : 'none (story start)'}\n${b.map(line).join('\n')}\nhalo after: ${b.at(-1) < NTP ? line(b.at(-1) + 1) : 'none (story end)'}`;
  const t1 = Date.now();
  const st = await R2.wave('A_staging', boards, (b, i, sh) => R2.ask({ wave: 'A_staging', job: pad(b[0]), snapshot: snap, task: task(b), schema: SC.staging, shard: sh }));
  save('staging.json', { boards: boards.map((b, i) => ({ board: ranges(b), answer: st[i] })) });
  save('timing.json', { time_graph_ms: tgMs, staging_ms: Date.now() - t1, total_ms: Date.now() - t0, time_graph_usd: R.spent(), staging_usd: R2.spent(), front_tokens: countTokens(FRONT), staging_front_tokens: countTokens(FRONT2) });
  await R2.close();
} else {
  const FRONT = FRONT_INSTR + BOARD_TASK + (SIDE === 'B2' ? WALK_ON : '') + '\n\nSOURCE (the whole source, cut into time points)\n\n' + markedSource(cut);
  const R = makeRunner({ run: 'T9-' + SIDE + (argv.rep ?? ''), outDir: OUT, front: FRONT });
  const boards = chunk(cut.points.map(t => t.n), 4).slice(0, LIM);
  const res = await R.wave('B_board', boards, (b, i, sh) => R.ask({ wave: 'B_board', job: pad(b[0]), snapshot: snapshot0,
    task: `TASK board\nboard time points: ${b.map(pad).join(', ')}\nhalo before: ${b[0] > 1 ? pad(b[0] - 1) : 'none (story start)'}\nhalo after: ${b.at(-1) < NTP ? pad(b.at(-1) + 1) : 'none (story end)'}`, schema: boardSchema, shard: sh }));
  // index: one Time Graph answer per time point (organizing), the staging part kept alongside
  const tg = [], staging = [];
  boards.forEach((b, i) => { const fr = res[i]?.frames ?? []; b.forEach((n, k) => { const f = fr.find(x => Number(String(x.tp).replace(/\D/g, '')) === n) ?? null; tg.push({ tp: pad(n), answer: f }); }); staging.push({ board: ranges(b), frames: fr }); });
  save('tg.json', tg); save('staging.json', { boards: staging });
  save('timing.json', { total_ms: Date.now() - t0, usd: R.spent(), front_tokens: countTokens(FRONT) });
  await R.close();
}
console.log(`T9 ${SIDE} done in ${Math.round((Date.now() - t0) / 1000)} s`);
