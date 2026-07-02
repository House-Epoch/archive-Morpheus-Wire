'use strict';
/* Quick geometry sanity check for directional-engine.js. Run: node selftest.js */
const eng = require('./directional-engine');

const env = {
  id: 'teahouse',
  grid: { width: 8, depth: 8 },
  walls: [
    { side: 'north', desc: 'a shoji screen wall', openings: [{ type: 'window', offset: 0, desc: 'a paper window onto the garden' }] },
    { side: 'south', desc: 'a hanging scroll wall' },
    { side: 'east', desc: 'an alcove with a flower arrangement' },
    { side: 'west', desc: 'a sliding door to the corridor', openings: [{ type: 'door', offset: 0, desc: 'a sliding corridor door' }] },
  ],
  structures: [
    { id: 'table_central', pos: { x: 0, z: 0 }, desc: 'a low lacquered tea table', landmark: true },
  ],
};

// Nova on the WEST seat, Kenji on the EAST seat, facing each other across the
// table. Camera lives to the south.
const cast = [
  { id: 'cast_nova', kind: 'cast', pos: { x: -1.5, z: 0 }, facing: 'cast_kenji', looking_at: 'cast_kenji' },
  { id: 'cast_kenji', kind: 'cast', pos: { x: 1.5, z: 0 }, facing: 'cast_nova', looking_at: 'cast_nova' },
];

let failures = 0;
function check(name, got, want) {
  const ok = got === want;
  if (!ok) failures++;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}: got=${JSON.stringify(got)} want=${JSON.stringify(want)}`);
}

// --- Master: camera south of the table, looking north. ---
const master = eng.solveFrame(env, cast, { mode: 'global', pos: { x: 0, z: 4 }, facing: 'north' });
const mNova = master.entities.find((e) => e.id === 'cast_nova');
const mKenji = master.entities.find((e) => e.id === 'cast_kenji');
console.log('--- master (camera faces north) ---');
check('camera_facing', master.camera_facing, 'north');
check('nova screen', mNova.screen_position, 'frame_left_third');
check('kenji screen', mKenji.screen_position, 'frame_right_third');
check('nova profile toward kenji (right)', mNova.body_facing, 'profile_right');
check('kenji profile toward nova (left)', mKenji.body_facing, 'profile_left');

// --- OTS onto Nova: behind Kenji's (east) shoulder → camera faces west. ---
const otsNova = eng.solveFrame(env, cast, { mode: 'focus', on: 'cast_nova', ots: 'cast_kenji' });
const oNova = otsNova.entities.find((e) => e.id === 'cast_nova');
const oKenji = otsNova.entities.find((e) => e.id === 'cast_kenji');
console.log('--- OTS onto Nova (camera reverses over east shoulder → west) ---');
check('camera faces west', otsNova.camera_facing, 'west');
check('nova faces camera (forward)', oNova.body_facing, 'forward');
check('kenji foreground shoulder', oKenji.depth, 'foreground');
check('kenji back to camera', oKenji.body_facing, 'backward');

// --- OTS onto Kenji: behind Nova's (west) shoulder → camera faces east. ---
const otsKenji = eng.solveFrame(env, cast, { mode: 'focus', on: 'cast_kenji', ots: 'cast_nova' });
console.log('--- OTS onto Kenji (reverse → east) ---');
check('camera faces east', otsKenji.camera_facing, 'east');

// --- Location views: north window vs south scroll must differ. ---
const views = eng.deriveLocationViews(env);
console.log('--- location views ---');
check('northfacing mentions window/garden', /window|shoji|garden/.test(views.northfacing), true);
check('southfacing mentions scroll', /scroll/.test(views.southfacing), true);
check('north != south', views.northfacing !== views.southfacing, true);
check('has landmark', views.landmarks.length >= 1, true);
console.log('northfacing:', JSON.stringify(views.northfacing));
console.log('southfacing:', JSON.stringify(views.southfacing));

// --- (B) two-shot focus: both principals framed on every cardinal angle. ---
// A 6x6 room, principals flanked tight around the centre table; focus on Nova
// with Kenji declared via `also` -> the engine aims at their centroid and widens
// so BOTH stay on-screen, and the four angles read four distinct facing pairs.
const smallEnv = {
  id: 'teahouse_small', grid: { width: 6, depth: 6 },
  walls: [
    { side: 'north', desc: 'a shoji screen wall' },
    { side: 'south', desc: 'a hanging scroll wall' },
    { side: 'east', desc: 'an alcove' },
    { side: 'west', desc: 'a sliding door' },
  ],
  structures: [{ id: 'obj_table', pos: { x: 0, z: 0 }, desc: 'a low table', landmark: true }],
};
const flank = [
  { id: 'cast_nova', kind: 'cast', pos: { x: -0.6, z: 0 }, facing: 'cast_kenji', looking_at: 'cast_kenji' },
  { id: 'cast_kenji', kind: 'cast', pos: { x: 0.6, z: 0 }, facing: 'cast_nova', looking_at: 'cast_nova' },
];
console.log('--- two-shot focus (on Nova, also Kenji), four cardinal angles ---');
const pairSet = new Set();
for (const angle of ['front', 'right', 'back', 'left']) {
  const s = eng.solveFrame(smallEnv, flank, { mode: 'focus', on: 'cast_nova', also: ['cast_kenji'], angle, dist: 2.4 });
  const nova = s.entities.find((e) => e.id === 'cast_nova');
  const kenji = s.entities.find((e) => e.id === 'cast_kenji');
  check(`kenji on-screen @${angle}`, kenji.off_screen, false);
  check(`nova on-screen @${angle}`, nova.off_screen, false);
  pairSet.add(`${nova.body_facing}|${kenji.body_facing}`);
}
check('4 distinct facing pairs across angles', pairSet.size, 4);

// --- (C) angle de-degeneracy: a corner subject's back vs left must differ. ---
// The old per-axis clamp collapsed back & left onto the SAME corner point (same
// facing). The look-ray clamp preserves the look DIRECTION, so they differ.
const corner = [
  { id: 'cast_solo', kind: 'cast', pos: { x: -3, z: -3 }, facing: 'north' },
];
const backSolve = eng.solveFrame(smallEnv, corner, { mode: 'focus', on: 'cast_solo', angle: 'back', dist: 2.4 });
const leftSolve = eng.solveFrame(smallEnv, corner, { mode: 'focus', on: 'cast_solo', angle: 'left', dist: 2.4 });
const backFacing = backSolve.entities.find((e) => e.id === 'cast_solo').body_facing;
const leftFacing = leftSolve.entities.find((e) => e.id === 'cast_solo').body_facing;
console.log('--- corner-subject de-degeneracy (back vs left) ---');
console.log('back facing:', backFacing, '| left facing:', leftFacing);
check('corner back != left body_facing', backFacing !== leftFacing, true);

// --- Spatial grounding: elevation, distances, apparent size, pairs. ---
{
  const envS = { id: 'lane', grid: { width: 16, depth: 16 }, walls: [], structures: [] };
  const castS = [
    // Mei on a third-floor balcony (+7m), Lin at street level, 6m apart laterally.
    { id: 'cast_mei', kind: 'cast', pos: { x: 0, z: -3 }, elevation: 7, facing: 'cast_lin' },
    { id: 'cast_lin', kind: 'cast', pos: { x: 0, z: 3 }, facing: 'cast_mei' },
  ];
  const s = eng.solveFrame(envS, castS, { mode: 'global', pos: { x: 0, z: 7 }, facing: 'north' });
  const mei = s.entities.find((e) => e.id === 'cast_mei');
  const lin = s.entities.find((e) => e.id === 'cast_lin');
  console.log('--- spatial grounding ---');
  check('mei elevated base_y', mei.base_y, 7);
  check('mei high in frame', mei.vertical_screen, 'high');
  check('lin level in frame', lin.vertical_screen, 'level');
  check('lin appears larger than mei', lin.apparent_height_frac > mei.apparent_height_frac, true);
  const pair = s.spatial_pairs[0];
  check('pair vertical 7m', pair.vertical_m, 7);
  check('pair higher is mei', pair.higher, 'cast_mei');
  check('pair 3d distance > lateral', pair.distance_m > pair.lateral_m, true);
  check('camera eye stamped', typeof s.camera.eye_y, 'number');
}

// --- (D) framing-tier min_dist: a too-close authored dist is floored. ---
{
  const solo = [{ id: 'cast_solo', kind: 'cast', pos: { x: 0, z: 0 }, facing: 'north' }];
  const near = eng.solveFrame(smallEnv, solo, { mode: 'focus', on: 'cast_solo', angle: 'front', dist: 0.8 });
  const floored = eng.solveFrame(smallEnv, solo, { mode: 'focus', on: 'cast_solo', angle: 'front', dist: 0.8, min_dist: 2.4 });
  const dNear = near.entities[0].distance_m;
  const dFloored = floored.entities[0].distance_m;
  console.log('--- focus min_dist clamp ---');
  console.log('near distance_m:', dNear, '| floored distance_m:', dFloored);
  check('unfloored stays close', dNear < 1.5, true);
  check('min_dist floors the orbit', dFloored >= 2.3, true);
  check('floored subject <= ~100% frame height', floored.entities[0].apparent_height_frac <= 1.05, true);
}

// --- (E) camera control: look_at lock, height_m, orbit_deg, pose passthrough. ---
{
  const solo = [
    { id: 'cast_a', kind: 'cast', pos: { x: -2, z: -1 }, facing: 'camera',
      posture: 'standing', pose: { right_arm: 'extended_forward', torso_lean_deg: 15 } },
  ];
  console.log('--- camera control + pose passthrough ---');
  // look_at target lock: exact forward vector toward the entity + aim stamped.
  const locked = eng.solveFrame(smallEnv, solo, { mode: 'global', pos: { x: 2, z: 2 }, look_at: 'cast_a' });
  const fwd = locked.camera.forward;
  const expLen = Math.hypot(-4, -3);
  check('look_at fwd x', Math.abs(fwd.x - (-4 / expLen)) < 0.01, true);
  check('look_at fwd z', Math.abs(fwd.z - (-3 / expLen)) < 0.01, true);
  check('look_at aim stamped', locked.camera.aim && locked.camera.aim.x === -2, true);
  check('look_at aim_y at chest', locked.camera.aim_y, 1.2);
  check('look_at entity on-screen', locked.entities[0].off_screen, false);
  // height_m overrides the eye height.
  const high = eng.solveFrame(smallEnv, solo, { mode: 'global', pos: { x: 2, z: 2 }, look_at: 'cast_a', height_m: 3.5 });
  check('height_m eye_y', high.camera.eye_y, 3.5);
  // orbit_deg: 90° puts the focus camera due EAST of the subject.
  const orb = eng.solveFrame(smallEnv, solo, { mode: 'focus', on: 'cast_a', orbit_deg: 90, dist: 2.5 });
  check('orbit 90 camera east of subject', orb.camera.pos.x > -2 + 2.0, true);
  check('orbit 90 faces west', orb.camera.cardinal, 'west');
  // pose passthrough to the solved entity (renderer contract).
  check('pose passthrough', orb.entities[0].pose && orb.entities[0].pose.right_arm, 'extended_forward');
}

// --- (F) RIG mode: position anchor + targets + auto-aim. ---
{
  const duo = [
    { id: 'cast_a', kind: 'cast', pos: { x: -1.5, z: 0 }, facing: 'cast_b' },
    { id: 'cast_b', kind: 'cast', pos: { x: 1.5, z: 0 }, facing: 'cast_a' },
  ];
  console.log('--- rig mode ---');
  // single-target lock from behind cast_b (generalized OTS axis a<-b)
  const rig1 = eng.solveFrame(smallEnv, duo, { mode: 'rig', position: 'cast_b:behind:1.0', targets: ['cast_a'] });
  check('rig behind-b pos x', rig1.camera.pos.x, 2.5);
  check('rig aims at a', rig1.camera.aim && rig1.camera.aim.x === -1.5, true);
  check('rig faces west', rig1.camera.cardinal, 'west');
  check('rig target onscreen', rig1.entities[0].off_screen, false);
  check('rig fit reported', typeof rig1.camera.targets_fit.lateral_norm, 'number');
  // multi-target group framing from a literal corner position
  const rig2 = eng.solveFrame(smallEnv, duo, { mode: 'rig', position: { x: 0, z: 2.6 }, targets: ['cast_a', 'cast_b'] });
  check('rig2 aim centroid x', rig2.camera.aim.x, 0);
  check('rig2 both onscreen', rig2.entities.every((e) => !e.off_screen), true);
  // side position: left of the a->b axis
  const rig3 = eng.solveFrame(smallEnv, duo, { mode: 'rig', position: 'cast_b:left:1.2', targets: ['cast_a'] });
  check('rig3 resolves off-axis', Math.abs(rig3.camera.pos.z) > 0.5, true);
}

// --- (G) rig foolproofing: auto-position + primary-target fallback. ---
{
  const duo = [
    { id: 'cast_a', kind: 'cast', pos: { x: -1.5, z: 0 }, facing: 'cast_b' },
    { id: 'cast_b', kind: 'cast', pos: { x: 1.5, z: 0 }, facing: 'cast_a' },
  ];
  console.log('--- rig foolproofing ---');
  // no position at all -> the rig places itself where everything fits.
  // (8x8 env: in an ENCLOSED room the wall-aware retreat stays inside the
  // shell, so the fit guarantee is 'best physically possible', not absolute.)
  const auto = eng.solveFrame(env, duo, { mode: 'rig', targets: ['cast_a', 'cast_b'] });
  check('auto-positioned flag', auto.camera.auto_positioned, true);
  check('auto rig fits all', auto.entities.every((e) => !e.off_screen), true);
  check('auto fit <= 1', auto.camera.targets_fit.lateral_norm <= 1, true);
  // an impossible SELECTED position (between a cross-level pair) degrades to
  // a clean primary-target shot, recorded as fit_fallback.
  const cross = [
    { id: 'cast_hi', kind: 'cast', pos: { x: 0, z: -2 }, elevation: 7, facing: 'cast_lo' },
    { id: 'cast_lo', kind: 'cast', pos: { x: 0, z: 2 }, facing: 'cast_hi' },
  ];
  const wedged = eng.solveFrame(smallEnv, cross,
    { mode: 'rig', position: { x: 0.4, z: 0 }, targets: ['cast_lo', 'cast_hi'], height_m: 1.0 });
  check('fallback recorded', wedged.camera.fit_fallback, 'primary_target');
  check('primary aimed', wedged.camera.aim_y < 2, true);
}

console.log(`\n${failures === 0 ? 'ALL PASS' : failures + ' FAILURES'}`);
process.exit(failures === 0 ? 0 : 1);
