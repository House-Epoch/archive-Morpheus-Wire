// chat-13 (Nik, D2): a wave or job started with no provider named runs on the provider selected in the person's account;
// a named provider overrides it. What reaches Morpheus Wire media is the `provider` argument of prepare_wave_item.
import test from 'node:test';
import assert from 'node:assert/strict';
import { PROVIDERS, providerArg, providerFix, resolveProvider } from './provider-choice.mjs';
import { createWaveApprovals, prepareWaveItems } from './waves.mjs';
import { runWaveNow } from './tools.mjs';

const PROJECT = 'project_abc123';
const WS = 'ws_main';
const WAVE = 'wave_' + 'c3'.repeat(16);
const HASH = 'e1'.repeat(32);
const A = { id: 'alice' };

/** The server's wiring (studio/server.mjs): approvals read the account's selection; items are prepared on the wave's provider. */
function studio({ selected = 'wallet', refuse = null } = {}) {
  const saved = { project_id: PROJECT, workspace_id: WS, wave_id: WAVE, manifest_hash: HASH, version: 2, state: 'pending_approval', items: [] };
  const sdk = [];
  const call = async (person, name, args) => {
    sdk.push({ name, args });
    if (name === 'get_approval_state') return { structuredContent: { ...saved } };
    if (name === 'story_atom_approve') return { structuredContent: {}, _meta: { 'story_atom/press_ticket': 'T', 'story_atom/approval': { manifest_hash: HASH, expected_version: 2, ticket_expires_at: new Date(Date.now() + 60000).toISOString() } } };
    if (name === 'story_atom_press') { saved.state = 'approved'; return { structuredContent: { ok: true } }; }
    throw new Error('unexpected ' + name);
  };
  const prefs = { payer: selected };
  const waves = createWaveApprovals({ call, providerOf: async (person, named) => resolveProvider(named, prefs.payer) });
  const media = [];
  const tools = {
    async call(name, args) {
      media.push({ name, args });
      if (name === 'read_wave') return { structuredContent: { items: [{ key: 'board_1:board_frame:time_point_0001' }, { key: 'board_1:board_frame:time_point_0002' }] } };
      if (name === 'prepare_wave_item') return refuse ? { isError: true, structuredContent: { code: refuse } } : { structuredContent: { ok: true } };
      throw new Error('unexpected ' + name);
    },
  };
  let rest = null;
  const runWave = async ({ project_id, workspace_id, wave_id, provider }) => {
    const body = { project_id, workspace_id, wave_id, ...(provider ? { provider } : {}) };
    const out = await waves.run(A, body);
    const first = await prepareWaveItems({ tools, project_id, wave_id, provider: out.provider, log: () => {}, onRest: p => { rest = p; } });
    return first?.fix ? { ...out, outcome: 'failed', error: first.code, fix: first.fix } : out;
  };
  const prepared = async () => { await rest; return media.filter(m => m.name === 'prepare_wave_item').map(m => m.args); };
  return { waves, runWave, sdk, media, prepared, prefs };
}
const requested = { approve: { project_id: PROJECT, workspace_id: WS, wave_id: WAVE } };

test('no provider named: the wave carries the account\'s selected provider to every media request', async () => {
  const t = studio({ selected: 'higgsfield' });
  const run = await runWaveNow({ runWave: t.runWave }, requested, PROJECT);
  assert.equal(run.outcome, 'approved');
  assert.equal(run.provider, 'higgsfield');
  const args = await t.prepared();
  assert.equal(args.length, 2);
  assert.ok(args.every(a => a.provider === 'higgsfield'), 'each prepare_wave_item names the selected provider');
  t.waves.close();
});

test('no provider named and the Morpheus Wallet selected: the media request names morpheus_wallet (Morpheus Wire hosted routes)', async () => {
  const t = studio({ selected: 'wallet' });
  const run = await runWaveNow({ runWave: t.runWave }, requested, PROJECT);
  assert.equal(run.provider, 'wallet');
  const args = await t.prepared();
  assert.equal(args.length, 2);
  // Named, because Morpheus Wire runs a call with no provider on the account's selection, which it reads itself.
  assert.ok(args.every(a => a.provider === 'morpheus_wallet'));
  t.waves.close();
});

test('a named provider overrides the account selection, both ways', async () => {
  const toWallet = studio({ selected: 'higgsfield' });
  assert.equal((await runWaveNow({ runWave: toWallet.runWave }, requested, PROJECT, 'wallet')).provider, 'wallet');
  assert.ok((await toWallet.prepared()).every(a => a.provider === 'morpheus_wallet'));
  toWallet.waves.close();
  const toHiggsfield = studio({ selected: 'wallet' });
  assert.equal((await runWaveNow({ runWave: toHiggsfield.runWave }, requested, PROJECT, 'higgsfield')).provider, 'higgsfield');
  assert.ok((await toHiggsfield.prepared()).every(a => a.provider === 'higgsfield'));
  toHiggsfield.waves.close();
});

test('the API route: preview and approve read the selection, and body.provider overrides it', async () => {
  const t = studio({ selected: 'runway' });
  const body = { project_id: PROJECT, workspace_id: WS, wave_id: WAVE };
  assert.equal((await t.waves.preview(A, body)).provider, 'runway');
  assert.equal((await t.waves.approve(A, { ...body, provider: 'higgsfield' })).provider, 'higgsfield');
  t.waves.close();
});

test('a switched selection never refuses the press (no payer_changed) and no payer goes to the approval', async () => {
  const t = studio({ selected: 'higgsfield' });
  const body = { project_id: PROJECT, workspace_id: WS, wave_id: WAVE };
  await t.waves.preview(A, body);
  t.prefs.payer = 'wallet';
  const v = await t.waves.approve(A, body);
  assert.equal(v.outcome, 'approved');
  assert.equal(v.provider, 'wallet');
  assert.ok(!('payer' in t.sdk.find(c => c.name === 'story_atom_approve').args));
  t.waves.close();
});

test('a provider auth refusal comes back to the chat with the fix in words; the rest of the wave is not sent', async () => {
  const t = studio({ selected: 'higgsfield', refuse: 'provider_not_connected' });
  const run = await runWaveNow({ runWave: t.runWave }, requested, PROJECT);
  assert.equal(run.outcome, 'failed');
  assert.equal(run.error, 'provider_not_connected');
  assert.match(run.tell, /Higgsfield .*not connected.*Connectors page.*Morpheus Wallet/);
  assert.equal((await t.prepared()).length, 1);
  t.waves.close();
});

test('any other refusal is not dressed as a provider problem, and the rest of the wave is still prepared', async () => {
  const t = studio({ selected: 'higgsfield', refuse: 'preset_field_missing' });
  const run = await runWaveNow({ runWave: t.runWave }, requested, PROJECT);
  assert.equal(run.outcome, 'approved');
  assert.equal(run.tell, undefined);
  assert.equal((await t.prepared()).length, 2);
  t.waves.close();
});

test('provider-choice: names, arguments and fixes', () => {
  assert.deepEqual(PROVIDERS, ['wallet', 'higgsfield', 'runway']);
  assert.equal(resolveProvider(undefined, 'runway'), 'runway');
  assert.equal(resolveProvider('higgsfield', 'wallet'), 'higgsfield');
  assert.equal(resolveProvider('stripe', 'higgsfield'), 'higgsfield');
  assert.equal(resolveProvider(undefined, undefined), 'wallet');
  assert.deepEqual(providerArg('wallet'), { provider: 'morpheus_wallet' }, 'the Wallet is named: a call with no provider runs on the account selection');
  assert.deepEqual(providerArg(undefined), {});
  assert.deepEqual(providerArg('higgsfield'), { provider: 'higgsfield' });
  assert.deepEqual(providerArg('runway'), { provider: 'runway' });
  assert.match(providerFix('provider_not_connected', 'runway'), /Connect Runway on the Connectors page/);
  assert.match(providerFix('invalid_provider', 'runway'), /Runway cannot make this yet/);
  assert.equal(providerFix('preset_field_missing', 'higgsfield'), null);
});
