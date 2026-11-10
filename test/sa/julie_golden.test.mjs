import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { addSource, segmentSource } from '../../service/sa/sources.mjs';
import { compileStoryMap } from '../../service/sa/story-map.mjs';
import { changeGraph } from '../../service/sa/pass.mjs';
import { readGraph, find } from '../../service/sa/reads.mjs';
import { graphReadback } from '../../service/sa/graph_readback.mjs';
import { migrateHeuristicSameAs } from '../../service/sa/migrations/same-as-heuristic.mjs';

const JULIE_PATH = new URL('../fixtures/theres_something_about_julie.txt', import.meta.url);

test('Julie Golden Test: deterministic screenplay structure, unified dialogue, scored 4-cell beats, alias folding, and live corrections', async () => {
  const scriptText = fs.readFileSync(JULIE_PATH, 'utf8');
  const store = createMemoryStore();
  const project_id = 'project_julie_golden';
  const user_id = 'user_julie_owner';

  await store.insert('sa_users', { id: user_id, name: 'Test User' });
  await store.insert('sa_projects', {
    id: project_id,
    owner_id: user_id,
    name: "There's Something About Julie",
    living_stage_completed_at: new Date().toISOString(),
  });

  // 1. Add and segment full Julie screenplay (835 25-word time points)
  const src = await addSource(store, {
    project_id,
    text: scriptText,
    file_name: 'theres_something_about_julie.txt',
    created_by: user_id,
  });
  const tpIds = await segmentSource(store, project_id, src.id);
  assert.equal(tpIds.length, 835, 'Julie screenplay segments into 835 25-word time points');

  // 2. Seed representative nodes and noisy LLM extractions that caused the 7 issues in the external agent's live run:
  //    - Main cast + short-name / case-variant / title+surname / role-mention aliases ("the stylist", "Ms. Vega", "ROSA VEGA", "ROSA", "Officer Reed", "MALE OFFICER", "DOOR-HOLDER", "DRIVER")
  //    - Locations including "The Last Light Bar" and a spurious "Second Chance Records" tag on 0078-0080 (when Julie only mentions it in dialogue at the bar)
  //    - Over-split dialogue fragments on 0076-0077 ("Milo.", "Yep.", "Got", "it, boss.")
  const seedNodes = [
    { id: 'location_the_last_light_bar', kind: 'locations', level: 4, name: 'The Last Light Bar', time_points: ['time_point_0004', 'time_point_0064'], version: 1, fields: { interior_exterior: 'interior' } },
    { id: 'location_second_chance_records', kind: 'locations', level: 4, name: 'Second Chance Records', time_points: ['time_point_0078', 'time_point_0101'], version: 1, fields: { interior_exterior: 'interior' } },
    { id: 'character_julie_hart', kind: 'characters', level: 4, name: 'Julie Hart', description: 'Hair stylist and record lover.', time_points: ['time_point_0010', 'time_point_0070', 'time_point_0078'], version: 1, fields: {} },
    { id: 'character_julie', kind: 'characters', level: 4, name: 'Julie', time_points: ['time_point_0074', 'time_point_0076', 'time_point_0078'], version: 1, fields: {} },
    { id: 'character_evan_mercer', kind: 'characters', level: 4, name: 'Evan Mercer', time_points: ['time_point_0002', 'time_point_0003', 'time_point_0064', 'time_point_0074', 'time_point_0076'], version: 1, fields: {} },
    { id: 'character_evan', kind: 'characters', level: 4, name: 'Evan', time_points: ['time_point_0075', 'time_point_0077'], version: 1, fields: {} },
    { id: 'character_milo_grant', kind: 'characters', level: 4, name: 'Milo Grant', time_points: ['time_point_0064', 'time_point_0074', 'time_point_0076'], version: 1, fields: {} },
    { id: 'character_milo', kind: 'characters', level: 4, name: 'Milo', time_points: ['time_point_0075', 'time_point_0076'], version: 1, fields: {} },
    { id: 'character_rosa_vega', kind: 'characters', level: 4, name: 'Rosa Vega', time_points: ['time_point_0020'], version: 1, fields: {} },
    { id: 'character_rosa_vega_caps', kind: 'characters', level: 4, name: 'ROSA VEGA', time_points: ['time_point_0021'], version: 1, fields: {} },
    { id: 'character_ms_vega', kind: 'characters', level: 4, name: 'Ms. Vega', time_points: ['time_point_0022'], version: 1, fields: {} },
    { id: 'character_rosa', kind: 'characters', level: 4, name: 'ROSA', time_points: ['time_point_0023'], version: 1, fields: {} },
    { id: 'character_officer_reed', kind: 'characters', level: 4, name: 'Officer Reed', time_points: ['time_point_0200'], version: 1, fields: {} },
    { id: 'character_reed', kind: 'characters', level: 4, name: 'Reed', time_points: ['time_point_0201'], version: 1, fields: {} },
    { id: 'character_male_officer', kind: 'characters', level: 4, name: 'MALE OFFICER', time_points: ['time_point_0200'], version: 1, fields: {} },
    { id: 'character_the_stylist', kind: 'characters', level: 4, name: 'the stylist', time_points: ['time_point_0201'], version: 1, fields: {} },
    { id: 'character_door_holder', kind: 'characters', level: 4, name: 'DOOR-HOLDER', time_points: ['time_point_0050'], version: 1, fields: {} },
    { id: 'character_driver', kind: 'characters', level: 4, name: 'DRIVER', time_points: ['time_point_0055'], version: 1, fields: {} },
    {
      id: 'dialogue_which_is_funny',
      kind: 'dialogue',
      level: 3,
      name: 'Which is funny. At the time, everybody had a fucking opinion about how we should.',
      time_points: ['time_point_0003'],
      version: 1,
      fields: {
        _semantic_relations: [{ relation: 'spoken_by', target: 'character_evan_mercer', time_points: ['time_point_0003'] }],
      },
    },
    {
      id: 'dialogue_milo',
      kind: 'dialogue',
      level: 3,
      name: 'Milo.',
      time_points: ['time_point_0076'],
      version: 1,
      fields: {
        _semantic_relations: [{ relation: 'spoken_by', target: 'character_evan_mercer', time_points: ['time_point_0076'] }],
      },
    },
    {
      id: 'dialogue_yep',
      kind: 'dialogue',
      level: 3,
      name: 'Yep.',
      time_points: ['time_point_0076'],
      version: 1,
      fields: {
        _semantic_relations: [{ relation: 'spoken_by', target: 'character_milo_grant', time_points: ['time_point_0076'] }],
      },
    },
    {
      id: 'dialogue_got',
      kind: 'dialogue',
      level: 3,
      name: 'Got',
      time_points: ['time_point_0076'],
      version: 1,
      fields: {},
    },
    {
      id: 'dialogue_it_boss',
      kind: 'dialogue',
      level: 3,
      name: 'it, boss.',
      time_points: ['time_point_0077'],
      version: 1,
      fields: {},
    },
  ];
  for (const n of seedNodes) await store.insert('sa_nodes', { project_id, ...n });
  // WP1: reads no longer guess identity. An existing project keeps its folds through the one-off migration, which stores each fold
  // the old heuristics made as an explicit same_as (basis: migrated_heuristic); everything below then reads exactly as before.
  const migrated = await migrateHeuristicSameAs(store, project_id);
  assert.ok(migrated.planned.length > 0 && migrated.planned.every(p => p.relation === 'same_as' && p.basis === 'migrated_heuristic'));
  assert.equal((await migrateHeuristicSameAs(store, project_id, { dryRun: true })).planned.length, 0, 'the migration is idempotent');

  // Simulate the noisy time_point tags from Stage 1 around 0064..0100 (including the spurious "Second Chance Records" island on 0078..0080)
  for (let n = 64; n <= 100; n++) {
    const id = `time_point_${String(n).padStart(4, '0')}`;
    const isIsland = n >= 78 && n <= 80;
    await store.update('sa_time_points', { project_id, id }, {
      location: isIsland ? 'location_second_chance_records' : 'location_the_last_light_bar',
      cast: n === 76 ? ['character_evan', 'character_milo', 'character_julie'] : ['character_evan_mercer', 'character_julie_hart'],
      ...(n === 76 ? { dialogue: ['Milo.', 'Yep.', 'Got'] } : {}),
      ...(n === 77 ? { dialogue: ['it, boss.'] } : {}),
    });
  }
  // Also simulate a cached `project.story_map` on `sa_projects` that previously blocked `node_retire`
  await store.update('sa_projects', { id: project_id }, {
    story_map: { cached_ref: 'character_the_stylist' },
  });

  // Compile Story Map
  const map = await compileStoryMap(store, project_id);
  assert.equal(map.format, 'screenplay');

  // GOLDEN ASSERTION 1: `time_point_0002` and `time_point_0003` Evan lines are `delivery: 'voiceover'`
  const tp2 = map.time_points.find(t => t.id === 'time_point_0002');
  const tp3 = map.time_points.find(t => t.id === 'time_point_0003');
  assert.ok(tp2.dialogue.length >= 1, 'time_point_0002 has Evan V.O. line');
  assert.equal(tp2.dialogue[0].delivery, 'voiceover');
  assert.equal(tp2.dialogue[0].speaker, 'Evan Mercer');
  assert.ok(tp3.dialogue.length >= 1, 'time_point_0003 has Evan V.O. line');
  assert.equal(tp3.dialogue[0].delivery, 'voiceover');
  assert.equal(tp3.dialogue[0].speaker, 'Evan Mercer');
  assert.match(tp3.dialogue[0].line, /^Which is funny\. At the time, everybody had a fucking opinion about how we should\./);

  // GOLDEN ASSERTION 2: `"Milo. The tap."` and `"Yep. Got it, boss."` are intact and owned ONCE by `time_point_0076` (0 duplicates on any board)
  const tp76 = map.time_points.find(t => t.id === 'time_point_0076');
  const tp77 = map.time_points.find(t => t.id === 'time_point_0077');
  assert.deepEqual(
    tp76.dialogue.map(d => ({ speaker: d.speaker, line: d.line, delivery: d.delivery })),
    [
      { speaker: 'Evan Mercer', line: 'Milo. The tap.', delivery: 'on_camera' },
      { speaker: 'Milo Grant', line: 'Yep. Got it, boss.', delivery: 'on_camera' },
    ]
  );
  assert.equal(tp77.dialogue.length, 0, 'time_point_0077 does not carry duplicate or split tail of Milo line');

  for (const b of map.board_candidates) {
    const allLines = [...b.on_screen_dialogue, ...b.voiceover_dialogue].map(d => `${d.speaker}|${d.line}`);
    assert.equal(new Set(allLines).size, allLines.length, `Board ${b.board_id} has 0 duplicate lines`);
  }

  // GOLDEN ASSERTION 3: A `complete_beat: true` 4-cell board `0074–0077` exists, and `0072–0075` is `complete_beat: false` (and never truncated mid-word as "...wide op")
  const board72_75 = map.board_candidates.find(
    b => b.time_points.join(',') === 'time_point_0072,time_point_0073,time_point_0074,time_point_0075'
  );
  assert.ok(board72_75, '0072-0075 board candidate exists in scene cover');
  assert.equal(board72_75.complete_beat, false, '0072-0075 is marked complete_beat: false because it ends mid-sentence on 0075');
  assert.ok(!board72_75.summary.endsWith('wide op'), 'board summary never truncates mid-word as "wide op"');

  const board74_77 = map.board_candidates.find(
    b => b.time_points.join(',') === 'time_point_0074,time_point_0075,time_point_0076,time_point_0077'
  );
  assert.ok(board74_77, '4-cell sliding window 0074-0077 exists in board_candidates');
  assert.equal(board74_77.complete_beat, true, '0074-0077 is a complete_beat: true 4-cell board');
  assert.deepEqual(
    board74_77.on_screen_dialogue.map(d => d.line),
    ['Milo. The tap.', 'Yep. Got it, boss.']
  );

  // GOLDEN ASSERTION 4: The bar scene runs `0064–0080` (`0064–0100`), unbroken by `"Second Chance Records"` mentioned in dialogue at `0078`
  const barScene = map.scenes.find(sc => sc.time_points.includes('time_point_0064'));
  assert.ok(barScene, 'Bar scene starting at 0064 exists');
  assert.equal(barScene.start_time_point, 'time_point_0064');
  assert.equal(barScene.end_time_point, 'time_point_0100');
  for (let n = 64; n <= 80; n++) {
    const id = `time_point_${String(n).padStart(4, '0')}`;
    assert.ok(barScene.time_points.includes(id), `${id} stays inside the bar scene`);
  }

  // GOLDEN ASSERTION 5: No `"the stylist"` in the cast; `"Ms. Vega"` / `"ROSA"` / `"ROSA VEGA"` merge into `"Rosa Vega"`; `"Reed"` / `"MALE OFFICER"` merge into `"Officer Reed"`
  const allSceneCastNames = new Set(map.scenes.flatMap(sc => sc.cast_names));
  assert.ok(!allSceneCastNames.has('the stylist'), '"the stylist" is folded/filtered out of scene cast');
  assert.ok(!allSceneCastNames.has('DOOR-HOLDER'), '"DOOR-HOLDER" is filtered out of scene cast');
  assert.ok(!allSceneCastNames.has('DRIVER'), '"DRIVER" is filtered out of scene cast');

  const vegaFind = await find(store, project_id, { kind: 'characters', query: 'Vega' });
  assert.equal(vegaFind.nodes.length, 1, 'Rosa Vega, ROSA VEGA, Ms. Vega, and ROSA fold into a single canonical character');
  assert.equal(vegaFind.nodes[0].name, 'Rosa Vega');

  const reedFind = await find(store, project_id, { kind: 'characters', query: 'Reed' });
  assert.equal(reedFind.nodes.length, 1, 'Officer Reed, Reed, and MALE OFFICER fold into Officer Reed');
  assert.equal(reedFind.nodes[0].name, 'Officer Reed');

  // GOLDEN ASSERTION 6: Parent-link count > 0 per folded alias, and live `story_atom_change` corrections work end-to-end and return `story_map_preview`
  const graphOut = await readGraph(store, project_id);
  for (const aliasId of ['character_julie', 'character_evan', 'character_milo', 'character_ms_vega', 'character_rosa_vega_caps', 'character_rosa', 'character_reed', 'character_male_officer', 'character_the_stylist']) {
    const parentLinks = graphOut.parents[aliasId] || graphOut.folded_parents[aliasId] || [];
    assert.ok(
      Array.isArray(parentLinks) && parentLinks.length > 0,
      `Folded alias ${aliasId} has parent link in readGraph (${JSON.stringify(parentLinks)})`
    );
  }
  assert.ok(graphOut.counts.folded_parent_links >= 9, 'readGraph reports folded_parent_links >= 9');
  const readback = await graphReadback(store, user_id, project_id);
  assert.ok(readback.counts.folded_parent_links >= 9, 'graphReadback reports folded_parent_links > 0');

  // Live correction test A: `node_retire` of `character_the_stylist` succeeds (not blocked by cached `project.story_map`)
  const retireRes = await changeGraph(store, {
    project_id,
    forms: {
      node_retire: [
        {
          node: 'character_the_stylist',
          // the migration wrote its stored same_as as version 2
          expected_version: (await store.get('sa_nodes', { project_id, id: 'character_the_stylist' })).version,
          reason: 'Role mention of Julie Hart, not a separate character',
          time_points: ['time_point_0201'],
          replacement: 'character_julie_hart',
        },
      ],
    },
  });
  assert.equal(retireRes.rejected.length, 0, 'node_retire of character_the_stylist succeeds without hidden project reference blocker');
  assert.equal(retireRes.written, 1);
  assert.ok(retireRes.story_map_preview, 'changeGraph returns story_map_preview');

  // Live correction test B: `dialogue` rename + `delivery` edit + `node_retire` of fragments via `story_atom_change`
  const editRes = await changeGraph(store, {
    project_id,
    forms: {
      dialogue: [
        {
          node: 'dialogue_milo',
          expected_version: 1,
          name: 'Milo. The tap.',
          delivery: 'on_camera',
          time_points: ['time_point_0076'],
        },
      ],
      node_retire: [
        {
          node: 'dialogue_got',
          expected_version: 1,
          reason: 'Fragment merged into Milo line',
          time_points: ['time_point_0076'],
        },
        {
          node: 'dialogue_it_boss',
          expected_version: 1,
          reason: 'Fragment merged into Milo line on 0076',
          time_points: ['time_point_0077'],
        },
      ],
      time_point: [
        {
          time_point: 'time_point_0077',
          dialogue: [],
        },
      ],
    },
  });
  assert.equal(editRes.rejected.length, 0);
  for (const w of editRes.written_entries) {
    assert.deepEqual(w.notes_added, [], `No structured fields were silently dumped into notes on ${w.kind}`);
  }
  const preview76 = editRes.story_map_preview.time_points.find(t => t.id === 'time_point_0076');
  const preview77 = editRes.story_map_preview.time_points.find(t => t.id === 'time_point_0077');
  assert.ok(preview76);
  assert.deepEqual(preview76.dialogue.map(d => d.line), ['Milo. The tap.', 'Yep. Got it, boss.']);
  assert.deepEqual(preview77.dialogue, []);
});

test('Unstructured Prose Golden Test: works with zero INT./EXT. sluglines or screenplay cues', async () => {
  const store = createMemoryStore();
  const project_id = 'project_unstructured_prose';

  // Pure unstructured prose (no INT./EXT., no ALL-CAPS speaker cues, no screenplay layout)
  const proseSlices = [
    {
      id: 'time_point_0001',
      order: 1,
      text: 'The rain streaks down the neon glass of The Last Light Bar while Evan Mercer narrates in voiceover: "Which is funny. At the time, everybody',
      location: 'location_the_last_light_bar',
      cast: ['character_evan_mercer'],
      dialogue: ['Which is funny. At the time, everybody had a fucking opinion about how we should.'],
    },
    {
      id: 'time_point_0002',
      order: 2,
      text: 'had a fucking opinion about how we should." Inside the bar, Evan wipes down the counter as Julie Hart steps up to a stool.',
      location: 'location_the_last_light_bar',
      cast: ['character_evan_mercer', 'character_julie_hart'],
      dialogue: ['Which is funny. At the time, everybody had a fucking opinion about how we should.'],
    },
    {
      id: 'time_point_0003',
      order: 3,
      text: 'Milo Grant freezes behind the counter, staring at Julie while leaving the tap wide open. Foam pours over the glass onto the counter.',
      location: 'location_the_last_light_bar',
      cast: ['character_milo_grant', 'character_julie_hart'],
      dialogue: [],
    },
    {
      id: 'time_point_0004',
      order: 4,
      text: 'Julie grabs a stack of napkins to help. Evan glances at Milo and says, "Milo. The tap." Milo blinks and replies, "Yep. Got',
      location: 'location_the_last_light_bar',
      cast: ['character_julie', 'character_evan', 'character_milo'],
      // Simulate over-split LLM fragments on unstructured text
      dialogue: [
        { speaker: 'Evan', line: 'Milo.' },
        { speaker: 'Evan', line: 'The tap.' },
        { speaker: 'Milo', line: 'Yep.' },
        { line: 'Got' },
      ],
    },
    {
      id: 'time_point_0005',
      order: 5,
      text: 'it, boss." Evan reaches over and shuts the tap off himself while Julie laughs warmly.',
      location: 'location_the_last_light_bar',
      cast: ['character_evan', 'character_julie'],
      dialogue: [
        { speaker: 'Milo', line: 'it, boss.' },
      ],
    },
    {
      id: 'time_point_0006',
      order: 6,
      text: 'Julie smiles at Evan across the bar counter. "I do that with coffee all the time. Wait, right by Second Chance Records, yeah?"',
      // Simulate LLM tagging Second Chance Records on 0006-0007 because Julie mentioned it in dialogue
      location: 'location_second_chance_records',
      cast: ['character_julie', 'character_evan'],
      dialogue: [
        { speaker: 'Julie', line: 'I do that with coffee all the time. Wait, right by Second Chance Records, yeah?' },
      ],
    },
    {
      id: 'time_point_0007',
      order: 7,
      text: 'Evan nods and leans on the bar counter, still talking with Julie about the neighborhood.',
      location: 'location_second_chance_records',
      cast: ['character_evan', 'character_julie'],
      dialogue: [],
    },
  ];

  for (const tp of proseSlices) {
    await store.insert('sa_time_points', { project_id, ...tp });
  }

  const proseNodes = [
    { id: 'location_the_last_light_bar', kind: 'locations', level: 4, name: 'The Last Light Bar', time_points: ['time_point_0001'], version: 1, fields: {} },
    { id: 'location_second_chance_records', kind: 'locations', level: 4, name: 'Second Chance Records', time_points: ['time_point_0006'], version: 1, fields: {} },
    { id: 'character_julie_hart', kind: 'characters', level: 4, name: 'Julie Hart', time_points: ['time_point_0002'], version: 1, fields: {} },
    { id: 'character_julie', kind: 'characters', level: 4, name: 'Julie', time_points: ['time_point_0004', 'time_point_0005', 'time_point_0006'], version: 1, fields: {} },
    { id: 'character_evan_mercer', kind: 'characters', level: 4, name: 'Evan Mercer', time_points: ['time_point_0001', 'time_point_0002'], version: 1, fields: {} },
    { id: 'character_evan', kind: 'characters', level: 4, name: 'Evan', time_points: ['time_point_0004', 'time_point_0005', 'time_point_0006'], version: 1, fields: {} },
    { id: 'character_milo_grant', kind: 'characters', level: 4, name: 'Milo Grant', time_points: ['time_point_0003'], version: 1, fields: {} },
    { id: 'character_milo', kind: 'characters', level: 4, name: 'Milo', time_points: ['time_point_0004'], version: 1, fields: {} },
  ];
  for (const n of proseNodes) {
    await store.insert('sa_nodes', { project_id, ...n });
  }
  await migrateHeuristicSameAs(store, project_id);   // WP1: the legacy short-name folds, stored as same_as

  const map = await compileStoryMap(store, project_id);

  // 1. Voiceover detected from unstructured prose context ("narrates in voiceover:")
  const tp1 = map.time_points.find(t => t.id === 'time_point_0001');
  const tp2 = map.time_points.find(t => t.id === 'time_point_0002');
  assert.equal(tp1.dialogue.length, 1);
  assert.equal(tp1.dialogue[0].delivery, 'voiceover', 'Voiceover detected from prose without screenplay cues');
  assert.equal(tp2.dialogue.length, 0, 'Duplicate line on 0002 is deduplicated (owned once by 0001)');

  // 2. Over-split fragments healed via contiguous verbatim prose stream ("Milo. The tap." and "Yep. Got it, boss.")
  const tp4 = map.time_points.find(t => t.id === 'time_point_0004');
  const tp5 = map.time_points.find(t => t.id === 'time_point_0005');
  assert.deepEqual(
    tp4.dialogue.map(d => ({ speaker: d.speaker, line: d.line })),
    [
      { speaker: 'Evan Mercer', line: 'Milo. The tap.' },
      { speaker: 'Milo Grant', line: 'Yep. Got it, boss.' },
    ],
    'Contiguous fragments in unstructured prose heal into full utterances owned by 0004'
  );
  assert.deepEqual(tp5.dialogue, [], 'Continuation fragment on 0005 is owned by 0004, not duplicated');

  // 3. Dialogue-mentioned location ("Second Chance Records" inside Julie's quote on 0006) does NOT break the bar scene
  assert.equal(map.scenes.length, 1, 'Entire 0001-0007 prose sequence stays in one unbroken scene at The Last Light Bar');
  assert.equal(map.scenes[0].location_name, 'The Last Light Bar');
});
