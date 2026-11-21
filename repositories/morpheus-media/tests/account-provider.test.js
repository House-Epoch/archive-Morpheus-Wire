import { test } from 'node:test';
import assert from 'node:assert/strict';
import { repository } from '../src/core/db.js';
import { selectRoute, WALLET } from '../src/core/execution/native.js';

// Owner decision 2026-11-11 (D2): with no provider named, a job runs on the provider selected in the person's account. The media service reads
// that selection itself (studio_prefs.payer, mapped through Story Atom's sa_users), so an outside agent on the Story Atom bridge, which passes
// neither provider nor selected_provider, gets the account's provider without anyone remembering to send it.
const fakeDb = ({ users = [], prefs = [], missing = [] } = {}) => {
  const reads = [];
  return {
    reads,
    from: table => ({ select: () => ({ eq: (col, value) => ({ limit: async () => {
      reads.push(table);
      if (missing.includes(table)) return { data: null, error: { code: 'PGRST205', message: 'missing' } };
      const rows = table === 'sa_users' ? users.filter(u => u.id === value) : table === 'studio_prefs' ? prefs.filter(p => p.user_id === value) : [];
      return { data: rows, error: null };
    } }) }) }),
  };
};
const UUID = '11111111-2222-3333-4444-555555555555';
const account = payer => fakeDb({ users: [{ id: 'user_nik', auth_user_id: UUID }], prefs: payer ? [{ user_id: UUID, payer }] : [] });
const ctxFor = (db, connections = [{ provider: 'higgsfield' }], extra = {}) =>
  ({ owner: 'user_nik', repo: repository(db, { log: () => {} }), replicate: {}, higgsfield: {}, providers: { list: async () => ({ connections }) }, ...extra });

test('the account selection is read by the media service: higgsfield selected, no provider named -> higgsfield', async () => {
  const s = await selectRoute(ctxFor(account('higgsfield')), { route: 'board_frame' });
  assert.deepEqual([s.source, s.provider], ['connected', 'higgsfield']);
});

test('a named provider overrides the account selection', async () => {
  assert.equal((await selectRoute(ctxFor(account('higgsfield')), { route: 'board_frame', provider: WALLET })).source, 'native');
  const named = await selectRoute(ctxFor(account('wallet')), { route: 'board_frame', provider: 'higgsfield' });
  assert.deepEqual([named.source, named.provider], ['connected', 'higgsfield']);
  // A caller that passed the selection itself (the Studio's selected_provider) is used before the read.
  const passed = await selectRoute(ctxFor(account('higgsfield'), undefined, { selectedProvider: WALLET }), { route: 'board_frame' });
  assert.equal(passed.source, 'native');
});

test('account set to wallet, unset, unknown to Story Atom, or no tables -> the hosted routes', async () => {
  for (const db of [account('wallet'), account(null), fakeDb(), fakeDb({ missing: ['sa_users', 'studio_prefs'] })]) {
    const s = await selectRoute(ctxFor(db), { route: 'board_frame' });
    assert.equal(s.source, 'native');
  }
  // A repo without the reader (tests, development) keeps the Wallet.
  assert.equal((await selectRoute({ owner: 'user_nik', repo: {}, replicate: {}, higgsfield: {}, providers: { list: async () => ({ connections: [] }) } }, { route: 'board_frame' })).source, 'native');
});

test('account set to higgsfield but not connected is refused, never silently swapped for the Wallet; runway is named as unsupported', async () => {
  await assert.rejects(selectRoute(ctxFor(account('higgsfield'), []), { route: 'board_frame' }), e => e.message === 'provider_not_connected');
  await assert.rejects(selectRoute(ctxFor(account('runway')), { route: 'board_frame' }), e => e.message === 'provider_not_supported');
});

test('a failed read is an error, and the selection is cached briefly per person', async () => {
  const broken = { from: () => ({ select: () => ({ eq: () => ({ limit: async () => ({ data: null, error: { code: '57014', message: 'timeout' } }) }) }) }) };
  await assert.rejects(repository(broken, { log: () => {} }).accountProvider('user_nik'), e => e.message === 'account_provider_unavailable' && e.status === 503);
  const db = account('higgsfield'), repo = repository(db, { log: () => {} });
  assert.equal(await repo.accountProvider('user_nik'), 'higgsfield');
  assert.equal(await repo.accountProvider('user_nik'), 'higgsfield');
  assert.deepEqual(db.reads, ['sa_users', 'studio_prefs'], 'the second read came from the cache');
  assert.equal(await repo.accountProvider('not a user id'), null);
});
