import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AgentValidationError,
  evaluateAgentSceneQuality,
  generateValidatedScene,
  inferAgentQualityRequirements,
} from '../src/agent-pipeline.mjs';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';

const registry = await loadRegistry();
const LIGHT_SOURCE = [
  'W seed=73 u=m tod=dusk',
  'P ch chair1 @0,0,0 label="Reading Chair"',
  'C beth @chair1 label="Beth Carter"',
].join('\n');
const ACTIVATED_INTERIOR_SOURCE = [
  'W seed=73 u=m tod=dusk scope=lot',
  'R stl(pop=900,dn=3,fill=0,morph=rural) context1',
  'R bld(rm=2,kit=1,liv=1)^2 home1 *',
  'K @t=0 auto(int)',
].join('\n');
const STACKED_SOURCE = [
  'W seed=73 u=m tod=day',
  'P ch chair1 @0,0,0',
  'P tb table1 @0,0,0',
  'P fl lamp1 @0,0,0',
  'P bs shelf1 @0,0,0',
  'P wr wardrobe1 @0,0,0',
  'P wd window1 @0,0,0',
].join('\n');
const SEPARATED_SOURCE = [
  'W seed=73 u=m tod=day',
  'P ch chair1 @0,0,0',
  'P tb table1 @2,0,0',
  'P fl lamp1 @4,0,0',
  'P bs shelf1 @0,0,2',
  'P wr wardrobe1 @2,0,2',
  'P wd window1 @4,0,2',
].join('\n');

function agentResult(source, tokenBase = 1) {
  return {
    title: 'Quality test scene',
    summary: 'A deterministic quality-gate fixture.',
    source,
    warnings: [],
    model: 'grok-4.3',
    responseId: 'quality-response-' + tokenBase,
    usage: {
      inputTokens: tokenBase,
      outputTokens: tokenBase + 1,
      totalTokens: tokenBase + 2,
      cachedTokens: 0,
      costUsdTicks: tokenBase + 3,
    },
    zeroDataRetention: true,
  };
}

test('quality requirements stay conservative for simple briefs and recognize explicit world asks', () => {
  const { worldFidelity: simpleFidelity, ...simpleRequirements } = inferAgentQualityRequirements('A simple reading room with a chair.');
  assert.deepEqual(simpleRequirements, {
    minimumRooms: 0,
    minimumStories: 0,
    minimumCameras: 0,
    minimumPcgContextSpanM: 0,
    minimumFocalCameras: 0,
    fullActivation: false,
    allowStacking: false,
    allowSubgrade: false,
    minimumBridges: 0,
    minimumWaterways: 0,
    requiresCrossingTopology: false,
    requiresHillSupport: false,
    hillResidentName: null,
    minimumDirectionalSpanM: 0,
    directionalDestinations: null,
    destinationContracts: [],
    minimumCourtyards: 0,
    minimumCourtyardRoomSides: 0,
    nightScene: false,
    minimumLightFixtures: 0,
    minimumExtras: 0,
    minimumPersonShots: 0,
  });
  assert.equal(simpleFidelity.minimumPropFamilies, 0);
  const { worldFidelity: houseFidelity, ...houseRequirements } = inferAgentQualityRequirements(
    'A two-story house with four separate rooms and interior camera shots.',
  );
  assert.deepEqual(
    houseRequirements,
    {
      minimumRooms: 4,
      minimumStories: 2,
      minimumCameras: 1,
      minimumPcgContextSpanM: 402.336,
      minimumFocalCameras: 1,
      fullActivation: false,
      allowStacking: false,
      allowSubgrade: false,
      minimumBridges: 0,
      minimumWaterways: 0,
      requiresCrossingTopology: false,
      requiresHillSupport: false,
      hillResidentName: null,
      minimumDirectionalSpanM: 0,
      directionalDestinations: null,
      destinationContracts: [],
      minimumCourtyards: 0,
      minimumCourtyardRoomSides: 0,
      nightScene: false,
      minimumLightFixtures: 0,
      minimumExtras: 0,
      minimumPersonShots: 0,
    },
  );
  assert.deepEqual(houseFidelity.locationPrograms.map((program) => program.id), ['residential']);
  assert.equal(
    inferAgentQualityRequirements('A house with a kitchen, living room, and bathroom.').minimumRooms,
    3,
  );
  assert.equal(inferAgentQualityRequirements('A building with multiple separate rooms.').minimumRooms, 2);
  assert.equal(inferAgentQualityRequirements('Use interior cameras throughout.').minimumCameras, 1);
  assert.equal(inferAgentQualityRequirements('Give the market full activation.').fullActivation, true);
  const nightBrief = inferAgentQualityRequirements(
    'A gas station at night with a named attendant Kai and eight background travelers.',
  );
  assert.equal(nightBrief.nightScene, true);
  assert.equal(nightBrief.minimumLightFixtures, 1);
  assert.equal(nightBrief.minimumExtras, 8);
  assert.equal(nightBrief.minimumPersonShots, 1);
  assert.equal(inferAgentQualityRequirements('Named cook: Mira stirs the pot.').minimumPersonShots, 1);
  assert.equal(inferAgentQualityRequirements('Cook the meal in a rustic kitchen.').minimumPersonShots, 0);
  assert.equal(inferAgentQualityRequirements('A plaza with some crowd extras.').minimumExtras, 1);
  assert.equal(inferAgentQualityRequirements('An isolated subject with no surroundings.').minimumPcgContextSpanM, 0);
  assert.equal(inferAgentQualityRequirements('Place two floor lamps and two office chairs.').minimumStories, 0);
  assert.equal(inferAgentQualityRequirements('Place two floor lamps and two office chairs.').minimumRooms, 0);
  assert.equal(inferAgentQualityRequirements('Make it three stories tall.').minimumStories, 3);
  assert.equal(inferAgentQualityRequirements('Include a security camera on the wall.').minimumCameras, 0);
  assert.equal(inferAgentQualityRequirements('An east-facing house with west windows.').minimumDirectionalSpanM, 0);
  assert.equal(inferAgentQualityRequirements('two winding rivers and three distinct bridges').minimumWaterways, 2);
  assert.equal(inferAgentQualityRequirements('two winding rivers and three distinct bridges').minimumBridges, 3);
  assert.equal(
    evaluateAgentSceneQuality('A simple reading room with a chair.', compileSpatialLang(LIGHT_SOURCE, registry)).issues.length,
    0,
  );
});

test('regional topology gate rejects disconnected crossings, floating hill support, and prop-scale destinations', () => {
  const prompt = 'Noah lived on top of a tall hill between two streams. He made bridges that go across both rivers so he could head east to the town plaza for a haircut, grocery store, and drive-through. West sat an old-time dojo with a courtyard square and practice rooms surrounding it.';
  const requirements = inferAgentQualityRequirements(prompt);
  assert.equal(requirements.minimumBridges, 2);
  assert.equal(requirements.minimumWaterways, 2);
  assert.equal(requirements.minimumDirectionalSpanM, 80);
  assert.equal(requirements.minimumCourtyardRoomSides, 3);
  const disconnected = compileSpatialLang([
    'W seed=38472 u=m tod=day scope=region',
    'R stl(pop=420,dn=2,fill=0,morph=rural) context1',
    'P bg east_bridge @6,1,0',
    'P bg west_bridge @-6,1,0',
    'P cn grocery @26,0,2',
    'P gs drive_thru @28,0,0',
    'P hl central_hill @0,8,0',
    'P hs dojo_west @-24,0,0',
    'P pad dojo_courtyard @-24,0,0',
    'P rm practice_room1 @-22,0,-3',
    'P rm practice_room2 @-22,0,3',
    'P rm practice_room3 @-26,0,0',
    'P hs noahs_house @0,12,0',
    'P pz town_plaza @24,0,0',
    'P rm barber_shop @25,0,-3',
    'P wt east_stream @12,0,0',
    'P wt west_stream @-12,0,0',
    'K @t=0 wide(town_plaza)',
  ].join('\n'), registry);
  const rejected = evaluateAgentSceneQuality(prompt, disconnected);
  assert.deepEqual(
    rejected.issues.map((issue) => issue.check),
    ['crossing-topology', 'hill-support', 'directional-span-m', 'courtyard-room-ring', 'destination-barber-envelope', 'destination-grocery-area-m2', 'travel-infrastructure-variety', 'mesh-overlap'],
  );

  const measured = compileSpatialLang([
    'W seed=64183 u=m tod=day scope=region',
    'R stl(pop=420,dn=5,fill=0,morph=rural) context1',
    'P hl central_hill @0,0,0 s=18,16,6',
    'P hs noahs_house @0,6,0',
    'P wt west_stream @-18,0,0 s=6,80,0.05',
    'P wt east_stream @18,0,0 s=6,80,0.05',
    'P bg west_bridge @-18,0.05,0',
    'P bg east_bridge @18,0.05,0',
    'P pz town_plaza @55,0,0',
    'P hs barber_shop @55,0,-10',
    'P hs grocery_store @55,0,10',
    'P gs drive_thru @72,0,0',
    'P hs dojo_west @-55,0,0',
    'P pad dojo_courtyard @-55,0,0 s=8,8,0.12',
    'P rm practice_room_n @-55,0,-7',
    'P rm practice_room_s @-55,0,7',
    'P rm practice_room_w @-62,0,0',
    'P rm practice_room_e @-48,0,0',
    'K @t=0 wide(town_plaza)',
  ].join('\n'), registry);
  const accepted = evaluateAgentSceneQuality(prompt, measured);
  assert.deepEqual(accepted.issues, []);
  assert.equal(accepted.metrics.matchedCrossings, 2);
  assert.ok(accepted.metrics.directionalSpanM >= accepted.requirements.minimumDirectionalSpanM);
});

test('post-compile quality failure retries with bounded feedback then accepts the activated interior', async () => {
  const prompt = 'A two-story house with four separate rooms and interior camera shots.';
  const calls = [];
  const outputs = [agentResult(LIGHT_SOURCE, 10), agentResult(ACTIVATED_INTERIOR_SOURCE, 20)];
  const result = await generateValidatedScene({
    apiKey: 'test-key-not-sent',
    prompt,
    registry,
    traceId: 'quality-retry',
    generate: async (options) => {
      calls.push(options);
      return outputs.shift();
    },
  });

  assert.equal(calls.length, 2);
  assert.equal(calls[1].validationFeedback.code, 'QUALITY_UNDERSPECIFIED');
  assert.match(calls[1].validationFeedback.repairLine, /^E! DOC quality-under-specified /u);
  assert.match(calls[1].validationFeedback.repairLine, /rooms=0\/4/u);
  assert.match(calls[1].validationFeedback.repairLine, /stories=0\/2/u);
  assert.match(calls[1].validationFeedback.repairLine, /cameras=0\/1/u);
  assert.match(calls[1].validationFeedback.repairLine, /pcg-context-span-m=0\/402\.336/u);
  assert.match(calls[1].validationFeedback.repairLine, /focal-cameras=0\/1/u);
  assert.equal(JSON.stringify(calls[1].validationFeedback).includes(LIGHT_SOURCE), false);
  assert.equal(result.agent.generationAttempts, 2);
  assert.match(result.agent.warnings[0], /scene-quality gate/u);
  assert.equal(result.compiled.scene.cameras.length > 0, true);
});

test('QUALITY_UNDERSPECIFIED shares the existing hard three-attempt cap', async () => {
  let calls = 0;
  await assert.rejects(
    generateValidatedScene({
      apiKey: 'test-key-not-sent',
      prompt: 'A three-story house with six separate rooms and an interior camera view.',
      registry,
      traceId: 'quality-cap',
      generate: async () => {
        calls += 1;
        return agentResult(LIGHT_SOURCE, calls);
      },
    }),
    (error) => {
      assert.ok(error instanceof AgentValidationError);
      assert.equal(error.code, 'QUALITY_UNDERSPECIFIED');
      assert.equal(error.agent.generationAttempts, 3);
      assert.match(error.repairLine, /^E! DOC quality-under-specified /u);
      return true;
    },
  );
  assert.equal(calls, 3);
});

test('heterogeneous XZ pileups retry, while an explicitly requested pile is allowed', async () => {
  const ordinaryPrompt = 'A showcase with a chair, table, lamp, bookshelf, wardrobe, and window.';
  const stacked = compileSpatialLang(STACKED_SOURCE, registry);
  const stackedReport = evaluateAgentSceneQuality(ordinaryPrompt, stacked);
  assert.deepEqual(stackedReport.issues.map((issue) => issue.check), ['xz-stack']);
  assert.equal(
    evaluateAgentSceneQuality('Stack those six different objects in one pile.', stacked).issues.length,
    0,
  );

  const calls = [];
  const outputs = [agentResult(STACKED_SOURCE, 10), agentResult(SEPARATED_SOURCE, 20)];
  const result = await generateValidatedScene({
    apiKey: 'test-key-not-sent',
    prompt: ordinaryPrompt,
    registry,
    traceId: 'stack-retry',
    generate: async (options) => {
      calls.push(options);
      return outputs.shift();
    },
  });
  assert.equal(calls.length, 2);
  assert.match(calls[1].validationFeedback.repairLine, /xz-stack=6\/5/u);
  assert.equal(result.agent.source, SEPARATED_SOURCE);
});

test('explicit full-world activation enforces a minimum renderable population and variety', () => {
  const prompt = 'Create full world activation of this two-story house.';
  const light = evaluateAgentSceneQuality(prompt, compileSpatialLang(LIGHT_SOURCE, registry));
  assert.equal(light.requirements.fullActivation, true);
  assert.deepEqual(
    light.issues.map((issue) => issue.check),
    ['rooms', 'stories', 'pcg-context-span-m', 'focal-cameras', 'activation-entities', 'activation-variety'],
  );

  const rich = evaluateAgentSceneQuality(prompt, compileSpatialLang(ACTIVATED_INTERIOR_SOURCE, registry));
  assert.deepEqual(rich.issues, []);
});

test('full activation rejects accidentally buried site content but permits explicit subgrade worlds', () => {
  const source = [
    'W seed=73 u=m tod=dusk scope=lot',
    'R stl(pop=900,dn=3,fill=0,morph=rural) context1',
    'R bld(rm=2,kit=1,liv=1)^2 home1 *',
    'P wt canal @0,-12,0 n=2',
    'K @t=0 auto(int)',
  ].join('\n');
  const compiled = compileSpatialLang(source, registry);
  const ordinary = evaluateAgentSceneQuality('Create full world activation for a canal-side house.', compiled);
  assert.deepEqual(ordinary.issues.map((issue) => issue.check), ['buried-content']);
  assert.equal(ordinary.issues[0].actual, 2);
  assert.deepEqual(
    evaluateAgentSceneQuality('Create full world activation for a house above an underground canal.', compiled).issues,
    [],
  );
});

test('large multi-location briefs require prop programs, travel infrastructure, and exact requested materials', () => {
  const prompt = 'A detailed large-scope town with a wooden home, concrete market, civic plaza, roads and travel infrastructure, with realistic functional props throughout.';
  const sparse = compileSpatialLang([
    'W seed=5519 u=m tod=day scope=region',
    'R stl(pop=420,dn=2,fill=0,morph=rural) site',
    'P hs site.wooden_home @-40,0,0',
    'P hs site.concrete_market @40,0,0',
    'P pz site.civic_plaza @0,0,40',
    'K @t=0 wide(site)',
    'K @t=0 orbit(site.civic_plaza,a=32)',
  ].join('\n'), registry);
  const sparseReport = evaluateAgentSceneQuality(prompt, sparse);
  const sparseChecks = new Set(sparseReport.issues.map((issue) => issue.check));
  assert.equal(sparseChecks.has('location-program-residential'), true);
  assert.equal(sparseChecks.has('location-program-retail-market'), true);
  assert.equal(sparseChecks.has('travel-infrastructure-variety'), true);
  assert.equal(sparseChecks.has('material-wd'), true);
  assert.equal(sparseChecks.has('material-cc'), true);

  const complete = compileSpatialLang([
    'W seed=5519 u=m tod=day scope=region',
    'R stl(pop=5000,dn=8,fill=1,morph=suburban) site',
    'R hs(rm=2,kit=1,liv=1,bth=1,off=1) site.wooden_home *',
    'R hs(rm=1,kit=1,liv=1,bth=1,off=1) site.concrete_market *',
    'P pz site.civic_plaza @0,0,40',
    'P bn site.civic_plaza.seating @-5,0,0 n=2',
    'P fbd site.civic_plaza.planters @5,0,0 n=2',
    'P lp site.civic_plaza.lights @0,0,6 n=2',
    'M site.wooden_home wd',
    'M site.concrete_market cc',
    'K @t=0 wide(site)',
    'K @t=0 orbit(site.civic_plaza,a=32)',
    'K @t=0 auto(int)',
  ].join('\n'), registry);
  const completeReport = evaluateAgentSceneQuality(prompt, complete);
  assert.deepEqual(completeReport.issues, []);
  assert.ok(completeReport.metrics.propFamilies >= completeReport.requirements.worldFidelity.minimumPropFamilies);
  assert.ok(completeReport.metrics.infrastructureTypes >= 3);
  assert.deepEqual(completeReport.metrics.authoredMaterials, ['cc', 'wd']);
});

test('solid mesh overlap is rejected while declared support contact is legal', () => {
  const overlap = compileSpatialLang([
    'W seed=17 u=m tod=day',
    'P tb table1 @0,0,0',
    'P ch chair1 @0,0,0',
  ].join('\n'), registry);
  const overlapReport = evaluateAgentSceneQuality('A table and chair arranged separately.', overlap);
  assert.equal(overlapReport.issues.some((issue) => issue.check === 'mesh-overlap'), true);
  assert.equal(overlapReport.metrics.meshCollisions, 1);

  const snapped = compileSpatialLang([
    'W seed=17 u=m tod=day',
    'P tb table1 @0,0,0',
    'P cup cup1 @0,0,0',
    'L cup1 on=table1',
  ].join('\n'), registry);
  assert.equal(evaluateAgentSceneQuality('A cup sitting on a table.', snapped).metrics.meshCollisions, 0);
});

test('explicit room children must remain inside the measured room envelope', () => {
  const inside = compileSpatialLang([
    'W seed=29 u=m tod=day scope=building',
    'R rom(type=off) office *',
    'P tb office.table @0,0,0',
    'K @t=0 auto(int)',
  ].join('\n'), registry);
  assert.equal(evaluateAgentSceneQuality('An office with a centered table.', inside).metrics.boundaryEscapes, 0);

  const escaped = compileSpatialLang([
    'W seed=29 u=m tod=day scope=building',
    'R rom(type=off) office *',
    'P tb office.table @10,0,0',
    'K @t=0 auto(int)',
  ].join('\n'), registry);
  const report = evaluateAgentSceneQuality('An office with a table inside the room.', escaped);
  assert.equal(report.metrics.boundaryEscapes, 1);
  assert.equal(report.issues.some((issue) => issue.check === 'space-boundary'), true);
});

test('material overrides remain semantic world values and affect world identity', () => {
  const wood = compileSpatialLang('W seed=7 u=m tod=day\nP tb table1 @0,0,0\nM table1 wd', registry);
  const metal = compileSpatialLang('W seed=7 u=m tod=day\nP tb table1 @0,0,0\nM table1 mt', registry);
  assert.notEqual(wood.worldHash, metal.worldHash);
  assert.equal(wood.worldState.entities.find((entity) => entity.id === 'table1').material, 'wd');
  assert.deepEqual(wood.worldState.materials, [{ target: 'table1', material: 'wd' }]);
});
