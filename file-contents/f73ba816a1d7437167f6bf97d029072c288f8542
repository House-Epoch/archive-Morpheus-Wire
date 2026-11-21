import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { startIngest, settled, readRun } from '../../service/sa/runs.mjs';
import { splitSourceInto25TokenSlices } from '../../service/sa/token-slicer.mjs';
import { cleanPropName, isQuoteOnlyProp, stage1Forms } from '../../pregraph/pregraph.mjs';
import { isTarget } from '../../pregraph/skill/mentions.mjs';
import { indexGraph, charSnippets, runTwoWaveCharacters, runTwoWaveLocations } from '../../pregraph/skill/binding.mjs';
import { buildStoryMap, characterLookText, characterWardrobeText, locationLookText } from '../../service/sa/story-map.mjs';
import { find, readNode, readWindow } from '../../service/sa/reads.mjs';
import { enrichSettings, consolidateExtrasBatch, runMacroCompassWave, enrichProject } from '../../skills/sa-enrich/run/enrich.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { changeGraph } from '../../service/sa/pass.mjs';

test('Upgrade 1: Path B 25-token punctuation-snapped slicer on ingest snaps to clause/sentence boundaries within [20, 30] tokens', async () => {
  const sample = [
    'Before dawn inside the Lantern Alley Silk Shop, young Lyra threaded a silver needle beside the brazier.',
    '"If a single stitch strays before dusk, the magistrate will shutter every loom on this canal," Kirya warned softly.',
    'Outside the cedar shutters, cold rain drummed steadily against the stone bridge.'
  ].join(' ');
  const { slices } = splitSourceInto25TokenSlices(sample);
  assert.ok(slices.length >= 2);
  assert.match(slices[0].text, /[.!?;—,"”]$/, 'First slice snaps cleanly to punctuation boundary');

  // Never split a speaker cue (`KIRYA:`) from their line even when `KIRYA:` lands right at token 24-25
  const speakerBoundarySample = [
    'Around them the ancient cedar forest glowed softly beneath a pale canopy of drifting silver lantern spores in the quiet dusk.',
    'KIRYA: "We cannot stay on this ridge much longer, the lower bridge is already collapsing into the river."'
  ].join(' ');
  const { slices: cueSlices } = splitSourceInto25TokenSlices(speakerBoundarySample);
  assert.ok(cueSlices.length >= 2);
  assert.ok(!/KIRYA\s*:?\s*$/.test(cueSlices[0].text), `Slice must never end on a speaker cue: got "${cueSlices[0].text}"`);
  assert.match(cueSlices[1].text, /^KIRYA:\s*"We cannot stay/, 'Next slice begins cleanly with the speaker cue and quote together');

  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Tester' });
  const proj = await createProject(store, { owner_id: user.id, name: 'Slicer Test' });
  const run = await startIngest(store, { project_id: proj.id, text: sample });
  await settled(run.run);
  const res = await readRun(store, run.run);
  assert.equal(res.status, 'done');
  assert.equal(res.result.time_points, slices.length);
});

test('Upgrade 2: cleanPropName strips leading articles and stage1Forms routes quote-only props to prop_mention while preserving known props', () => {
  assert.equal(cleanPropName('a carved game board'), 'carved game board');
  assert.equal(cleanPropName('the carved game board'), 'carved game board');
  assert.equal(cleanPropName('an old lantern'), 'old lantern');

  const sliceText = 'Lyra set the bronze lamp on the table. "Grandmother told stories of golden peaches and a silk crane," she whispered.';
  const answer = {
    characters: ['Lyra'],
    props: ['a bronze lamp', 'golden peaches', 'the silk crane', 'the knife'],
    dialogue: ['Grandmother told stories of golden peaches and a silk crane'],
    action: 'Lyra set the bronze lamp on the table.',
  };
  const known = { props: [{ node: 'prop_knife', name: 'knife' }] };
  const forms = stage1Forms(answer, 'time_point_0001', known, null, null, sliceText);

  assert.deepEqual(forms.props.map(p => p.name), ['bronze lamp'], 'Only physical stage prop not yet in known.props is created');
  assert.deepEqual(forms.time_point[0].props, ['bronze lamp', 'knife'], 'Physical stage prop + known scene prop stay in time_point.props');
  assert.ok(forms.time_point[0].mentions.includes('prop_mention: golden peaches'), 'Quote-only prop becomes prop_mention');
  assert.ok(forms.time_point[0].mentions.includes('prop_mention: silk crane'), 'Quote-only prop with leading article becomes stripped prop_mention');
});

test('Upgrade 3: isTarget resolves multi-word lowercase prose descriptions for both characters and locations while blocking bare pronouns', () => {
  const g = indexGraph({
    time_points: [{ id: 'time_point_0001', order: 1, text: 'The old boatman rowed toward the lantern shop.' }],
    nodes: [
      { id: 'c_boatman', kind: 'characters', name: 'the old boatman', time_points: ['time_point_0001'] },
      { id: 'c_man', kind: 'characters', name: 'the man', time_points: ['time_point_0001'] },
      { id: 'c_he', kind: 'characters', name: 'he', time_points: ['time_point_0001'] },
      { id: 'l_shop', kind: 'locations', name: 'the lantern shop', time_points: ['time_point_0001'] },
      { id: 'l_room', kind: 'locations', name: 'the room', time_points: ['time_point_0001'] },
      { id: 'l_inside', kind: 'locations', name: 'inside', time_points: ['time_point_0001'] },
    ],
  });
  assert.equal(isTarget(g, 'characters', 'c_boatman'), true, 'Multi-word descriptive character is a valid target');
  assert.equal(isTarget(g, 'characters', 'c_man'), false, 'Bare generic head "the man" is not a target');
  assert.equal(isTarget(g, 'characters', 'c_he'), false, 'Pronoun "he" is never a target');
  assert.equal(isTarget(g, 'locations', 'l_shop'), true, 'Multi-word descriptive location is a valid target');
  assert.equal(isTarget(g, 'locations', 'l_room'), false, 'Bare generic head "the room" is not a target');
  assert.equal(isTarget(g, 'locations', 'l_inside'), false, 'Pointer "inside" is never a target');
});

test('Upgrade 4: charSnippets prioritizes reveal moments, Wave 2 sends appearance + shared_locations + shared_cast, and Wave 1 locations include upstream container', async () => {
  const tps = [
    { id: 'time_point_0001', order: 1, text: 'Lyra walked quietly along the path.', location: 'location_high_forest', cast: ['character_lyra'] },
    { id: 'time_point_0002', order: 2, text: 'Lyra paused by the stream.', location: 'location_high_forest', cast: ['character_lyra'] },
    { id: 'time_point_0003', order: 3, text: 'Lyra met her father Obe, a tall commander with silver hair and amber eyes.', location: 'location_council_hall', cast: ['character_lyra', 'character_obe'] },
  ];
  const nodes = [
    { id: 'character_lyra', kind: 'characters', name: 'Lyra', fields: { appearance: 'young courier' }, time_points: ['time_point_0001', 'time_point_0002', 'time_point_0003'] },
    { id: 'character_obe', kind: 'characters', name: 'Obe', fields: { appearance: 'silver-haired commander' }, time_points: ['time_point_0003'] },
  ];
  const g = indexGraph({ time_points: tps, nodes });
  const snips = charSnippets(g, g.nodes.get('character_lyra'));
  assert.deepEqual(snips.map(s => s.at), ['time_point_0001', 'time_point_0003'], 'First appearance + high-signal kinship/look reveal beat uninformative middle beat');

  const wave2Payloads = [];
  await runTwoWaveCharacters({
    config: { provider: 'test', repairModel: 'm' },
    ask: async ({ callType, prompt }) => {
      if (callType === 'binding_characters_wave2') wave2Payloads.push(JSON.parse(prompt));
      return { text: JSON.stringify({ role: 'lead', same_as: null, persona_of: null, evidence: '' }) };
    },
    record: async () => {},
    project: 'p_test',
    signal: null,
  }, g, new Map(), g.byKind('characters'), null);

  assert.equal(wave2Payloads[0].target.appearance, 'young courier');
  assert.ok(Array.isArray(wave2Payloads[0].candidate_roots[0].shared_locations));
  assert.ok(Array.isArray(wave2Payloads[0].candidate_roots[0].shared_cast));

  // Location Wave 1 upstream building container across >6 TPs
  const locTps = Array.from({ length: 12 }, (_, i) => ({
    id: `time_point_${String(i + 1).padStart(4, '0')}`,
    order: i + 1,
    text: i === 0 ? 'INT. COMMAND CENTER - NIGHT' : (i === 10 ? 'He stepped toward the console.' : 'They waited silently.'),
  }));
  const locNodes = [
    { id: 'location_command_center', kind: 'locations', name: 'Command Center', time_points: ['time_point_0001'] },
    { id: 'location_console', kind: 'locations', name: 'console', time_points: ['time_point_0011'] },
  ];
  const gLoc = indexGraph({ time_points: locTps, nodes: locNodes });
  let consoleNearby = [];
  await runTwoWaveLocations({
    config: { provider: 'test', repairModel: 'm' },
    ask: async ({ prompt }) => {
      const body = JSON.parse(prompt);
      if (body.target?.id === 'location_console') consoleNearby = body.nearby_candidates || [];
      return { text: JSON.stringify({ scale: 'part', same_as: null, parent: 'location_command_center', evidence: 'console' }) };
    },
    record: async () => {},
    project: 'p_test',
    signal: null,
  }, gLoc, new Map(), gLoc.byKind('locations'), null);
  assert.ok(consoleNearby.some(c => c.id === 'location_command_center'), 'Upstream macro container is included even 10 time points after scene start');
});

test('Upgrade 5: Story Map & Reads promote enriched looks/wardrobe, scene_key, transition_from_prev, story_compass, compressed notes, with_nodes, inbound_relations, and compiled window TPs', async () => {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Nik' });
  const proj = await createProject(store, { owner_id: user.id, name: 'Compass Story' });
  const project_id = proj.id;

  await store.insert('sa_time_points', {
    project_id, id: 'time_point_0001', order: 1,
    text: 'INT. COUNCIL HALL - NIGHT\nLyra enters wearing a dark travel cloak. "We must leave before dawn," Lyra says to Kirya.',
    location: 'location_council_hall', cast: ['character_lyra', 'character_kirya'], props: ['prop_lantern'],
    action: 'Lyra enters wearing a dark travel cloak.', dialogue: ['We must leave before dawn'], time_of_day: 'night', source_span: {},
  });
  await store.insert('sa_time_points', {
    project_id, id: 'time_point_0002', order: 2,
    text: 'EXT. STONE BRIDGE - DAWN\nLyra crosses the stone bridge alone with the lantern.',
    location: null, cast: ['character_lyra'], props: ['prop_lantern'],
    action: 'Lyra crosses the stone bridge alone with the lantern.', dialogue: [], time_of_day: 'dawn', source_span: {},
  });

  const absorbedLines = Array.from({ length: 8 }, (_, i) => `absorbs mention "she" at time_point_0001 — "she wore a silver braid and dark cloak #${i}"`).join('\n');
  await submitForm(store, {
    project_id,
    kind: 'characters',
    entries: [
      { name: 'Lyra', species: 'human', eyes: 'amber', hair_color: 'silver', skin: 'olive', appearance: 'tall scout', notes: `brave lead\n${absorbedLines}`, time_points: ['time_point_0001', 'time_point_0002'] },
      { name: 'Kirya', appearance: 'elder advisor', time_points: ['time_point_0001'] },
    ],
  });
  await submitForm(store, {
    project_id,
    kind: 'wardrobe',
    entries: [
      { name: 'Dark travel cloak', appearance: 'Heavy wool cloak with brass clasp', worn_by: ['character_lyra'], born_from: ['character_lyra'], time_points: ['time_point_0001'] },
    ],
  });
  await submitForm(store, {
    project_id,
    kind: 'locations',
    entries: [
      { name: 'Council Hall', architecture: 'carved cedar', lighting: 'torchlight', interior_exterior: 'interior', time_points: ['time_point_0001'] },
      { name: 'Stone Bridge', interior_exterior: 'exterior', time_points: ['time_point_0002'] },
    ],
  });
  await submitForm(store, {
    project_id,
    kind: 'props',
    entries: [{ name: 'Lantern', time_points: ['time_point_0001', 'time_point_0002'] }],
  });
  await submitForm(store, {
    project_id,
    kind: 'dialogue',
    entries: [{ name: 'We must leave before dawn', time_points: ['time_point_0001'] }],
  });
  await changeGraph(store, {
    project_id,
    forms: {
      semantic_relation: [{ node: 'dialogue_we_must_leave_before_dawn', relation: 'spoken_by', target: 'character_lyra', time_points: ['time_point_0001'] }],
    },
  });
  await submitForm(store, {
    project_id,
    kind: 'theme',
    entries: [{ name: 'Duty vs Exile', description: 'Choosing between home and survival.', time_points: ['time_point_0001'] }],
  });

  const nodes = await store.list('sa_nodes', { project_id });
  const tps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  const edges = await store.list('sa_edges', { project_id });
  const map = buildStoryMap({ project_id, nodes, timePoints: tps, edges, sources: [] });

  const lyraRoster = map.cast_roster.find(c => c.id === 'character_lyra');
  assert.ok(lyraRoster.has_look, 'Enriched look fields populate cast_roster.has_look');
  assert.match(lyraRoster.look, /amber eyes/);
  assert.match(lyraRoster.wardrobe, /Heavy wool cloak/);

  const hallRoster = map.location_roster.find(l => l.id === 'location_council_hall');
  assert.ok(hallRoster.has_look, 'Enriched architecture/lighting fields populate location_roster.has_look');
  assert.match(hallRoster.look, /carved cedar/);
  assert.ok(!/interior/i.test(hallRoster.look), 'interior_exterior flag is not mixed into look text');

  const bridgeRoster = map.location_roster.find(l => l.id === 'location_stone_bridge');
  assert.equal(bridgeRoster.look, null, 'Location with only interior_exterior flag has null look');
  assert.equal(bridgeRoster.has_look, false, 'Location with only interior_exterior flag does not count as ready');
  assert.equal(map.indexes.readiness_report.summary.locations_with_look, 1);

  assert.equal(map.scenes[0].scene_key, 'scene_time_point_0001');
  assert.ok(map.scenes[1].transition_from_prev, 'Scene 2 includes transition_from_prev delta');
  assert.equal(map.scenes[1].transition_from_prev.location_relation, 'new_location');
  assert.deepEqual(map.scenes[1].transition_from_prev.cast_departed, ['character_kirya']);
  assert.equal(map.indexes.who_with_whom[0].first_shared_time_point, 'time_point_0001');
  assert.equal(map.indexes.readiness_report.summary.foundations_status, 'populated');
  assert.equal(map.story_compass.roots_l1.length, 1);

  // readNode: compressed notes (>5 absorbed mentions), bounded inbound_relations (counts + recent, full list opt-in)
  const lyraNode = await readNode(store, project_id, 'character_lyra');
  assert.equal(lyraNode.node.fields.absorbed_mentions_count, 8);
  assert.match(lyraNode.node.fields.notes, /\(\+8 absorbed pronoun\/alias mentions\)/);
  assert.equal(lyraNode.inbound_relations?.total, 1);
  assert.equal(lyraNode.inbound_relations?.counts?.spoken_by, 1);
  assert.ok(lyraNode.inbound_relations?.recent?.some(r => r.relation === 'spoken_by' && r.from_node === 'dialogue_we_must_leave_before_dawn'));
  assert.equal(lyraNode.inbound_relations?.items, undefined, 'Full inbound items list is omitted by default');

  const lyraFullInbound = await readNode(store, project_id, 'character_lyra', { include_inbound: true });
  assert.equal(lyraFullInbound.inbound_relations?.items?.length, 1);

  // find: with_nodes co-occurrence filter + owner on brief
  const coFound = await find(store, project_id, { with_nodes: ['character_lyra', 'character_kirya'] });
  assert.ok(coFound.nodes.some(n => n.node === 'location_council_hall'));
  assert.ok(!coFound.nodes.some(n => n.node === 'location_stone_bridge'));
  const dlgBrief = coFound.nodes.find(n => n.node === 'dialogue_we_must_leave_before_dawn');
  assert.equal(dlgBrief?.owner, 'character_lyra');

  // readWindow: compiled location & cast on time_point_0002 where raw t.location was null
  const win = await readWindow(store, project_id, 'time_point_0001', 'time_point_0002');
  const tp2 = win.time_points.find(t => t.time_point === 'time_point_0002');
  assert.equal(tp2.location, 'location_stone_bridge');
});

test('Upgrade 6: enrichSettings defaults to low effort + 16 parallel, consolidateExtrasBatch and runMacroCompassWave work cleanly', async () => {
  const s = enrichSettings({}, {});
  assert.equal(s.effort, 'low');
  assert.equal(s.parallel, 16);

  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Nik' });
  const proj = await createProject(store, { owner_id: user.id, name: 'Macro Enrich' });
  const project_id = proj.id;
  await store.insert('sa_time_points', { project_id, id: 'time_point_0001', order: 1, text: 'Lyra enters the hall.', source_span: {} });
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Lyra', time_points: ['time_point_0001'] }] });

  const config = {
    provider: 'openai',
    openaiKey: 'fixture',
    repairModel: 'fixture-model',
    repairMaxTokens: 500,
    macroCompass: true,
    callModel: async ({ callType }) => {
      if (callType.startsWith('enrich_window')) return { text: JSON.stringify({ looks: [{ target: 'character_lyra', eyes: 'green', provenance: 'evidence', evidence: 'green' }], wardrobe: [], conditions: [], places: [], motion: [] }), input: 1, output: 1 };
      if (callType.startsWith('enrich_consolidate')) return { text: JSON.stringify({ fields: { eyes: 'green', provenance: 'evidence', evidence: 'green' }, wardrobe: [], conditions: [], motion: [] }), input: 1, output: 1 };
      if (callType === 'enrich_macro_l1_roots') return { text: JSON.stringify({ genre: [{ name: 'Animated Fantasy', description: 'Mythic journey.' }], theme: [{ name: 'Courage', description: 'Facing the unknown.' }] }), input: 1, output: 1 };
      return { text: JSON.stringify({}), input: 1, output: 1 };
    },
  };

  const res = await enrichProject({ store, project_id, config });
  assert.equal(res.enrichment.calls, 9, '1 window + 1 target + places + 1 scene + 5 macro compass calls');
  const nodes = await store.list('sa_nodes', { project_id });
  assert.ok(nodes.some(n => n.kind === 'genre' && n.name === 'Animated Fantasy'));
  assert.ok(nodes.some(n => n.kind === 'theme' && n.name === 'Courage'));
});
