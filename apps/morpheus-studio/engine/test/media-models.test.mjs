// listModels input validation and read-only behaviour, with a fake runtime (no network, no engine, no spend).
import test from 'node:test';
import assert from 'node:assert/strict';
import { listModels } from '../media.mjs';

const calls = [];
const rt = (tools = ['models_explore', 'generate_image']) => ({
  local: { repo: { provider: async () => null } },
  mwLocal: {
    providerById: id => ({ higgsfield: { id: 'higgsfield' }, runway: { id: 'runway' }, other: { id: 'other' } })[id] || null,
    providers: {
      list: async () => ({ connections: [] }), token: async () => 't', exchange: async () => ({}),
      session: async (_p, _o, op) => op({
        tools: async () => tools.map(name => ({ name, inputSchema: { type: 'object' } })),
        call: async (name, args) => { calls.push([name, args]); return { content: [{ type: 'text', text: '{"models":["a"]}' }] }; },
      }),
    },
  },
});

test('listModels: unknown, hidden and catalog-less providers are refused', async () => {
  for (const [id, msg] of [['nope', 'NO_SUCH_PROVIDER'], ['runway', 'NO_SUCH_PROVIDER'], ['other', 'NO_MODEL_CATALOG']])
    await assert.rejects(listModels(rt(), id), e => e.message === msg && e.status === 404);
});
test('listModels: missing catalog tool is a 404, and only models_explore {action:list} is ever called', async () => {
  await assert.rejects(listModels(rt(['generate_image']), 'higgsfield'), e => e.message === 'provider_tool_not_found');
  const r = await listModels(rt(), 'higgsfield');
  assert.deepEqual(calls, [['models_explore', { action: 'list' }]]);
  assert.deepEqual(r.models, { models: ['a'] });
});
