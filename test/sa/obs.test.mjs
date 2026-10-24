// Observability (Observe contract): the trace header is echoed and logged, tool errors carry a ref that the log
// repeats with the same trace, refusals are logged, and no record holds the bearer token. Each test logs to its own temp dir.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createObs } from '../../service/obs.mjs';
import { startStoryAtom, SERVICE_TOKEN } from '../helpers/sa_server.mjs';

const TRACE = 't_0123456789abcd';
const REF_RE = /^E-[0-9A-HJKMNP-TV-Z]{6}$/;
const NO_PROJECT = 'project_' + 'z'.repeat(24);

async function setup(t) {
  const dir = mkdtempSync(join(tmpdir(), 'sa-obs-'));
  const obs = createObs({ service: 'sa', dir, stdout: false });
  const sa = await startStoryAtom({ obs });
  t.after(async () => { await sa.close(); rmSync(dir, { recursive: true, force: true }); });
  const events = () => existsSync(obs.file) ? readFileSync(obs.file, 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l)) : [];
  // the log is written as the response finishes, which can be just after the client has the answer
  const until = async pred => { for (let i = 0; i < 100; i++) { const hit = events().find(pred); if (hit) return hit; await new Promise(r => setTimeout(r, 20)); } return null; };
  const post = (path, body, headers = {}) => fetch(sa.url + path, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) });
  const rpc = (token, name, args, headers = {}) => post('/mcp', { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } },
    { ...(token ? { authorization: 'Bearer ' + token } : {}), 'x-morpheus-trace': TRACE, ...headers });
  return { dir, obs, sa, events, until, post, rpc };
}

test('a request keeps its trace header and logs one http line with that trace', async t => {
  const x = await setup(t);
  const r = await x.post('/mcp', { jsonrpc: '2.0', id: 1, method: 'tools/list' }, { 'x-morpheus-trace': TRACE });
  assert.equal(r.status, 200);
  assert.equal(r.headers.get('x-morpheus-trace'), TRACE);
  await r.text();
  const line = await x.until(e => e.ev === 'http' && e.trace === TRACE);
  assert.ok(line, 'an http line carries the trace');
  assert.equal(line.svc, 'sa');
  assert.equal(line.method, 'POST');
  assert.equal(line.path, '/mcp');
  assert.equal(line.status, 200);
  assert.equal(line.from, 'header', 'the trace came in on the header, not made here');
});

test('a failed tool call returns a ref that the log repeats with the same trace', async t => {
  const x = await setup(t);
  const { user, token } = await x.sa.signIn('obs-owner');
  const r = await x.rpc(token, 'story_atom_graph', { project_id: NO_PROJECT });
  const body = await r.json();
  assert.equal(body.result.isError, true);
  const sc = body.result.structuredContent;
  assert.equal(sc.code, 'NO_SUCH_PROJECT');
  assert.match(sc.ref, REF_RE);
  const line = await x.until(e => e.ev === 'tool.error' && e.ref === sc.ref);
  assert.ok(line, 'a tool.error line carries the returned ref');
  assert.equal(line.lvl, 'error');
  assert.equal(line.trace, TRACE);
  assert.equal(line.tool, 'story_atom_graph');
  assert.equal(line.code, 'NO_SUCH_PROJECT');
  assert.equal(line.cid, sc.cid, 'the request id is logged with the error');
  assert.equal(line.user, user, 'the caller is identified by id only');
  assert.equal(line.project, NO_PROJECT);
  const call = await x.until(e => e.ev === 'tool.call' && e.trace === TRACE && e.tool === 'story_atom_graph');
  assert.equal(call.ok, false);
  assert.equal(typeof call.ms, 'number');
});

test('a tool call without a valid token is refused and logged as auth.refused', async t => {
  const x = await setup(t);
  const none = await x.rpc(null, 'story_atom_skill', {});
  assert.equal(none.status, 401);
  await none.text();
  const noToken = await x.until(e => e.ev === 'auth.refused' && e.trace === TRACE);
  assert.ok(noToken, 'auth.refused is logged');
  assert.equal(noToken.lvl, 'warn');
  assert.equal(noToken.why, 'no_token');

  const bogus = 'story_atom_token_' + 'x'.repeat(43);
  const inactive = await x.rpc(bogus, 'story_atom_skill', {});
  assert.equal(inactive.status, 401);
  await inactive.text();
  const found = await x.until(e => e.ev === 'auth.refused' && e.why === 'inactive_token');
  assert.ok(found, 'an unknown token is logged as an inactive token');
  assert.equal(found.reason, 'unknown');
});

test('no record in the log holds the bearer token', async t => {
  const x = await setup(t);
  const { token } = await x.sa.signIn('obs-secret-check');
  const ok = await x.rpc(token, 'story_atom_skill', {});
  await ok.text();
  const failed = await x.rpc(token, 'story_atom_graph', { project_id: NO_PROJECT });
  await failed.text();
  await x.until(e => e.ev === 'tool.error');
  const raw = readFileSync(x.obs.file, 'utf8');
  assert.ok(raw.includes('tool.error') && raw.includes('tool.call'), 'the log has the records being checked');
  assert.equal(raw.includes(token), false, 'the full token is absent');
  assert.equal(raw.includes(token.slice('story_atom_token_'.length)), false, 'the secret part is absent');
  assert.equal(/bearer/i.test(raw), false, 'no authorization scheme text is logged');
});

test('the SDK bridge logs a tool error with its ref and the trace', async t => {
  const x = await setup(t);
  const { token } = await x.sa.signIn('obs-bridge');
  const r = await x.post('/internal/sdk/mcp', { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'get_project_state', arguments: { project_id: NO_PROJECT } } },
    { authorization: 'Bearer ' + SERVICE_TOKEN, 'x-storyatom-authorization': 'Bearer ' + token, 'x-morpheus-trace': TRACE });
  const body = await r.json();
  assert.equal(body.result.isError, true);
  const sc = body.result.structuredContent;
  assert.equal(sc.code, 'NO_SUCH_PROJECT');
  assert.match(sc.ref, REF_RE);
  const line = await x.until(e => e.ev === 'tool.error' && e.ref === sc.ref);
  assert.ok(line, 'the bridge logs tool.error with the returned ref');
  assert.equal(line.trace, TRACE);
  assert.equal(line.tool, 'get_project_state');
  assert.equal(line.stage, 'lookup');
});
