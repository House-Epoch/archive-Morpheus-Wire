import test from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import express from 'express';
import { users, PROJECT, readyMedia } from './helpers.js';
import { stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { sealer } from '../src/core/providers.js';
import { ROUTES, ROUTES_NOT_READY, tablePrice } from '../src/core/execution/routes.js';
import { STUDIO_PRESS_ROUTES } from '../src/core/internal.js';

// The Studio's image card on the person's own Higgsfield account, a normal paid route (Nik 2026-10-30): the studio_image
// route, prepared by the Studio, approved only by the card's press (POST /internal/job_approve), then executed once.
async function higgsfield() {
  const app = express(); app.use(express.json());
  const state = { calls: [] };
  const tool = { name: 'generate_image', description: 'Higgsfield image', inputSchema: { type: 'object', required: ['params'], properties: { params: { anyOf: [
    { type: 'object', additionalProperties: {}, required: ['model'], properties: { model: { type: 'string' }, prompt: { type: 'string' },
      medias: { type: 'array', items: { type: 'object', properties: { role: { type: 'string' }, value: { type: 'string' } }, required: ['value', 'role'] } } } },
    { type: 'string' }] } } } };
  app.post('/mcp', async (req, res) => {
    if (req.get('authorization') !== 'Bearer provider-test-secret') return res.sendStatus(401);
    const server = new Server({ name: 'fake-higgsfield', version: '1.0.0' }, { capabilities: { tools: {} } });
    server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools: [tool] }));
    server.setRequestHandler(CallToolRequestSchema, async r => { state.calls.push(r.params.arguments); return { content: [{ type: 'text', text: JSON.stringify({ job_id: 'hf-1', status: 'queued' }) }] }; });
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    res.on('close', () => { void transport.close(); void server.close(); });
    await server.connect(transport); await transport.handleRequest(req, res, req.body);
  });
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.on('listening', r));
  return { state, url: 'http://127.0.0.1:' + server.address().port + '/mcp', close: () => new Promise(r => server.close(r)) };
}

async function wired(t) {
  const remote = await higgsfield(); t.after(remote.close);
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const key = randomBytes(32).toString('base64');
  const s = await stack({ env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, PROVIDER_TOKEN_KEY: key, PROVIDER_DISPATCH_ENABLED: 'true' },
    discover: async () => ({ resource: remote.url }) }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)", [JSON.stringify({ owner: users[0], provider: 'higgsfield',
    authorization_server: 'https://auth.test', client_id: 'test', access_enc: sealer(key).seal('provider-test-secret'), scope: 'images' })]);
  const press = (body, { user = users[0], token = sa.token } = {}) => fetch(s.url + '/internal/job_approve', { method: 'POST',
    headers: { 'content-type': 'application/json', authorization: 'Bearer ' + token, 'x-user-id': user }, body: JSON.stringify(body) });
  return { remote, sa, s, press };
}
const jobFrom = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/execution']; };
// What the Studio sends (cloud-studio images.mjs request): the card's prompt and ratio on Nano Banana 2.1 at 1k, high thinking.
const card = (extra = {}) => ({ project_id: PROJECT, provider: 'higgsfield', route: 'studio_image', tool: 'generate_image', prompt: 'A lighthouse at dusk',
  arguments: { params: { model: 'nano_banana_2_1', thinking_level: 'high', resolution: '1k', aspect_ratio: '16:9' } }, idempotency_key: 'studio-img_0001', ...extra });

test('studio_image: a paid Nano Banana 2.1 route at 1k, high thinking, no fallback, never in a wave, ready to prepare', () => {
  const r = ROUTES.studio_image;
  assert.deepEqual([r.tool, r.model, r.args, r.fallback, r.wave, r.aspect], ['generate_image', 'nano_banana_2_1', { thinking_level: 'high', resolution: '1k' }, null, null, 'workspace']);
  assert.equal(tablePrice({ model: r.model, ...r.args }), 1.5, 'the card shows the Nano Banana 1k price');
  assert.equal(ROUTES_NOT_READY.has('studio_image'), false);
});

test('the card press approves the Studio card job once at the shown hash; the job then runs once on the person\'s Higgsfield', async t => {
  const { remote, s, press } = await wired(t);
  const job = jobFrom(await s.call('prepare_provider_job', card()));
  assert.equal(job.state, 'prepared');
  assert.deepEqual(job.spec.arguments.params, { model: 'nano_banana_2_1', thinking_level: 'high', resolution: '1k', aspect_ratio: '16:9', prompt: 'A lighthouse at dusk' });
  // A ratio the card leaves out is the model's own; a ratio no workspace has is refused.
  assert.equal(jobFrom(await s.call('prepare_provider_job', card({ idempotency_key: 'studio-img_0002', arguments: { params: { model: 'nano_banana_2_1' } } }))).spec.arguments.params.aspect_ratio, undefined);
  assert.equal((await s.call('prepare_provider_job', card({ idempotency_key: 'studio-img_0003', arguments: { params: { aspect_ratio: '5:1' } } }))).structuredContent.code, 'route_mismatch');
  const body = { project_id: PROJECT, job_id: job.job_id, manifest_hash: job.manifest_hash, expected_version: job.version };
  // Without the service token, or for another person, nothing is approved (another person's job reads as not found).
  assert.equal((await press(body, { token: 'wrong-token' })).status, 401);
  assert.equal((await press(body, { user: users[1] })).status, 404);
  assert.equal((await press({ ...body, manifest_hash: 'f'.repeat(64) })).status, 409, 'a changed card is not this approval');
  assert.equal((await press({ ...body, expected_version: 0 })).status, 400);
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'prepared');
  // A model tool still cannot approve it, and an unapproved job never reaches Higgsfield.
  assert.equal((await s.call('execute_provider_job', { project_id: PROJECT, job_id: job.job_id, expected_version: job.version })).isError, true);
  assert.equal(remote.state.calls.length, 0);
  const good = await press(body);
  assert.equal(good.status, 200);
  const approved = (await good.json()).data;
  assert.deepEqual([approved.state, approved.version, approved.route, approved.manifest_hash], ['approved', job.version + 1, 'studio_image', job.manifest_hash]);
  // The same press again (a retried request) answers the same approval and approves nothing new.
  assert.equal((await (await press(body)).json()).data.version, approved.version);
  const sent = jobFrom(await s.call('execute_provider_job', { project_id: PROJECT, job_id: job.job_id, expected_version: approved.version }));
  assert.equal(sent.state, 'response_received');
  assert.equal(remote.state.calls.length, 1);
  assert.deepEqual(remote.state.calls[0].params, { model: 'nano_banana_2_1', thinking_level: 'high', resolution: '1k', aspect_ratio: '16:9', prompt: 'A lighthouse at dusk' });
});

test('the card press approves only a Studio card: never another route or a workspace job', async t => {
  const { s, press } = await wired(t);
  const spec = route => ({ provider: 'higgsfield', route, tool: 'generate_image', arguments: { params: { model: 'nano_banana_2_1', prompt: 'x' } }, schema_hash: 'a'.repeat(64) });
  const other = await s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'card-press-other', spec: spec('style_transfer') });
  const inWorkspace = await s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'card-press-ws01', workspace_id: 'workspace_trailer', spec: spec('studio_image') });
  for (const j of [other, inWorkspace]) {
    assert.equal((await press({ project_id: PROJECT, job_id: j.job_id, manifest_hash: j.manifest_hash, expected_version: j.version })).status, 400, j.spec.route);
    assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: j.job_id })).state, 'prepared');
  }
});

// Nik 2026-10-30 (option A, "1.a."): a cast picture edit from the Studio's character card is its own paid Nano Banana 2.1 job at 1:1,
// 1k, high thinking, approved only by the card's "Make this change" press.
test('cast_edit: a paid Nano Banana 2.1 edit at 1:1, 1k, high thinking, no fallback, never in a wave, pressed only from the card', () => {
  const r = ROUTES.cast_edit;
  assert.deepEqual([r.tool, r.model, r.args, r.fallback, r.wave, r.media_role], ['generate_image', 'nano_banana_2_1', { thinking_level: 'high', resolution: '1k', aspect_ratio: '1:1' }, null, null, 'image_references']);
  assert.equal(tablePrice({ model: r.model, ...r.args }), 1.5, 'an edit costs the Nano Banana 1k price');
  assert.equal(ROUTES_NOT_READY.has('cast_edit'), false);
  assert.equal(STUDIO_PRESS_ROUTES.has('cast_edit'), true);
});

// Executing a job with image inputs (media_import_url, bound inputs) is covered by the media dispatch tests; here: the job the Studio
// prepares and the card's press on it.
test('the card press approves a cast edit with its two pictures, at 1:1, 1k, high thinking', async t => {
  const { remote, s, press } = await wired(t);
  const picture = await readyMedia(s.db, { key: 'cast-edit-pic' }), sheet = await readyMedia(s.db, { key: 'cast-edit-sheet' });
  const job = jobFrom(await s.call('prepare_provider_job', { project_id: PROJECT, provider: 'higgsfield', route: 'cast_edit', tool: 'generate_image',
    prompt: 'Mei with shorter hair. Keep her face and look.', arguments: { params: { model: 'nano_banana_2_1', thinking_level: 'high', resolution: '1k', aspect_ratio: '1:1' } },
    inputs: [{ role: 'image_references', media_id: picture.media_id }, { role: 'image_references', media_id: sheet.media_id }], idempotency_key: 'studio-edit_0001' }));
  assert.equal(job.state, 'prepared');
  // Image 1 the character's picture, image 2 the style reference sheet, in the order the Studio sent them.
  const { medias, ...params } = job.spec.arguments.params;
  assert.deepEqual(params, { model: 'nano_banana_2_1', thinking_level: 'high', resolution: '1k', aspect_ratio: '1:1', prompt: 'Mei with shorter hair. Keep her face and look.' });
  assert.deepEqual(medias.map(m => m.role), ['image_references', 'image_references']);
  assert.deepEqual(job.spec.inputs.map(i => i.media_id), medias.map(m => m.value));
  // Any other shape is refused: the edit is square.
  assert.equal((await s.call('prepare_provider_job', { project_id: PROJECT, provider: 'higgsfield', route: 'cast_edit', tool: 'generate_image', prompt: 'x',
    arguments: { params: { aspect_ratio: '16:9' } }, idempotency_key: 'studio-edit_0002' })).structuredContent.code, 'route_mismatch');
  assert.equal(remote.state.calls.length, 0, 'nothing reaches Higgsfield before the press');
  const good = await press({ project_id: PROJECT, job_id: job.job_id, manifest_hash: job.manifest_hash, expected_version: job.version });
  assert.equal(good.status, 200);
  const approved = (await good.json()).data;
  assert.deepEqual([approved.state, approved.route, approved.manifest_hash], ['approved', 'cast_edit', job.manifest_hash]);
});

// Live 2026-10-30 10:10 UTC: every Studio press was refused (400) because the Studio knows a person only by its own uuid, and
// X-User-Id takes a Story Atom user_<name>. The press now names its owner with the person's own session token, verified with
// Story Atom as on /mcp.
test('the card press takes its owner from the person\'s own session token; a bad token is refused, a uuid user id is not an owner', async t => {
  const { s, sa } = await wired(t);
  const job = jobFrom(await s.call('prepare_provider_job', card({ idempotency_key: 'studio-img_0100' })));
  const body = JSON.stringify({ project_id: PROJECT, job_id: job.job_id, manifest_hash: job.manifest_hash, expected_version: job.version });
  const press = headers => fetch(s.url + '/internal/job_approve', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, ...headers }, body });
  assert.equal((await press({ 'x-user-id': '7770ae8d-51bc-448a-87ed-336849cb4643' })).status, 400, 'a Studio uuid is not a Morpheus Wire owner');
  assert.equal((await press({ 'x-person-authorization': 'Bearer not-a-session' })).status, 401);
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'prepared');
  const good = await press({ 'x-person-authorization': 'Bearer ' + s.token });
  assert.equal(good.status, 200);
  assert.equal((await good.json()).data.state, 'approved');
});
