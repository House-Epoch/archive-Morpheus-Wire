import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DAG, KINDS, isAllowedEdge, needsTimePoints, isRootKind, kindFromId, levelOf } from '../../service/sa/level_dag.mjs';
import { slug } from '../../service/sa/ids.mjs';

const board = readFileSync(new URL('../../docs/samo/12-master-plan-board-verbatim.md', import.meta.url), 'utf8');
const section = board.slice(board.indexOf('## LEVEL DAG — node kinds'), board.indexOf('## DEPLOYMENT v0.2'));

test('config holds exactly the 40 board kinds with the board levels', () => {
  assert.equal(KINDS.length, 40);
  const perLevel = [1, 2, 3, 4, 5, 6].map(l => KINDS.filter(k => levelOf(k) === l).length);
  assert.deepEqual(perLevel, [4, 6, 5, 6, 9, 10]);
  for (const k of KINDS) assert.match(k, /^[a-z]+(_[a-z]+)*$/);
  for (const k of KINDS) assert.equal(slug(DAG.kinds[k].label), k);
});

test('born_from in the config equals the LEVEL DAG arrows on the board, exactly', () => {
  const arrows = [...section.matchAll(/^- ARROW: (.+?) → (.+)$/gm)].map(m => [m[1].trim(), m[2].trim()]);
  const root = arrows.filter(([, to]) => to.startsWith('TIME POINTS'));
  const edges = arrows.filter(([, to]) => !to.startsWith('TIME POINTS')).map(([c, p]) => `${slug(c)}->${slug(p)}`).sort();
  // 13j (Nik 23:36): same identity = identity parent, characters born_from the canonical character node; instance cycles stay refused by the validator
  const config = KINDS.flatMap(k => DAG.kinds[k].born_from.map(p => `${k}->${p}`)).filter(e => e !== 'characters->characters').sort();
  assert.deepEqual(config, edges);
  assert.deepEqual(root.map(([c]) => slug(c)).sort(), ['genre', 'space', 'theme', 'time']);
  assert.deepEqual(KINDS.filter(isRootKind).sort(), ['genre', 'space', 'theme', 'time']);
});

test('kind DAG is acyclic, every parent is a kind, parents never sit above the child', () => {
  const sameLevel = [];
  // 13j (Nik 23:36): same identity = identity parent, characters born_from the canonical character node; instance cycles stay refused by the validator
  assert.ok(DAG.kinds.characters.born_from.includes('characters'));
  for (const k of KINDS) for (const p of DAG.kinds[k].born_from) {
    if (k === 'characters' && p === 'characters') continue;
    assert.ok(KINDS.includes(p), `${k} -> ${p}`);
    assert.ok(levelOf(p) <= levelOf(k), `${k} -> ${p} points up`);
    if (levelOf(p) === levelOf(k)) sameLevel.push(`${k}->${p}`);
  }
  // The board's arrows contain these same-level edges although its rule text says "no same-level parents".
  // The arrows are encoded exactly (job SA-1); the conflict is an open question in BUILD_NOTES.md.
  assert.deepEqual(sameLevel.sort(), ['advancements->world', 'culture->world', 'events->world', 'existence->world']);
  const seen = new Set(), onPath = new Set();
  const visit = k => { if (onPath.has(k)) throw new Error('cycle at ' + k); if (seen.has(k)) return;
    onPath.add(k); DAG.kinds[k].born_from.filter(p => !(k === 'characters' && p === 'characters')).forEach(visit); onPath.delete(k); seen.add(k); };
  KINDS.forEach(visit);
});

test('edge checks, time point rule and id-prefix lookup', () => {
  assert.ok(isAllowedEdge('arcs', 'characters'));
  assert.ok(isAllowedEdge('characters', 'characters'));   // 13j identity edge (the one documented exception)
  assert.ok(isAllowedEdge('progression', 'perspective'));
  assert.ok(!isAllowedEdge('characters', 'arcs'));
  assert.ok(!isAllowedEdge('time_of_day', 'setting'));   // board arrow is Time of Day -> Time only
  assert.ok(!needsTimePoints('genre') && !needsTimePoints('theme') && needsTimePoints('characters'));
  assert.equal(kindFromId('time_of_day_night'), 'time_of_day');
  assert.equal(kindFromId('time_main'), 'time');
  assert.equal(kindFromId('character_evan_mercer'), 'characters');
  assert.equal(kindFromId('narrative_voice_dry'), 'narrative_voice');
  assert.equal(kindFromId('banana'), null);
});
