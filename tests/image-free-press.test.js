import test from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import express from 'express';
import { fixture, users, PROJECT } from './helpers.js';
import { stack } from './stack.js';
import { sealer } from '../src/core/providers.js';
import { toolsFor, toolByName } from '../src/core/tools/index.js';
import { FREE_IMAGE, freeImageArguments } from '../src/core/execution/jobs.js';
import { ROUTES, GPT } from '../src/core/execution/routes.js';
import { tablePrice } from '../src/core/execution/routes.js';

// wb10-mw-press: the one-job APPROVE press (v20), the image_free route, and the Studio-only gate. SQL runs in PGlite; the
// provider is a local fixture server, so no live provider is called and nothing is spent.

const OWNER = users[0];
const rpc = async (db, action, p, owner = OWNER) =>
  (await db.query('select public.mwcp_execution($1,$2,$3::jsonb) result', [owner, action, JSON.stringify(p)])).rows[0].result;
const press = async (db, p, owner = OWNER) =>
  (await db.query('select public.mwcp_execution_press($1,$2::jsonb) result', [owner, JSON.stringify(p)])).rows[0].result;
const refusal = (promise) => promise.then(() => { throw Error('expected refusal'); }, e => e.message);
const freeSpec = (extra = {}) => ({ provider: 'higgsfield', route: 'image_free', tool: 'generate_image',
  arguments: { params: { model: GPT, variant: 'flare', quality: 'medium', resolution: '1k', aspect_ratio: '1:1', prompt: 'A lamp' } }, schema_hash: 'a'.repeat(64), ...extra });
const prepared = (db, key = 'free-image-key-0001', extra = {}) => rpc(db, 'prepare', { project_id: PROJECT, idempotency_key: key, spec: freeSpec(), ...extra });
const pressBody = (job, extra = {}) => ({ project_id: PROJECT, job_id: job.job_id, manifest_hash: job.manifest_hash, expected_version: job.version, ...extra });

test('image_free: arguments are checked, model and variant are the route\'s, and only priced rows are accepted', () => {
  const route = ROUTES.image_free;
  const ok = freeImageArguments('image_free', route, { params: { aspect_ratio: '16:9', quality: 'high', resolution: '2k', prompt: 'x' } });
  assert.deepEqual(ok.params, { aspect_ratio: '16:9', quality: 'high', resolution: '2k', prompt: 'x', model: GPT, variant: 'flare' });
  const fieldsOf = args => { try { freeImageArguments('image_free', route, args); return null; } catch (e) { return e.details?.fields ?? e.message; } };
  assert.deepEqual(fieldsOf({ params: { aspect_ratio: '5:4', quality: 'medium', resolution: '1k' } }), ['aspect_ratio']);
  assert.deepEqual(fieldsOf({ params: { aspect_ratio: '1:1', quality: 'low', resolution: '1k' } }), ['quality']);
  assert.deepEqual(fieldsOf({ params: { aspect_ratio: '1:1', quality: 'medium', resolution: '4k' } }), ['resolution']);
  assert.deepEqual(fieldsOf({ params: { aspect_ratio: '1:1', quality: 'medium', resolution: '1k', model: 'seedream_5_flash' } }), ['model']);
  assert.deepEqual(fieldsOf({ params: { aspect_ratio: '1:1', quality: 'medium', resolution: '1k', variant: 'other' } }), ['variant']);
  assert.ok(FREE_IMAGE.aspect_ratio.includes('auto'));
  // high at 1k has no row in the price table: refused, never priced at a guessed tier.
  assert.throws(() => freeImageArguments('image_free', route, { params: { aspect_ratio: '1:1', quality: 'high', resolution: '1k' } }), { message: 'price_not_in_table', status: 409 });
});

test('image_free prices come from the route table; high at 2k and medium at any resolution have rows', () => {
  assert.equal(tablePrice({ model: GPT, quality: 'high', resolution: '2k' }), 2.75);
  assert.equal(tablePrice({ model: GPT, quality: 'medium', resolution: '1k' }), 0.5);
  assert.equal(tablePrice({ model: GPT, quality: 'high', resolution: '1k' }), null);
  assert.equal(ROUTES.image_free.wave, null);
});

test('the press is not an MCP tool: no host lists or calls it', () => {
  assert.equal(toolByName('approve_provider_job'), null);
  const base = { surface: 'chat_exposed', orchestrate: 'autonomous_loop', reasoning: 'read_write', allow_tools: [] };
  for (const host of ['claude', 'chatgpt', 'studio', 'generic']) assert.ok(!toolsFor({ ...base, host }).some(t => t.name === 'approve_provider_job'), host);
});

test('press: approves only its owner\'s prepared job at the frozen hash, idempotently, and records the press', async t => {
  const db = await fixture(); t.after(() => db.close());
  const job = await prepared(db);
  assert.equal(job.state, 'prepared');
  // Refused, and each leaves the job prepared: a wrong hash, a stale version, another owner, another project.
  assert.match(await refusal(press(db, pressBody(job, { manifest_hash: 'b'.repeat(64) }))), /REVISION_CONFLICT/);
  assert.match(await refusal(press(db, pressBody(job, { expected_version: job.version + 1 }))), /REVISION_CONFLICT/);
  assert.match(await refusal(press(db, pressBody(job), users[1])), /not_found/);
  assert.match(await refusal(press(db, pressBody(job, { project_id: 'project_other' }))), /not_found/);
  assert.equal((await rpc(db, 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'prepared');
  // The right press approves at version + 1 with a 15 minute window.
  const approved = await press(db, pressBody(job));
  assert.equal(approved.state, 'approved'); assert.equal(approved.version, job.version + 1);
  assert.ok(approved.approval_expires_at);
  // The same press again answers its recorded result: nothing new, the version does not move.
  assert.deepEqual(await press(db, pressBody(job)), approved);
  assert.equal((await rpc(db, 'read', { project_id: PROJECT, job_id: job.job_id })).version, approved.version);
  const rows = (await db.query('select action, workspace_id from public.mwcp_presses where project_id=$1', [PROJECT])).rows;
  assert.equal(rows.length, 1); assert.equal(rows[0].action, 'approve'); assert.equal(rows[0].workspace_id, null);
});

test('press: a cancelled job cannot be pressed and nothing is recorded', async t => {
  const db = await fixture(); t.after(() => db.close());
  const job = await prepared(db, 'free-image-key-0002');
  await rpc(db, 'cancel', { project_id: PROJECT, job_id: job.job_id, expected_version: job.version });
  assert.match(await refusal(press(db, pressBody(job))), /REVISION_CONFLICT/);
  assert.equal((await db.query('select count(*)::int n from public.mwcp_presses')).rows[0].n, 0);
});

// A fake Higgsfield MCP server with the image tool's params schema; every upstream call is counted as one submission.
async function providerServer() {
  const app = express(); app.use(express.json());
  const state = { calls: 0, args: [] };
  const tool = { name: 'generate_image', description: 'Fixture image generation', inputSchema: { type: 'object', properties: { params: { type: 'object',
    properties: { prompt: { type: 'string' }, model: { type: 'string' }, variant: { type: 'string' }, quality: { type: 'string' }, resolution: { type: 'string' }, aspect_ratio: { type: 'string' } },
    required: ['model', 'prompt'], additionalProperties: false } }, required: ['params'], additionalProperties: false } };
  app.post('/mcp', async (req, res) => {
    if (req.get('authorization') !== 'Bearer provider-test-secret') return res.sendStatus(401);
    const server = new Server({ name: 'fixture-provider', version: '1.0.0' }, { capabilities: { tools: {} } });
    server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools: [tool] }));
    server.setRequestHandler(CallToolRequestSchema, async request => { state.calls++; state.args.push(request.params.arguments); return { content: [{ type: 'text', text: JSON.stringify({ task_id: 'upstream-1', status: 'queued' }) }] }; });
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    res.on('close', () => { void transport.close(); void server.close(); });
    await server.connect(transport); await transport.handleRequest(req, res, req.body);
  });
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.on('listening', r));
  return { state, url: 'http://127.0.0.1:' + server.address().port + '/mcp', close: () => new Promise(r => server.close(r)) };
}
const connect = (s, key) => s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)", [JSON.stringify({ owner: OWNER, provider: 'higgsfield', authorization_server: 'https://auth.test', client_id: 'test', access_enc: sealer(key).seal('provider-test-secret'), scope: 'images' })]);
const jobFrom = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/execution']; };

test('image_free over MCP: prepare -> service-token press -> execute submits once; a bad press or a repeat submits nothing', async t => {
  const remote = await providerServer(); t.after(remote.close);
  const key = randomBytes(32).toString('base64');
  const svc = randomBytes(24).toString('base64url');
  const s = await stack({ env: { PROVIDER_TOKEN_KEY: key, PROVIDER_DISPATCH_ENABLED: 'true', SERVICE_TOKEN: svc }, discover: async () => ({ resource: remote.url }) }); t.after(s.close);
  await connect(s, key);
  const args = { project_id: PROJECT, provider: 'higgsfield', route: 'image_free', tool: 'generate_image', prompt: 'A lamp on a desk', idempotency_key: 'image-free-0001',
    arguments: { params: { aspect_ratio: '1:1', quality: 'high', resolution: '2k' } } };
  // Refused before anything is stored: a high 1k image has no price row.
  assert.equal((await s.call('prepare_provider_job', { ...args, arguments: { params: { aspect_ratio: '1:1', quality: 'high', resolution: '1k' } } })).isError, true);
  const prep = jobFrom(await s.call('prepare_provider_job', args));
  assert.equal(prep.state, 'prepared'); assert.equal(remote.state.calls, 0);
  assert.equal(prep.spec.route, 'image_free'); assert.equal(prep.spec.arguments.params.model, GPT); assert.equal(prep.spec.arguments.params.variant, 'flare');
  assert.equal(prep.spec.arguments.params.prompt, 'A lamp on a desk');
  // Execute before a press is refused; no model host can press (the tool is not listed or callable).
  assert.equal((await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: prep.version })).isError, true);
  assert.equal((await s.call('approve_provider_job', { project_id: PROJECT, job_id: prep.job_id, manifest_hash: prep.manifest_hash, expected_version: prep.version })).isError, true);
  assert.equal(remote.state.calls, 0);
  // The press route: refused without the service token; a wrong hash is refused; the right press approves; execute submits once.
  const press = (body, { token = svc, user = OWNER } = {}) => fetch(s.url + '/internal/job_approve', { method: 'POST',
    headers: { 'content-type': 'application/json', authorization: 'Bearer ' + token, 'x-user-id': user }, body: JSON.stringify(body) });
  const pressBody = (extra = {}) => ({ project_id: PROJECT, job_id: prep.job_id, manifest_hash: prep.manifest_hash, expected_version: prep.version, ...extra });
  assert.equal((await press(pressBody(), { token: 'wrong' })).status, 401);
  assert.equal((await press(pressBody(), { user: users[1] })).ok, false);
  assert.equal((await press(pressBody({ manifest_hash: 'c'.repeat(64) }))).ok, false);
  assert.equal((await rpcRead(s, prep.job_id)).state, 'prepared');
  const approved = (await (await press(pressBody())).json()).data;
  assert.equal(approved.state, 'approved');
  assert.deepEqual((await (await press(pressBody())).json()).data, approved); // a retry of the same press answers the same
  const submitted = jobFrom(await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: approved.version }));
  assert.equal(submitted.state, 'response_received'); assert.equal(remote.state.calls, 1);
  assert.equal(remote.state.args[0].params.quality, 'high'); assert.equal(remote.state.args[0].params.model, GPT);
  // A repeat execute never resubmits.
  await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: approved.version });
  assert.equal(remote.state.calls, 1);
});

const rpcRead = (s, job_id) => s.repo.execution(OWNER, 'read', { project_id: PROJECT, job_id });
