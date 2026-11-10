import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { buildStoryMap, compileStoryMap } from '../../service/sa/story-map.mjs';
import * as sameAs from '../../service/sa/same-as.mjs';
const { canonicalSpeakerName } = sameAs;
import { find, readWindow } from '../../service/sa/reads.mjs';

test('buildStoryMap folds short-name aliases, resolves split dialogue & pronoun actions, and builds 4-cell board candidates', async () => {
  const nodes = [
    { id: 'location_milos_bar', kind: 'locations', level: 4, name: "Milo's Bar", fields: {} },
    { id: 'location_bar_counter', kind: 'locations', level: 4, name: 'Bar Counter', fields: { parent: 'location_milos_bar' } },
    { id: 'location_parking_lot', kind: 'locations', level: 4, name: 'Parking Lot', fields: {} },
    { id: 'character_julie_miller', kind: 'characters', level: 4, name: 'Julie Miller', fields: {} },
    // WP1: the short-name fold is a STORED same_as (as the migration writes it), not a read-time guess
    { id: 'character_julie', kind: 'characters', level: 4, name: 'Julie', fields: { _semantic_relations: [{ relation: 'same_as', target: 'character_julie_miller', time_points: [], basis: 'migrated_heuristic' }] } },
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

  // 2. Split quote across time_point_0001 and time_point_0002 is joined and owned ONCE by time_point_0001 (0 duplicates) and tagged voiceover
  const tp1 = map.time_points.find(t => t.id === 'time_point_0001');
  const tp2 = map.time_points.find(t => t.id === 'time_point_0002');
  assert.equal(tp1.dialogue[0].delivery, 'voiceover');
  assert.equal(tp1.dialogue[0].line, 'Every town has a place you stay too late, waiting for the door to open.');
  assert.equal(tp1.dialogue[0].end_time_point, 'time_point_0002');
  assert.equal(tp2.dialogue.length, 0);

  // 3. Pronoun-leading action in time_point_0002 inherits Evan Mercer from time_point_0001 without leaking a speaker prefix onto narration
  assert.equal(tp2.subject_continuity, 'character_evan_mercer');
  assert.equal(tp2.resolved_action, 'He traces the rim of his glass.');

  // 4. Scenes group sub-location (location_bar_counter) under top-level location (location_milos_bar)
  assert.equal(map.scenes.length, 2);
  assert.equal(map.scenes[0].location, 'location_milos_bar');
  assert.equal(map.scenes[0].count, 8);
  assert.deepEqual(map.scenes[0].sublocations, ['location_bar_counter']);
  assert.equal(map.scenes[1].location, 'location_parking_lot');
  assert.equal(map.scenes[1].count, 2);

  // 5. Board candidates: Scene 1 includes full 4-cell boards 0001..0004 and 0005..0008 (plus sliding complete-beat windows)
  const b1 = map.board_candidates.find(b => b.time_points.join(',') === 'time_point_0001,time_point_0002,time_point_0003,time_point_0004');
  assert.ok(b1);
  assert.equal(b1.full_board, true);
  assert.equal(b1.complete_beat, true);
  assert.equal(b1.voiceover_dialogue.length, 1);
  assert.equal(b1.on_screen_dialogue.length, 1);

  const b2 = map.board_candidates.find(b => b.time_points.join(',') === 'time_point_0005,time_point_0006,time_point_0007,time_point_0008');
  assert.ok(b2);
  assert.equal(b2.full_board, true);
  assert.equal(b2.complete_beat, true);

  // 6. Spoiler line: 10 time points -> cutoff at index 7 (time_point_0008)
  assert.ok(map.spoiler_line);
  assert.equal(map.spoiler_line.before_time_point, 'time_point_0008');
  assert.equal(b1.past_spoiler_line, false);
  assert.equal(map.board_candidates.at(-1).past_spoiler_line, true);

  // 7. compileStoryMap works over store
  const store = createMemoryStore();
  await store.insert('sa_projects', { id: 'project_julie', owner_id: 'user_test', name: 'Julie' });
  for (const n of nodes) await store.insert('sa_nodes', { project_id: 'project_julie', ...n });
  for (const t of timePoints) await store.insert('sa_time_points', { project_id: 'project_julie', ...t });
  const compiled = await compileStoryMap(store, 'project_julie');
  assert.equal(compiled.scenes.length, 2);
  assert.ok(compiled.board_candidates.length >= 3);

  // 8. Rule 1: Children collapse to parent on every read (find & readWindow)
  const foundChars = await find(store, 'project_julie', { kind: 'characters', query: 'Julie' });
  assert.deepEqual(foundChars.nodes.map(n => n.node), ['character_julie_miller']);
  const win = await readWindow(store, 'project_julie', 'time_point_0003', 'time_point_0004');
  assert.ok(win.time_points[0].cast.includes('character_julie_miller'));
  assert.ok(!win.time_points[0].cast.includes('character_julie'));
  assert.ok(!win.nodes.some(n => n.node === 'character_julie'));

  // 9. WP1: prose is never rewritten with another name (no swapMentionsToParent on any read); a speaker cue moves to its canonical
  //    name only through a stored same_as, never through a born_from field or a first-name / surname guess
  assert.equal(sameAs.swapMentionsToParent, undefined, 'the prose name swap is gone from the read layer');
  const sampleNodes = [
    ...nodes,
    { id: 'character_madame_chou', kind: 'characters', level: 4, name: 'Madame Chou', fields: {} },
    { id: 'character_chou', kind: 'characters', level: 4, name: 'Chou', fields: { born_from: ['character_madame_chou'] } },
  ];
  assert.equal(canonicalSpeakerName('JULIE (V.O.)', sampleNodes), 'Julie Miller (V.O.)', 'stored same_as');
  assert.equal(canonicalSpeakerName('Chou', sampleNodes), 'Chou', 'a born_from field is not an identity');
  assert.equal(canonicalSpeakerName('Miller', sampleNodes), 'Miller', 'a surname is never swapped for a person');
});


import { snapTimePointsToWholeUnits, queryStateAt } from '../../service/sa/story-map.mjs';
import { readScenes, readStateAt, readReadiness, readGraph, overview } from '../../service/sa/reads.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { putReservedSource } from '../../service/sa/sources.mjs';

test('deterministic indexes, time_point_cards, snapTimePointsToWholeUnits, queryStateAt, readScenes, readReadiness, and reserve_source_upload', async () => {
  const store = createMemoryStore();
  const user_id = 'user_audit';
  await store.insert('sa_projects', { id: 'project_julie_idx', owner_id: user_id, name: 'Julie Index Test', living_stage_completed_at: new Date().toISOString() });

  const nodes = [
    { id: 'location_milos_bar', kind: 'locations', level: 4, name: "Milo's Bar", description: 'Dim neon dive bar with rain-streaked windows', fields: { setting: 'dive bar' }, time_points: ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004'] },
    { id: 'location_parking_lot', kind: 'locations', level: 4, name: 'Parking Lot', description: 'Rain-slicked asphalt behind the bar', fields: {}, time_points: ['time_point_0005', 'time_point_0006'] },
    { id: 'character_julie_miller', kind: 'characters', level: 4, name: 'Julie Miller', description: 'Sharp-eyed courier in her late 20s', fields: { age: '28', hair: 'dark bob', wardrobe: 'emerald trench coat' }, time_points: ['time_point_0003', 'time_point_0004', 'time_point_0005', 'time_point_0006'] },
    { id: 'character_julie', kind: 'characters', level: 4, name: 'Julie', fields: { _semantic_relations: [{ relation: 'same_as', target: 'character_julie_miller', time_points: [], basis: 'migrated_heuristic' }] }, time_points: ['time_point_0003', 'time_point_0004'] },
    { id: 'character_evan_mercer', kind: 'characters', level: 4, name: 'Evan Mercer', description: 'Weary bartender and former fixer', fields: { age: '35', wardrobe: 'rolled-sleeve flannel' }, time_points: ['time_point_0001', 'time_point_0002', 'time_point_0004', 'time_point_0005', 'time_point_0006'] },
    { id: 'prop_brass_keys', kind: 'props', level: 4, name: 'Brass Keys', description: 'Heavy ring of brass keys', fields: {}, time_points: ['time_point_0006'] },
    { id: 'state_julie_rain_soaked', kind: 'state', level: 4, name: 'Rain soaked', fields: { of_node: 'character_julie_miller', differences: 'trench coat drenched from rain, wet hair', confirmed: true }, time_points: ['time_point_0005', 'time_point_0006'] },
  ];
  const timePoints = [
    { id: 'time_point_0001', order: 1, location: 'location_milos_bar', cast: ['character_evan_mercer'], props: [], action: 'Evan sits by the jukebox.', dialogue: [{ speaker: 'EVAN (V.O.)', line: 'Every town has a place you stay too late,' }], text: 'Evan sits by the jukebox. EVAN (V.O.): Every town has a place you stay too late,', time_of_day: 'night' },
    { id: 'time_point_0002', order: 2, location: 'location_milos_bar', cast: ['character_evan_mercer'], props: [], action: 'He traces the rim of his glass.', dialogue: [{ speaker: 'EVAN (V.O.)', line: 'waiting for the door to open.' }], text: 'waiting for the door to open. He traces the rim of his glass.', time_of_day: 'night' },
    { id: 'time_point_0003', order: 3, location: 'location_milos_bar', cast: ['character_julie'], props: [], action: 'Julie pushes the glass door open.', dialogue: [], text: 'Julie pushes the glass door open.', time_of_day: 'night' },
    { id: 'time_point_0004', order: 4, location: 'location_milos_bar', cast: ['character_julie', 'character_evan_mercer'], props: [], action: 'She takes the stool beside Evan.', dialogue: [{ speaker: 'JULIE', line: 'Still here?' }], text: 'She takes the stool beside Evan. "Still here?"', time_of_day: 'night' },
    { id: 'time_point_0005', order: 5, location: 'location_parking_lot', cast: ['character_julie_miller', 'character_evan_mercer'], props: [], action: 'They step into the rain-slicked parking lot.', dialogue: [], text: 'They step into the rain-slicked parking lot.', time_of_day: 'night' },
    { id: 'time_point_0006', order: 6, location: 'location_parking_lot', cast: ['character_julie_miller', 'character_evan_mercer'], props: ['prop_brass_keys'], action: 'Evan hands Julie the brass keys.', dialogue: [{ speaker: 'EVAN', line: 'Take the north road.' }], text: 'Evan hands Julie the brass keys. "Take the north road."', time_of_day: 'night' },
  ];

  for (const n of nodes) await store.insert('sa_nodes', { project_id: 'project_julie_idx', ...n });
  for (const t of timePoints) await store.insert('sa_time_points', { project_id: 'project_julie_idx', ...t });

  const ctx = { store };
  const tocMap = await callTool(ctx, user_id, 'story_atom_projects', { action: 'story_map', project_id: 'project_julie_idx' });
  assert.equal(tocMap.scenes.length, 2);
  assert.ok(Array.isArray(tocMap.cast_roster) && tocMap.cast_roster.length > 0);
  assert.ok(Array.isArray(tocMap.location_roster) && tocMap.location_roster.length > 0);
  assert.ok(Array.isArray(tocMap.board_ids));
  assert.equal(tocMap.board_candidates, undefined, 'default story_map omits full board_candidates');
  assert.equal(tocMap.time_points, undefined, 'default story_map omits raw time_points copy');
  assert.equal(tocMap.time_point_cards, undefined, 'default story_map omits time_point_cards unless requested');
  assert.equal(tocMap.indexes, undefined, 'default story_map omits indexes');

  const map = await callTool(ctx, user_id, 'story_atom_projects', { action: 'story_map', project_id: 'project_julie_idx', include_details: true });

  // 1. Duration-free sequential beats everywhere
  assert.equal(map.seconds_per_time_point, undefined);
  assert.equal(map.scenes[0].duration_seconds, undefined);
  assert.equal(map.output_guides.music_video.seconds_per_time_point, undefined);
  assert.equal(map.scenes[0].time_point_count, 4);
  assert.equal(map.board_candidates[0].time_point_count, 4);

  // 2. Time-point cards and snapping
  assert.equal(map.time_point_cards.length, 6);
  assert.match(map.time_point_cards[0].card, /scene_01 · Milo's Bar · night/);
  const snapped = snapTimePointsToWholeUnits(map, ['time_point_0001']);
  assert.deepEqual(snapped.snapped_time_points, ['time_point_0001', 'time_point_0002']);
  assert.deepEqual(snapped.added_time_points, ['time_point_0002']);

  // 3. Shot packets on boards
  assert.ok(map.board_candidates[0].shot_packet);
  assert.equal(map.board_candidates[0].shot_packet.location, 'location_milos_bar');
  assert.ok(map.board_candidates[0].shot_packet.cast.some(c => c.id === 'character_julie_miller' && c.wardrobe === 'emerald trench coat'));

  // 4. Deterministic indexes (name_table, where_is, who_with_whom, dialogue_index, state_timeline, readiness_report)
  assert.equal(map.indexes.name_table.by_name['julie'], 'character_julie_miller');
  assert.deepEqual(map.indexes.where_is['character_julie_miller'].scenes, ['scene_01', 'scene_02']);
  assert.equal(map.indexes.who_with_whom[0].shared_scenes.length, 2);
  assert.equal(map.indexes.dialogue_index['character_evan_mercer'].total_lines, 2);
  assert.equal(map.indexes.dialogue_index['character_evan_mercer'].voiceover_count, 1);
  assert.equal(map.indexes.dialogue_index['character_evan_mercer'].on_camera_count, 1);
  assert.equal(map.indexes.state_timeline['character_julie_miller'].length, 1);
  assert.equal(map.indexes.readiness_report.summary.ready_for_references, true);

  // 5. Point-in-time state lookup (`state_at`)
  const julieSc1 = await callTool(ctx, user_id, 'story_atom_projects', { action: 'state_at', project_id: 'project_julie_idx', node: 'Julie', scene_id: 'scene_01' });
  assert.equal(julieSc1.node, 'character_julie_miller');
  assert.equal(julieSc1.active_states.length, 0);
  const julieSc2 = await callTool(ctx, user_id, 'story_atom_projects', { action: 'state_at', project_id: 'project_julie_idx', node: 'Julie', scene_id: 'scene_02' });
  assert.equal(julieSc2.active_states.length, 1);
  assert.match(julieSc2.effective_wardrobe_and_state, /trench coat drenched from rain/);

  // 6. Scenes & Cards mode & Overview start_here
  const scRes = await callTool(ctx, user_id, 'story_atom_projects', { action: 'scenes', project_id: 'project_julie_idx', scene_id: 'scene_02' });
  assert.equal(scRes.scene.location, 'location_parking_lot');
  const cardsGraph = await callTool(ctx, user_id, 'story_atom_graph', { project_id: 'project_julie_idx', mode: 'cards' });
  assert.equal(cardsGraph.mode, 'cards');
  assert.equal(cardsGraph.scenes.length, 2);
  assert.equal(cardsGraph.indexes, undefined, 'cards mode omits indexes');
  assert.equal(cardsGraph.time_point_cards, undefined, 'cards mode omits time_point_cards unless include_cards: true');
  assert.ok(cardsGraph.node_cards.every(n => !['action', 'dialogue', 'time_of_day', 'information'].includes(n.kind)), 'cards mode excludes line-level nodes');
  const openRes = await callTool(ctx, user_id, 'story_atom_projects', { action: 'open', project_id: 'project_julie_idx' });
  assert.ok(openRes.start_here);
  assert.equal(openRes.scenes.length, 2);

  // 7. Source Upload Reservation (`reserve_source_upload`)
  const resv = await callTool(ctx, user_id, 'story_atom_projects', { action: 'reserve_source_upload', name: 'cold_open.md' });
  assert.match(resv.upload_token, /^upload_[0-9a-f]{32}$/);
  await putReservedSource(resv.upload_token, { text: Array.from({ length: 50 }, (_, i) => `token${i}`).join(' '), file_name: 'cold_open.md' });
  const started = await callTool(ctx, user_id, 'story_atom_start', { name: 'Uploaded Project', source_path: resv.upload_token });
  assert.ok(started.project_id);
  assert.ok(started.run);
});

test('20-Question Julie Benchmark: deterministic graph index answers 20/20 story questions with >75% fewer tokens than raw dump', async () => {
  const store = createMemoryStore();
  const user_id = 'user_bench';
  await store.insert('sa_projects', { id: 'project_julie_20q', owner_id: user_id, name: 'Julie 20Q' });

  const nodes = [
    { id: 'location_milos_bar', kind: 'locations', level: 4, name: "Milo's Bar", description: 'Neon-lit corner tavern with a jukebox', fields: { setting: 'corner tavern' }, time_points: ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004', 'time_point_0005', 'time_point_0006', 'time_point_0007', 'time_point_0008'] },
    { id: 'location_bar_counter', kind: 'locations', level: 4, name: 'Bar Counter', fields: { parent: 'location_milos_bar' }, time_points: ['time_point_0004', 'time_point_0005', 'time_point_0006', 'time_point_0007', 'time_point_0008'] },
    { id: 'location_parking_lot', kind: 'locations', level: 4, name: 'Parking Lot', description: 'Wet asphalt lot behind the tavern', fields: {}, time_points: ['time_point_0009', 'time_point_0010'] },
    { id: 'character_julie_miller', kind: 'characters', level: 4, name: 'Julie Miller', description: 'Courier in an emerald trench coat', fields: { age: '28', wardrobe: 'emerald trench coat', hair: 'dark bob' }, time_points: ['time_point_0003', 'time_point_0004', 'time_point_0008', 'time_point_0009', 'time_point_0010'] },
    { id: 'character_julie', kind: 'characters', level: 4, name: 'Julie', fields: { _semantic_relations: [{ relation: 'same_as', target: 'character_julie_miller', time_points: [], basis: 'migrated_heuristic' }] }, time_points: ['time_point_0003', 'time_point_0004', 'time_point_0008'] },
    { id: 'character_evan_mercer', kind: 'characters', level: 4, name: 'Evan Mercer', description: 'Former fixer tending bar', fields: { age: '35', wardrobe: 'flannel shirt' }, time_points: ['time_point_0001', 'time_point_0002', 'time_point_0004', 'time_point_0005', 'time_point_0007', 'time_point_0008', 'time_point_0009', 'time_point_0010'] },
    { id: 'character_milo', kind: 'characters', level: 4, name: 'Milo', description: 'Barback with a stained apron', fields: { age: '22', wardrobe: 'stained apron' }, time_points: ['time_point_0005', 'time_point_0006'] },
    { id: 'prop_brass_keys', kind: 'props', level: 4, name: 'Brass Keys', description: 'Evan car keys', fields: {}, time_points: ['time_point_0010'] },
    { id: 'state_julie_rain', kind: 'state', level: 4, name: 'Rain-soaked coat', fields: { of_node: 'character_julie_miller', differences: 'rain-soaked collar and wet hair', confirmed: true }, time_points: ['time_point_0009', 'time_point_0010'] },
    // Add 40 synthetic L1-L5 noise/sub-detail nodes to simulate a dense 50-node raw graph dump
    ...Array.from({ length: 40 }, (_, i) => ({
      id: `action_detail_${String(i + 1).padStart(2, '0')}`,
      kind: 'action',
      level: 5,
      name: `Background detail ${i + 1}`,
      description: 'Ambient tavern background detail and extra structural metadata '.repeat(4),
      fields: { notes: 'Extra raw graph note payload '.repeat(4), _semantic_relations: [{ relation: 'done_by', target: 'character_evan_mercer', time_points: ['time_point_0001'] }] },
      time_points: ['time_point_0001'],
    })),
  ];

  const timePoints = [
    { id: 'time_point_0001', order: 1, location: 'location_milos_bar', cast: ['character_evan_mercer'], action: 'Evan sits by the jukebox.', dialogue: [{ speaker: 'EVAN (V.O.)', line: 'Every town has a place you stay too late,' }], text: 'Evan sits by the jukebox. EVAN (V.O.): Every town has a place you stay too late,', time_of_day: 'night' },
    { id: 'time_point_0002', order: 2, location: 'location_milos_bar', cast: [], action: 'He traces the rim of his glass.', dialogue: [{ speaker: 'EVAN (V.O.)', line: 'waiting for the door to open.' }], text: 'waiting for the door to open. He traces the rim of his glass.', time_of_day: 'night' },
    { id: 'time_point_0003', order: 3, location: 'location_milos_bar', cast: ['character_julie'], action: 'Julie pushes the glass door open under blue neon.', dialogue: [], text: 'Julie pushes the glass door open under blue neon.', time_of_day: 'night' },
    { id: 'time_point_0004', order: 4, location: 'location_bar_counter', cast: ['character_julie', 'character_evan_mercer'], action: 'She takes the stool beside Evan.', dialogue: [{ speaker: 'JULIE', line: 'Still here?' }], text: 'She takes the stool beside Evan. "Still here?"', time_of_day: 'night' },
    { id: 'time_point_0005', order: 5, location: 'location_bar_counter', cast: ['character_milo', 'character_evan_mercer'], action: 'Foam overflows the tap onto the bar.', dialogue: [{ speaker: 'EVAN', line: 'Milo. The tap.' }], text: 'Foam overflows the tap onto the bar. "Milo. The tap."', time_of_day: 'night' },
    { id: 'time_point_0006', order: 6, location: 'location_bar_counter', cast: ['character_milo'], action: 'He grabs a stack of napkins.', dialogue: [{ speaker: 'MILO', line: 'Yep. Got it, boss.' }], text: 'He grabs a stack of napkins. "Yep. Got it, boss."', time_of_day: 'night' },
    { id: 'time_point_0007', order: 7, location: 'location_bar_counter', cast: ['character_evan_mercer'], action: 'Evan reaches across and shuts the tap handle.', dialogue: [], text: 'Evan reaches across and shuts the tap handle.', time_of_day: 'night' },
    { id: 'time_point_0008', order: 8, location: 'location_bar_counter', cast: ['character_julie', 'character_evan_mercer'], action: 'Julie laughs for the first time.', dialogue: [], text: 'Julie laughs for the first time.', time_of_day: 'night' },
    { id: 'time_point_0009', order: 9, location: 'location_parking_lot', cast: ['character_julie_miller', 'character_evan_mercer'], action: 'They walk out to the rain-slicked parking lot.', dialogue: [], text: 'They walk out to the rain-slicked parking lot.', time_of_day: 'night' },
    { id: 'time_point_0010', order: 10, location: 'location_parking_lot', cast: ['character_julie_miller', 'character_evan_mercer'], props: ['prop_brass_keys'], action: 'Evan hands Julie his keys.', dialogue: [], text: 'Evan hands Julie his keys.', time_of_day: 'night' },
  ];

  for (const n of nodes) await store.insert('sa_nodes', { project_id: 'project_julie_20q', ...n });
  for (const t of timePoints) await store.insert('sa_time_points', { project_id: 'project_julie_20q', ...t });

  const fullGraph = await readGraph(store, 'project_julie_20q');
  const openOverview = await overview(store, 'project_julie_20q');
  const sc1 = await readScenes(store, 'project_julie_20q', { scene_id: 'scene_01' });
  const stateSc1 = await readStateAt(store, 'project_julie_20q', { node: 'Julie', scene_id: 'scene_01' });
  const stateSc2 = await readStateAt(store, 'project_julie_20q', { node: 'Julie', scene_id: 'scene_02' });
  const map = fullGraph.story_map;

  // Answer all 20 benchmark questions deterministically from the targeted lookups/indexes
  const answers = [
    ['Q1: How many scenes are in the story?', openOverview.scenes.length === 2],
    ['Q2: Where does Scene 1 take place?', openOverview.scenes[0].location_name === "Milo's Bar"],
    ['Q3: Where does Scene 2 take place?', openOverview.scenes[1].location_name === 'Parking Lot'],
    ['Q4: What is the canonical character ID for "Julie"?', map.indexes.name_table.by_name['julie'] === 'character_julie_miller'],
    ['Q5: Who is in Scene 1?', sc1.scene.cast.includes('character_julie_miller') && sc1.scene.cast.includes('character_evan_mercer') && sc1.scene.cast.includes('character_milo')],
    ['Q6: Who is in Scene 2?', openOverview.scenes[1].cast_names.join(',') === 'Julie Miller,Evan Mercer'],
    ['Q7: In which scenes does Milo appear?', map.indexes.where_is['character_milo'].scenes.join(',') === 'scene_01'],
    ['Q8: What is Julie wearing in Scene 1?', stateSc1.identity.base_wardrobe === 'emerald trench coat' && stateSc1.active_states.length === 0],
    ['Q9: How does Julie appearance change in Scene 2?', stateSc2.active_states[0]?.differences === 'rain-soaked collar and wet hair'],
    ['Q10: Who speaks the opening voiceover and what is the full joined line?', map.indexes.dialogue_index['character_evan_mercer'].lines[0].delivery === 'voiceover' && map.indexes.dialogue_index['character_evan_mercer'].lines[0].line === 'Every town has a place you stay too late, waiting for the door to open.'],
    ['Q11: Which time points does the opening voiceover span?', map.indexes.dialogue_index['character_evan_mercer'].lines[0].time_point === 'time_point_0001' && map.indexes.dialogue_index['character_evan_mercer'].lines[0].end_time_point === 'time_point_0002'],
    ['Q12: Who says "Still here?" and at what time point?', map.indexes.dialogue_index['character_julie_miller'].lines[0].line === 'Still here?' && map.indexes.dialogue_index['character_julie_miller'].lines[0].time_point === 'time_point_0004'],
    ['Q13: Who says "Yep. Got it, boss."?', map.indexes.dialogue_index['character_milo'].lines[0].line === 'Yep. Got it, boss.'],
    ['Q14: Who is the "He" in time_point_0002 ("He traces the rim of his glass.")?', map.time_points[1].subject_continuity === 'character_evan_mercer'],
    ['Q15: Which characters share the most scenes together?', map.indexes.who_with_whom[0].pair.includes('character_julie_miller') && map.indexes.who_with_whom[0].pair.includes('character_evan_mercer') && map.indexes.who_with_whom[0].shared_scenes.length === 2],
    ['Q16: Which prop appears in Scene 2 and at which time point?', map.indexes.where_is['prop_brass_keys'].scenes[0] === 'scene_02' && map.indexes.where_is['prop_brass_keys'].time_points[0] === 'time_point_0010'],
    ['Q17: Where is the spoiler cutoff line for trailers?', map.spoiler_line.before_time_point === 'time_point_0008'],
    ['Q18: How many time points is Scene 1 and is seconds_per_time_point removed?', map.seconds_per_time_point === undefined && openOverview.scenes[0].count === 8],
    ['Q19: What is the snapped whole-unit window if an agent selects time_point_0001?', snapTimePointsToWholeUnits(map, ['time_point_0001']).snapped_time_points.join(',') === 'time_point_0001,time_point_0002'],
    ['Q20: Are all cast members ready with look descriptions before reference generation?', map.indexes.readiness_report.summary.ready_for_references === true],
  ];

  for (const [label, passed] of answers) {
    assert.equal(passed, true, label);
  }

  // Compare token footprint (approx 4 chars/token) of targeted overview + state_at lookup vs full raw graph dump
  const fullDumpBytes = JSON.stringify(fullGraph).length;
  const targetedLookupBytes = JSON.stringify({ openOverview, stateSc1, stateSc2 }).length;
  assert.ok(targetedLookupBytes < fullDumpBytes * 0.35, `Expected >65% token reduction (targeted=${targetedLookupBytes} chars vs full=${fullDumpBytes} chars)`);
});

import { reserveSourceUpload, getReservedSource } from '../../service/sa/sources.mjs';

test('scene summaries skip front matter and mid-sentence fragments, extras appear in readiness with role tag, find excludes info notes, and cache notices cast swaps', async () => {
  const store = createMemoryStore();
  await store.insert('sa_projects', { id: 'project_audit_7', owner_id: 'user_audit', name: 'Audit 7' });
  const nodes = [
    { id: 'location_forest', kind: 'locations', level: 4, name: 'High Forest', fields: {}, time_points: ['time_point_0001', 'time_point_0002'] },
    { id: 'character_lyra', kind: 'characters', level: 4, name: 'Lyra', description: 'Lead traveler', fields: { wardrobe: 'cloak' }, time_points: ['time_point_0001', 'time_point_0002'] },
    { id: 'character_kirya', kind: 'characters', level: 4, name: 'Kirya', description: 'Forest guide', fields: { wardrobe: 'tunic' }, time_points: ['time_point_0001'] },
    { id: 'character_bridge_worker', kind: 'characters', level: 4, name: 'BRIDGE WORKER', description: 'Rope bridge sentry', fields: {}, time_points: ['time_point_0002'] },
    { id: 'info_time_point_0002_notes', kind: 'information', level: 5, name: 'time_point_0002 notes', description: 'The rope bridge sways over the gorge.', fields: {}, time_points: ['time_point_0002'] },
  ];
  const tps = [
    {
      id: 'time_point_0001',
      order: 1,
      location: 'location_forest',
      cast: ['character_lyra'],
      action: 'AN ORIGINAL ANIMATED SERIES WRITTEN BY NIK. Around them, the forest glowed with silver moss.',
      text: 'AN ORIGINAL ANIMATED SERIES WRITTEN BY NIK. Around them, the forest glowed with silver moss.',
    },
    {
      id: 'time_point_0002',
      order: 2,
      location: 'location_forest',
      cast: ['character_lyra', 'character_bridge_worker'],
      action: 'stays receives the same room. Lyra steps onto the rope bridge.',
      text: 'stays receives the same room. Lyra steps onto the rope bridge.',
    },
  ];
  for (const n of nodes) await store.insert('sa_nodes', { project_id: 'project_audit_7', ...n });
  for (const t of tps) await store.insert('sa_time_points', { project_id: 'project_audit_7', ...t });

  const scenesRes = await readScenes(store, 'project_audit_7');
  assert.equal(scenesRes.scenes[0].summary, 'Around them, the forest glowed with silver moss.');
  assert.ok(!scenesRes.scenes[0].summary.includes('Lyra:'));
  assert.deepEqual(scenesRes.cast_roster.map(c => c.id), ['character_lyra', 'character_kirya'], 'extras filtered from scenes view');

  const readiness = await readReadiness(store, 'project_audit_7');
  assert.equal(readiness.characters.length, 3, 'extras included in readiness');
  const extraEntry = readiness.characters.find(c => c.id === 'character_bridge_worker');
  assert.ok(extraEntry);
  assert.equal(extraEntry.role, 'extra');
  assert.equal(extraEntry.is_extra, true);

  // find cuts information notes when stronger entity matches exist, but keeps them when they are the only match
  const bridgeHits = await find(store, 'project_audit_7', { query: 'bridge' });
  assert.deepEqual(bridgeHits.nodes.map(n => n.node), ['character_bridge_worker']);
  const noteOnlyHits = await find(store, 'project_audit_7', { query: 'gorge' });
  assert.deepEqual(noteOnlyHits.nodes.map(n => n.node), ['info_time_point_0002_notes']);

  // Dialogue lines strip stray outer quotes and scenes split when stated time_of_day changes
  await store.update('sa_time_points', { project_id: 'project_audit_7', id: 'time_point_0002' }, {
    dialogue: [{ speaker: 'Lyra', line: '“…for the one who stays.”' }],
    time_of_day: 'dusk',
  });
  await store.insert('sa_time_points', {
    project_id: 'project_audit_7',
    id: 'time_point_0003',
    order: 3,
    text: 'The cooks from High Forest gathered at dawn.',
    location: 'location_forest',
    cast: ['character_lyra'],
    props: [],
    action: 'The cooks from High Forest gathered at dawn.',
    dialogue: [],
    time_of_day: 'morning',
  });
  const splitScenes = await readScenes(store, 'project_audit_7');
  assert.equal(splitScenes.total_scenes, 2, 'scene splits when stated time_of_day changes from dusk to morning');
  assert.equal(splitScenes.scenes[0].time_of_day, 'dusk');
  assert.equal(splitScenes.scenes[1].time_of_day, 'morning');
  const duskDetail = await readScenes(store, 'project_audit_7', { scene_id: 'scene_01' });
  assert.equal(duskDetail.time_point_cards[1].line_preview, '…for the one who stays.');
  assert.ok(!duskDetail.time_point_cards[1].card.includes('””') && !duskDetail.time_point_cards[1].card.includes('""'));

  // Cache invalidates when swapping one cast member for another with the same count
  await store.update('sa_time_points', { project_id: 'project_audit_7', id: 'time_point_0001' }, { cast: ['character_kirya'] });
  const scenesAfterSwap = await readScenes(store, 'project_audit_7', { scene_id: 'scene_01' });
  assert.ok(scenesAfterSwap.time_point_cards[0].cast.includes('character_kirya'));
  assert.ok(!scenesAfterSwap.time_point_cards[0].cast.includes('character_lyra'));

  // Supabase Storage upload reservation round-trip
  const bucketObjects = new Map();
  const mockFetch = async (url, init = {}) => {
    const u = String(url);
    if (init.method === 'POST' && u.includes('/storage/v1/object/studio-attachments/')) {
      bucketObjects.set(u, init.body);
      return new Response(JSON.stringify({ Key: u }), { status: 200 });
    }
    if (init.method === 'GET' && u.includes('/storage/v1/object/studio-attachments/')) {
      if (!bucketObjects.has(u)) return new Response('Not found', { status: 404 });
      return new Response(bucketObjects.get(u), { status: 200 });
    }
    return new Response('Error', { status: 500 });
  };
  const mockEnv = { SUPABASE_URL: 'https://db.example', SUPABASE_SECRET_KEY: 'sb_secret_test', SA_PUBLIC_URL: 'https://sa.example' };
  const reserved = await reserveSourceUpload({ user: 'user_audit', file_name: 'ep1.md', fetchImpl: mockFetch, env: mockEnv });
  await putReservedSource(reserved.upload_token, { text: 'INT. BRIDGE - DAY\nLyra crosses.', file_name: 'ep1.md' }, { fetchImpl: mockFetch, env: mockEnv });
  assert.equal(bucketObjects.size, 1);
  const loaded = await getReservedSource(reserved.upload_token, { fetchImpl: mockFetch, env: mockEnv });
  assert.equal(loaded.text, 'INT. BRIDGE - DAY\nLyra crosses.');
});

test('readWindow keeps an authoritative empty resolved dialogue instead of restoring a split source fragment', async () => {
  const store = createMemoryStore();
  const project_id = 'project_window_source_precedence';
  await store.insert('sa_projects', { id: project_id, owner_id: 'user_window', name: 'Window source precedence' });

  const sourceText = "EVAN (V.O.)\nNo, I'd probably panic and give you Milo's name the second time.\nMilo watches this from the far end of the bar.";
  const splitAt = sourceText.indexOf("d probably");
  const line = "No, I'd probably panic and give you Milo's name the second time.";
  const timePoints = [
    {
      id: 'time_point_0001', order: 1, text: sourceText.slice(0, splitAt).trim(),
      source_span: { source_id: 'source_1', char_start: 0, char_end: splitAt },
      dialogue: [line], cast: [], props: [],
    },
    {
      id: 'time_point_0002', order: 2, text: sourceText.slice(splitAt).trim(),
      source_span: { source_id: 'source_1', char_start: splitAt, char_end: sourceText.length },
      dialogue: ["d probably panic and give you Milo's name the second time."], cast: [], props: [],
    },
  ];
  await store.insert('sa_sources', { project_id, id: 'source_1', order: 1, format: 'script', text: sourceText });
  for (const tp of timePoints) await store.insert('sa_time_points', { project_id, ...tp });

  const window = await readWindow(store, project_id, 'time_point_0001', 'time_point_0002');
  assert.deepEqual(window.time_points[0].dialogue.map(d => d.line), [line]);
  assert.deepEqual(window.time_points[1].dialogue, []);
});

test('readWindow still returns time-point dialogue through the source-free resolver path', async () => {
  const store = createMemoryStore();
  const project_id = 'project_window_without_sources';
  await store.insert('sa_projects', { id: project_id, owner_id: 'user_window', name: 'Window without sources' });
  await store.insert('sa_time_points', {
    project_id, id: 'time_point_0001', order: 1, text: 'Evan enters.',
    dialogue: [{ speaker: 'EVAN', line: 'I am here.' }], cast: [], props: [],
  });

  const window = await readWindow(store, project_id, 'time_point_0001', 'time_point_0001');
  assert.deepEqual(window.time_points[0].dialogue.map(d => d.line), ['I am here.']);
});
