import test from 'node:test';
import assert from 'node:assert/strict';
import { payerStatus, PAYER_NAMES } from '../src/cloud-studio/studio/payer-status.ts';

const wallet = { balance: 1250.5 };
const prov = (higgsfield, runway, available = true) => ({
  available,
  providers: [
    { id: 'higgsfield', name: 'Higgsfield', configured: true, ...higgsfield },
    { id: 'runway', name: 'Runway', configured: true, ...runway },
  ],
});

test('wallet line shows the wallet balance', () => {
  assert.equal(payerStatus('wallet', wallet, prov({ connected: false, credits: null }, { connected: false, credits: null })), '1,250.5 credits');
  assert.equal(payerStatus('wallet', null, null), '');
});

test('a connected provider shows its credits, and the number changes when switching', () => {
  const p = prov({ connected: true, credits: 42.5 }, { connected: true, credits: 7 });
  assert.equal(payerStatus('higgsfield', wallet, p), '42.5 credits');
  assert.equal(payerStatus('runway', wallet, p), '7 credits');
  assert.notEqual(payerStatus('higgsfield', wallet, p), payerStatus('runway', wallet, p));
});

test('a connected provider that reports no balance shows Connected, not a number', () => {
  const p = prov({ connected: true, credits: null }, { connected: false, credits: null });
  assert.equal(payerStatus('higgsfield', wallet, p), 'Connected');
});

test('an unconnected, unconfigured or unreachable provider says so', () => {
  assert.equal(payerStatus('runway', wallet, prov({ connected: true, credits: 1 }, { connected: false, credits: null })), 'Not connected');
  assert.equal(payerStatus('runway', wallet, prov({ connected: true, credits: 1 }, { connected: false, credits: null }, false)), 'Unavailable');
  assert.equal(payerStatus('runway', wallet, { available: true, providers: [{ id: 'runway', name: 'Runway', configured: false, connected: false, credits: null }] }), 'Unavailable');
  assert.equal(payerStatus('higgsfield', wallet, null), '');
});

test('every payer has a display name', () => {
  assert.deepEqual(PAYER_NAMES, { wallet: 'Morpheus Wallet', higgsfield: 'Higgsfield', runway: 'Runway' });
});
