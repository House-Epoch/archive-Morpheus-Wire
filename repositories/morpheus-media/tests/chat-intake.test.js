import test from 'node:test';
import assert from 'node:assert/strict';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { users, PROJECT } from './helpers.js';

// Graceful chat intake (EJ Q1): a call without workspace_id takes the project's only workspace from Story Atom; with several
// or none it is refused with workspace_required and plain words the chat can act on. Refusals carry their details.
const WS = 'workspace_trailer';
async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const call = s.call; s.call = (name, args) => call(name, args, { client: 'chatgpt' });
  sa.state.tokens.set(s.token, { user_id: users[0] });
  sa.require(users[0], PROJECT, WS, [{ node: 'location_kitchen', slot: 'location_draft', kind: 'location' }]);
  return { sa, s };
}
const ask = (s, extra = {}) => s.call('request_wave_approval', { project_id: PROJECT, wave: 'references', idempotency_key: 'wave-intake-01', ...extra });

test('one workspace: the call without workspace_id runs on it and says so', async t => {
  const { sa, s } = await wired(t);
  sa.state.workspaces.set(PROJECT, [{ workspace_id: WS, name: 'Trailer' }]);
  const r = await ask(s);
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  assert.equal(r._meta['mw/payload'].workspace_id, WS);
  assert.match(r.content[0].text, /Workspace workspace_trailer \(the project's only workspace\)/);
  assert.ok(sa.state.calls.some(c => c.path === '/internal/project_workspaces' && c.body.project_id === PROJECT && c.user === users[0]));
});

test('several workspaces: refused with workspace_required, the choices, and what to do', async t => {
  const { sa, s } = await wired(t);
  sa.state.workspaces.set(PROJECT, [{ workspace_id: WS, name: 'Trailer' }, { workspace_id: 'workspace_pilot', name: 'Pilot' }]);
  const r = await ask(s);
  assert.equal(r.isError, true);
  assert.equal(r.structuredContent.code, 'workspace_required');
  assert.deepEqual(r.structuredContent.details.workspaces.map(w => w.workspace_id), [WS, 'workspace_pilot']);
  assert.match(r.content[0].text, /^workspace_required: This project has several workspaces: workspace_trailer \(Trailer\), workspace_pilot \(Pilot\)\. Ask the person which one/);
});

test('Story Atom cannot list workspaces: refused plainly; a call that names its workspace never asks', async t => {
  const { sa, s } = await wired(t);
  const r = await ask(s);
  assert.equal(r.structuredContent.code, 'workspace_required');
  assert.match(r.content[0].text, /Send workspace_id/);
  const named = await ask(s, { workspace_id: WS, idempotency_key: 'wave-intake-02' });
  assert.equal(named.isError, undefined, named.content?.[0]?.text);
  assert.equal(sa.state.calls.filter(c => c.path === '/internal/project_workspaces').length, 1);
});

test('a refusal with details reaches the chat in plain words: storyboard_not_approved names the board and the next step', async t => {
  const { s } = await wired(t);
  const r = await s.call('approve_storyboard', { project_id: PROJECT, workspace_id: WS, board: 'board_0001' });
  assert.equal(r.isError, true);
  // Without the review store's rows the board has no reviewed frames yet.
  assert.equal(r.structuredContent.code, 'storyboard_not_found');
  assert.match(r.content[0].text, /^storyboard_not_found: No reviewed frames for board_0001 yet/);
  assert.equal(r.structuredContent.details.board, 'board_0001');
});
