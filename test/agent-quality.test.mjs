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
  assert.deepEqual(inferAgentQualityRequirements('A simple reading room with a chair.'), {
    minimumRooms: 0,
    minimumStories: 0,
    minimumCameras: 0,
    fullActivation: false,
    allowStacking: false,
    allowSubgrade: false,
  });
  assert.deepEqual(
    inferAgentQualityRequirements('A two-story house with four separate rooms and interior camera shots.'),
    {
      minimumRooms: 4,
      minimumStories: 2,
      minimumCameras: 1,
      fullActivation: false,
      allowStacking: false,
      allowSubgrade: false,
    },
  );
  assert.equal(
    inferAgentQualityRequirements('A house with a kitchen, living room, and bathroom.').minimumRooms,
    3,
  );
  assert.equal(inferAgentQualityRequirements('A building with multiple separate rooms.').minimumRooms, 2);
  assert.equal(inferAgentQualityRequirements('Use interior cameras throughout.').minimumCameras, 1);
  assert.equal(inferAgentQualityRequirements('Give the market full activation.').fullActivation, true);
  assert.equal(inferAgentQualityRequirements('Place two floor lamps and two office chairs.').minimumStories, 0);
  assert.equal(inferAgentQualityRequirements('Place two floor lamps and two office chairs.').minimumRooms, 0);
  assert.equal(inferAgentQualityRequirements('Make it three stories tall.').minimumStories, 3);
  assert.equal(inferAgentQualityRequirements('Include a security camera on the wall.').minimumCameras, 0);
  assert.equal(
    evaluateAgentSceneQuality('A simple reading room with a chair.', compileSpatialLang(LIGHT_SOURCE, registry)).issues.length,
    0,
  );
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
    ['rooms', 'stories', 'activation-entities', 'activation-variety'],
  );

  const rich = evaluateAgentSceneQuality(prompt, compileSpatialLang(ACTIVATED_INTERIOR_SOURCE, registry));
  assert.deepEqual(rich.issues, []);
});

test('full activation rejects accidentally buried site content but permits explicit subgrade worlds', () => {
  const source = [
    'W seed=73 u=m tod=dusk scope=lot',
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
