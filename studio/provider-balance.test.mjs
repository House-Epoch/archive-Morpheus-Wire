import test from 'node:test';
import assert from 'node:assert/strict';
import { higgsfieldAccount, providerBalance } from './higgsfield.mjs';

// The Higgsfield balance is read by Morpheus Wire with the person's own grant. A stub account records what it was asked.
function stubAccount(credits = 42.5) {
  const calls = [];
  const account = higgsfieldAccount({ call: async (person, method, pathname) => {
    calls.push({ person, method, pathname });
    if (pathname === '/higgsfield/balance') return { credits };
    throw new Error('unexpected ' + pathname);
  } });
  return { account, calls };
}

test('higgsfield connected: the live credits come from the person\'s account, through Morpheus', async () => {
  const { account, calls } = stubAccount(42.5);
  const result = await providerBalance('higgsfield', { connected: true, account, person: 'P' });
  assert.deepEqual(result, { credits: 42.5 });
  assert.deepEqual(calls, [{ person: 'P', method: 'GET', pathname: '/higgsfield/balance' }]);
});

test('higgsfield not connected: null with a reason and no account request', async () => {
  const { account, calls } = stubAccount();
  const result = await providerBalance('higgsfield', { connected: false, account, person: 'P' });
  assert.deepEqual(result, { credits: null, reason: 'not_connected' });
  assert.equal(calls.length, 0);
});

test('higgsfield with Morpheus unavailable: null with a reason and no account request', async () => {
  const { account, calls } = stubAccount();
  const result = await providerBalance('higgsfield', { available: false, connected: false, account, person: 'P' });
  assert.deepEqual(result, { credits: null, reason: 'providers_unavailable' });
  assert.equal(calls.length, 0);
});

test('runway reports balance unavailable and sends no request', async () => {
  const { account, calls } = stubAccount();
  const result = await providerBalance('runway', { connected: true, account, person: 'P' });
  assert.deepEqual(result, { credits: null, reason: 'balance_not_available' });
  assert.equal(calls.length, 0);
});

test('an unknown provider is rejected', async () => {
  await assert.rejects(providerBalance('stripe', { connected: true }), /invalid_provider/);
  await assert.rejects(providerBalance('wallet', {}), /invalid_provider/);
});
