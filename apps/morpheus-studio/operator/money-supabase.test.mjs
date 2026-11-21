import './test-fast-image-gate.mjs';   // first: no real 10 s image spacing in tests
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createFakeRest } from './db/fake-supabase.mjs';
import {
  createSupabaseAnswerLog, createSupabaseCostLog, createSupabaseExploreStore, createSupabaseImageStore,
  createSupabasePrefs, createSupabaseWallet,
} from './db/money.mjs';
import { createMoney } from './money.mjs';
import { studioBackend } from './db/client.mjs';
import { createImages } from './images.mjs';
import { makeExploreImages, exploreFile } from './explore-images.mjs';
import { PAYERS } from './higgsfield.mjs';

const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4]);
const KEY = 'sk-test-secret-key';
const REQ = '123e4567-e89b-12d3-a456-426614174000';

const prompts = n => Array.from({ length: n }, (_, i) => ({ label: 'Option ' + (i + 1), prompt: 'warm film look ' + (i + 1) }));
// Exploration runs on Replicate (Nik 2026-10-31): a finished prediction and its output picture.
const EXPLORE_PNG = await (await import('sharp')).default({ create: { width: 8, height: 8, channels: 3, background: '#123' } }).png().toBuffer();
function explorer() {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    if (String(url) === 'https://replicate.delivery/x/out.png') return { ok: true, status: 200, arrayBuffer: async () => EXPLORE_PNG };
    calls.push(JSON.parse(init.body));
    return { ok: true, status: 201, json: async () => ({ id: 'predabcdefgh12', status: 'succeeded', output: 'https://replicate.delivery/x/out.png' }) };
  };
  return { calls, fetchImpl };
}

test('prefs: defaults, independent saves, validation, same as the file backend', async () => {
  const prefs = createSupabasePrefs({ rest: createFakeRest() });
  assert.deepEqual(await prefs.get('u1'), { use_subscription: false, payer: 'wallet' });
  assert.deepEqual(PAYERS, ['wallet', 'higgsfield', 'runway']);
  assert.deepEqual(await prefs.set('u1', { payer: 'runway' }), { use_subscription: false, payer: 'runway' });
  assert.deepEqual(await prefs.set('u1', { use_subscription: true }), { use_subscription: true, payer: 'runway' });
  assert.deepEqual(await prefs.get('u1'), { use_subscription: true, payer: 'runway' });
  assert.deepEqual(await prefs.get('u2'), { use_subscription: false, payer: 'wallet' });
  await assert.rejects(prefs.set('u1', { payer: 'stripe' }), /invalid_payer/);
  await assert.rejects(prefs.set('u1', { use_subscription: 'yes' }), /invalid_use_subscription/);
  await assert.rejects(prefs.set('u1', {}), /invalid_use_subscription/);
  await assert.rejects(prefs.get('../x'), /invalid_user/);
});

test('costs: one row per entry, owner-scoped, unattributed when no user is given', async () => {
  const rest = createFakeRest();
  const costs = createSupabaseCostLog({ rest });
  await costs.record({ kind: 'model', user: 'u1', project: 'p1', ms: 12 });
  await costs.record({ kind: 'stage1_summary', tokens: 5 });
  const [a, b] = rest.tables.studio_costs;
  assert.equal(a.user_id, 'u1'); assert.equal(a.kind, 'model'); assert.equal(a.project_id, 'p1');
  assert.equal(a.entry.ms, 12); assert.match(a.at, /^\d{4}-\d\d-\d\dT/);
  assert.equal(b.user_id, 'unattributed'); assert.equal(b.project_id, null);
});

test('answers: stored whole with the model response id and calls', async () => {
  const rest = createFakeRest();
  await createSupabaseAnswerLog({ rest }).record({ at: '2026-10-24T10:00:00.000Z', stage: 'time_graph', api: 'responses', model: 'gpt-6-luna', id: 'resp_1', text: 'full answer', calls: [{ name: 'x' }] });
  const [row] = rest.tables.studio_answers;
  assert.deepEqual({ user_id: row.user_id, at: row.at, stage: row.stage, model: row.model, response_id: row.response_id, text: row.text, calls: row.calls },
    { user_id: 'unattributed', at: '2026-10-24T10:00:00.000Z', stage: 'time_graph', model: 'gpt-6-luna', response_id: 'resp_1', text: 'full answer', calls: [{ name: 'x' }] });
});

test('explore: bytes round-trip, owner-only read, and the daily cap counts today only', async () => {
  const rest = createFakeRest();
  const store = createSupabaseExploreStore({ rest });
  const { calls, fetchImpl } = explorer();
  const out = await makeExploreImages({ person: 'u1', project: 'p1', prompts: prompts(2), replicateToken: KEY, fetchImpl, store });
  assert.equal(out.length, 2);
  assert.equal(calls.length, 2);
  assert.equal(calls[0].input.width, 992, 'Z-Image Turbo, no input image');
  assert.equal(rest.tables.studio_explore_usage.length, 2);
  const file = await exploreFile({ person: 'u1', id: out[0].id, store });
  assert.equal(Buffer.from(file.bytes).subarray(1, 4).toString('latin1'), 'PNG'); assert.equal(file.contentType, 'image/png');
  assert.equal(await exploreFile({ person: 'intruder', id: out[0].id, store }), null);
  assert.equal(await exploreFile({ person: 'u1', id: '../../x', store }), null);
  // Yesterday's usage does not count; today's does.
  rest.tables.studio_explore_usage.push({ user_id: 'old', project_id: 'p', image_id: 'ex_000000000000', at: '2000-01-01T00:00:00.000Z' });
  assert.equal(await store.usedToday('old'), 0);
  assert.equal(await store.usedToday('u1'), 2);
});

test('explore: no daily cap on the Supabase backend either (Nik 2026-10-25); every image is still recorded', async () => {
  const store = createSupabaseExploreStore({ rest: createFakeRest() });
  const { fetchImpl } = explorer();
  for (let i = 0; i < 7; i++) await makeExploreImages({ person: 'heavy', project: 'p', prompts: prompts(4), replicateToken: KEY, fetchImpl, store });
  const more = await makeExploreImages({ person: 'heavy', project: 'p', prompts: prompts(1), replicateToken: KEY, fetchImpl, store });
  assert.equal(more.length, 1);
  assert.equal(await store.usedToday('heavy'), 29);
  const results = await Promise.allSettled(Array.from({ length: 7 }, () => makeExploreImages({ person: 'racer', project: 'p', prompts: prompts(4), replicateToken: KEY, fetchImpl, store })));
  assert.equal(results.filter(r => r.status === 'fulfilled').length, 7);
});

test('images: request, approve, done, and bytes served from the Supabase store with the real wallet', async () => {
  const rest = createFakeRest();
  const wallet = createSupabaseWallet({ rest });
  await wallet.seed('u1', 10, 'dev-seed');
  const higgsfield = {
    async submitFlare() { return { request_id: REQ }; },
    async status() { return { status: 'completed', images: [{ url: 'https://cdn.example/out.png' }] }; },
  };
  const fetchImpl = async () => new Response(PNG, { status: 200, headers: { 'content-type': 'image/png' } });
  const dir = await mkdtemp(path.join(tmpdir(), 'images-sb-'));
  const images = createImages({
    dir, wallet, higgsfield, pollMs: 0, sleep: async () => {}, fetchImpl, store: createSupabaseImageStore({ rest }),
  });
  const v = await images.request('u1', { project_id: 'project_one', prompt: 'a red fox' });
  await images.approve('u1', v.image_id, { person: 'p1' });
  await images.jobOf(v.image_id);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'done'); assert.equal(done.credits_spent, 2.75); assert.equal(done.has_file, true);
  const summary = await wallet.summary('u1');
  assert.equal(summary.balance, 7.25); assert.equal(summary.held, 0);
  const f = await images.filePath('u1', v.image_id);
  assert.deepEqual(f.bytes, PNG); assert.equal(f.contentType, 'image/png');
  await assert.rejects(images.get('intruder', v.image_id), { status: 404 });
  assert.equal(rest.tables.studio_image_jobs[0].user_id, 'u1');
  assert.ok(!JSON.stringify(done).includes('hold_'));
  assert.ok(!JSON.stringify(rest.tables.studio_image_jobs).includes(dir));
});

test('money factory: supabase backend exposes every store; the file backend keeps the old files', async () => {
  const rest = createFakeRest();
  const sb = createMoney({ backend: 'supabase', rest });
  for (const k of ['wallet', 'prefs', 'costs', 'answers', 'explore', 'images']) assert.ok(sb[k], k);
  assert.throws(() => createMoney({ backend: 'supabase', rest: null }), /supabase_not_configured/);
  const dir = await mkdtemp(path.join(tmpdir(), 'money-'));
  const file = createMoney({ backend: 'file', dir });
  await file.costs.record({ kind: 'model', user: 'u1' });
  await file.answers.record({ at: 'x', text: 'y' });
  assert.match(await readFile(path.join(dir, 'studio-costs.jsonl'), 'utf8'), /"kind":"model"/);
  assert.equal((await readFile(path.join(dir, 'answers.jsonl'), 'utf8')).trim(), '{"at":"x","text":"y"}');
});

test('studioBackend: Supabase only when both URL and secret key are set and STUDIO_STORE is not file', () => {
  assert.equal(studioBackend({ SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: 's' }), 'supabase');
  assert.equal(studioBackend({ SUPABASE_URL: 'https://x.supabase.co' }), 'file');
  assert.equal(studioBackend({ SUPABASE_SECRET_KEY: 's' }), 'file');
  assert.equal(studioBackend({ SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: 's', STUDIO_STORE: 'file' }), 'file');
  assert.equal(studioBackend({}), 'file');
});
