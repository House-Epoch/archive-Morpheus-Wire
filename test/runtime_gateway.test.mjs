import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { randomBytes } from 'node:crypto';
import { pathToFileURL } from 'node:url';
import { createAuthenticationFixture } from './authentication_fixture.mjs';
import { createStorage } from '../service/storage.mjs';
import { createRuntimeAuthentication, createCredentialVerifier } from '../service/runtime_authentication.mjs';
import { createStoryToolService, STORY_TOOLS } from '../service/story_tools.mjs';
import { createStoryAtomServer } from '../service/server.mjs';
import { proofKeyChallenge } from '../service/authentication.mjs';
import { ROLE_REINFORCEMENT, WORKSPACE_REINFORCEMENT } from '../service/schema_mode.mjs';

const listen = server => new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve('http://127.0.0.1:' + server.address().port)));
const close = server => new Promise(resolve => server.close(resolve));
test('credential transport verifies remotely and keeps each Supabase key family in its documented headers', async () => {
  for (const secret of ['sb_secret_fixture', 'legacy_service_role_fixture']) {
    const calls = [];
    const client = createCredentialVerifier({ url: 'https://credential.example', secret, fetch: async (url, options) => {
      calls.push({ url: String(url), options });
      return Response.json(String(url).includes('/auth/v1/user') ? { id: 'credential_subject', email_confirmed_at: '2026-01-01' } : [{ id: 1 }]);
    } });
    assert.equal((await client.verifyCredential('user_session')).data.user.id, 'credential_subject');
    assert.equal(calls[0].url, 'https://credential.example/auth/v1/user');
    assert.equal(calls[0].options.headers.Authorization, 'Bearer user_session');
    assert.equal(calls[0].options.headers.apikey, secret);
    assert.equal(calls[0].options.redirect, 'error');
    assert.ok(await client.verifyTerms({ auth_subject: 'subject', terms_version: 'terms' }));
    assert.equal(calls[1].options.headers.Authorization, secret.startsWith('sb_secret_') ? undefined : 'Bearer ' + secret);
  }
});

test('actual gateway OAuth and both mounted connector resources enforce one authority and owner isolation', {
  skip: !process.env.MORPHEUS_APP_MODULE || !process.env.WEB_HOME_GATEWAY_MODULE ? 'Cross-repository paths are required.' : false,
}, async t => {
  const { createApp } = await import(pathToFileURL(process.env.MORPHEUS_APP_MODULE).href);
  const { createStoryAtomAuthenticator } = await import(new URL('../samo/story_atom_auth.js', pathToFileURL(process.env.MORPHEUS_APP_MODULE)));
  const { createMediaToolService } = await import(new URL('../samo/media_tools.js', pathToFileURL(process.env.MORPHEUS_APP_MODULE)));
  const { createPrivateMediaHandler } = await import(new URL('../server.js', pathToFileURL(process.env.MORPHEUS_APP_MODULE)));
  const { createOAuthGateway } = await import(pathToFileURL(process.env.WEB_HOME_GATEWAY_MODULE).href);
  const db = await createAuthenticationFixture(), servers = [];
  const homepage = 'https://home.integration.test', story = 'https://story.integration.test', media = 'https://media.integration.test';
  const serviceToken = randomBytes(32).toString('hex'), storage = createStorage({ rpc: db.rpc });
  const authentication = createRuntimeAuthentication({
    env: { PUBLIC_ORIGIN: story, HOMEPAGE_ORIGIN: homepage, MORPHEUS_CLOUD_ORIGIN: media, SERVICE_TOKEN: serviceToken },
    rpc: db.rpc, storage, verifyCredential: async token => token === 'credential_owner'
      ? { data: { user: { id: db.auth_subject, email_confirmed_at: '2026-01-01' } } } : { error: { message: 'unauthorized' } },
  });
  const observations = [];
  const storyServer = createStoryAtomServer({ authentication, observe: value => observations.push(value),
    toolService: createStoryToolService({ storage }) });
  const privateServer = createServer(authentication.privateHandler);
  servers.push(storyServer, privateServer);
  const storyBase = await listen(storyServer), privateBase = await listen(privateServer);
  const verifier = createStoryAtomAuthenticator({ internalUrl: privateBase, serviceToken, resource: media + '/mcp', allowLoopbackForTests: true });
  const mediaTools = createMediaToolService({ storage: { readRun: async args => {
    await storage.assertProjectOwner(args);
    return { run_id: args.run_id, project_id: args.project_id, workspace_id: args.workspace_id, manifest: { private: true }, jobs: [] };
  } } });
  const mediaPrivate = createServer(createPrivateMediaHandler({ authenticator: verifier, toolService: mediaTools }));
  servers.push(mediaPrivate); const mediaPrivateBase = await listen(mediaPrivate);
  const mediaServer = createApp({ env: { PUBLIC_ORIGIN: media, HOMEPAGE_ORIGIN: homepage, NODE_ENV: 'test' },
    service: { version: 'test' }, authenticator: verifier, toolService: mediaTools }).listen();
  await new Promise(resolve => mediaServer.listening ? resolve() : mediaServer.once('listening', resolve));
  servers.push(mediaServer); const mediaBase = 'http://127.0.0.1:' + mediaServer.address().port;
  const gateway = createOAuthGateway({ internalUrl: privateBase, homepageOrigin: homepage, serviceToken, allowLoopbackForTests: true });
  const gatewayServer = createServer(async (req, res) => { if (await gateway(req, res)) return; res.writeHead(404); res.end(); });
  servers.push(gatewayServer); const gatewayBase = await listen(gatewayServer);
  const http = async (base, path, { body, headers = {}, method = body ? 'POST' : 'GET' } = {}) => {
    const response = await fetch(base + path, { method, redirect: 'manual', headers: {
      ...(body ? { 'Content-Type': 'application/json' } : {}), ...headers,
    }, ...(body ? { body: typeof body === 'string' ? body : JSON.stringify(body) } : {}) });
    return { status: response.status, headers: response.headers, data: await response.json().catch(() => null) };
  };
  let issued, client;
  const mcp = (base, token, name, args) => http(base, '/mcp', { headers: { Authorization: 'Bearer ' + token, Accept: 'application/json, text/event-stream' },
    body: { jsonrpc: '2.0', id: 1, method: name ? 'tools/call' : 'tools/list', ...(name ? { params: { name, arguments: name === 'read_wave' ? { workspace_id: 'workspace_authentication', run_id: 'run_authentication', ...args } : args } } : {}) } });
  try {
    await t.test('resource metadata advertises the same gateway issuer and private probes are rejected', async () => {
      for (const base of [storyBase, mediaBase]) {
        const metadata = await http(base, '/.well-known/oauth-protected-resource');
        assert.equal(metadata.status, 200); assert.deepEqual(metadata.data.authorization_servers, [homepage]);
        assert.equal((await http(base, '/mcp', { body: { jsonrpc: '2.0', id: 1, method: 'tools/list' } })).status, 401);
        assert.equal((await http(base, '/oauth/token', { body: {} })).status, 404);
        assert.equal((await http(base, '/internal/authentication/project', { body: {} })).status, 404);
      }
      assert.equal((await http(privateBase, '/oauth/register', { body: {} })).status, 401);
      assert.equal((await http(gatewayBase, '/mcp', { body: {} })).status, 404);
      assert.equal((await http(gatewayBase, '/oauth/consent', { body: {}, headers: { Origin: 'https://attacker.test' } })).status, 403);
      assert.equal((await http(gatewayBase, '/.well-known/oauth-authorization-server')).data.issuer, homepage);
    });
    await t.test('gateway performs DCR, S256, request display, consent and form-encoded exchange', async () => {
      const redirect = 'https://chatgpt.com/connector_platform_oauth_redirect', verifier = randomBytes(32).toString('base64url');
      const registered = await http(gatewayBase, '/oauth/register', { body: { client_name: 'Gateway integration', redirect_uris: [redirect] } });
      assert.equal(registered.status, 201); client = registered.data.client_id;
      const started = await http(gatewayBase, '/oauth/authorize?' + new URLSearchParams({
        client_id: client, response_type: 'code', redirect_uri: redirect, code_challenge_method: 'S256', code_challenge: proofKeyChallenge(verifier), resource: media + '/mcp', state: 'preserved_state',
      }));
      assert.equal(started.status, 302);
      const request = new URLSearchParams(new URL(started.headers.get('location')).hash.slice('/connectors?'.length + 1)).get('request');
      const details = await http(gatewayBase, '/oauth/requests/' + request, { headers: { Authorization: 'Bearer credential_owner' } });
      assert.equal(details.status, 200); assert.equal(details.data.client_name, 'Gateway integration');
      const approved = await http(gatewayBase, '/oauth/consent', { headers: { Authorization: 'Bearer credential_owner', Origin: homepage }, body: { request, decision: 'allow' } });
      assert.equal(approved.status, 200);
      const callback = new URL(approved.data.redirect); assert.equal(callback.searchParams.get('iss'), homepage); assert.equal(callback.searchParams.get('state'), 'preserved_state');
      const result = await http(gatewayBase, '/oauth/token', { headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ grant_type: 'authorization_code', client_id: client, redirect_uri: redirect, code: callback.searchParams.get('code'), code_verifier: verifier, resource: story + '/mcp' }).toString() });
      assert.equal(result.status, 200); issued = result.data.access_token; assert.equal(result.data.expires_in, 900);
    });
    await t.test('same issued bearer reaches both actual resources; old tools and direct browser mutations are absent', async () => {
      const storyList = await mcp(storyBase, issued), mediaList = await mcp(mediaBase, issued);
      assert.equal(storyList.status, 200); assert.equal(mediaList.status, 200);
      assert.deepEqual(storyList.data.result.tools.map(tool => tool.name), STORY_TOOLS.map(tool => tool.name));
      assert.deepEqual(mediaList.data.result.tools.map(tool => tool.name), ['read_wave']);
      for (const path of ['/operations/waves/old/approve', '/portal/workspace/old', '/providers/connections'])
        assert.equal((await http(mediaBase, path, { body: {} })).status, 404);
      assert.equal((await http(storyBase, '/events')).status, 404);
      assert.equal((await http(storyBase, '/api/runs')).status, 404);
    });
    await t.test('each tool call uses the token owner and refuses cross-owner access or forged identity', async () => {
      for (const [base, name] of [[storyBase, 'story_atom_find'], [mediaBase, 'read_wave']]) {
        const own = await mcp(base, issued, name, { project_id: db.project_id }); assert.equal(own.status, 200); assert.ok(!own.data.result.isError);
        const other = await mcp(base, issued, name, { project_id: db.other_project_id }); assert.ok(other.data.result.isError);
        const forged = await mcp(base, issued, name, { project_id: db.other_project_id, owner_user_id: db.other_owner_user_id });
        assert.ok(forged.status === 400 || forged.data.result.isError);
      }
      assert.ok(!JSON.stringify(observations).includes(issued));
      assert.ok(observations.every(row => row.owner_user_id === db.owner_user_id));
    });
    await t.test('private media endpoints require service identity and exact SA ownership; absent execution fails closed', async () => {
      const body = { owner_user_id: db.owner_user_id, project_id: db.project_id, workspace_id: 'workspace_authentication', run_id: 'run_authentication' };
      assert.equal((await http(mediaPrivateBase, '/internal/media/read', { body })).status, 401);
      const headers = { 'x-story-atom-service-token': serviceToken };
      assert.equal((await http(mediaPrivateBase, '/internal/media/read', { body, headers })).status, 200);
      assert.equal((await http(mediaPrivateBase, '/internal/media/read', { body: { ...body, owner_user_id: db.other_owner_user_id }, headers })).status, 404);
      assert.equal((await http(mediaPrivateBase, '/internal/media/approve', { body: { ...body, manifest_hash: 'fixture', manifest_version: 1, approval_id: 'approval_fixture' }, headers })).status, 503);
    });
    await t.test('gateway revocation invalidates both resources immediately', async () => {
      assert.equal((await http(gatewayBase, '/oauth/revoke', { body: { client_id: client, token: issued } })).status, 200);
      assert.equal((await mcp(storyBase, issued)).status, 401); assert.equal((await mcp(mediaBase, issued)).status, 401);
    });
  } finally { await Promise.all(servers.map(close)); await db.close(); }
});

test('HTTP adapters preserve host detection and reinforce success, unknown, scope and service-error results', {
  skip: !process.env.MORPHEUS_APP_MODULE ? 'Morpheus module path is required.' : false,
}, async () => {
  const { createApp } = await import(pathToFileURL(process.env.MORPHEUS_APP_MODULE).href);
  const frozen = await import(new URL('../samo/response_reinforcement.js', pathToFileURL(process.env.MORPHEUS_APP_MODULE)));
  assert.equal(frozen.ROLE_REINFORCEMENT, ROLE_REINFORCEMENT);
  assert.equal(frozen.WORKSPACE_REINFORCEMENT, WORKSPACE_REINFORCEMENT);
  const identity = { owner_user_id: 'user_profile', client_id: 'oauth_client_profile', scopes: ['projects:read', 'projects:write'] };
  for (const connector of ['story_atom', 'morpheus_wire']) {
    const seen = [], observations = [];
    const toolService = {
      tools: [
        { name: 'story_atom_start', description: 'Source adapter probe', inputSchema: { type: 'object' }, requiredScopes: ['projects:write'] },
        { name: 'read_wave', description: 'Scope probe', inputSchema: { type: 'object' }, requiredScopes: ['media:read'] },
      ],
      call: async (_name, args, context) => {
        seen.push(context);
        if (args.fail) throw Error('private_source_text_and_bearer_must_not_escape');
        return { run_id: 'run_profile', status: 'preparing' };
      },
      resources: {
        list: async context => { seen.push(context); return { resources: [] }; },
        read: async (uri, context) => { seen.push(context); return { contents: [{ uri, mimeType: 'text/html', text: '<p>Profile probe</p>' }] }; },
      },
    };
    const server = connector === 'story_atom'
      ? createStoryAtomServer({ authentication: { publicOrigin: 'https://story.profile.test', authenticate: async () => identity }, toolService, observe: row => observations.push(row) })
      : createApp({ env: { PUBLIC_ORIGIN: 'https://media.profile.test', HOMEPAGE_ORIGIN: 'https://home.profile.test', NODE_ENV: 'test' },
        service: { version: 'test' }, authenticator: { authenticate: async () => identity }, toolService, observe: row => observations.push(row) });
    const listener = connector === 'story_atom' ? server : createServer(server);
    const base = await listen(listener);
    const call = async (method, params, userAgent = 'Claude') => {
      const response = await fetch(base + '/mcp', { method: 'POST', headers: {
        Authorization: 'Bearer private_test_bearer', Accept: 'application/json, text/event-stream', 'Content-Type': 'application/json', 'User-Agent': userAgent,
      }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }) });
      assert.equal(response.status, 200); return (await response.json()).result;
    };
    const assertReinforced = result => {
      const text = result.content.filter(item => item.type === 'text').map(item => item.text).join('\n');
      assert.ok(text.includes(ROLE_REINFORCEMENT)); assert.ok(text.includes(WORKSPACE_REINFORCEMENT));
      assert.ok(!text.includes('private_source_text_and_bearer_must_not_escape'));
      assert.ok(!text.includes('private_test_bearer'));
    };
    try {
      assertReinforced(await call('tools/call', { name: 'story_atom_start', arguments: {} }, 'Gemini'));
      assert.equal(seen.at(-1).agent, 'gemini'); assert.deepEqual(seen.at(-1).profile.signals, ['user_agent']);
      await call('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'ChatGPT', version: 'test' } });
      assertReinforced(await call('tools/call', { name: 'story_atom_start', arguments: {} }));
      assert.equal(seen.at(-1).profile.host, 'chatgpt'); assert.equal(seen.at(-1).profile.tier, 1);
      assert.equal(seen.at(-1).profile.surface, 'inline_app'); assert.equal(seen.at(-1).agent, 'chatgpt');
      assert.deepEqual(seen.at(-1).profile.signals, ['initialize']); assert.equal(seen.at(-1).project_id, undefined);
      await call('resources/list', {}); assert.equal(seen.at(-1).profile.host, 'chatgpt');
      await call('resources/read', { uri: 'ui://storyhouse/profile_test@1' }); assert.equal(seen.at(-1).profile.host, 'chatgpt');
      for (const params of [
        { name: 'unknown_tool', arguments: {} },
        { name: 'read_wave', arguments: {} },
        { name: 'story_atom_start', arguments: { fail: true } },
        { name: 'story_atom_start', arguments: { owner_user_id: 'user_other' } },
      ]) { const result = await call('tools/call', params); assert.equal(result.isError, true); assertReinforced(result); }
      await call('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'Codex CLI', version: 'test' } });
      await call('tools/call', { name: 'story_atom_start', arguments: {} });
      assert.equal(seen.at(-1).profile.host, 'cli'); assert.equal(seen.at(-1).profile.tier, 3);
      assert.ok(observations.every(row => row.host && row.tier));
      assert.ok(!JSON.stringify(observations).includes('private_test_bearer'));
      assert.ok(!JSON.stringify(observations).includes('private_source_text_and_bearer_must_not_escape'));
    } finally { await close(listener); }
  }
});
