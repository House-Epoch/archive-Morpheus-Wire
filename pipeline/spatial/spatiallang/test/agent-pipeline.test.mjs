import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AGENT_REQUEST_LIMITS,
  normalizeModelSource,
  parseGrokStructuredOutput,
  repairCommonAgentSyntax,
} from '../src/agent.mjs';
import { AgentValidationError, generateValidatedScene } from '../src/agent-pipeline.mjs';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';

const VALID_SOURCE = [
  'W seed=73 u=m tod=dusk',
  'P ch chair1 @0,0,0 label="Reading Chair"',
  'C beth @chair1 label="Beth Carter"',
].join('\n');
const INVALID_SOURCE = 'W seed=73 u=m tod=dusk\nP zz bad label="Bad Code"';
const INVALID_WITHOUT_SUGGESTION = 'W seed=73 u=m tod=dusk\nthis is not SpatialLang';

function agentResult(source, tokenBase = 1) {
  return {
    title: 'Test scene',
    summary: 'A deterministic labeled test scene.',
    source,
    warnings: [],
    model: 'grok-4.3',
    responseId: 'response-' + tokenBase,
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

test('normalizes whole model wrappers without weakening the compiler', async () => {
  const fence = String.fromCharCode(96).repeat(3);
  const wrapped = '\u200B' + fence + 'spatiallang\n' + VALID_SOURCE + '\n' + fence + '\u2060';
  assert.equal(normalizeModelSource(wrapped), VALID_SOURCE);
  assert.equal(normalizeModelSource('SpatialLang: ' + VALID_SOURCE), VALID_SOURCE);
  assert.equal(
    normalizeModelSource('Here is the document:\n' + VALID_SOURCE + '\nThanks!'),
    VALID_SOURCE,
  );
  assert.equal(
    normalizeModelSource('NL [room] A room\n' + VALID_SOURCE + '\nEND [room]'),
    VALID_SOURCE,
  );
  assert.equal(
    normalizeModelSource(VALID_SOURCE.replace(/\n/g, '\\n')),
    VALID_SOURCE,
  );

  const registry = await loadRegistry();
  assert.throws(() => compileSpatialLang(VALID_SOURCE + '\ntrailing prose', registry), /Unknown statement prefix/);
  const repaired = repairCommonAgentSyntax(
    'W seed=1 u=m tod=day\nR bed room1.bedset *\nR rom(type=off) room1 *',
    registry,
  );
  assert.match(repaired, /^R bed\(\) room1\.bedset \*$/mu);
  assert.match(repaired, /^R rom\(type=off\) room1 \*$/mu);
});

test('agent request limits leave headroom for visually complete structured worlds', () => {
  assert.deepEqual(AGENT_REQUEST_LIMITS, {
    promptCharacters: 8000,
    sourceCharacters: 65536,
    maxOutputTokens: 24000,
    attemptTimeoutMs: 240000,
    reasoningEffort: 'high',
  });
  // Granular richness is the product goal: the source ceiling matches the
  // low-RAM profile sourceBytes budget, and output tokens must never be the
  // binding constraint on scene detail.
  assert.ok(AGENT_REQUEST_LIMITS.sourceCharacters >= 65536);
  assert.ok(AGENT_REQUEST_LIMITS.maxOutputTokens >= 24000);
});

test('parses a whole fenced structured response and classifies incomplete output', () => {
  const fence = String.fromCharCode(96).repeat(3);
  const structured = agentResult(VALID_SOURCE);
  const payload = {
    status: 'completed',
    output: [{ type: 'message', content: [{ type: 'output_text', text: fence + 'json\n' + JSON.stringify(structured) + '\n' + fence }] }],
  };
  assert.deepEqual(parseGrokStructuredOutput(payload), structured);
  assert.throws(
    () => parseGrokStructuredOutput({ status: 'incomplete', incomplete_details: { reason: 'max_output_tokens' } }),
    (error) => {
      assert.equal(error.code, 'XAI_INCOMPLETE');
      assert.match(error.message, /reason=max_output_tokens/);
      return true;
    },
  );
});

test('regenerates once after deterministic validation and sends a bounded E line', async () => {
  const registry = await loadRegistry();
  const calls = [];
  const outputs = [agentResult(INVALID_SOURCE, 10), agentResult(VALID_SOURCE, 20)];
  const generate = async (options) => {
    calls.push(options);
    return outputs.shift();
  };
  const result = await generateValidatedScene({
    apiKey: 'test-key-not-sent',
    prompt: 'A labeled test scene with Beth',
    registry,
    traceId: 'test-trace',
    generate,
  });
  assert.equal(calls.length, 2);
  assert.equal(calls[0].validationFeedback, null);
  assert.equal(calls[1].validationFeedback.code, 'MCG201');
  assert.equal(calls[1].validationFeedback.description, calls[1].validationFeedback.message);
  assert.equal(calls[1].validationFeedback.site, 'P:bad');
  assert.equal(calls[1].validationFeedback.suggestion, 'pz');
  assert.match(calls[1].validationFeedback.repairLine, /^E! /);
  assert.equal(JSON.stringify(calls[1].validationFeedback).includes(INVALID_SOURCE), false);
  assert.equal(result.agent.source, VALID_SOURCE);
  assert.equal(result.agent.generationAttempts, 2);
  assert.equal(result.agent.usage.totalTokens, 34);
  assert.match(result.agent.warnings[0], /SpatialLang validator/);
  assert.equal(result.compiled.validation.personLabels, 1);
});

test('regenerates after an unresolved generated-room reference without surfacing an intermediate failure', async () => {
  const registry = await loadRegistry();
  const badSource = [
    'W seed=58321 u=m tod=dawn scope=lot',
    'R hs(rm=1,kit=1,liv=0,bth=1) pavilion1 *',
    'C meiling @pavilion1.liv',
  ].join('\n');
  const repairedSource = [
    'W seed=58321 u=m tod=dawn scope=lot',
    'R hs(rm=1,kit=1,liv=1,bth=1) pavilion1 *',
    'C meiling @pavilion1.liv',
  ].join('\n');
  const calls = [];
  const outputs = [agentResult(badSource), agentResult(repairedSource)];
  const result = await generateValidatedScene({
    apiKey: 'test-key-not-sent',
    prompt: 'A pavilion with Meiling in the living room',
    registry,
    traceId: 'unresolved-room-reference',
    generate: async (options) => {
      calls.push(options);
      return outputs.shift();
    },
  });
  assert.equal(calls.length, 2);
  assert.equal(calls[1].validationFeedback.code, 'MCG306');
  assert.match(calls[1].validationFeedback.message, /Unresolved reference pavilion1\.liv/u);
  assert.equal(result.agent.generationAttempts, 2);
  assert.match(result.agent.warnings[0], /validator/u);
});

test('caps hard failures without sugg= at three attempts', async () => {
  const registry = await loadRegistry();
  let calls = 0;
  const generate = async () => {
    calls += 1;
    return agentResult(INVALID_WITHOUT_SUGGESTION, calls);
  };
  await assert.rejects(
    generateValidatedScene({
      apiKey: 'test-key-not-sent',
      prompt: 'A tiny test scene',
      registry,
      traceId: 'test-trace',
      generate,
    }),
    (error) => {
      assert.ok(error instanceof AgentValidationError);
      assert.equal(error.code, 'MCG100');
      assert.equal(error.agent.generationAttempts, 3);
      return true;
    },
  );
  assert.equal(calls, 3);
});

test('after three failed E! repairs applies sugg= once and reports it loudly', async () => {
  const registry = await loadRegistry();
  let calls = 0;
  const result = await generateValidatedScene({
    apiKey: 'test-key-not-sent',
    prompt: 'A tiny test scene',
    registry,
    traceId: 'test-trace',
    generate: async () => {
      calls += 1;
      return agentResult(INVALID_SOURCE, calls);
    },
  });
  assert.equal(calls, 3);
  assert.equal(result.agent.generationAttempts, 3);
  assert.equal(result.engineSubstitution.loud, true);
  assert.equal(result.engineSubstitution.site, 'P:bad');
  assert.notEqual(result.engineSubstitution.from, result.engineSubstitution.to);
  assert.match(result.agent.warnings[0], /^ENGINE SUBSTITUTION/);
  assert.doesNotMatch(result.agent.source, /P zz bad/);
  assert.equal(result.compiled.validation.canonical, true);
});

test('retries one incomplete provider response within the three-attempt cap', async () => {
  const registry = await loadRegistry();
  const calls = [];
  const incomplete = new Error('safe incomplete response');
  incomplete.code = 'XAI_INCOMPLETE';
  incomplete.usage = agentResult('', 5).usage;
  incomplete.zeroDataRetention = true;
  const generate = async (options) => {
    calls.push(options);
    if (calls.length === 1) throw incomplete;
    return agentResult(VALID_SOURCE, 10);
  };
  const result = await generateValidatedScene({
    apiKey: 'test-key-not-sent',
    prompt: 'A tiny labeled test scene',
    registry,
    traceId: 'test-trace',
    generate,
  });
  assert.equal(calls.length, 2);
  assert.equal(calls[1].validationFeedback, null);
  assert.equal(result.agent.generationAttempts, 2);
  assert.equal(result.agent.usage.totalTokens, 19);
  assert.match(result.agent.warnings[0], /incomplete or unreadable/);
});

test('retries a throttled provider response within the same bounded cap', async () => {
  const registry = await loadRegistry();
  let calls = 0;
  const throttled = new Error('provider throttled');
  throttled.code = 'XAI_429';
  const result = await generateValidatedScene({
    apiKey: 'test-key-not-sent',
    prompt: 'A tiny labeled test scene',
    registry,
    traceId: 'test-trace',
    generate: async () => {
      calls += 1;
      if (calls === 1) throw throttled;
      return agentResult(VALID_SOURCE, 10);
    },
  });
  assert.equal(calls, 2);
  assert.equal(result.agent.generationAttempts, 2);
  assert.equal(result.agent.usage, null);
  assert.match(result.agent.warnings[0], /incomplete or unreadable/);
});
