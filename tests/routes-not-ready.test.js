import test from 'node:test';
import assert from 'node:assert/strict';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { users, PROJECT } from './helpers.js';
import { ROUTES_NOT_READY } from '../src/core/execution/routes.js';
import { workflowContract } from '../src/core/tools/doctrine.js';
import { loadConfig } from '../src/core/config.js';

// EJ 2026-10-27: routes with no built-in prompt that the first end-to-end test does not use are marked not ready, so the agent
// cannot start them as if supported. The production default (env ROUTES_NOT_READY unset) is pinned here.
const WS = 'workspace_trailer';
async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' },
    env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, ROUTES_NOT_READY: undefined, PROVIDER_DISPATCH_ENABLED: 'true' } }); t.after(s.close);
  const call = s.call; s.call = (name, args) => call(name, args, { client: 'chatgpt' });
  sa.state.tokens.set(s.token, { user_id: users[0] });
  return { sa, s };
}

test('the default list: the eight EJ named (clip is ready once the native video key is set); the env can name others or none', () => {
  assert.deepEqual([...ROUTES_NOT_READY].sort(), ['cast_state', 'clip_extend', 'comic_page', 'condition', 'frame_edit', 'frame_regenerate', 'person_age', 'wardrobe']);
  const svc = { role: 'mcp', defaultOrigin: 'https://plugin.test' };
  assert.equal(loadConfig({ PUBLIC_ORIGIN: 'https://plugin.test', HIGGSFIELD_API_KEY: 'id:secret' }, svc).routesNotReady, ROUTES_NOT_READY);
  assert.ok(loadConfig({ PUBLIC_ORIGIN: 'https://plugin.test' }, svc).routesNotReady.has('clip'), 'no native video key: clip is not ready (native-clip.test.js)');
  assert.equal(loadConfig({ PUBLIC_ORIGIN: 'https://plugin.test', ROUTES_NOT_READY: '' }, svc).routesNotReady.size, 0);
  const contract = workflowContract({ routesNotReady: ROUTES_NOT_READY });
  assert.ok(contract.routes.includes('clip') && !contract.routes.includes('clip_extend') && contract.routes.includes('storyboard') && contract.routes_not_ready.includes('frame_regenerate'));
});

test('prepare_provider_job refuses a route not ready, in plain words; a clip still meets the storyboard gate first', async t => {
  const { s } = await wired(t);
  const r = await s.call('prepare_provider_job', { project_id: PROJECT, workspace_id: WS, provider: 'higgsfield', route: 'comic_page', tool: 'generate_image', prompt: 'x', idempotency_key: 'not-ready-0001' });
  assert.equal(r.structuredContent.code, 'route_not_ready');
  assert.match(r.content[0].text, /^route_not_ready: This step \(comic_page\) is not ready yet/);
  const clip = await s.call('prepare_provider_job', { project_id: PROJECT, workspace_id: WS, provider: 'higgsfield', route: 'clip', node: 'board_0001', tool: 'generate_video', prompt: 'x', idempotency_key: 'not-ready-0002' });
  assert.equal(clip.structuredContent.code, 'storyboard_not_approved');
});

test('a wave leaves a not-ready slot out as unrouted route_not_ready and prices the rest', async t => {
  const { sa, s } = await wired(t);
  sa.require(users[0], PROJECT, WS, [{ node: 'location_kitchen', slot: 'location_draft', kind: 'location' }, { node: 'state_julie_wet', slot: 'cast_state', kind: 'state' }]);
  const r = await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'not-ready-wave-01' });
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  const data = r._meta['mw/payload'];
  assert.deepEqual(data.items.map(i => i.route), ['location_draft']);
  assert.deepEqual(data.unrouted, [{ node: 'state_julie_wet', slot: 'cast_state', reason: 'route_not_ready' }]);
});
