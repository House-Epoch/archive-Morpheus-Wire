import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, appendFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createFileWallet, createMemoryWallet, LABELS } from './wallet.mjs';
import { createSupabaseWallet } from './db/money.mjs';
import { createFakeRest } from './db/fake-supabase.mjs';

const backends = {
  memory: async () => createMemoryWallet(),
  file: async () => createFileWallet(await mkdtemp(path.join(os.tmpdir(), 'wallet-'))),
  supabase: async () => createSupabaseWallet({ rest: createFakeRest() }),
};
const rejects = (p, status, message) => assert.rejects(p, e => e.status === status && (!message || e.message === message));

for (const [name, make] of Object.entries(backends)) {
  test(`${name}: seed then summary math`, async () => {
    const w = await make();
    assert.deepEqual(await w.summary('u1'), { balance: 0, available: 0, held: 0, entries: [] });
    const e = await w.seed('u1', 100, 'dev-seed');
    assert.equal(e.type, 'seed'); assert.equal(e.label, LABELS.seed); assert.equal(e.amount, 100); assert.equal(e.seq, 1);
    const s = await w.summary('u1');
    assert.equal(s.balance, 100); assert.equal(s.available, 100); assert.equal(s.held, 0);
    assert.equal(await w.hasSeed('u1', 'dev-seed'), true);
    assert.equal(await w.hasSeed('u1', 'other'), false);
  });

  test(`${name}: hold reduces available not balance`, async () => {
    const w = await make();
    await w.seed('u1', 100);
    const h = await w.hold('u1', 5, 'img');
    assert.match(h.hold_id, /^hold_[0-9a-f]{32}$/); assert.equal(h.amount, 5);
    const s = await w.summary('u1');
    assert.equal(s.balance, 100); assert.equal(s.available, 95); assert.equal(s.held, 5);
  });

  test(`${name}: settle debits actual and returns remainder`, async () => {
    const w = await make();
    await w.seed('u1', 100);
    const h = await w.hold('u1', 5);
    assert.deepEqual(await w.settle('u1', h.hold_id, 0.5), { debited: 0.5, returned: 4.5 });
    const s = await w.summary('u1');
    assert.equal(s.balance, 99.5); assert.equal(s.available, 99.5); assert.equal(s.held, 0);
    assert.deepEqual(s.entries.map(e => e.label), [LABELS.release, LABELS.debit, LABELS.hold, LABELS.seed]);
    assert.deepEqual(s.entries.map(e => e.seq), [4, 3, 2, 1]);
    assert.equal(s.entries[0].hold_id, h.hold_id);
  });

  test(`${name}: settle with zero actual writes only a release; full actual only a debit`, async () => {
    const w = await make();
    await w.seed('u1', 10);
    const a = await w.hold('u1', 2);
    assert.deepEqual(await w.settle('u1', a.hold_id, 0), { debited: 0, returned: 2 });
    const b = await w.hold('u1', 2);
    assert.deepEqual(await w.settle('u1', b.hold_id, 2), { debited: 2, returned: 0 });
    const s = await w.summary('u1');
    assert.equal(s.balance, 8); assert.equal(s.available, 8);
    assert.deepEqual(s.entries.map(e => e.type), ['debit', 'hold', 'release', 'hold', 'seed']);
  });

  test(`${name}: release returns all`, async () => {
    const w = await make();
    await w.seed('u1', 10);
    const h = await w.hold('u1', 4);
    assert.deepEqual(await w.release('u1', h.hold_id), { returned: 4 });
    const s = await w.summary('u1');
    assert.equal(s.balance, 10); assert.equal(s.available, 10); assert.equal(s.held, 0);
  });

  test(`${name}: hold beyond available is refused with 402 and writes no row`, async () => {
    const w = await make();
    await w.seed('u1', 10);
    await w.hold('u1', 8);
    await rejects(w.hold('u1', 2.01), 402, 'insufficient_credits');
    const s = await w.summary('u1');
    assert.equal(s.entries.length, 2); assert.equal(s.available, 2);
  });

  test(`${name}: settle twice and release after settle are refused with 409`, async () => {
    const w = await make();
    await w.seed('u1', 10);
    const h = await w.hold('u1', 3);
    await w.settle('u1', h.hold_id, 1);
    await rejects(w.settle('u1', h.hold_id, 1), 409, 'hold_not_open');
    await rejects(w.release('u1', h.hold_id), 409, 'hold_not_open');
    await rejects(w.settle('u1', 'hold_nope', 1), 409, 'hold_not_open');
    await rejects(w.release('u1', 'hold_nope'), 409, 'hold_not_open');
    assert.equal((await w.summary('u1')).balance, 9);
  });

  test(`${name}: settle actual above held is refused`, async () => {
    const w = await make();
    await w.seed('u1', 10);
    const h = await w.hold('u1', 3);
    await rejects(w.settle('u1', h.hold_id, 3.01), 400, 'invalid_amount');
    await rejects(w.settle('u1', h.hold_id, -1), 400, 'invalid_amount');
    const s = await w.summary('u1');
    assert.equal(s.held, 3); assert.equal(s.balance, 10);
  });

  test(`${name}: invalid amounts and users are refused`, async () => {
    const w = await make();
    for (const bad of [0, -1, NaN, Infinity, '5', null, undefined, 1000000.01, 0.001]) {
      await rejects(w.seed('u1', bad), 400, 'invalid_amount');
      await rejects(w.hold('u1', bad), 400, 'invalid_amount');
    }
    await rejects(w.seed('u1', 1, 'x'.repeat(201)), 400);
    await rejects(w.summary('../evil'), 400, 'invalid_user');
    await rejects(w.seed('', 1), 400, 'invalid_user');
    assert.equal((await w.summary('u1')).entries.length, 0);
  });

  test(`${name}: 20 concurrent hold(10) on 100 credits -> exactly 10 succeed`, async () => {
    const w = await make();
    await w.seed('u1', 100);
    const results = await Promise.allSettled(Array.from({ length: 20 }, () => w.hold('u1', 10)));
    assert.equal(results.filter(r => r.status === 'fulfilled').length, 10);
    const refused = results.filter(r => r.status === 'rejected');
    assert.equal(refused.length, 10);
    assert.ok(refused.every(r => r.reason.status === 402));
    const s = await w.summary('u1');
    assert.equal(s.available, 0); assert.equal(s.held, 100); assert.equal(s.balance, 100);
  });

  test(`${name}: 2-decimal rounding is exact`, async () => {
    const w = await make();
    await w.seed('u1', 0.1); await w.seed('u1', 0.1); await w.seed('u1', 0.1);
    const s = await w.summary('u1');
    assert.equal(s.balance, 0.3); assert.equal(s.available, 0.3);
    await rejects(w.seed('u1', 0.004), 400, 'invalid_amount'); // rounds to 0
  });

  test(`${name}: users are isolated`, async () => {
    const w = await make();
    await w.seed('a', 5);
    assert.equal((await w.summary('b')).balance, 0);
  });
}

test('file: state is recomputed by a new instance on the same dir', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'wallet-'));
  const w1 = createFileWallet(dir);
  await w1.seed('u1', 100, 'dev-seed');
  const h = await w1.hold('u1', 5);
  const w2 = createFileWallet(dir);
  const s = await w2.summary('u1');
  assert.equal(s.balance, 100); assert.equal(s.available, 95); assert.equal(s.held, 5);
  assert.equal(await w2.hasSeed('u1', 'dev-seed'), true);
  await w2.settle('u1', h.hold_id, 1);
  const s3 = await createFileWallet(dir).summary('u1');
  assert.equal(s3.balance, 99); assert.equal(s3.held, 0);
  assert.equal(s3.entries[0].seq, 4);
});

test('file: requestCredits appends a line, lastRequest returns the latest per user', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'wallet-'));
  const w = createFileWallet(dir);
  assert.equal(await w.lastRequest('u1'), null);
  const a = await w.requestCredits('u1');
  assert.match(a.at, /^\d{4}-\d\d-\d\dT/);
  assert.equal(await w.lastRequest('u1'), a.at);
  assert.equal(await w.lastRequest('u2'), null);
  const b = await w.requestCredits('u1');
  await w.requestCredits('u2');
  assert.equal(await createFileWallet(dir).lastRequest('u1'), b.at);
  const lines = (await readFile(path.join(dir, 'wallet', '_requests.jsonl'), 'utf8')).trim().split('\n').map(l => JSON.parse(l));
  assert.equal(lines.length, 3);
  assert.deepEqual(Object.keys(lines[0]), ['at', 'user']);
  assert.deepEqual(lines.map(l => l.user), ['u1', 'u1', 'u2']);
  await rejects(w.requestCredits('../evil'), 400, 'invalid_user');
  await rejects(w.lastRequest(''), 400, 'invalid_user');
  assert.equal((await w.summary('u1')).balance, 0);
});

test('file: rows are JSON lines under wallet/<user>.jsonl and corrupt lines are skipped', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'wallet-'));
  const w = createFileWallet(dir);
  await w.seed('u1', 10, 'r');
  const file = path.join(dir, 'wallet', 'u1.jsonl');
  const row = JSON.parse((await readFile(file, 'utf8')).trim());
  assert.deepEqual(Object.keys(row), ['seq', 'at', 'type', 'amount_c', 'ref']);
  assert.equal(row.amount_c, 1000);
  await appendFile(file, '{"seq":2,"at":"x","type":"hol\n\nnot json\n');
  const s = await createFileWallet(dir).summary('u1');
  assert.equal(s.balance, 10); assert.equal(s.entries.length, 1);
  await w.seed('u1', 1);
  assert.equal((await createFileWallet(dir).summary('u1')).balance, 11);
});
