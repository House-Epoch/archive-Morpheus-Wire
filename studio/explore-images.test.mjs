import './test-fast-image-gate.mjs';   // before any module that loads the image gate
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, readdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import sharp from 'sharp';
import { buildContextualExplorePrompts, makeExploreImages, exploreFilePath } from './explore-images.mjs';

const KEY = 'r8_test_secret_token';
const PNG = await sharp({ create: { width: 8, height: 8, channels: 3, background: { r: 20, g: 40, b: 80 } } }).png().toBuffer();
const Z = 'https://api.replicate.com/v1/models/prunaai/z-image-turbo/predictions';
const NANO = 'https://api.replicate.com/v1/models/google/nano-banana-2.1/predictions';
const OUT = 'https://replicate.delivery/xezq/out.png';

// A mocked Replicate: a prediction that has finished when it is created (Prefer: wait), and its output picture. Nothing else answers.
function fakeFetch({ fail = false, status = 'succeeded' } = {}) {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    const u = String(url);
    if (u === OUT) return { ok: true, status: 200, arrayBuffer: async () => PNG };
    calls.push({ url: u, init, body: init.body ? JSON.parse(init.body) : null });
    if (u !== Z && u !== NANO) throw new Error('unexpected network call ' + u);
    if (fail) return { ok: false, status: 503, json: async () => ({}) };
    return { ok: true, status: 201, json: async () => ({ id: 'pred' + calls.length + 'abcdefgh', status, output: status === 'succeeded' ? OUT : null, metrics: { predict_time: 1.2 } }) };
  };
  return { calls, fetchImpl };
}

const prompts = n => Array.from({ length: n }, (_, i) => ({ label: 'Option ' + (i + 1), prompt: 'warm film look ' + (i + 1) }));
const tempDir = () => mkdtemp(path.join(tmpdir(), 'explore-'));
const PREFIX = 'Visual frame from the story, faithful to the target medium (live action, animation, 3D/Unreal render, or stylistic art): ';

test('no input image (Nik 2026-10-31): Z-Image Turbo on Replicate at most 1 MP, writes the PNGs and returns urls', async () => {
  const dir = await tempDir();
  const { calls, fetchImpl } = fakeFetch();
  const out = await makeExploreImages({ person: 'user-1', project: 'p1', prompts: prompts(2), replicateToken: KEY, fetchImpl, dir });
  assert.equal(out.length, 2);
  for (const [i, img] of out.entries()) {
    assert.match(img.id, /^ex_[0-9a-f]{12}$/);
    assert.equal(img.url, '/studio-api/explore/' + img.id);
    assert.equal(img.label, 'Option ' + (i + 1));
    assert.equal(img.prompt, PREFIX + 'warm film look ' + (i + 1));
  }
  assert.equal(calls.length, 2);
  for (const c of calls) {
    assert.equal(c.url, Z);
    assert.deepEqual({ ...c.body.input, prompt: undefined }, { prompt: undefined, width: 992, height: 992, output_format: 'png' });
    assert.equal(c.init.headers.Authorization, 'Bearer ' + KEY);
    assert.equal(c.init.headers.Prefer, 'wait=60');
  }
  const folders = (await readdir(dir, { withFileTypes: true })).filter(d => d.isDirectory());
  assert.equal(folders.length, 1);
  const files = await readdir(path.join(dir, folders[0].name));
  assert.equal(files.filter(f => f.endsWith('.png')).length, 2);
  assert.equal((await readFile(path.join(dir, folders[0].name, out[0].id + '.png'))).subarray(1, 4).toString('latin1'), 'PNG');
});

test('with an input image (Nik 2026-10-31): Nano Banana 2.1 at 1K on Replicate, Google web and image search on, the pictures as image_input', async () => {
  const dir = await tempDir();
  const { calls, fetchImpl } = fakeFetch();
  // first_base no longer picks the model: an input image does.
  const out = await makeExploreImages({ person: 'u1', project: 'p', replicateToken: KEY, fetchImpl, dir,
    prompts: [{ label: 'Portrait', prompt: 'hero close-up', size: '9:16', first_base: true, references: [{ bytes: PNG, type: 'image/png' }, { bytes: PNG, type: 'image/png' }] }] });
  assert.equal(out.length, 1);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, NANO);
  const { prompt, image_input, ...rest } = calls[0].body.input;
  assert.equal(prompt, PREFIX + 'hero close-up');
  assert.deepEqual(rest, { aspect_ratio: '9:16', resolution: '1K', google_search: true, image_search: true, output_format: 'png' });
  assert.equal(image_input.length, 2);
  for (const uri of image_input) assert.match(uri, /^data:image\/(jpeg|png);base64,/);
});

test('cost rows: one JSON line per image with Replicate\'s per-image price, no token', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch();
  const out = await makeExploreImages({ person: 'user-2', project: 'p9', prompts: [...prompts(1), { label: 'Edit', prompt: 'x', references: [{ bytes: PNG, type: 'image/png' }] }], replicateToken: KEY, fetchImpl, dir });
  const rows = (await readFile(path.join(dir, 'cost.log'), 'utf8')).trim().split('\n').map(JSON.parse);
  assert.equal(rows.length, 2);
  const byId = Object.fromEntries(rows.map(r => [r.id, r]));
  assert.deepEqual([byId[out[0].id].usd, byId[out[0].id].output_tokens, byId[out[0].id].project], [0.005, null, 'p9'], 'Z-Image up to 1 MP');
  assert.equal(byId[out[1].id].usd, 0.0336, 'Nano Banana 2.1 1K');
  assert.match(rows[0].person_hash, /^[0-9a-f]{16}$/);
  assert.ok(!JSON.stringify(rows).includes(KEY));
});

test('no Replicate token -> explore_unavailable, no network call (OpenAI is no longer an exploration route)', async () => {
  const dir = await tempDir();
  const { calls, fetchImpl } = fakeFetch();
  await assert.rejects(makeExploreImages({ person: 'u', project: 'p', prompts: prompts(1), replicateToken: '', fetchImpl, dir }), { code: 'explore_unavailable' });
  await assert.rejects(makeExploreImages({ person: 'u', project: 'p', prompts: prompts(1), key: 'sk-openai', fetchImpl, dir }), { code: 'explore_unavailable' });
  assert.equal(calls.length, 0);
});

test('7 prompts -> the first six are made (a card holds six, the style reference sheet)', async () => {
  const dir = await tempDir();
  const { calls, fetchImpl } = fakeFetch();
  const made = await makeExploreImages({ person: 'u', project: 'p', prompts: prompts(7), replicateToken: KEY, fetchImpl, dir });
  assert.equal(made.length, 6);
  assert.equal(calls.length, 6);
});

test('no daily cap (Nik 2026-10-25): 40 images in one day for one person are all made', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch();
  for (let i = 0; i < 10; i++) await makeExploreImages({ person: 'heavy', project: 'p', prompts: prompts(4), replicateToken: KEY, fetchImpl, dir });
  const more = await makeExploreImages({ person: 'heavy', project: 'p', prompts: prompts(1), replicateToken: KEY, fetchImpl, dir });
  assert.equal(more.length, 1);
});

test('calls in flight together all land', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch();
  const results = await Promise.allSettled(Array.from({ length: 7 }, () => makeExploreImages({ person: 'racer', project: 'p', prompts: prompts(4), replicateToken: KEY, fetchImpl, dir })));
  assert.equal(results.filter(r => r.status === 'fulfilled').length, 7);
});

test('upstream failure -> explore_failed without the token in the message, never resubmitted', async () => {
  const dir = await tempDir();
  const { calls, fetchImpl } = fakeFetch({ fail: true });
  await assert.rejects(makeExploreImages({ person: 'u', project: 'p', prompts: [{ label: 'Base', prompt: 'one base', first_base: true }], replicateToken: KEY, fetchImpl, dir }), err => {
    assert.equal(err.code, 'explore_failed');
    assert.ok(!String(err.message).includes(KEY));
    return true;
  });
  assert.equal(calls.length, 1, 'one submission, no other provider');
  const failed = fakeFetch({ status: 'failed' });
  await assert.rejects(makeExploreImages({ person: 'u', project: 'p', prompts: prompts(1), replicateToken: KEY, fetchImpl: failed.fetchImpl, dir }), { code: 'explore_failed' });
  assert.equal(failed.calls.length, 1);
});

test('exploreFilePath returns the owner file, refuses another person and traversal', async () => {
  const dir = await tempDir();
  const { fetchImpl } = fakeFetch();
  const [img] = await makeExploreImages({ person: 'owner', project: 'p', prompts: prompts(1), replicateToken: KEY, fetchImpl, dir });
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
  const [img] = await makeExploreImages({ person: 'nik-owner', project: 'p', prompts: prompts(1), replicateToken: KEY, fetchImpl, dir: exploreDir });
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
  const dir = await tempDir();
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    if (String(url) === OUT) return { ok: true, status: 200, arrayBuffer: async () => PNG };
    const prompt = JSON.parse(init.body).input.prompt;
    calls.push(prompt);
    if (/failed/.test(prompt)) return { ok: false, status: 500, json: async () => ({}) };
    return { ok: true, status: 201, json: async () => ({ id: 'predabcdefgh12', status: 'succeeded', output: OUT }) };
  };
  const out = await makeExploreImages({ person: 'u1', project: 'p', replicateToken: KEY, fetchImpl, dir, prompts: [
    { label: 'A', prompt: 'failed scene' }, { label: 'B', prompt: 'plain scene' },
  ] });
  assert.deepEqual(out.map(o => o.label), ['B']);
  assert.equal(calls.length, 2);
  assert.equal(calls.filter(prompt => /failed/.test(prompt)).length, 1);
  assert.equal(calls.filter(prompt => /plain/.test(prompt)).length, 1);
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
