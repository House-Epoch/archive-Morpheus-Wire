// LOCAL DEVELOPMENT ONLY: the dev internal link (service/sa/dev-link.mjs). In dev mode (SA_DEV_USER, no SERVICE_TOKEN)
// SA_DEV_INTERNAL_TOKEN opens /internal/* for a local Morpheus Wire and is sent to it on the outbound handoffs, while the
// token-less MCP calls of dev mode keep working. Refused anywhere but a local dev-mode run.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../../service/app.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitTimePointForm } from '../../service/sa/time_points.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { createSdkBridge } from '../../service/sdk/bridge.mjs';
import { devInternalToken, linkToken, loopbackOrigin, withDevInternalToken } from '../../service/sa/dev-link.mjs';
import { listen, fakeMorpheus } from '../helpers/sa_server.mjs';

const DEV = 'dev-internal-link-token-0123456789abcdef0123';
const WAVE = 'wave_' + 'c'.repeat(32), HASH = 'd'.repeat(64), TICKET = 'story_atom/press_ticket';
const dev = (extra = {}) => ({ SA_DEV_USER: 'user_dev', SA_DEV_INTERNAL_TOKEN: DEV, ...extra });
const refused = (env, why) => assert.throws(() => devInternalToken(env), e => e.message.startsWith('DEV_INTERNAL_TOKEN_REFUSED') && (!why || e.message.includes(why)));

test('devInternalToken: null when unset; the token in a local dev-mode run', () => {
  assert.equal(devInternalToken({ SA_DEV_USER: 'user_dev' }), null);
  assert.equal(devInternalToken({}), null);
  assert.equal(devInternalToken(dev()), DEV);
  for (const url of ['http://127.0.0.1:3217', 'http://localhost:3217/', 'http://[::1]:3217', 'https://localhost'])
    assert.equal(devInternalToken(dev({ MW_INTERNAL_URL: url })), DEV, url);
  assert.equal(linkToken(dev()), DEV);
  assert.equal(linkToken({ SERVICE_TOKEN: 'prod-service-token-0123456789abcdef' }), 'prod-service-token-0123456789abcdef', 'production link unchanged');
  assert.equal(linkToken({}), null);
});

test('devInternalToken: refused outside local dev mode', () => {
  refused(dev({ SERVICE_TOKEN: 'prod-service-token-0123456789abcdef' }), 'SERVICE_TOKEN');
  refused({ SA_DEV_INTERNAL_TOKEN: DEV }, 'SA_DEV_USER');
  refused(dev({ SA_DEV_USER: 'ejdev' }), 'SA_DEV_USER');
  refused(dev({ SUPABASE_URL: 'https://x.supabase.co' }), 'Supabase');
  refused(dev({ SUPABASE_SECRET_KEY: 'sb_secret' }), 'Supabase');
  refused(dev({ NODE_ENV: 'production' }), 'deployment');
  refused(dev({ RAILWAY_ENVIRONMENT: 'production' }), 'deployment');
  refused(dev({ RAILWAY_PROJECT_ID: 'p' }), 'deployment');
  refused(dev({ SA_DEV_INTERNAL_TOKEN: 'short' }), '32 characters');
  refused(dev({ SA_DEV_INTERNAL_TOKEN: 'has a space in it 0123456789abcdef0123' }), '32 characters');
  for (const url of ['http://morpheus.railway.internal:8080', 'https://morpheus-cloud-mcp-production.up.railway.app', 'http://192.168.1.20:3217', 'http://127.0.0.1:3217/x', 'http://user:pw@localhost:3217'])
    refused(dev({ MW_INTERNAL_URL: url }), 'loopback');
  assert.equal(loopbackOrigin('ftp://localhost/'), false);
});

test('withDevInternalToken: reads SA_DEV_INTERNAL_TOKEN_FILE (trimmed); a given token wins; an unreadable file is refused', () => {
  const dir = mkdtempSync(join(tmpdir(), 'sa-dev-link-'));
  try {
    const file = join(dir, 'link.token');
    writeFileSync(file, DEV + '\n');
    assert.equal(withDevInternalToken({ SA_DEV_INTERNAL_TOKEN_FILE: file }).SA_DEV_INTERNAL_TOKEN, DEV);
    assert.equal(withDevInternalToken({ SA_DEV_INTERNAL_TOKEN_FILE: file, SA_DEV_INTERNAL_TOKEN: 'given' }).SA_DEV_INTERNAL_TOKEN, 'given');
    const plain = { SA_DEV_USER: 'user_dev' };
    assert.equal(withDevInternalToken(plain), plain, 'no file: env unchanged');
    assert.throws(() => withDevInternalToken({ SA_DEV_INTERNAL_TOKEN_FILE: join(dir, 'missing') }), /DEV_INTERNAL_TOKEN_REFUSED/);
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

test('createApp refuses the dev token next to a SERVICE_TOKEN (never both)', () => {
  assert.throws(() => createApp({ store: createMemoryStore(), env: dev({ SERVICE_TOKEN: 'prod-service-token-0123456789abcdef' }), log: () => {} }), /DEV_INTERNAL_TOKEN_REFUSED/);
});

async function devStory(store) {
  const u = await createUser(store, { name: 'Dev' });
  const p = await createProject(store, { owner_id: u.id, name: 'Lighthouse' });
  for (let i = 1; i <= 3; i++) await store.insert('sa_time_points', { project_id: p.id, id: timePointId(i), order: i, text: `moment ${i}`, source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  await submitForm(store, { project_id: p.id, kind: 'locations', entries: [{ name: 'Lighthouse', time_points: [timePointId(1)] }] });
  await submitTimePointForm(store, { project_id: p.id, entries: [{ time_point: timePointId(1), location: 'location_lighthouse' }] });
  await createWorkspace(store, { project_id: p.id, name: 'Trailer', output: 'trailer' });
  return { user: u.id, project_id: p.id, ws: 'workspace_trailer' };
}
async function serve(env) {
  const store = createMemoryStore();
  const story = await devStory(store);
  const srv = await listen(createApp({ store, env: { ...env, SA_DEV_USER: story.user }, log: () => {} }));
  const internal = (path, body, { token = DEV, user = story.user, method = 'POST' } = {}) => fetch(srv.url + path, { method,
    headers: { 'content-type': 'application/json', ...(token ? { authorization: 'Bearer ' + token } : {}), ...(user ? { 'x-user-id': user } : {}) },
    ...(method === 'POST' ? { body: JSON.stringify(body ?? {}) } : {}) }).then(async r => ({ status: r.status, body: await r.json().catch(() => null) }));
  let id = 0;
  const tool = (name, args = {}) => fetch(srv.url + '/mcp', { method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method: 'tools/call', params: { name, arguments: args } }) }).then(r => r.json()).then(b => b.result);
  return { ...srv, store, story, internal, tool };
}

test('dev link: /internal/* answer the dev token only; token-less MCP calls still act as the dev user', async () => {
  const s = await serve({ SA_DEV_INTERNAL_TOKEN: DEV });
  try {
    assert.equal((await s.internal('/internal/health', null, { method: 'GET', user: null })).status, 200);
    assert.equal((await s.internal('/internal/health', null, { method: 'GET', user: null, token: 'wrong-token-0123456789abcdef0123456789' })).status, 401);
    assert.equal((await s.internal('/internal/health', null, { method: 'GET', user: null, token: null })).status, 401);
    const need = await s.internal('/internal/required_media', { project_id: s.story.project_id, workspace_id: s.story.ws });
    assert.equal(need.status, 200);
    assert.ok(need.body.items.some(i => i.slot === 'storyboard' && i.time_points.length === 3), JSON.stringify(need.body));
    const fields = await s.internal('/internal/graph_fields', { project_id: s.story.project_id, workspace_id: s.story.ws });
    assert.equal(fields.status, 200);
    // ownership unchanged: another person's id gets nothing
    assert.equal((await s.internal('/internal/required_media', { project_id: s.story.project_id, workspace_id: s.story.ws }, { user: 'user_nobody' })).status, 404);
    // dev mode is still on: no token on /mcp acts as SA_DEV_USER
    const projects = await s.tool('story_atom_projects', { action: 'list' });
    assert.equal(projects.isError, undefined, JSON.stringify(projects));
    assert.ok(JSON.stringify(projects.structuredContent).includes(s.story.project_id));
  } finally { await s.close(); }
});

test('dev mode without the dev token: /internal/* stay closed (404), as before', async () => {
  const s = await serve({});
  try {
    assert.equal((await s.internal('/internal/health', null, { method: 'GET', user: null })).status, 404);
    assert.equal((await s.internal('/internal/required_media', { project_id: s.story.project_id, workspace_id: s.story.ws })).status, 404);
  } finally { await s.close(); }
});

test('dev link outbound: the APPROVE press reaches the local Morpheus Wire with the dev token, after a token-less preview', async () => {
  const mw = await fakeMorpheus({ token: DEV });
  const s = await serve({ SA_DEV_INTERNAL_TOKEN: DEV, MW_INTERNAL_URL: mw.url });
  try {
    const preview = await s.tool('story_atom_approve', { project_id: s.story.project_id, workspace_id: s.story.ws, wave_id: WAVE, manifest_hash: HASH, expected_version: 1, estimate_credits: 3 });
    const ticket = preview._meta?.[TICKET];
    assert.ok(ticket, JSON.stringify(preview));
    assert.equal(mw.calls.length, 0, 'a preview hands nothing over');
    const pressed = await s.tool('story_atom_press', { ticket, payload: { wave_id: WAVE, manifest_hash: HASH, expected_version: 1 } });
    assert.equal(pressed.isError, undefined, JSON.stringify(pressed));
    assert.deepEqual([mw.calls[0].path, mw.calls[0].user], ['/internal/approve', s.story.user]);
    assert.match(mw.calls[0].body.press_id, /^press_[0-9a-f]{32}$/);
  } finally { await s.close(); await mw.close(); }
});

test('dev link outbound: the SDK bridge reads media and probes Morpheus Wire with the dev token', async () => {
  const store = createMemoryStore();
  const story = await devStory(store);
  const seen = [];
  const fetchImpl = async (url, init = {}) => {
    seen.push({ path: new URL(url).pathname, auth: init.headers?.authorization ?? init.headers?.Authorization ?? null });
    if (String(url).endsWith('/internal/health')) return Response.json({ status: 'ok' });
    if (String(url).endsWith('/internal/project_media')) return Response.json({ media: [], links: [], previews: {} });
    return Response.json({ tools: [] });
  };
  const env = { SA_DEV_USER: story.user, SA_DEV_INTERNAL_TOKEN: DEV, MW_INTERNAL_URL: 'http://127.0.0.1:3217' };
  const bridge = createSdkBridge({ store, env, morpheus: {}, deps: { widgetHtml: '<html/>', fetchImpl } });
  const r = await bridge({}, { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'get_connection_status', arguments: { project_id: story.project_id } } });
  const checks = r.body.result.structuredContent.checks;
  assert.equal(checks.morpheus.status, 'passed', JSON.stringify(checks));
  assert.equal(checks.media_catalog.status, 'passed');
  assert.ok(seen.length >= 2 && seen.every(x => x.auth === 'Bearer ' + DEV), JSON.stringify(seen.map(x => x.path)));
});
