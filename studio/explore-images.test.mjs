import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, readdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { makeExploreImages, exploreFilePath } from './explore-images.mjs';

const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4]);
const KEY = 'sk-test-secret-key';

function fakeFetch({ fail = false, tokens = 1000 } = {}) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init, body: JSON.parse(init.body) });
    if (fail) return { ok: false, status: 500, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => ({ data: [{ b64_json: PNG.toString('base64') }], usage: { output_tokens: tokens } }) };
  };
  return { calls, fetchImpl };
}

const prompts = n => Array.from({ length: n }, (_, i) => ({ label: 'Option ' + (i + 1), prompt: 'warm film look ' + (i + 1) }));
const tempDir = () => mkdtemp(path.join(tmpdir(), 'explore-'));

test('ok path: calls gpt-image-2 low 1024, writes the PNGs and returns urls', async () => {
  const dir = await tempDir();
  const { calls, fetchImpl } = fakeFetch();
  const out = await makeExploreImages({ person: 'user-1', project: 'p1', prompts: prompts(2), key: KEY, fetchImpl, dir });
  assert.equal(out.length, 2);
  for (const [i, img] of out.entries()) {
    assert.match(img.id, /^ex_[0-9a-f]{12}$/);
    assert.equal(img.url, '/studio-api/explore/' + img.id);
    assert.equal(img.label, 'Option ' + (i + 1));
    assert.equal(img.prompt, 'Quick concept sketch for a film look option, not final: warm film look ' + (i + 1));
  }
  assert.equal(calls.length, 2);
  for (const c of calls) {
    assert.equal(c.url, 'https://api.openai.com/v1/images/generations');
    assert.deepEqual({ model: c.body.model, quality: c.body.quality, size: c.body.size, n: c.body.n }, { model: 'gpt-image-2', quality: 'low', size: '1024x1024', n: 1 });
    assert.equal(c.init.headers.Authorization, 'Bearer ' + KEY);
  }
  const folders = (await readdir(dir, { withFileTypes: true })).filter(d => d.isDirectory());
  assert.equal(folders.length, 1);
  const files = await readdir(path.join(dir, folders[0].name));
  assert.equal(files.filter(f => f.endsWith('.png')).length, 2);
  assert.deepEqual(await readFile(path.join(dir, folders[0].name, out[0].id + '.png')), PNG);
});

test('cost rows: one JSON line per image with output_tokens and usd, no key', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch({ tokens: 2000 });
  const out = await makeExploreImages({ person: 'user-2', project: 'p9', prompts: prompts(1), key: KEY, fetchImpl, dir });
  const rows = (await readFile(path.join(dir, 'cost.log'), 'utf8')).trim().split('\n').map(JSON.parse);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].id, out[0].id);
  assert.equal(rows[0].project, 'p9');
  assert.equal(rows[0].output_tokens, 2000);
  assert.ok(Math.abs(rows[0].usd - 0.06) < 1e-12);
  assert.match(rows[0].person_hash, /^[0-9a-f]{16}$/);
  assert.ok(!JSON.stringify(rows).includes(KEY));
});

test('no key -> explore_unavailable, no network call', async () => {
  const dir = await tempDir();
  const { calls, fetchImpl } = fakeFetch();
  await assert.rejects(makeExploreImages({ person: 'u', project: 'p', prompts: prompts(1), key: '', fetchImpl, dir }), { code: 'explore_unavailable' });
  assert.equal(calls.length, 0);
});

test('5 prompts -> explore_limit, no network call', async () => {
  const dir = await tempDir();
  const { calls, fetchImpl } = fakeFetch();
  await assert.rejects(makeExploreImages({ person: 'u', project: 'p', prompts: prompts(5), key: KEY, fetchImpl, dir }), { code: 'explore_limit' });
  assert.equal(calls.length, 0);
});

test('daily cap: 24 per person per day, then explore_limit; other people unaffected', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch();
  for (let i = 0; i < 6; i++) await makeExploreImages({ person: 'capped', project: 'p', prompts: prompts(4), key: KEY, fetchImpl, dir });
  await assert.rejects(makeExploreImages({ person: 'capped', project: 'p', prompts: prompts(1), key: KEY, fetchImpl, dir }), { code: 'explore_limit' });
  const other = await makeExploreImages({ person: 'someone-else', project: 'p', prompts: prompts(1), key: KEY, fetchImpl, dir });
  assert.equal(other.length, 1);
});

test('daily cap counts in-flight calls too', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch();
  const results = await Promise.allSettled(Array.from({ length: 7 }, () => makeExploreImages({ person: 'racer', project: 'p', prompts: prompts(4), key: KEY, fetchImpl, dir })));
  assert.equal(results.filter(r => r.status === 'fulfilled').length, 6);
  const [rejected] = results.filter(r => r.status === 'rejected');
  assert.equal(rejected.reason.code, 'explore_limit');
});

test('upstream failure -> explore_failed without the key in the message', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch({ fail: true });
  await assert.rejects(makeExploreImages({ person: 'u', project: 'p', prompts: prompts(1), key: KEY, fetchImpl, dir }), err => {
    assert.equal(err.code, 'explore_failed');
    assert.ok(!String(err.message).includes(KEY));
    return true;
  });
});

test('exploreFilePath returns the owner file, refuses another person and traversal', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch();
  const [img] = await makeExploreImages({ person: 'owner', project: 'p', prompts: prompts(1), key: KEY, fetchImpl, dir });
  const file = exploreFilePath({ person: 'owner', id: img.id, dir });
  assert.ok(file && path.isAbsolute(file) && file.endsWith(img.id + '.png'));
  assert.equal(exploreFilePath({ person: 'intruder', id: img.id, dir }), null);
  assert.equal(exploreFilePath({ person: 'owner', id: '../../' + img.id, dir }), null);
  assert.equal(exploreFilePath({ person: 'owner', id: 'ex_../../cost', dir }), null);
  assert.equal(exploreFilePath({ person: 'owner', id: '../cost.log', dir }), null);
  assert.equal(exploreFilePath({ person: 'owner', id: undefined, dir }), null);
});
