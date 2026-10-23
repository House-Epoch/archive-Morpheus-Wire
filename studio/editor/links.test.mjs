import test from 'node:test';
import assert from 'node:assert/strict';
import { createLinks } from './links.mjs';

test('sign and verify round trip', () => {
  const links = createLinks({});
  const token = links.sign({ user: 'u1', kind: 'media', id: 'em_' + 'a'.repeat(24) });
  assert.deepEqual(links.verify(token), { user: 'u1', kind: 'media', id: 'em_' + 'a'.repeat(24) });
  assert.equal(token.split('.').length, 2);
});

test('tampered payload or signature is rejected', () => {
  const links = createLinks({});
  const [body, sig] = links.sign({ user: 'u1', kind: 'render', id: 'rnd_x' }).split('.');
  const forged = Buffer.from(JSON.stringify({ u: 'u2', k: 'render', i: 'rnd_x', e: Date.now() + 1e6 })).toString('base64url');
  assert.equal(links.verify(forged + '.' + sig), null);
  assert.equal(links.verify(body + '.' + sig.slice(0, -2) + 'AA'), null);
  assert.equal(links.verify(body), null);
  assert.equal(links.verify(body + '.' + sig + '.x'), null);
  assert.equal(links.verify(''), null);
  assert.equal(links.verify(undefined), null);
  assert.equal(createLinks({}).verify(body + '.' + sig), null); // another secret
});

test('expired tokens are rejected', () => {
  let t = 1000;
  const links = createLinks({ ttlMs: 500, now: () => t });
  const token = links.sign({ user: 'u', kind: 'media', id: 'x' });
  t = 1499; assert.ok(links.verify(token));
  t = 1501; assert.equal(links.verify(token), null);
});

test('unknown kinds cannot be signed', () => {
  assert.throws(() => createLinks({}).sign({ user: 'u', kind: 'other', id: 'x' }));
});
