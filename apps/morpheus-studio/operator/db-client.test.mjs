import test from 'node:test';
import assert from 'node:assert/strict';
import { createRest, studioBackend, studioClient } from './db/client.mjs';

const KEY = 'sb_secret_test_value_123';

// A supabase-js stand-in: each from()/rpc() call records its chain and resolves to respond(call), as the real builder does.
function fakeClient(respond = () => ({ data: [], error: null })) {
  const calls = [];
  const query = call => {
    calls.push(call);
    const q = {
      eq: (col, v) => (call.chain.push(['eq', col, v]), q),
      gte: (col, v) => (call.chain.push(['gte', col, v]), q),
      order: (col, opts) => (call.chain.push(['order', col, opts]), q),
      limit: n => (call.chain.push(['limit', n]), q),
      select: (cols, opts) => (call.chain.push(['select', cols, opts]), q),
      then: (ok, bad) => Promise.resolve().then(() => respond(call)).then(ok, bad),
    };
    return q;
  };
  const from = table => ({
    select: (cols, opts) => query({ kind: 'select', table, cols, opts, chain: [] }),
    insert: rows => query({ kind: 'insert', table, rows, chain: [] }),
    upsert: (rows, opts) => query({ kind: 'upsert', table, rows, opts, chain: [] }),
    update: patch => query({ kind: 'update', table, patch, chain: [] }),
  });
  const rpc = (fn, args) => query({ kind: 'rpc', fn, args, chain: [] });
  return { calls, from, rpc };
}

test('select builds filters, order and limit on the table; count reads the exact count', async () => {
  const client = fakeClient(() => ({ data: [{ seq: 2 }], error: null }));
  const rest = createRest({ client });
  const rows = await rest.select('studio_wallet_entries', { eq: { user_id: 'u1', type: 'seed' }, gte: { at: '2026-10-24' }, order: 'seq.desc', limit: 20, columns: 'seq' });
  assert.deepEqual(rows, [{ seq: 2 }]);
  const [call] = client.calls;
  assert.equal(call.table, 'studio_wallet_entries');
  assert.equal(call.cols, 'seq');
  assert.deepEqual(call.chain, [
    ['eq', 'user_id', 'u1'], ['eq', 'type', 'seed'], ['gte', 'at', '2026-10-24'],
    ['order', 'seq', { ascending: false }], ['limit', 20],
  ]);

  const counted = fakeClient(() => ({ data: null, count: 7, error: null }));
  assert.equal(await createRest({ client: counted }).count('studio_explore_usage', { eq: { user_id: 'u1' } }), 7);
  assert.deepEqual(counted.calls[0].opts, { count: 'exact', head: true });
});

test('insert with onConflict upserts; rpc passes the arguments and returns null as null', async () => {
  const client = fakeClient(call => ({ data: call.kind === 'rpc' ? null : [], error: null }));
  const rest = createRest({ client });
  await rest.insert('studio_prefs', [{ user_id: 'u1' }], { onConflict: 'user_id' });
  assert.equal(client.calls[0].kind, 'upsert');
  assert.deepEqual(client.calls[0].opts, { onConflict: 'user_id', ignoreDuplicates: false });
  assert.equal(await rest.rpc('studio_wallet_hold', { p_user: 'u1', p_amount_c: 500 }), null);
  assert.equal(client.calls[1].kind, 'rpc');
  assert.deepEqual(client.calls[1].args, { p_user: 'u1', p_amount_c: 500 });
});

test('a function RAISE with a bare code comes through as detail; other failures carry no body text', async () => {
  const raised = fakeClient(() => ({ data: null, error: { message: 'invalid_amount', code: 'P0001' } }));
  await assert.rejects(createRest({ client: raised }).rpc('studio_wallet_settle', {}), err => err.status === 400 && err.detail === 'invalid_amount');

  const leaky = fakeClient(() => ({ data: null, error: { message: 'Key (user_id)=(' + KEY + ') already exists', code: '23505' } }));
  await assert.rejects(createRest({ client: leaky }).insert('studio_prefs', [{}], { onConflict: 'user_id' }), err => {
    assert.equal(err.status, 503); assert.equal(err.code, 'store_error'); assert.equal(err.detail, undefined);
    assert.ok(!String(err.message).includes(KEY));
    return true;
  });

  const offline = fakeClient(() => { throw new Error('ECONNRESET ' + KEY); });
  await assert.rejects(createRest({ client: offline }).select('studio_prefs'), err => {
    assert.equal(err.status, 503); assert.equal(err.code, 'store_unavailable');
    assert.ok(!String(err.message).includes(KEY));
    return true;
  });
});

test('createRest refuses to start without a client; studioBackend and studioClient follow the env', () => {
  assert.throws(() => createRest({ client: null }), { status: 503 });
  assert.equal(studioBackend({ SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: KEY, STUDIO_STORE: 'file' }), 'file');
  assert.equal(studioClient({}), null);
  assert.equal(studioClient({ STUDIO_STORE: 'file', SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: KEY }), null);
  let a = null; try { a = studioClient({ SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: KEY }); } catch (e) { assert.equal(e.code, 'ERR_MODULE_NOT_FOUND'); }
  assert.ok(!a || (typeof a.from === 'function' && typeof a.rpc === 'function'));
  if (a) assert.equal(studioClient({ SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: KEY }), a, 'one client per URL and key');
});
