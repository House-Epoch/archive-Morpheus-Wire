import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { loadConfig } from '../src/core/config.js';
import { oauthRoutes } from '../src/core/oauth.js';

const service = { role: 'mcp', name: 'test-sdk', defaultOrigin: 'https://sdk.example.test', sharedToken: true };
test('shared OAuth advertises and hands off to its canonical issuer while retaining browser origins', async t => {
  const config = loadConfig({ HOMEPAGE_ORIGIN: 'https://app.example.test', OAUTH_ISSUER: 'https://example.test' }, service);
  assert.equal(config.homepage, 'https://app.example.test');
  assert.ok(config.browserOrigins.has('https://app.example.test'));
  const app = express();
  oauthRoutes(app, {}, config);
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const origin = `http://127.0.0.1:${server.address().port}`;
  for (const path of ['/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp']) {
    const metadata = await (await fetch(origin + path)).json();
    assert.deepEqual(metadata.authorization_servers, ['https://example.test']);
    assert.equal(metadata.resource, 'https://sdk.example.test/mcp');
  }
  const discovery = await fetch(origin + '/.well-known/oauth-authorization-server', { redirect: 'manual' });
  assert.equal(discovery.headers.get('location'), 'https://example.test/.well-known/oauth-authorization-server');
  const authorize = await fetch(origin + '/oauth/authorize?state=preserved', { redirect: 'manual' });
  assert.equal(authorize.headers.get('location'), 'https://example.test/oauth/authorize?state=preserved');
  assert.throws(() => loadConfig({ OAUTH_ISSUER: 'http://example.test' }, service));
});

test('standalone OAuth uses its own issuer even with a separate homepage', () => {
  const app = express();
  const config = loadConfig({ HOMEPAGE_ORIGIN: 'https://app.example.test' }, { ...service, sharedToken: false });
  const result = oauthRoutes(app, {}, config);
  assert.deepEqual(result.protectedResource.authorization_servers, [result.authServer.issuer]);
});
