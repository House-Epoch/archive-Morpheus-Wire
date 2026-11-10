import test from 'node:test';
import assert from 'node:assert/strict';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { users, PROJECT } from './helpers.js';
import { ROUTES_NOT_READY, ROUTE_NOT_READY_REASONS, notReadyEntry } from '../src/core/execution/routes.js';
import { workflowContract } from '../src/core/tools/doctrine.js';
import { loadConfig } from '../src/core/config.js';

// EJ 2026-10-27: routes with no built-in prompt that the first end-to-end test does not use are marked not ready, so the agent
// cannot start them as if supported. The production default (env ROUTES_NOT_READY unset) is pinned here.
const WS = 'workspace_trailer';
async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' },
    env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, ROUTES_NOT_READY: 'cast_state,person_age,condition,comic_page,clip_extend', PROVIDER_DISPATCH_ENABLED: 'true' } }); t.after(s.close);
  const call = s.call; s.call = (name, args) => call(name, args, { client: 'chatgpt' });
  sa.state.tokens.set(s.token, { user_id: users[0] });
  return { sa, s };
}

test('the default list: the five not-ready routes (clip is ready once the native video key is set); the env can name others or none', () => {
  assert.deepEqual([...ROUTES_NOT_READY].sort(), ['clip_extend']);
  const svc = { role: 'mcp', defaultOrigin: 'https://plugin.test' };
  assert.equal(loadConfig({ PUBLIC_ORIGIN: 'https://plugin.test', HIGGSFIELD_API_KEY: 'id:secret' }, svc).routesNotReady, ROUTES_NOT_READY);
  assert.ok(loadConfig({ PUBLIC_ORIGIN: 'https://plugin.test' }, svc).routesNotReady.has('clip'), 'no native video key: clip is not ready (native-clip.test.js)');
  assert.equal(loadConfig({ PUBLIC_ORIGIN: 'https://plugin.test', ROUTES_NOT_READY: '' }, svc).routesNotReady.size, 0);
  const contract = workflowContract({ routesNotReady: ROUTES_NOT_READY });
  assert.ok(contract.routes.includes('clip') && !contract.routes.includes('clip_extend') && contract.routes.includes('board_frame') && contract.routes.includes('wardrobe') && contract.routes.includes('cast_state') && contract.routes.includes('comic_page'));
});

test('prepare_provider_job refuses a route not ready, in plain words; a clip with an unapproved board is advised, then meets the provider check', async t => {
  const { s } = await wired(t);
  const r = await s.call('prepare_provider_job', { project_id: PROJECT, workspace_id: WS, provider: 'higgsfield', route: 'comic_page', tool: 'generate_image', prompt: 'x', idempotency_key: 'not-ready-0001' });
  assert.equal(r.structuredContent.code, 'route_not_ready');
  assert.match(r.content[0].text, /^route_not_ready: Comic pages are not available yet: no tested page engine on the native route\. Nothing was started/);
  assert.deepEqual(r.structuredContent.details, { route: 'comic_page', reason: ROUTE_NOT_READY_REASONS.comic_page });
  const clip = await s.call('prepare_provider_job', { project_id: PROJECT, workspace_id: WS, provider: 'higgsfield', route: 'clip', node: 'board_0001', tool: 'generate_video', prompt: 'x', idempotency_key: 'not-ready-0002' });
  // The unapproved board is an advisory now (storyboard_not_approved is a warning, not a refusal): the clip gets past the gate
  // and stops at the provider's own key check, which this harness has no key for.
  assert.equal(clip.structuredContent.code, 'higgsfield_key_not_configured');
});

test('a wave leaves a not-ready slot out as unrouted route_not_ready and prices the rest', async t => {
  const { sa, s } = await wired(t);
  sa.require(users[0], PROJECT, WS, [{ node: 'location_kitchen', slot: 'location_draft', kind: 'location' }, { node: 'state_julie_wet', slot: 'cast_state', kind: 'state' }]);
  const r = await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'not-ready-wave-01' });
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  const data = r._meta['mw/payload'];
  assert.deepEqual(data.items.map(i => i.route), ['location_draft']);
  assert.deepEqual(data.unrouted, [{ node: 'state_julie_wet', slot: 'cast_state', ...notReadyEntry('cast_state') }]);
  assert.equal(data.unrouted[0].code, 'route_not_ready');
  assert.equal(data.unrouted[0].reason, ROUTE_NOT_READY_REASONS.cast_state);
});

test('every not-ready route has its own plain reason in the one table, and a refusal carries {route, reason}', () => {
  for (const name of ROUTES_NOT_READY) {
    const reason = ROUTE_NOT_READY_REASONS[name];
    assert.match(reason, /^[A-Z].* not available yet: .*\.$/, name);
    assert.deepEqual(notReadyEntry(name), { code: 'route_not_ready', route: name, reason });
  }
  assert.equal(new Set(Object.values(ROUTE_NOT_READY_REASONS)).size, Object.keys(ROUTE_NOT_READY_REASONS).length, 'each reason is specific to its route');
  assert.equal(ROUTE_NOT_READY_REASONS.frame_edit, 'Frame edits are not available yet: no tested edit engine on the native route.');
});

test('prepare_wave_item meets the same gate: a wave item on a not-ready route is refused route_not_ready', async () => {
  const { prepareWaveItem } = await import('../src/core/tools/execution.js');
  const wave = { state: 'approved', workspace_id: WS, project_id: PROJECT, wave_id: 'wave_nr', items: [{ key: 'i1', route: 'cast_state', node: 'state_x', slot: 'cast_state', kind: 'state' }] };
  const ctx = { owner: users[0], config: { routesNotReady: new Set(['cast_state', ...ROUTES_NOT_READY]) }, repo: { wave: async () => wave }, storyAtom: {} };
  await assert.rejects(prepareWaveItem(ctx, { project_id: PROJECT, wave_id: 'wave_nr', item: 'i1', idempotency_key: 'not-ready-item-1' }),
    e => e.message === 'route_not_ready' && e.details.route === 'cast_state' && e.details.reason === ROUTE_NOT_READY_REASONS.cast_state);
});
