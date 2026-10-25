// Internal pregraph endpoint: auth, gates, identity, view and resume, with fake Studio functions (no network, no model).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mountInternalPregraph, serviceAuthOk, serviceAuth, hostPerson, stageOf, progressOf, runView } from './internal-pregraph.mjs';

const TOKEN = 'test-service-token-0123456789';
const fail = (status, message) => Object.assign(new Error(message), { status });
const RESUMABLE = new Set(['interrupted', 'failed', 'stopped', 'blocked']);
const route = handler => async (req, res) => {
  try { await handler(req, res); }
  catch (error) { if (!res.headersSent) res.status(error.status || 500).json({ error: error.message }); else res.end(); }
};

// A tiny stand-in for the Express app: records the handlers per method and path.
function fakeApp() {
  const routes = new Map();
  return { routes, post: (path, ...handlers) => routes.set('POST ' + path, handlers), get: (path, ...handlers) => routes.set('GET ' + path, handlers) };
}
async function send(app, method, path, { headers = {}, body, query = {}, params = {} } = {}) {
  const handlers = app.routes.get(method + ' ' + path);
  const req = { get: name => headers[name.toLowerCase()], body, query, params };
  const res = { statusCode: 200, body: undefined, headersSent: false, status(code) { this.statusCode = code; return this; }, json(value) { this.body = value; this.headersSent = true; return this; }, end() {} };
  let i = 0;
  const run = async () => { const handler = handlers[i++]; if (handler) await handler(req, res, run); };
  await run();
  return res;
}
const bearer = token => ({ authorization: 'Bearer ' + token });

// Fake Studio functions. The real start gate (checkSource, PREGRAPH_USERS, one run per user) lives in server.mjs; these fakes
// only stand in for it, so the tests check how the route maps each refusal and what identity the run is started with.
function setup({ env = { STORY_ATOM_SERVICE_TOKEN: TOKEN }, runs = [] } = {}) {
  const app = fakeApp();
  const state = { starts: [], resumes: [], active: new Set() };
  const byId = new Map(runs.map(r => [r.id, r]));
  mountInternalPregraph(app, {
    env,
    route,
    users: new Set(['host@example.com']),
    startPregraph: async (person, body, opts) => {
      state.starts.push({ person, body, opts });
      if (state.active.has(person.id)) throw fail(409, 'pregraph_already_running');
      if (typeof body.text === 'string' && body.text.split(/\s+/).length > 5) throw fail(413, 'source_too_long');
      state.active.add(person.id);
      return { id: 'pg_new', project: 'project_new', status: 'running' };
    },
    resumePregraph: (person, id) => {
      state.resumes.push({ person, id });
      const run = byId.get(id);
      if (!run || run.user !== person.id) throw fail(404, 'not_found');
      return { id, project: run.project, status: 'running' };
    },
    pregraphView: (person, id) => {
      const run = byId.get(id);
      if (!run || run.user !== person.id) throw fail(404, 'not_found');
      return { resumable: RESUMABLE.has(run.status) };
    },
    runState: id => byId.get(id),
  });
  return { app, state };
}
const startBody = { user_id: 'u1', email: 'host@example.com', name: 'Story', text: 'one two three' };

test('serviceAuthOk: only the exact Bearer token passes', () => {
  assert.equal(serviceAuthOk('Bearer ' + TOKEN, TOKEN), true);
  assert.equal(serviceAuthOk('bearer ' + TOKEN, TOKEN), true);
  assert.equal(serviceAuthOk('Bearer ' + TOKEN + 'x', TOKEN), false);
  assert.equal(serviceAuthOk('Bearer wrong', TOKEN), false);
  assert.equal(serviceAuthOk(TOKEN, TOKEN), false, 'a bare token without the scheme is refused');
  assert.equal(serviceAuthOk(undefined, TOKEN), false);
  assert.equal(serviceAuthOk('Bearer ' + TOKEN, ''), false, 'an empty configured token never matches');
});

test('401 on a wrong token and on a missing header', async () => {
  const { app, state } = setup();
  const wrong = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer('nope'), body: startBody });
  assert.equal(wrong.statusCode, 401);
  const missing = await send(app, 'POST', '/studio-internal/pregraph', { body: startBody });
  assert.equal(missing.statusCode, 401);
  const view = await send(app, 'GET', '/studio-internal/pregraph/:run_id', { headers: bearer('nope'), params: { run_id: 'pg_1' }, query: { user_id: 'u1' } });
  assert.equal(view.statusCode, 401);
  assert.equal(state.starts.length, 0, 'nothing starts without the token');
});

test('404 on both routes when STORY_ATOM_SERVICE_TOKEN is unset, before any auth check', async () => {
  const { app, state } = setup({ env: {} });
  const start = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: startBody });
  assert.equal(start.statusCode, 404);
  const view = await send(app, 'GET', '/studio-internal/pregraph/:run_id', { headers: bearer(TOKEN), params: { run_id: 'pg_1' }, query: { user_id: 'u1' } });
  assert.equal(view.statusCode, 404);
  assert.equal(state.starts.length, 0);
});

test('403 not_allowed for an email off the allowlist, and for a missing email; no run starts', async () => {
  const { app, state } = setup();
  const other = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: { ...startBody, email: 'stranger@example.com' } });
  assert.equal(other.statusCode, 403);
  assert.equal(other.body.error, 'not_allowed');
  const none = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: { ...startBody, email: undefined } });
  assert.equal(none.statusCode, 403);
  assert.equal(none.body.error, 'not_allowed');
  assert.equal(state.starts.length, 0);
});

test('allowlist email matches regardless of case', async () => {
  const { app } = setup();
  const res = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: { ...startBody, email: 'Host@Example.com' } });
  assert.equal(res.statusCode, 200);
});

test('a source over the word cap is refused by the start gate (413) and no run is recorded', async () => {
  const { app, state } = setup();
  const res = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: { ...startBody, text: 'a b c d e f g' } });
  assert.equal(res.statusCode, 413);
  assert.equal(res.body.error, 'source_too_long');
  assert.equal(state.active.size, 0);
});

test('start answers {run_id, project_id, status} and the run is started approved as the host user', async () => {
  const { app, state } = setup();
  const res = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: { ...startBody, extra: 'dropped' } });
  assert.equal(res.statusCode, 200);
  assert.deepEqual(res.body, { run_id: 'pg_new', project_id: 'project_new', status: 'running' });
  assert.equal(state.starts.length, 1);
  const { person, body, opts } = state.starts[0];
  assert.equal(person.id, 'u1');
  assert.equal(person.email, 'host@example.com');
  assert.equal(person.service, true, 'the run is flagged as host-started');
  assert.equal(person.jwt, null, 'a host run has no person session');
  assert.deepEqual(opts, { approved: true }, 'the host call is the approval');
  assert.deepEqual(body, { name: 'Story', text: 'one two three', project_id: undefined }, 'only name, text and project_id are passed on');
});

test('a second start for the same user is refused while the first is active', async () => {
  const { app, state } = setup();
  const first = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: startBody });
  assert.equal(first.statusCode, 200);
  const second = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: startBody });
  assert.equal(second.statusCode, 409);
  assert.equal(second.body.error, 'pregraph_already_running');
  assert.equal(state.starts.length, 2, 'the refusal came from the start gate, not a second run');
});

test('host run identity: service token and X-User-Id; a person-started run keeps its cloud token and no extra header', () => {
  const env = { STORY_ATOM_SERVICE_TOKEN: TOKEN };
  const host = serviceAuth(hostPerson({ user_id: 'u1', email: 'host@example.com' }), env);
  assert.deepEqual(host, { token: TOKEN, headers: { 'X-User-Id': 'u1' } });
  const person = { id: 'u1', email: 'host@example.com', name: 'N', jwt: 'person-jwt' };
  assert.equal(serviceAuth(person, env), null, 'no service identity for a person-started run');
  assert.deepEqual(serviceAuth(person, env) ?? {}, {}, 'the person run adds no headers');
});

test('GET: the owner sees the view; another user gets 404', async () => {
  const runs = [{ id: 'pg_1', user: 'u1', project: 'project_a', status: 'running', events: [{ type: 'stage2_mode', mode: 'binding' }], seen: { stage2_mode: { first: 1, last: 1 } }, result: null }];
  const { app } = setup({ runs });
  const owner = await send(app, 'GET', '/studio-internal/pregraph/:run_id', { headers: bearer(TOKEN), params: { run_id: 'pg_1' }, query: { user_id: 'u1' } });
  assert.equal(owner.statusCode, 200);
  assert.deepEqual(Object.keys(owner.body).sort(), ['blocked_reason', 'done', 'progress', 'project_id', 'resumable', 'run_id', 'stage', 'status'].sort());
  assert.equal(owner.body.run_id, 'pg_1');
  assert.equal(owner.body.stage, 'binding');
  assert.equal(owner.body.status, 'running');
  assert.equal(owner.body.done, false);
  assert.equal(owner.body.resumable, false);
  const other = await send(app, 'GET', '/studio-internal/pregraph/:run_id', { headers: bearer(TOKEN), params: { run_id: 'pg_1' }, query: { user_id: 'u2' } });
  assert.equal(other.statusCode, 404);
});

test('GET without user_id is refused (400)', async () => {
  const { app } = setup({ runs: [{ id: 'pg_1', user: 'u1', project: 'p', status: 'running', events: [], seen: {} }] });
  const res = await send(app, 'GET', '/studio-internal/pregraph/:run_id', { headers: bearer(TOKEN), params: { run_id: 'pg_1' }, query: {} });
  assert.equal(res.statusCode, 400);
});

test('resume: run_id goes to the resume path with the host identity; start is not called', async () => {
  const runs = [{ id: 'pg_1', user: 'u1', project: 'project_a', status: 'interrupted', events: [], seen: {} }];
  const { app, state } = setup({ runs });
  const res = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: { ...startBody, run_id: 'pg_1' } });
  assert.equal(res.statusCode, 200);
  assert.deepEqual(res.body, { run_id: 'pg_1', project_id: 'project_a', status: 'running' });
  assert.equal(state.starts.length, 0);
  assert.equal(state.resumes.length, 1);
  assert.equal(state.resumes[0].id, 'pg_1');
  assert.equal(state.resumes[0].person.service, true);
  assert.equal(state.resumes[0].person.id, 'u1');
});

test('resume of another user’s run is refused (404) and nothing resumes', async () => {
  const runs = [{ id: 'pg_1', user: 'u2', project: 'project_a', status: 'failed', events: [], seen: {} }];
  const { app } = setup({ runs });
  const res = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: { ...startBody, run_id: 'pg_1' } });
  assert.equal(res.statusCode, 404);
});

test('a run_id that is not a non-empty string is refused (400)', async () => {
  const { app } = setup();
  const res = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: { ...startBody, run_id: 7 } });
  assert.equal(res.statusCode, 400);
});

test('POST without user_id is refused (400)', async () => {
  const { app, state } = setup();
  const res = await send(app, 'POST', '/studio-internal/pregraph', { headers: bearer(TOKEN), body: { ...startBody, user_id: '' } });
  assert.equal(res.statusCode, 400);
  assert.equal(state.starts.length, 0);
});

test('stageOf: time_graph before Stage 2, binding once it starts, cleanup once a cleanup stage reports', () => {
  assert.equal(stageOf({ seen: { 'progress:stage1': { first: 1, last: 2 } }, events: [] }), 'time_graph');
  assert.equal(stageOf({ seen: { stage1_done: {}, stage2_mode: {} }, events: [] }), 'binding');
  assert.equal(stageOf({ seen: { stage2_mode: {}, 'binding_write:1': {} }, events: [] }), 'binding');
  assert.equal(stageOf({ seen: { stage2_mode: {}, 'progress:cleanup': {} }, events: [] }), 'cleanup');
  assert.equal(stageOf({ seen: { stage2_mode: {} }, events: [{ type: 'stage2_pass', pass: 'l5_pass' }] }), 'cleanup');
  assert.equal(stageOf({}), 'time_graph');
});

test('progressOf: time points from the newest Stage 1 batch, pass and round from Stage 2', () => {
  const state = { events: [
    { type: 'stage1_batch_saved', saved: 4, of: 12 },
    { type: 'stage1_batch_saved', saved: 8, of: 12 },
    { type: 'stage2_pass', mode: 'binding', pass: 'binding', round: 2 },
    { type: 'binding_write', round: 3 },
  ] };
  assert.deepEqual(progressOf(state), { time_points_saved: 8, time_points_total: 12, pass: 'binding', round: 2 });
  assert.deepEqual(progressOf({ events: [] }), { time_points_saved: null, time_points_total: null, pass: null, round: null });
});

test('runView: blocked_reason only for a blocked run, done only for a done run', () => {
  const blocked = runView({ id: 'pg_1', project: 'p', status: 'blocked', events: [], seen: {}, result: { blocked: true, reason: 'job covers unknown time points' } }, true);
  assert.equal(blocked.blocked_reason, 'job covers unknown time points');
  assert.equal(blocked.resumable, true);
  assert.equal(blocked.done, false);
  const done = runView({ id: 'pg_2', project: 'p', status: 'done', events: [], seen: {}, result: { done: true } }, false);
  assert.equal(done.done, true);
  assert.equal(done.blocked_reason, null);
  assert.equal(done.project_id, 'p');
});
