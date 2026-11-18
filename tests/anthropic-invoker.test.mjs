import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createAnthropicStoryInvoker, createStoryComprehensionApplication,
  buildStep1CacheRequest, buildCombinedWarmupRequest, TWO_STEP_WIRE_FORMAT,
} from '../src/v2-comprehension/index.mjs';

const entry = () => ({ stage: 'lexicon', projectId: 'p', ownerAuthId: 'owner', sourceId: 'source', proposalId: 'draft',
  request: buildStep1CacheRequest({ sourceId: 'source', markedText: '[tp_0001] A lamp.', totalTps: 1 }) });
const synthetic = 'synthetic-test-value-never-a-live-key';
const http = (payload, status = 200) => ({ ok: status === 200, status, headers: { get: () => 'request-test' }, text: async () => JSON.stringify(payload) });

test('transport checks admission before connection and sends exact native cache request with measured usage', async () => {
  const order = []; let sent;
  const usage = { input_tokens: 7, output_tokens: 3, cache_creation_input_tokens: 100, cache_read_input_tokens: 50 };
  const invoke = createAnthropicStoryInvoker({
    authorizeRequest: async (scope) => { order.push('admit'); assert.equal(scope.projectId, 'p'); assert.equal(scope.effort, 'medium'); return { allowed: true, receiptId: 'permit' }; },
    getApiKey: async () => { order.push('key'); return synthetic; },
    fetchImpl: async (url, options) => { order.push('http'); sent = JSON.parse(options.body); assert.equal(url, 'https://api.anthropic.com/v1/messages'); assert.equal(options.headers['x-api-key'], synthetic); return http({ model: 'claude-opus-5-5', id: 'msg_test', stop_reason: 'end_turn', content: [{ type: 'text', text: '{"phase":"lexicon","entities":[]}' }], usage }); },
  });
  const result = await invoke(entry());
  assert.deepEqual(order, ['admit', 'key', 'http']);
  assert.equal(sent.model, 'claude-opus-5-5'); assert.equal(sent.cache_breakpoints, undefined);
  assert.deepEqual(sent.messages[0].content[0].cache_control, { type: 'ephemeral' });
  assert.deepEqual(result.receipt.usage, usage); assert.equal(result.receipt.billingState, 'provider_usage_returned');
  assert.equal(result.parsed.phase, 'lexicon'); assert.ok(!JSON.stringify(result).includes(synthetic));
});

test('denied admission and invalid request perform zero key reads and HTTP effects', async () => {
  let effects = 0;
  const invoke = createAnthropicStoryInvoker({ authorizeRequest: async () => ({ allowed: false }), getApiKey: async () => { effects++; return synthetic; }, fetchImpl: async () => { effects++; } });
  await assert.rejects(() => invoke(entry()), { code: 'story_provider_effect_denied' });
  await assert.rejects(() => invoke({ ...entry(), request: { ...entry().request, model: 'other' } }), { code: 'invalid_story_provider_request' });
  assert.equal(effects, 0);
});

test('transport uncertainty has unknown billing and never retries', async () => {
  let calls = 0;
  const invoke = createAnthropicStoryInvoker({ authorizeRequest: async () => ({ allowed: true }), getApiKey: async () => synthetic, fetchImpl: async () => { calls++; throw new Error(synthetic); } });
  const result = await invoke(entry());
  assert.equal(calls, 1); assert.equal(result.parsed, null); assert.equal(result.raw, null);
  assert.equal(result.receipt.billingState, 'unknown_transport_outcome'); assert.equal(result.receipt.usage, null);
  assert.ok(!JSON.stringify(result).includes(synthetic));
});

test('malformed success and rejected HTTP preserve raw evidence without fabricated usage or secret leakage', async () => {
  const invoke = createAnthropicStoryInvoker({ authorizeRequest: async () => ({ allowed: true }), getApiKey: async () => synthetic,
    fetchImpl: async () => http({ error: { type: 'invalid_request_error', message: synthetic } }, 400) });
  const rejected = await invoke(entry());
  assert.equal(rejected.stop_reason, 'http_error'); assert.equal(rejected.receipt.http_status, 400);
  assert.equal(rejected.parsed, null); assert.ok(!JSON.stringify(rejected).includes(synthetic));
  const malformed = createAnthropicStoryInvoker({ authorizeRequest: async () => ({ allowed: true }), getApiKey: async () => synthetic,
    fetchImpl: async () => http({ stop_reason: 'end_turn', content: [{ type: 'text', text: 'unfinished {' }] }) });
  const result = await malformed(entry());
  assert.equal(result.raw, 'unfinished {'); assert.equal(result.parsed, null); assert.equal(result.receipt.billingState, 'unknown_usage_missing');
});

test('warmup uses worker effort because changing effort invalidates the message cache', () => {
  const frozenBundle = { combinedPrefixDigest: 'digest', lexicon: { entities: [], knownFacts: [] }, personaLinks: [] };
  assert.equal(buildCombinedWarmupRequest({ sourceId: 'source', markedText: 'text', frozenBundle }).output_config.effort, 'low');
});

test('owner application applies host-only pool limits and persists raw attempts before explicit adoption', async () => {
  const saved = []; const provider = []; let adopted = false;
  const store = {
    beginComprehensionProposal: async () => ({ created: true, assetId: 'source-asset', sourceSha256: null, existingEntityIdsByCanonical: {} }),
    recordComprehensionAttempt: async ({ entry }) => saved.push(entry),
    finishComprehensionProposal: async ({ proposal }) => ({ status: proposal.status, proposal }),
    adoptComprehensionProposal: async () => { adopted = true; }, getComprehensionProposal: async () => null,
  };
  const app = createStoryComprehensionApplication({ store, poolSize: 1, maxParallel: 2,
    readSource: async () => 'Bea held the brass lantern in the hall. She heard the bell and looked toward the outer gate. Tom crossed the courtyard and called to her. Bea waited beside the gate while Tom fetched a key.',
    invokeModel: async (args) => {
      provider.push(args); assert.ok(saved.some(row => row.outcome === 'started' && row.sequence === provider.length));
      const parsed = args.stage === 'lexicon' ? { phase: 'lexicon', entities: [{ name: 'Bea', slug: 'bea', cls: 'character' }] }
        : args.stage === 'cache_ready' ? { phase: 'cache_ready', ready: true }
          : { phase: 'time_graph', wire_format: TWO_STEP_WIRE_FORMAT, tps: args.pool.coreTpIds.map(id => ({ tp: Number(id.slice(3)), d: 2, p: ['e1'] })) };
      return { parsed, raw: JSON.stringify(parsed), stop_reason: 'end_turn' };
    },
  });
  const result = await app.prepare({ projectId: 'p', ownerAuthId: 'owner', sourceId: 'source', proposalId: 'draft', policyFlags: { STORY_ATOM_TWO_STEP_ENABLED: true }, poolSize: 50 });
  assert.equal(result.status, 'completed'); assert.equal(adopted, false);
  const pools = provider.filter(row => row.stage === 'time_graph');
  assert.ok(pools.length > 1); assert.ok(pools.every(row => row.pool.coreTpIds.length === 1));
  assert.ok(pools.every(row => row.request.output_config.effort === provider[1].request.output_config.effort));
  assert.equal(saved.filter(row => row.responseScope === 'raw').length, provider.length);
  assert.ok(result.proposal.attempts.every(row => !Object.hasOwn(row, 'response')));
});
