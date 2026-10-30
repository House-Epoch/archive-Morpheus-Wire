import './test-fast-image-gate.mjs';   // before any module that loads the image gate
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, readdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { buildContextualExplorePrompts, makeExploreImages, exploreFilePath } from './explore-images.mjs';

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
    assert.equal(img.prompt, 'Visual frame from the story, faithful to the target medium (live action, animation, 3D/Unreal render, or stylistic art): warm film look ' + (i + 1));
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

test('7 prompts -> the first six are made (a card holds six, the style reference sheet)', async () => {
  const dir = await tempDir();
  const { calls, fetchImpl } = fakeFetch();
  const made = await makeExploreImages({ person: 'u', project: 'p', prompts: prompts(7), key: KEY, fetchImpl, dir });
  assert.equal(made.length, 6);
  assert.equal(calls.length, 6);
});

test('no daily cap (Nik 2026-10-25): 40 images in one day for one person are all made', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch();
  for (let i = 0; i < 10; i++) await makeExploreImages({ person: 'heavy', project: 'p', prompts: prompts(4), key: KEY, fetchImpl, dir });
  const more = await makeExploreImages({ person: 'heavy', project: 'p', prompts: prompts(1), key: KEY, fetchImpl, dir });
  assert.equal(more.length, 1);
});

test('calls in flight together all land', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch();
  const results = await Promise.allSettled(Array.from({ length: 7 }, () => makeExploreImages({ person: 'racer', project: 'p', prompts: prompts(4), key: KEY, fetchImpl, dir })));
  assert.equal(results.filter(r => r.status === 'fulfilled').length, 7);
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

test('buildContextualExplorePrompts synthesizes low-quality concept prompts for character, style, lighting, scene, and iterative refinement', () => {
  const charPrompts = buildContextualExplorePrompts({
    node: { name: 'Julie', description: 'Teenage lead singer', fields: { appearance: 'seventeen, dark bob', wardrobe: 'leather jacket' } },
    storyStyle: '90s gritty anime',
    lighting: 'neon rain',
    mode: 'character',
  });
  // Nik 2026-10-30: a character is shown as a close-up face or a front full body on a plain background, never in a scene.
  assert.equal(charPrompts.length, 2);
  assert.deepEqual(charPrompts.map(p => p.label), ['Close-up face', 'Front full body']);
  for (const p of charPrompts) assert.match(p.prompt, /plain non-distracting background/);
  // Nik 2026-10-30: "it should be a single person in the shot": the solo subject is said first.
  for (const p of charPrompts) assert.ok(p.prompt.startsWith('Solo subject: only this one person in the frame, no other people. '), p.prompt);
  assert.doesNotMatch(charPrompts.map(p => p.prompt).join(' '), /in their setting|moment from the story/);
  assert.match(charPrompts[0].prompt, /Julie, a character/);
  assert.match(charPrompts[0].prompt, /leather jacket/);
  assert.match(charPrompts[0].prompt, /90s gritty anime/);

  const stylePrompts = buildContextualExplorePrompts({
    subject: 'Julie',
    storyStyle: 'inked noir comic',
    sceneSummary: 'rooftop under neon rain',
    mode: 'style',
  });
  assert.deepEqual(stylePrompts.map(p => p.label), ['Key frame', 'Character in style', 'Place in style']);
  assert.match(stylePrompts[0].prompt, /inked noir comic/);

  const lightPrompts = buildContextualExplorePrompts({
    subject: 'Neon Diner',
    lighting: 'warm sodium streetlamp and cyan neon',
    mode: 'lighting',
  });
  assert.deepEqual(lightPrompts.map(p => p.label), ['Story lighting', 'High contrast', 'Warm atmospheric']);
  assert.match(lightPrompts[0].prompt, /warm sodium streetlamp/);

  const scenePrompts = buildContextualExplorePrompts({
    subject: 'Opening Rooftop',
    sceneSummary: 'Julie steps onto the rain-slick rooftop before the first verse',
    mode: 'scene',
  });
  assert.deepEqual(scenePrompts.map(p => p.label), ['Establishing wide', 'Character moment', 'Key detail']);

  const iterPrompts = buildContextualExplorePrompts({
    subject: 'Julie',
    node: { name: 'Julie', fields: { appearance: 'seventeen, dark bob' } },
    iterationNote: 'swap to a vintage oversized denim jacket and warmer backlight',
    mode: 'iterate',
  });
  assert.deepEqual(iterPrompts.map(p => p.label), ['Refined concept', 'Closer variation', 'In another scene']);
  assert.match(iterPrompts[0].prompt, /Refinement to test: swap to a vintage oversized denim jacket and warmer backlight/);
});

test('exploreFilePath resolves from FILE_DIR/explore when DEFAULT_DIR does not yet hold the image', async () => {
  const fileDir = await tempDir();
  const exploreDir = path.join(fileDir, 'explore');
  const { fetchImpl } = fakeFetch();
  const [img] = await makeExploreImages({ person: 'nik-owner', project: 'p', prompts: prompts(1), key: KEY, fetchImpl, dir: exploreDir });
  const prev = process.env.FILE_DIR;
  process.env.FILE_DIR = fileDir;
  try {
    const resolved = exploreFilePath({ person: 'nik-owner', id: img.id });
    assert.ok(resolved && resolved.endsWith(img.id + '.png'));
    assert.equal(exploreFilePath({ person: 'other-owner', id: img.id }), null);
  } finally {
    if (prev === undefined) delete process.env.FILE_DIR;
    else process.env.FILE_DIR = prev;
  }
});

test('explore: each prompt submits once and successful sibling images are kept', async () => {
  const { makeExploreImages } = await import('./explore-images.mjs');
  const { mkdtemp } = await import('node:fs/promises');
  const { tmpdir } = await import('node:os');
  const path = await import('node:path');
  const dir = await mkdtemp(path.join(tmpdir(), 'explore-'));
  const png = Buffer.from('89504e470d0a1a0a', 'hex').toString('base64');
  const calls = [];
  const fetchImpl = async (url, init) => {
    const prompt = JSON.parse(init.body).prompt;
    calls.push(prompt);
    if (/failed/.test(prompt)) return { ok: false, status: 500, json: async () => ({ error: { code: 'server_error' } }) };
    return { ok: true, status: 200, json: async () => ({ data: [{ b64_json: png }], usage: { output_tokens: 10 } }) };
  };
  const out = await makeExploreImages({ person: 'u1', project: 'p', key: 'k', fetchImpl, dir, prompts: [
    { label: 'A', prompt: 'failed scene' }, { label: 'B', prompt: 'plain scene' },
  ] });
  assert.deepEqual(out.map(o => o.label), ['B']);
  assert.equal(calls.length, 2);
  assert.equal(calls.filter(prompt => /failed/.test(prompt)).length, 1);
  assert.equal(calls.filter(prompt => /plain/.test(prompt)).length, 1);
});

test('explore: a failed first-base Replicate submission does not fall back to another provider submission', async () => {
  const dir = await tempDir();
  const seen = [];
  const fetchImpl = async url => {
    seen.push(String(url));
    return { ok: false, status: 503, text: async () => 'unavailable', json: async () => ({}) };
  };
  await assert.rejects(makeExploreImages({ person: 'u1', project: 'p', key: KEY, replicateToken: 'replicate-test', fetchImpl, dir,
    prompts: [{ label: 'Base', prompt: 'one base', first_base: true }] }), { code: 'explore_failed' });
  assert.equal(seen.length, 1);
  assert.ok(seen[0].includes('replicate.com/v1/models/prunaai/p-image/predictions'));
});

test('explore: first-base generation uses Replicate prunaai/p-image when replicateToken is provided, and edits use OpenAI gpt-image-2', async () => {
  const dir = await tempDir();
  const sharp = (await import('sharp')).default;
  const realPng = await sharp({ create: { width: 8, height: 8, channels: 3, background: { r: 20, g: 40, b: 80 } } }).png().toBuffer();
  const seen = [];
  const fetchImpl = async (url, init) => {
    seen.push({ url, init });
    if (String(url).includes('replicate.com/v1/models/prunaai/p-image/predictions')) {
      return { ok: true, status: 201, json: async () => ({ status: 'succeeded', output: ['https://replicate.delivery/p-image-out.png'] }) };
    }
    if (String(url).includes('replicate.delivery/p-image-out.png')) {
      return { ok: true, status: 200, arrayBuffer: async () => realPng };
    }
    return { ok: true, status: 200, json: async () => ({ data: [{ b64_json: realPng.toString('base64') }], usage: { output_tokens: 100 } }) };
  };
  const firstOut = await makeExploreImages({
    person: 'u1',
    project: 'p',
    key: KEY,
    replicateToken: 'r8_test_token',
    fetchImpl,
    dir,
    prompts: [{ label: 'Full figure', prompt: 'hero standing', size: '9:16', first_base: true, references: [{ bytes: realPng, type: 'image/png' }] }],
  });
  assert.equal(firstOut.length, 1);
  assert.ok(seen.some(s => String(s.url).includes('prunaai/p-image')), 'first-base uses prunaai/p-image');
  const repCall = seen.find(s => String(s.url).includes('prunaai/p-image'));
  assert.equal(JSON.parse(repCall.init.body).input.aspect_ratio, '9:16');

  seen.length = 0;
  const editOut = await makeExploreImages({
    person: 'u1',
    project: 'p',
    key: KEY,
    replicateToken: 'r8_test_token',
    fetchImpl,
    dir,
    prompts: [{ label: 'Portrait', prompt: 'hero close-up', size: '1:1', first_base: false, references: [{ bytes: realPng, type: 'image/png' }] }],
  });
  assert.equal(editOut.length, 1);
  assert.ok(seen.some(s => String(s.url).includes('/v1/images/edits')), 'established subject reference uses OpenAI edits');
});

test('keepExploreImage: a picture made elsewhere (a Higgsfield cast edit) is kept as this person\'s exploration image, as PNG', async () => {
  const { keepExploreImage, createFileExploreStore, exploreFile } = await import('./explore-images.mjs');
  const { mkdtemp, readFile } = await import('node:fs/promises');
  const { tmpdir } = await import('node:os');
  const { default: sharp } = await import('sharp');
  const dir = await mkdtemp(path.join(tmpdir(), 'keep-'));
  const store = createFileExploreStore(dir);
  const jpg = await sharp({ create: { width: 4, height: 4, channels: 3, background: '#808080' } }).jpeg().toBuffer();
  const kept = await keepExploreImage({ person: 'u1', project: 'p', label: 'Portrait', prompt: 'Edit image 1', bytes: jpg, store });
  assert.match(kept.id, /^ex_[0-9a-f]{12}$/);
  assert.equal(kept.url, '/studio-api/explore/' + kept.id);
  const file = await exploreFile({ person: 'u1', id: kept.id, store });
  const bytes = await readFile(file.path);
  assert.equal(bytes.subarray(1, 4).toString('latin1'), 'PNG');
  assert.equal(await exploreFile({ person: 'u2', id: kept.id, store }), null, 'another person never reads it');
  await assert.rejects(keepExploreImage({ person: 'u1', project: 'p', label: 'x', prompt: 'x', bytes: Buffer.alloc(0), store }), e => e.code === 'explore_failed');
});
