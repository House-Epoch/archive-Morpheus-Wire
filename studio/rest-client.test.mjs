import test from 'node:test';
import assert from 'node:assert/strict';
import { createRest } from './db/rest.mjs';

const URL_BASE = 'https://proj.supabase.co';
const KEY = 'sb_secret_test_value_123';

// A fetch stand-in that records each request and answers with the given response.
function fakeFetch(respond = () => ({ ok: true, status: 200, text: async () => '[]', headers: new Map() })) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url: new URL(url), init });
    return respond(url, init);
  };
  return { calls, fetchImpl };
}

test('select builds PostgREST filters, order and limit, and sends the key only in headers', async () => {
  const { calls, fetchImpl } = fakeFetch(() => ({ ok: true, status: 200, text: async () => '[{"seq":2}]' }));
  const rest = createRest({ url: URL_BASE + '/', key: KEY, fetchImpl });
  const rows = await rest.select('studio_wallet_entries', { eq: { user_id: 'u1', type: 'seed' }, gte: { at: '2026-10-24T00:00:00.000Z' }, order: 'seq.desc', limit: 20, columns: 'seq' });
  assert.deepEqual(rows, [{ seq: 2 }]);
  const { url, init } = calls[0];
  assert.equal(url.origin + url.pathname, URL_BASE + '/rest/v1/studio_wallet_entries');
  assert.equal(url.searchParams.get('user_id'), 'eq.u1');
  assert.equal(url.searchParams.get('type'), 'eq.seed');
  assert.equal(url.searchParams.get('at'), 'gte.2026-10-24T00:00:00.000Z');
  assert.equal(url.searchParams.get('order'), 'seq.desc');
  assert.equal(url.searchParams.get('limit'), '20');
  assert.equal(url.searchParams.get('select'), 'seq');
  assert.equal(init.method, 'GET');
  assert.equal(init.headers.apikey, KEY);
  assert.equal(init.headers.Authorization, 'Bearer ' + KEY);
  assert.ok(!url.toString().includes(KEY));
});

test('insert with onConflict upserts; rpc posts JSON to the function and returns null as null', async () => {
  const { calls, fetchImpl } = fakeFetch(respondJson(null));
  const rest = createRest({ url: URL_BASE, key: KEY, fetchImpl });
  await rest.insert('studio_prefs', [{ user_id: 'u1' }], { onConflict: 'user_id' });
  assert.equal(calls[0].url.searchParams.get('on_conflict'), 'user_id');
  assert.match(calls[0].init.headers.Prefer, /resolution=merge-duplicates/);
  const out = await rest.rpc('studio_wallet_hold', { p_user: 'u1', p_amount_c: 500 });
  assert.equal(out, null);
  assert.equal(calls[1].url.pathname, '/rest/v1/rpc/studio_wallet_hold');
  assert.equal(calls[1].init.method, 'POST');
  assert.deepEqual(JSON.parse(calls[1].init.body), { p_user: 'u1', p_amount_c: 500 });
});

test('count reads the content-range total', async () => {
  const { fetchImpl, calls } = fakeFetch(() => ({ ok: true, status: 200, text: async () => '[]', headers: new Headers({ 'content-range': '*/7' }) }));
  const rest = createRest({ url: URL_BASE, key: KEY, fetchImpl });
  assert.equal(await rest.count('studio_explore_usage', { eq: { user_id: 'u1' } }), 7);
  assert.equal(calls[0].init.headers.Prefer, 'count=exact');
});

test('a function RAISE with a bare code comes through as detail; other failures carry no body text', async () => {
  const rest = createRest({ url: URL_BASE, key: KEY, fetchImpl: fakeFetch(respondJson({ message: 'invalid_amount', code: 'P0001' }, 400)).fetchImpl });
  await assert.rejects(rest.rpc('studio_wallet_settle', {}), err => err.status === 400 && err.detail === 'invalid_amount');

  const leaky = createRest({ url: URL_BASE, key: KEY, fetchImpl: fakeFetch(respondJson({ message: 'Key (user_id)=(' + KEY + ') already exists' }, 409)).fetchImpl });
  await assert.rejects(leaky.insert('studio_prefs', [{}]), err => {
    assert.equal(err.status, 503); assert.equal(err.code, 'store_error'); assert.equal(err.detail, undefined);
    assert.ok(!String(err.message).includes(KEY));
    return true;
  });

  const down = createRest({ url: URL_BASE, key: KEY, fetchImpl: fakeFetch(respondJson({ message: 'boom' }, 500)).fetchImpl });
  await assert.rejects(down.select('studio_prefs'), err => err.status === 503 && err.code === 'store_error' && err.message === 'store_error');

  const offline = createRest({ url: URL_BASE, key: KEY, fetchImpl: async () => { throw new Error('ECONNRESET ' + KEY); } });
  await assert.rejects(offline.select('studio_prefs'), err => {
    assert.equal(err.status, 503); assert.equal(err.code, 'store_unavailable');
    assert.ok(!String(err.message).includes(KEY));
    return true;
  });
});

test('createRest refuses to start without a URL or a key', () => {
  assert.throws(() => createRest({ url: '', key: KEY }), { status: 503 });
  assert.throws(() => createRest({ url: URL_BASE, key: '' }), { status: 503 });
});

function respondJson(body, status = 200) {
  return () => ({
    ok: status >= 200 && status < 300, status,
    text: async () => (body === null ? '' : JSON.stringify(body)),
    json: async () => body,
    headers: new Headers(),
  });
}
