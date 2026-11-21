import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fixture, media, users, PROJECT } from './helpers.js';
import { makeRepo, mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { DOWN_FLAG_AFTER_MS, serviceTokenMatches, storyAtom } from '../src/core/story-atom.js';
import { loadConfig } from '../src/core/config.js';

const held = async db => (await db.query('select kind,payload,delivered_at from public.mwcp_outbox order by outbox_id')).rows;

test('the shared service token: constant-time match, at least 32 characters, read from the environment only', () => {
  assert.equal(serviceTokenMatches('a'.repeat(40), 'a'.repeat(40)), true);
  assert.equal(serviceTokenMatches('a'.repeat(40), 'b'.repeat(40)), false);
  assert.equal(serviceTokenMatches(undefined, 'a'.repeat(40)), false);
  assert.equal(serviceTokenMatches('a'.repeat(40), null), false);
  const base = { PUBLIC_ORIGIN: 'https://plugin.test' };
  assert.equal(loadConfig(base, mcpService).serviceToken, null);
  assert.throws(() => loadConfig({ ...base, SERVICE_TOKEN: 'short' }, mcpService), /at least 32/);
  assert.equal(loadConfig({ ...base, SERVICE_TOKEN: 'x'.repeat(32), SA_INTERNAL_URL: 'http://storyatom.railway.internal:8080/' }, mcpService).storyAtomUrl, 'http://storyatom.railway.internal:8080');
  assert.throws(() => loadConfig({ ...base, SA_INTERNAL_URL: 'http://user:pw@storyatom.railway.internal' }, mcpService), /SA_INTERNAL_URL/);
  // Never hardcoded: no source file carries a service token value or reads one from anywhere but process env.
  const files = [];
  const walk = dir => { for (const f of readdirSync(dir)) { const p = join(dir, f); statSync(p).isDirectory() ? walk(p) : p.endsWith('.js') && files.push(p); } };
  walk('src');
  for (const f of files) {
    const text = readFileSync(f, 'utf8');
    assert.ok(!/SERVICE_TOKEN\s*[:=]\s*['"`]/.test(text), f + ' hardcodes SERVICE_TOKEN');
  }
});

test('MW → SA handoffs carry the service token and the person\'s id; while Story Atom is down they are held, then delivered in order', async t => {
  const db = await fixture(); t.after(() => db.close());
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const repo = makeRepo(db);
  let clock = Date.parse('2026-10-19T12:00:00Z');
  const link = storyAtom({ url: sa.url, serviceToken: sa.token, repo, now: () => clock });
  // Delivered now.
  assert.deepEqual(await link.raiseFlag(users[0], { project_id: PROJECT, kind: 'provider_failure', node: 'character_julie', message: 'failed' }), { delivered: true, held: false });
  assert.deepEqual(sa.state.flags.map(f => [f.user, f.project_id, f.source, f.kind, f.node]), [[users[0], PROJECT, 'system', 'provider_failure', 'character_julie']]);
  assert.equal(link.status().state, 'connected');
  // Story Atom goes down: the call that finds out marks it, and every handoff is held instead of lost.
  sa.down();
  const linkPayload = { project_id: PROJECT, link_id: 'link_' + 'a'.repeat(32), node: 'time_point_0001', media_id: 'media_' + 'b'.repeat(32), role: 'clip', workspace_id: 'workspace_trailer', time_point: 'time_point_0001', rebase: false };
  assert.deepEqual(await link.linkMedia(users[0], linkPayload), { delivered: false, held: true });
  assert.deepEqual(await link.frameFlag(users[0], { project_id: PROJECT, workspace_id: 'workspace_trailer', time_point: 'time_point_0002', value: 'keep' }), { delivered: false, held: true });
  assert.equal(link.isDown(), true); assert.equal(link.status().state, 'reconnecting');
  await assert.rejects(link.requiredMedia(users[0], PROJECT, 'workspace_trailer'), /story_atom_unavailable/);
  // Under a minute: no outage flag yet. Past a minute: one per affected project, once.
  assert.equal(await link.noteOutage(users[0], PROJECT), false);
  clock += DOWN_FLAG_AFTER_MS + 1;
  assert.equal(await link.noteOutage(users[0], PROJECT), true);
  assert.equal(await link.noteOutage(users[0], PROJECT), false);
  assert.deepEqual((await held(db)).map(r => [r.kind, r.delivered_at]), [['link_media', null], ['frame_flag', null], ['raise_flag', null]]);
  assert.equal((await held(db))[2].payload.kind, 'story_atom_unreachable');
  // Back: the probe sees it, the held handoffs go out in order, nothing is left.
  sa.up();
  assert.equal(await link.probe(), true);
  const flushed = await link.flush();
  assert.equal(flushed.delivered, 3);
  assert.deepEqual(sa.state.links.map(l => [l.node, l.media_id, l.role, l.workspace_id, l.time_point, l.rebase, l.user]), [['time_point_0001', linkPayload.media_id, 'clip', 'workspace_trailer', 'time_point_0001', false, users[0]]]);
  assert.deepEqual(sa.state.frames.map(f => [f.time_point, f.value]), [['time_point_0002', 'keep']]);
  assert.deepEqual(sa.state.flags.map(f => f.kind), ['provider_failure', 'story_atom_unreachable']);
  assert.ok((await held(db)).every(r => r.delivered_at));
  assert.equal(link.status().state, 'connected');
});

test('Story Atom verifies the one shared token; MCP calls use it and the person it names', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const token = 'storyatom_issued.token-0123456789abcdef';
  sa.state.tokens.set(token, { user_id: users[1], scopes: ['projects:read', 'media:read', 'not_a_scope'] });
  const profile = await s.call('get_profile', {}, { auth: token });
  assert.match(profile.content[0].text, /scopes/);
  assert.ok(sa.state.calls.some(c => c.path === '/internal/verify_token' && c.body.token === token && c.user === null));
  // Its scopes are honoured: read-only here, so no write tool is offered or runs.
  const tools = (await s.rpc('tools/list', {}, { auth: token })).body.result.tools.map(t => t.name);
  assert.ok(tools.includes('list_media')); assert.ok(!tools.includes('link_node_media'));
  const denied = await s.call('raise_flag', { project_id: PROJECT, kind: 'test', message: 'x' }, { auth: token });
  assert.equal(denied.isError, true);
  // Not issued by Story Atom: refused with the sign-in challenge. The local OAuth token is not accepted either.
  assert.equal((await s.rpc('tools/list', {}, { auth: 'not-issued-token-0000000000000000' })).status, 401);
  assert.equal((await s.rpc('tools/list', {}, { auth: s.token })).status, 401);
});

test('SA → MW internal routes: service token and user id required; no route without SERVICE_TOKEN configured', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const post = (path, headers, body = {}) => fetch(s.url + path, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) });
  assert.equal((await post('/internal/rebase_choices', {})).status, 401);
  assert.equal((await post('/internal/rebase_choices', { authorization: 'Bearer ' + 'z'.repeat(45), 'x-user-id': users[0] })).status, 401);
  assert.equal((await post('/internal/rebase_choices', { authorization: 'Bearer ' + sa.token })).status, 400);
  assert.equal((await post('/internal/rebase_choices', { authorization: 'Bearer ' + sa.token, 'x-user-id': users[0] }, { project_id: 'Bad Id' })).status, 400);
  const health = await fetch(s.url + '/internal/health', { headers: { authorization: 'Bearer ' + sa.token } });
  assert.equal(health.status, 200); assert.equal((await health.json()).story_atom.state, 'connected');
  const plain = await stack(); t.after(plain.close);
  assert.equal((await fetch(plain.url + '/internal/health', { headers: { authorization: 'Bearer ' + sa.token } })).status, 404);
});

// Story Atom owns users (12 DEPLOYMENT v0.2): a user id is user_<name>, never a uuid, in the header, the shared token
// answer, the homepage session and every owner column.
test('user ids are Story Atom user_<name> strings everywhere; a uuid user is refused', async t => {
  const UUID_USER = '11111111-1111-4111-8111-111111111111';
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const post = (headers, body) => fetch(s.url + '/internal/rebase_choices', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, ...headers }, body: JSON.stringify(body) });
  const body = sa.press(users[0], 'rebase', { project_id: PROJECT, workspace_id: 'workspace_trailer', base_version: 1, rebase: [{ node: 'character_julie', choice: 'edit_only' }] });
  assert.equal((await post({ 'x-user-id': UUID_USER }, body)).status, 400);
  assert.equal((await post({ 'x-user-id': 'User_Julie' }, body)).status, 400);
  assert.equal((await post({ 'x-user-id': users[0] }, body)).status, 200);
  // A token Story Atom answers with a uuid user is not a Story Atom user: refused.
  sa.state.tokens.set('uuid_user.token-0123456789abcdef', { user_id: UUID_USER });
  assert.equal((await s.rpc('tools/list', {}, { auth: 'uuid_user.token-0123456789abcdef' })).status, 401);
  // The homepage session is the same shared token, resolved by Story Atom to the same user.
  sa.state.tokens.set('homepage_session.token-0123456789abcdef', { user_id: users[0] });
  const portal = await fetch(s.url + '/portal/workspace/' + PROJECT, { headers: { origin: 'https://home.test', authorization: 'Bearer homepage_session.token-0123456789abcdef' } });
  assert.equal(portal.status, 200);
  assert.ok(sa.state.calls.some(c => c.path === '/internal/verify_token' && c.body.token === 'homepage_session.token-0123456789abcdef'));
  // SQL: every owner column takes only a Story Atom user id.
  await assert.rejects(media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'a.png', mime_type: 'image/png', size: 10, idempotency_key: 'reserve-uuid-0001' }, UUID_USER), /mwcp_valid_user|check constraint/);
  const columns = (await s.db.query("select table_name from information_schema.columns where table_schema='public' and table_name like 'mwcp\_%' and column_name='owner_user_id' and data_type<>'text'")).rows;
  assert.deepEqual(columns, []);
});

test('the health probe needs an authenticated ok: a 401 or 404 keeps the outage and admits nothing', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const db = await fixture(); t.after(() => db.close());
  const repo = makeRepo(db);
  const wrong = storyAtom({ url: sa.url, serviceToken: 'wrong-service-token-0123456789abcdef0123', repo });
  assert.equal(await wrong.probe(), false);
  assert.equal(wrong.status().state, 'reconnecting');
  const elsewhere = storyAtom({ url: sa.url + '/not_story_atom', serviceToken: sa.token, repo });
  assert.equal(await elsewhere.probe(), false);
  assert.equal(elsewhere.isDown(), true);
  const right = storyAtom({ url: sa.url, serviceToken: sa.token, repo });
  assert.equal(await right.probe(), true);
  assert.equal(right.status().state, 'connected');
});

test('Story Atom outage telemetry reports only fixed endpoint, status, elapsed time and error class', async () => {
  const logs = [];
  let clock = 100;
  const client = (fetchImpl, timeoutMs = 2000) => storyAtom({
    url: 'http://story.test', serviceToken: 'x'.repeat(40), repo: {}, timeoutMs,
    now: () => clock, fetchImpl, log: event => logs.push(event),
  });
  const upstream = client(async () => {
    clock += 23;
    return { status: 503, ok: false, json: async () => ({ error: 'private_upstream_detail', problems: ['omitted'] }) };
  });
  await assert.rejects(upstream.workspaceNodes(users[0], PROJECT, 'workspace_main'), /story_atom_unavailable/);

  const network = client(async () => {
    clock += 11;
    throw Error('http://private-host/path?token=hidden');
  });
  await assert.rejects(network.boardInputs(users[0], { project_id: PROJECT, workspace_id: 'workspace_main', time_point: 'time_point_0001' }),
    /story_atom_unavailable/);

  const timeout = client(async (_url, { signal }) => new Promise((resolve, reject) => {
    const failOnAbort = () => reject(signal.reason);
    if (signal.aborted) failOnAbort();
    else signal.addEventListener('abort', failOnAbort, { once: true });
  }), 1);
  await Promise.all([
    assert.rejects(timeout.requiredMedia(users[0], PROJECT, 'workspace_main'), /story_atom_unavailable/),
    new Promise(resolve => setTimeout(resolve, 5)), // keep the event loop alive until AbortSignal.timeout fires
  ]);

  const failures = logs.filter(event => event.event === 'story_atom_call_failed');
  assert.deepEqual(failures.map(({ action, status, error_class }) => [action, status, error_class]), [
    ['workspace_nodes', 503, 'upstream_5xx'],
    ['board_inputs', null, 'network_error'],
    ['required_media', null, 'timeout'],
  ]);
  assert.deepEqual(failures.map(event => Object.keys(event).sort()), Array(3).fill(['action', 'elapsed_ms', 'error_class', 'event', 'status']));
  assert.ok(failures.every(event => Number.isFinite(event.elapsed_ms) && event.elapsed_ms >= 0));
  assert.ok(!JSON.stringify(failures).includes('private-host'));
  assert.ok(!JSON.stringify(failures).includes('private_upstream_detail'));
});
