import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createPrefs, PAYERS } from './higgsfield.mjs';

const fresh = async () => createPrefs(await mkdtemp(path.join(tmpdir(), 'prefs-')));

test('defaults: wallet pays, no subscription', async () => {
  assert.deepEqual(await (await fresh()).get('u1'), { use_subscription: false, payer: 'wallet' });
  assert.deepEqual(PAYERS, ['wallet', 'higgsfield', 'runway']);
});

test('payer and subscription are saved independently', async () => {
  const prefs = await fresh();
  assert.deepEqual(await prefs.set('u1', { payer: 'runway' }), { use_subscription: false, payer: 'runway' });
  assert.deepEqual(await prefs.set('u1', { use_subscription: true }), { use_subscription: true, payer: 'runway' });
  assert.deepEqual(await prefs.get('u1'), { use_subscription: true, payer: 'runway' });
  assert.deepEqual(await prefs.get('u2'), { use_subscription: false, payer: 'wallet' });
});

test('rejects an unknown payer, a non-boolean subscription and an empty change', async () => {
  const prefs = await fresh();
  await assert.rejects(prefs.set('u1', { payer: 'stripe' }), /invalid_payer/);
  await assert.rejects(prefs.set('u1', { use_subscription: 'yes' }), /invalid_use_subscription/);
  await assert.rejects(prefs.set('u1', {}), /invalid_use_subscription/);
  await assert.rejects(prefs.get('../x'), /invalid_user/);
});
