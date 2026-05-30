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

console.log(`\n${failures === 0 ? 'ALL PASS' : failures + ' FAILURES'}`);
process.exit(failures === 0 ? 0 : 1);
