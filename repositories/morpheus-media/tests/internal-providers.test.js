import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { internalRoutes } from '../src/core/internal.js';
import { mediaTools } from '../src/core/tools/media.js';

// Story Atom's list_media_providers is served by GET /internal/providers (story-atom service/sdk/bridge.mjs mediaRead): a GET with the
// shared service token and the person's user id. It must say which provider jobs run on, exactly as this service's own tool does.
const CONNECTIONS = [{ provider: 'higgsfield', status: 'connected' }];
async function readProviders(accountProvider) {
  const app = express(); app.use(express.json());
  const owners = [];
  internalRoutes(app, { config: { serviceToken: 'private-test' }, storyAtom: { status: () => ({ state: 'connected' }) },
    repo: { ready: async () => true, accountProvider: async owner => { owners.push(owner); return accountProvider(); } },
    providers: { list: async () => ({ connections: CONNECTIONS }) } });
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.on('listening', r));
  try {
    const r = await fetch('http://127.0.0.1:' + server.address().port + '/internal/providers', { method: 'GET', redirect: 'error',
      headers: { authorization: 'Bearer private-test', 'x-user-id': 'user_owner', 'content-type': 'application/json' } });
    assert.equal(r.status, 200);
    return { body: await r.json(), owners };
  } finally { await new Promise(r => { server.close(r); server.closeAllConnections(); }); }
}
const toolData = async accountProvider => (await mediaTools.find(t => t.name === 'list_media_providers').run({ owner: 'user_owner',
  config: { homepage: 'https://home.test' }, repo: { accountProvider: async () => accountProvider() },
  providers: { list: async () => ({ connections: CONNECTIONS }), check: async () => ({ tools: [] }) } })).data;
const selectionOf = d => ({ selected_provider: d.selected_provider, selected_in_account: d.selected_in_account, selection_error: d.selection_error });

test('GET /internal/providers carries the account selection beside the unchanged connections, as list_media_providers does', async () => {
  const cases = [
    [() => 'higgsfield', { connections: CONNECTIONS, selected_provider: 'higgsfield', selected_in_account: true }],
    [() => 'wallet', { connections: CONNECTIONS, selected_provider: 'morpheus_wallet', selected_in_account: true }],
    [() => null, { connections: CONNECTIONS, selected_provider: 'morpheus_wallet', selected_in_account: false }],
    [() => { throw Error('prefs_unavailable'); }, { connections: CONNECTIONS, selected_provider: 'morpheus_wallet', selected_in_account: false, selection_error: 'prefs_unavailable' }],
  ];
  for (const [account, expected] of cases) {
    const { body, owners } = await readProviders(account);
    assert.deepEqual(body, expected);
    assert.deepEqual(owners, ['user_owner'], 'the selection is read for the person the call names');
    assert.deepEqual(selectionOf(body), selectionOf(await toolData(account)), 'the endpoint and the tool agree');
  }
});
