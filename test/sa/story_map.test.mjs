import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { buildStoryMap, compileStoryMap } from '../../service/sa/story-map.mjs';
import { swapMentionsToParent, canonicalSpeakerName } from '../../service/sa/same-as.mjs';
import { find, readWindow } from '../../service/sa/reads.mjs';

test('buildStoryMap folds short-name aliases, resolves split dialogue & pronoun actions, and builds 4-cell board candidates', async () => {
  const nodes = [
    { id: 'location_milos_bar', kind: 'locations', level: 4, name: "Milo's Bar", fields: {} },
    { id: 'location_bar_counter', kind: 'locations', level: 4, name: 'Bar Counter', fields: { parent: 'location_milos_bar' } },
    { id: 'location_parking_lot', kind: 'locations', level: 4, name: 'Parking Lot', fields: {} },
    { id: 'character_julie_miller', kind: 'characters', level: 4, name: 'Julie Miller', fields: {} },
    { id: 'character_julie', kind: 'characters', level: 4, name: 'Julie', fields: {} },
    { id: 'character_evan_mercer', kind: 'characters', level: 4, name: 'Evan Mercer', fields: {} },
    { id: 'character_milo', kind: 'characters', level: 4, name: 'Milo', fields: {} },
  ];

  const timePoints = [
    {
      id: 'time_point_0001',
      order: 1,
      location: 'location_milos_bar',
      cast: ['character_evan_mercer'],
      action: 'Evan sits by the jukebox.',
      dialogue: [{ speaker: 'EVAN (V.O.)', line: 'Every town has a place you stay too late,' }],
      text: 'Evan sits by the jukebox. EVAN (V.O.): Every town has a place you stay too late,',
      time_of_day: 'night',
    },
    {
      id: 'time_point_0002',
      order: 2,
      location: 'location_milos_bar',
      cast: [],
      action: 'He traces the rim of his glass.',
      dialogue: [{ speaker: 'EVAN (V.O.)', line: 'waiting for the door to open.' }],
      text: 'waiting for the door to open. He traces the rim of his glass.',
    },
    {
      id: 'time_point_0003',
      order: 3,
      location: 'location_milos_bar',
      cast: ['character_julie'],
      action: 'Julie pushes the glass door open under blue neon.',
      dialogue: [],
      text: 'Julie pushes the glass door open under blue neon.',
    },
    {
      id: 'time_point_0004',
      order: 4,
      location: 'location_bar_counter',
      cast: ['character_julie', 'character_evan_mercer'],
      action: 'She takes the stool beside Evan.',
      dialogue: [{ speaker: 'JULIE', line: 'Still here?' }],
      text: 'She takes the stool beside Evan. "Still here?"',
    },
    {
      id: 'time_point_0005',
      order: 5,
      location: 'location_bar_counter',
      cast: ['character_milo', 'character_evan_mercer'],
      action: 'Foam overflows the tap onto the bar.',
      dialogue: [{ speaker: 'EVAN', line: 'Milo. The tap.' }],
      text: 'Foam overflows the tap onto the bar. "Milo. The tap."',
    },
    {
      id: 'time_point_0006',
      order: 6,
      location: 'location_bar_counter',
      cast: ['character_milo'],
      action: 'He grabs a stack of napkins.',
      dialogue: [{ speaker: 'MILO', line: 'Yep. Got it, boss.' }],
      text: 'He grabs a stack of napkins. "Yep. Got it, boss."',
    },
    {
      id: 'time_point_0007',
      order: 7,
      location: 'location_bar_counter',
      cast: ['character_evan_mercer'],
      action: 'Evan reaches across and shuts the tap handle.',
      dialogue: [],
      text: 'Evan reaches across and shuts the tap handle.',
    },
    {
      id: 'time_point_0008',
      order: 8,
      location: 'location_bar_counter',
      cast: ['character_julie', 'character_evan_mercer'],
      action: 'Julie laughs for the first time.',
      dialogue: [],
      text: 'Julie laughs for the first time.',
    },
    {
      id: 'time_point_0009',
      order: 9,
      location: 'location_parking_lot',
      cast: ['character_julie_miller', 'character_evan_mercer'],
      action: 'They walk out to the rain-slicked parking lot.',
      dialogue: [],
      text: 'They walk out to the rain-slicked parking lot.',
    },
    {
      id: 'time_point_0010',
      order: 10,
      location: 'location_parking_lot',
      cast: ['character_julie_miller', 'character_evan_mercer'],
      action: 'Evan hands Julie his keys.',
      dialogue: [],
      text: 'Evan hands Julie his keys.',
    },
  ];

  const map = buildStoryMap({ project_id: 'project_julie', nodes, timePoints });

  // 1. Short-name alias folding: character_julie folded into character_julie_miller
  const tp3 = map.time_points.find(t => t.id === 'time_point_0003');
  assert.deepEqual(tp3.cast, ['character_julie_miller']);

  // 2. Split quote across time_point_0001 and time_point_0002 is joined and tagged voiceover
  const tp1 = map.time_points.find(t => t.id === 'time_point_0001');
  const tp2 = map.time_points.find(t => t.id === 'time_point_0002');
  assert.equal(tp1.dialogue[0].delivery, 'voiceover');
  assert.equal(tp1.dialogue[0].full_line, 'Every town has a place you stay too late, waiting for the door to open.');
  assert.equal(tp2.dialogue[0].continued_from, 'time_point_0001');

  // 3. Pronoun-leading action in time_point_0002 inherits Evan Mercer from time_point_0001
  assert.equal(tp2.subject_continuity, 'character_evan_mercer');
  assert.match(tp2.resolved_action, /^Evan Mercer: He traces the rim of his glass\./);

  // 4. Scenes group sub-location (location_bar_counter) under top-level location (location_milos_bar)
  assert.equal(map.scenes.length, 2);
  assert.equal(map.scenes[0].location, 'location_milos_bar');
  assert.equal(map.scenes[0].count, 8);
  assert.deepEqual(map.scenes[0].sublocations, ['location_bar_counter']);
  assert.equal(map.scenes[1].location, 'location_parking_lot');
  assert.equal(map.scenes[1].count, 2);

  // 5. Board candidates: Scene 1 produces two full 4-cell boards (0001..0004 and 0005..0008)
  assert.equal(map.board_candidates.length, 3);
  assert.deepEqual(map.board_candidates[0].time_points, ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004']);
  assert.equal(map.board_candidates[0].full_board, true);
  assert.equal(map.board_candidates[0].complete_beat, true);
  assert.equal(map.board_candidates[0].voiceover_dialogue.length, 2);
  assert.equal(map.board_candidates[0].on_screen_dialogue.length, 1);

  assert.deepEqual(map.board_candidates[1].time_points, ['time_point_0005', 'time_point_0006', 'time_point_0007', 'time_point_0008']);
  assert.equal(map.board_candidates[1].full_board, true);
  assert.equal(map.board_candidates[1].complete_beat, true);

  // 6. Spoiler line: 10 time points -> cutoff at index 7 (time_point_0008)
  assert.ok(map.spoiler_line);
  assert.equal(map.spoiler_line.before_time_point, 'time_point_0008');
  assert.equal(map.board_candidates[0].past_spoiler_line, false);
  assert.equal(map.board_candidates[2].past_spoiler_line, true);

  // 7. compileStoryMap works over store
  const store = createMemoryStore();
  await store.insert('sa_projects', { id: 'project_julie', owner_id: 'user_test', name: 'Julie' });
  for (const n of nodes) await store.insert('sa_nodes', { project_id: 'project_julie', ...n });
  for (const t of timePoints) await store.insert('sa_time_points', { project_id: 'project_julie', ...t });
  const compiled = await compileStoryMap(store, 'project_julie');
  assert.equal(compiled.scenes.length, 2);
  assert.equal(compiled.board_candidates.length, 3);

  // 8. Rule 1: Children collapse to parent on every read (find & readWindow)
  const foundChars = await find(store, 'project_julie', { kind: 'characters', query: 'Julie' });
  assert.deepEqual(foundChars.nodes.map(n => n.node), ['character_julie_miller']);
  const win = await readWindow(store, 'project_julie', 'time_point_0003', 'time_point_0004');
  assert.ok(win.time_points[0].cast.includes('character_julie_miller'));
  assert.ok(!win.time_points[0].cast.includes('character_julie'));
  assert.ok(!win.nodes.some(n => n.node === 'character_julie'));

  // 9. Rule 2 & Rule 3: Mentions swapped for parent name in prose/action, but quoted dialogue stays word-for-word
  const sampleNodes = [
    ...nodes,
    { id: 'character_madame_chou', kind: 'characters', level: 4, name: 'Madame Chou', fields: {} },
    { id: 'character_chou', kind: 'characters', level: 4, name: 'Chou', fields: { born_from: ['character_madame_chou'] } },
  ];
  const sampleText = 'Julie steps toward Chou and says, "Julie is my name, Chou, tell Evan I waited."';
  const swapped = swapMentionsToParent(sampleText, sampleNodes);
  assert.equal(swapped, 'Julie Miller steps toward Madame Chou and says, "Julie is my name, Chou, tell Evan I waited."');
  assert.equal(canonicalSpeakerName('JULIE (V.O.)', sampleNodes), 'Julie Miller (V.O.)');
  assert.equal(canonicalSpeakerName('Chou', sampleNodes), 'Madame Chou');
});
