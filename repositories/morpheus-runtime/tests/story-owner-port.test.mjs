import test from 'node:test';
import assert from 'node:assert/strict';
import { createStoryOwnerPort, createRuntimeDispatcher, createMcpHost, startHttpServer } from '../src/hosts/index.mjs';

const auth = { ownerAuthId: '11111111-1111-4111-8111-111111111111', principalId: 'seat', projectId: 'p', role: 'orchestrator' };
const args = { ...auth, projectId: 'p', requestId: 'request', payload: { sourceId: 'source', proposalId: 'draft' } };
function fixture(flags = { STORY_ATOM_TWO_STEP_ENABLED: true }) {
  const calls = [];
  const application = {
    prepare: async ctx => { calls.push(['prepare', ctx]); return { proposalId: ctx.proposalId, status: 'completed', proposal: { status: 'completed' } }; },
    read: async ctx => { calls.push(['read', ctx]); return { proposalId: ctx.proposalId, status: 'completed', result: { coverage: { expected: 2, accepted: 2 } } }; },
    adopt: async ctx => { calls.push(['adopt', ctx]); return { proposalId: ctx.proposalId, timePointCount: 2 }; },
  };
  const store = { patchTimePoint: async ctx => { calls.push(['patch', ctx]); return { tpId: ctx.tpId, revision: 2 }; }, patchCard: async ctx => ctx };
  const port = createStoryOwnerPort({ application, store, resolvePolicyFlags: async () => flags,
    resolveWriteContext: async () => ({ expectedEpoch: 7, callerImpl: 'v2_primary', ownerAuthId: 'untrusted-host-owner' }) });
  return { calls, port };
}

test('owner port uses verified scope and literal host flags, with review separate from adoption', async () => {
  const { port, calls } = fixture(); const result = await port.comprehend(args);
  assert.equal(result.outcome, 'prepared'); assert.equal(result.data.comprehended, false); assert.equal(result.data.adoptionRequired, true);
  assert.deepEqual(calls.map(row => row[0]), ['prepare']); assert.equal(calls[0][1].expectedEpoch, 7);
  assert.equal(calls[0][1].ownerAuthId, auth.ownerAuthId);
  await port.readComprehension({ ...args, payload: { proposalId: 'draft' } });
  await port.adoptComprehension({ ...args, requestId: 'adopt', payload: { proposalId: 'draft' } });
  assert.deepEqual(calls.map(row => row[0]), ['prepare','read','adopt']);
  const disabled = fixture({ STORY_ATOM_TWO_STEP_ENABLED: 'true' });
  assert.equal((await disabled.port.comprehend(args)).error.code, 'story_two_step_disabled'); assert.equal(disabled.calls.length, 0);
});

test('closed payload rejects source text, client flags, pool sizes and owner authority before owner work', async () => {
  const { port, calls } = fixture();
  for (const extra of [{ sourceText: 'bypass' }, { policyFlags: { STORY_ATOM_TWO_STEP_ENABLED: true } }, { poolSize: 1 }, { ownerAuthId: 'other' }]) {
    assert.equal((await port.comprehend({ ...args, payload: { ...args.payload, ...extra } })).error.code, 'invalid_story_payload');
  }
  assert.equal(calls.length, 0);
});

test('public MCP exposes precise payloads and routes prepare/read/adopt with request scope and replay', async () => {
  const { port, calls } = fixture();
  const dispatcher = createRuntimeDispatcher({ v2Ports: { story: port } });
  const mcp = createMcpHost({ dispatcher, authContext: auth });
  const schema = mcp.listTools().find(row => row.name === 'story.comprehend').inputSchema.properties.payload;
  assert.deepEqual(schema.required, ['sourceId','proposalId']); assert.equal(schema.additionalProperties, false);
  const call = async (name, payload, requestId) => (await mcp.handleRpcMessage({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: { projectId: 'p', requestId, payload } } })).result.structuredContent;
  const prepared = await call('story.comprehend', args.payload, 'prepare');
  assert.equal(prepared.outcome, 'prepared'); assert.equal(calls[0][1].requestId, 'prepare');
  assert.equal((await call('story.comprehend', args.payload, 'prepare')).outcome, 'unchanged');
  assert.equal((await call('story.readComprehension', { proposalId: 'draft' }, 'read')).data.status, 'completed');
  assert.equal((await call('story.adoptComprehension', { proposalId: 'draft' }, 'adopt')).outcome, 'applied');
  assert.deepEqual(calls.map(row => row[0]), ['prepare','read','adopt']);
});

test('public MCP TP patch preserves concurrency envelope and requires observed revision', async () => {
  const { port, calls } = fixture();
  const mcp = createMcpHost({ dispatcher: createRuntimeDispatcher({ v2Ports: { story: port } }), authContext: auth });
  const request = { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'story.patchTimePoint', arguments: { projectId: 'p', requestId: 'patch', expectedRevision: 1,
    payload: { sourceId: 'source', tpId: 'tp_0001', patch: { duration_seconds: 2.5, duration_source: 'user_edit' } } } } };
  assert.equal((await mcp.handleRpcMessage(request)).result.structuredContent.outcome, 'applied');
  assert.equal(calls[0][1].expectedRevision, 1); assert.equal(calls[0][1].requestId, 'patch');
  const missing = await port.patchTimePoint({ ...args, payload: request.params.arguments.payload });
  assert.equal(missing.error.code, 'story_revision_required');
});

test('uncomposed public story operations fail honestly without synthetic graph', async () => {
  const dispatcher = createRuntimeDispatcher();
  const result = await dispatcher.dispatch({ contract: 'runtime.command/1', contractVersion: '1.0.0', operation: 'story.comprehend', projectId: 'p', requestId: 'missing', payload: args.payload }, auth);
  assert.equal(result.outcome, 'blocked'); assert.equal(result.error.code, 'story_port_not_configured'); assert.equal(result.data, null);
});

test('HTTP without a verifier rejects asserted owner headers and an arbitrary bearer', async () => {
  const server = await startHttpServer({ dispatcher: createRuntimeDispatcher() });
  try {
    const response = await fetch(server.baseUrl + '/v1/projects/p/commands', {
      method: 'POST', headers: { 'content-type': 'application/json', 'x-morpheus-owner-auth-id': auth.ownerAuthId, authorization: 'Bearer unsigned-test' },
      body: JSON.stringify({ contract: 'runtime.command/1', contractVersion: '1.0.0', projectId: 'p', requestId: 'unauth', operation: 'runtime.capabilities', payload: {} }),
    });
    assert.equal(response.status, 401); assert.equal((await response.json()).error.code, 'unauthenticated');
  } finally { await server.close(); }
});

test('domain read ports receive verified identity context and requested asset identity', async () => {
  const calls = [];
  const v2Ports = {
    story: { getState: async scope => { calls.push(scope); return { lexicon: [] }; } },
    spatial: {
      getState: async scope => { calls.push(scope); return { scenes: [] }; },
      getMedia: async scope => { calls.push(scope); return { assetId: scope.assetId, evidenceScope: 'metadata_only' }; },
    },
  };
  const dispatcher = createRuntimeDispatcher({ v2Ports });
  const server = await startHttpServer({ dispatcher, authenticateRequest: req => req.headers.authorization === 'Bearer read-fixture' ? auth : null });
  try {
    for (const path of ['story', 'spatial/state', 'spatial/media/asset_1']) {
      const response = await fetch(server.baseUrl + '/v2/projects/p/' + path, { headers: { authorization: 'Bearer read-fixture', 'x-morpheus-owner-auth-id': 'forged-owner' } });
      assert.equal(response.status, 200);
    }
    assert.equal(calls.length, 3);
    assert.ok(calls.every(scope => scope.context.ownerAuthId === auth.ownerAuthId && scope.context.principalId === 'seat' && scope.context.projectId === 'p'));
    assert.equal(calls[0].ownerAuthId, auth.ownerAuthId); assert.equal(calls[2].assetId, 'asset_1');
  } finally { await server.close(); }
});
