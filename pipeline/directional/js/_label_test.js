'use strict';
const path = require('path');
const os = require('os');
const eng = require('./directional-engine');
const rnd = require('./directional-renderer');

const env = {
  id: 'teahouse', grid: { width: 8, depth: 8 },
  walls: [
    { side: 'north', desc: 'a shoji screen wall' },
    { side: 'south', desc: 'a hanging scroll wall' },
    { side: 'east', desc: 'an alcove' },
    { side: 'west', desc: 'a sliding door' },
  ],
  structures: [{ id: 'table_central', pos: { x: 0, z: 0 }, desc: 'a low tea table', landmark: true }],
};
// PROJECT-SHAPE entities: exactly what pipeline `_frame_entities` emits —
// NO label, NO color, NO pose (only id/kind/pos/facing/looking_at/posture/surface).
const entities = [
  { id: 'cast_min_zhu', kind: 'cast', pos: { x: -0.9, z: 0.2 }, facing: 'cast_mei',
    looking_at: 'cast_mei', posture: 'standing', surface: 'floor' },
  { id: 'cast_mei', kind: 'cast', pos: { x: 0.7, z: 0.1 }, facing: 'south',
    looking_at: 'south', posture: 'standing', surface: 'floor' },
  { id: 'prop_lacquered_box', kind: 'prop', pos: { x: 0, z: -1.2 }, posture: 'standing', surface: 'floor' },
];
(async () => {
  const dir = path.join(os.homedir(), '.morpheuswire-local-data', 'tmp');
  for (const shot of ['mid', 'wide', 'closeup']) {
    // RIG mode, no authored position -> deterministic shot framing kicks in.
    const camera = { mode: 'rig', facing: 'north', targets: ['cast_min_zhu', 'cast_mei'], shot: shot };
    const solve = eng.solveFrame(env, entities, camera);
    const c = solve.camera || {};
    console.log(`[${shot}] eye_y=${c.eye_y} pos=(${c.pos && c.pos.x},${c.pos && c.pos.z}) aim_y=${c.aim_y}`);
    const out = path.join(dir, `frame_${shot}.png`);
    await rnd.renderCapture({ env, entities, camera, solve }, out, { labels: false, width: 1280, height: 960 });
    console.log('RENDERED', out);
  }
})().catch((e) => { console.error('ERR', e && e.message ? e.message : e); process.exit(1); });
