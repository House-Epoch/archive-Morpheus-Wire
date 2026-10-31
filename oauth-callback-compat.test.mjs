import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { mountOAuthGateway } from './oauth-gateway.mjs';

test('registers both ChatGPT callback formats and Claude while refusing unrelated redirect URLs', async t => {
  const app = express();
  const registered = [];
  mountOAuthGateway(app, { env: {}, personFor: async () => null,
    supabase: { rpc: async (_name, { action, p }) => {
      assert.equal(action, 'register');
      registered.push(p);
      return { data: {} };
    } },
  });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const post = uri => fetch(`http://127.0.0.1:${server.address().port}/oauth/register`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ client_name: 'Host', redirect_uris: [uri], token_endpoint_auth_method: 'none' }),
  });
  for (const uri of ['https://chatgpt.com/connector_platform_oauth_redirect',
    'https://chatgpt.com/connector/oauth/connection-id_123', 'https://claude.ai/api/mcp/auth_callback']) {
    const response = await post(uri);
    assert.equal(response.status, 201, uri);
    assert.deepEqual((await response.json()).redirect_uris, [uri]);
    assert.deepEqual(registered.at(-1).redirect_uris, [uri]);
  }
  const count = registered.length;
  for (const uri of ['https://chatgpt.com.evil.test/connector/oauth/id',
    'https://chatgpt.com@evil.test/connector/oauth/id', 'http://chatgpt.com/connector/oauth/id',
    'https://chatgpt.com/connector/oauth/', 'https://chatgpt.com/connector/oauth/id/extra',
    'https://chatgpt.com/connector/oauth/id?next=https://evil.test',
    'https://chatgpt.com/connector/oauth/id#fragment', 'https://chatgpt.com/connector/oauth/id%2Fextra']) {
    const response = await post(uri);
    assert.equal(response.status, 400, uri);
    assert.deepEqual(await response.json(), { error: 'invalid_client_metadata' });
  }
  assert.equal(registered.length, count);
});
