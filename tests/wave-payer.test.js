import test from 'node:test';
import assert from 'node:assert/strict';
import { mcpService, stack } from './stack.js';
import { users, PROJECT } from './helpers.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { assertPayer, PAYERS } from '../src/core/execution/payer.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { waveTools } from '../src/core/tools/waves.js';

// The Pay With account of a wave (wb6): stored on the wave, returned by every read, bound into the manifest the APPROVE press signs,
// and checked at dispatch before anything is claimed or submitted. Missing payer = today's behaviour. No provider is called here.

const WS = 'workspace_trailer';
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r; };
const payload = r => r._meta['mw/payload'];
const CAST = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' });
const SPEC = { provider: 'higgsfield', route: 'cast_turnaround', tool: 'generate_image', arguments: { params: { model: CAST.model, prompt: 'x', aspect_ratio: '16:9' } }, schema_hash: 'a'.repeat(64) };
const PAYER_CODES = ['runway_not_supported_yet', 'wallet_billing_not_supported_for_waves', 'payer_provider_mismatch'];

// Story Atom is wired (estimate_wave reads the workspace's required media from it); dispatch is enabled, no provider is connected.
async function stackWithDispatch(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  // An inline-app surface, so results carry their payload in _meta (mw/payload).
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { PROVIDER_DISPATCH_ENABLED: 'true', SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const call = s.call; s.call = (name, args) => call(name, args, { client: 'chatgpt' });
  s.sa = sa;
  return s;
}
// A wave request as the repository stores it (the same shape request_wave_approval sends), then its approval.
async function approvedWave(s, { payer, key, wave = 'references' }) {
  const req = { project_id: PROJECT, workspace_id: WS, wave, items: [CAST], idempotency_key: key, ...(payer === undefined ? {} : { payer }) };
  const w = await s.repo.wave(users[0], 'request', req);
  return s.repo.approveWave(users[0], w.wave_id, w.manifest_hash, w.version);
}
// An admitted wave job (prepare_wave_item's job, written through the execution store): it is approved at once.
const admit = (s, wave, key) => s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: key, wave_id: wave.wave_id, item_key: CAST.key, spec: SPEC });

test('the dispatch gate: missing payer and higgsfield on higgsfield pass; runway and wallet are refused; a provider mismatch is refused', () => {
  assert.deepEqual(PAYERS, ['higgsfield', 'wallet', 'runway']);
  assert.doesNotThrow(() => assertPayer(undefined, 'higgsfield'));
  assert.doesNotThrow(() => assertPayer(null, 'runway'), 'no payer is today\'s behaviour, whatever the provider');
  assert.doesNotThrow(() => assertPayer('higgsfield', 'higgsfield'));
  const refusal = (payer, provider, code, status) => assert.throws(() => assertPayer(payer, provider),
    e => e.message === code && e.status === status && e.details.reason === code, code);
  refusal('runway', 'higgsfield', 'runway_not_supported_yet', 501);
  refusal('runway', 'runway', 'runway_not_supported_yet', 501);
  refusal('wallet', 'higgsfield', 'wallet_billing_not_supported_for_waves', 501);
  refusal('higgsfield', 'runway', 'payer_provider_mismatch', 409);
  refusal('bogus', 'higgsfield', 'payer_provider_mismatch', 409);
});

test('request_wave_approval takes an optional payer; its schema refuses anything else', () => {
  const request = waveTools.find(t => t.name === 'request_wave_approval');
  const base = { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'wave-payer-schema' };
  for (const payer of PAYERS) assert.equal(request.input.safeParse({ ...base, payer }).success, true, payer);
  assert.equal(request.input.safeParse(base).success, true, 'payer is optional');
  assert.equal(request.input.safeParse({ ...base, payer: 'stripe' }).success, false);
});

test('the payer is stored on the wave and returned by the request, read_wave and estimate_wave; no payer stays null and binds nothing new', async t => {
  const s = await stackWithDispatch(t);
  const base = { project_id: PROJECT, workspace_id: WS, wave: 'references' };
  const req = await s.repo.wave(users[0], 'request', { ...base, items: [CAST], idempotency_key: 'wave-payer-0001', payer: 'higgsfield' });
  assert.equal(req.payer, 'higgsfield');
  assert.equal((await s.repo.wave(users[0], 'read', { project_id: PROJECT, wave_id: req.wave_id })).payer, 'higgsfield');
  const plain = await s.repo.wave(users[0], 'request', { ...base, items: [CAST], idempotency_key: 'wave-payer-0002' });
  assert.equal(plain.payer, null, 'a request without a payer has none');
  assert.notEqual(plain.manifest_hash, req.manifest_hash, 'the payer is part of the manifest the press approves');
  assert.equal((await s.repo.wave(users[0], 'read', { project_id: PROJECT, wave_id: plain.wave_id })).payer, null);
});

test('estimate_wave echoes the payer it was given and refuses an unknown one', async t => {
  const s = await stackWithDispatch(t);
  s.sa.require(users[0], PROJECT, WS, [{ node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' }]);
  const bad = await s.call('estimate_wave', { project_id: PROJECT, workspace_id: WS, wave: 'references', payer: 'stripe' });
  assert.equal(bad.isError, true);
  const est = (extra) => s.call('estimate_wave', { project_id: PROJECT, workspace_id: WS, wave: 'references', ...extra });
  assert.equal(payload(ok(await est({ payer: 'wallet' }))).payer, 'wallet');
  assert.equal(payload(ok(await est({}))).payer, null);
});

test('the SQL gateway refuses an unknown payer, and a repeated key with another payer is an idempotency conflict', async t => {
  const s = await stackWithDispatch(t);
  const base = { project_id: PROJECT, workspace_id: WS, wave: 'references', items: [CAST] };
  await assert.rejects(s.repo.wave(users[0], 'request', { ...base, idempotency_key: 'wave-payer-0003', payer: 'stripe' }), /invalid_request/);
  await s.repo.wave(users[0], 'request', { ...base, idempotency_key: 'wave-payer-0004', payer: 'higgsfield' });
  await assert.rejects(s.repo.wave(users[0], 'request', { ...base, idempotency_key: 'wave-payer-0004', payer: 'wallet' }), /idempotency_conflict/);
  await assert.rejects(s.repo.wave(users[0], 'request', { ...base, idempotency_key: 'wave-payer-0004' }), /idempotency_conflict/);
});

test('the APPROVE press binds the payer: a manifest from the same items without the payer is a revision conflict', async t => {
  const s = await stackWithDispatch(t);
  const base = { project_id: PROJECT, workspace_id: WS, items: [CAST], idempotency_key: 'wave-payer-0005' };
  const withPayer = await s.repo.wave(users[0], 'request', { ...base, wave: 'references', payer: 'higgsfield' });
  const without = await s.repo.wave(users[0], 'request', { ...base, wave: 'output', idempotency_key: 'wave-payer-0006' });
  await assert.rejects(s.repo.approveWave(users[0], withPayer.wave_id, without.manifest_hash, withPayer.version), /REVISION_CONFLICT/);
  const approved = await s.repo.approveWave(users[0], withPayer.wave_id, withPayer.manifest_hash, withPayer.version);
  assert.deepEqual([approved.state, approved.payer], ['approved', 'higgsfield']);
});

test('dispatch of a wave job refuses wallet and runway before anything is claimed, and the job stays approved', async t => {
  const s = await stackWithDispatch(t);
  for (const [payer, code] of [['wallet', 'wallet_billing_not_supported_for_waves'], ['runway', 'runway_not_supported_yet']]) {
    const wave = await approvedWave(s, { payer, key: 'wave-payer-' + payer + '-1', wave: payer === 'wallet' ? 'references' : 'cover' });
    const job = await admit(s, wave, 'wave-payer-job-' + payer);
    assert.equal(job.state, 'approved');
    const r = await s.call('execute_provider_job', { project_id: PROJECT, job_id: job.job_id, expected_version: job.version });
    assert.equal(r.isError, true);
    assert.equal(r.structuredContent.code, code);
    assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'approved', 'nothing was claimed');
  }
});

test('dispatch of a wave job whose item provider is not the payer\'s is refused as a mismatch', async t => {
  const s = await stackWithDispatch(t);
  const wave = await approvedWave(s, { payer: 'higgsfield', key: 'wave-payer-mismatch-1' });
  const job = await s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'wave-payer-job-mm', wave_id: wave.wave_id, item_key: CAST.key, spec: { ...SPEC, provider: 'runway' } });
  const r = await s.call('execute_provider_job', { project_id: PROJECT, job_id: job.job_id, expected_version: job.version });
  assert.equal(r.structuredContent.code, 'payer_provider_mismatch');
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'approved');
});

test('dispatch of a higgsfield-paid or unpaid wave job passes the gate: it reaches today\'s provider path, not a payer refusal', async t => {
  const s = await stackWithDispatch(t);
  for (const [payer, key] of [['higgsfield', 'wave-payer-hf-1'], [undefined, 'wave-payer-none-1']]) {
    const wave = await approvedWave(s, { payer, key, wave: payer ? 'references' : 'output' });
    const job = await admit(s, wave, 'wave-payer-job-' + key);
    const r = await s.call('execute_provider_job', { project_id: PROJECT, job_id: job.job_id, expected_version: job.version });
    const code = r.structuredContent?.code ?? null;
    assert.ok(!PAYER_CODES.includes(code), (payer ?? 'no payer') + ' must not be refused as a payer: ' + code);
    assert.notEqual(code, null, 'no provider connection here, so the call fails after the gate');
    assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'approved', 'nothing was claimed');
  }
});
