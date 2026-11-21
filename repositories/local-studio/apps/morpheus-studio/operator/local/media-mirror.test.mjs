import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readdir, readFile, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createSqliteDb } from './sqlite-db.mjs';
import { backfillProject, collectMedia, createMediaMirror, kindFor, mirrorToolResult, nameFor } from './media-mirror.mjs';
import { createStudioMcp } from './studio-mcp.mjs';

const P = 'proj_1';
const M = c => 'media_' + c.repeat(32);
const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3]);

async function setup() {
  const root = await mkdtemp(path.join(os.tmpdir(), 'mirror-test-'));
  const db = createSqliteDb(':memory:', { mediaRoot: root });
  const logs = [];
  const fetched = [];
  const fetchDelivery = async id => { fetched.push(id); return { bytes: PNG, type: 'image/png' }; };
  const files = async dir => readdir(path.join(root, P, dir)).catch(() => []);
  return { root, db, logs, fetched, fetchDelivery, files, log: l => logs.push(l), done: () => { db.close(); return rm(root, { recursive: true, force: true }); } };
}

test('collectMedia finds ids with inherited hints and ignores non-media ids', () => {
  const found = collectMedia({ states: [{ name: 'Julie', media: [{ role: 'state', media_id: M('a') }] }], id: 'x', other: { id: M('b') } });
  assert.deepEqual([...found.keys()], [M('a'), M('b')]);
  assert.equal(found.get(M('a')).name, 'Julie');
  assert.equal(found.get(M('a')).role, 'state');
});

test('kindFor and nameFor decide folder and readable name', () => {
  assert.equal(kindFor({ node: 'character_julie' }, 'media'), 'cast');
  assert.equal(kindFor({ node: 'location_bar' }, 'media'), 'locations');
  assert.equal(kindFor({ node: 'prop_key' }, 'media'), 'props');
  assert.equal(kindFor({ time_point: 'time_point_0003' }, 'media'), 'storyboard');
  assert.equal(kindFor({ role: 'frame' }, 'media'), 'storyboard');
  assert.equal(kindFor({}, 'cover'), 'cover');
  assert.equal(kindFor({}, 'states'), 'cast');
  assert.equal(kindFor({}, 'wave', { wave: 'storyboards' }), 'storyboard');
  assert.equal(kindFor({}, 'something'), 'sources');
  assert.equal(nameFor({ time_point: 'time_point_0003' }, 'storyboard', M('a')), 'frame-03');
  assert.equal(nameFor({ name: 'Julie' }, 'cast', M('a')), 'Julie');
  assert.equal(nameFor({ node: 'character_ada' }, 'cast', M('a')), 'ada');
  assert.equal(nameFor({ role: 'state', name: 'Julie', state: 'night' }, 'cast', M('a')), 'Julie-night');
  assert.equal(nameFor({ role: 'cover' }, 'cover', M('a')), 'cover');
  assert.equal(nameFor({}, 'sources', M('c')), 'media-cccccccc');
});

test('a cover set result lands as cover/cover.png, a cast link as cast/julie.png, a frame as storyboard/frame-03.png', async () => {
  const t = await setup();
  try {
    await mirrorToolResult({ db: t.db, project_id: P, tool: 'cover', args: { action: 'set', media_id: M('1') }, structured: { linked: true }, fetchDelivery: t.fetchDelivery, log: t.log });
    await mirrorToolResult({ db: t.db, project_id: P, tool: 'media', args: { action: 'link', node: 'character_julie', role: 'icon', media_id: M('2') }, structured: { ok: true }, fetchDelivery: t.fetchDelivery, log: t.log });
    await mirrorToolResult({ db: t.db, project_id: P, tool: 'media', args: { action: 'link', node: 'time_point_0003', role: 'frame', media_id: M('3') }, structured: {}, fetchDelivery: t.fetchDelivery, log: t.log });
    assert.deepEqual(await t.files('cover'), ['cover.png']);
    assert.deepEqual(await t.files('cast'), ['julie.png']);
    assert.deepEqual(await t.files('storyboard'), ['frame-03.png']);
    assert.deepEqual(await readFile(path.join(t.root, P, 'cast', 'julie.png')), PNG);
    assert.deepEqual(await t.db.storage.download(`local/${P}/${M('2')}`), PNG);
  } finally { await t.done(); }
});

test('idempotent per media id: a second result does not fetch or write again', async () => {
  const t = await setup();
  try {
    const call = () => mirrorToolResult({ db: t.db, project_id: P, tool: 'states', args: { action: 'accept' }, structured: { states: [{ name: 'Julie', media_id: M('4') }] }, fetchDelivery: t.fetchDelivery, log: t.log });
    assert.deepEqual(await call(), { mirrored: 1, skipped: 0, failed: 0 });
    assert.deepEqual(await call(), { mirrored: 0, skipped: 1, failed: 0 });
    assert.equal(t.fetched.length, 1);
    assert.deepEqual(await t.files('cast'), ['julie.png']);
  } finally { await t.done(); }
});

test('media list and delivery results are not mirrored; a failing fetch logs one line and never throws', async () => {
  const t = await setup();
  try {
    const list = await mirrorToolResult({ db: t.db, project_id: P, tool: 'media', args: { action: 'list' }, structured: { media: [{ media_id: M('5') }] }, fetchDelivery: t.fetchDelivery, log: t.log });
    assert.deepEqual(list, { mirrored: 0, skipped: 0, failed: 0 });
    const bad = await mirrorToolResult({ db: t.db, project_id: P, tool: 'cover', args: {}, structured: { media_id: M('6') }, fetchDelivery: async () => { throw new Error('delivery down'); }, log: t.log });
    assert.equal(bad.failed, 1);
    assert.deepEqual(t.logs.map(l => [l.media_mirror, l.error]), [['fail', 'delivery down']]);
    const none = await mirrorToolResult({ db: t.db, project_id: P, tool: 'cover', args: {}, structured: { media_id: M('7') }, fetchDelivery: async () => null, log: t.log });
    assert.equal(none.skipped, 1);
    const invalid = await mirrorToolResult({ db: t.db, project_id: '../x', tool: 'cover', args: {}, structured: { media_id: M('8') }, fetchDelivery: t.fetchDelivery, log: t.log });
    assert.deepEqual(invalid, { mirrored: 0, skipped: 0, failed: 0 });
  } finally { await t.done(); }
});

test('backfillProject mirrors listed pictures once and skips non-images', async () => {
  const t = await setup();
  try {
    const rows = [
      { media_id: M('a'), role: 'icon', node: 'location_bar', name: 'The Bar', mime_type: 'image/png' },
      { media_id: M('b'), role: 'frame', time_point: 'time_point_0012', mime_type: 'image/png' },
      { media_id: M('c'), role: 'clip', mime_type: 'video/mp4' },
      { nope: true },
    ];
    const args = { db: t.db, project_id: P, listMedia: async () => rows, fetchDelivery: t.fetchDelivery, log: t.log };
    assert.deepEqual(await backfillProject(args), { found: 3, mirrored: 2, skipped: 1, failed: 0 });
    assert.deepEqual(await t.files('locations'), ['the-bar.png']);
    assert.deepEqual(await t.files('storyboard'), ['frame-12.png']);
    assert.deepEqual(await backfillProject(args), { found: 3, mirrored: 0, skipped: 3, failed: 0 });
    const broken = await backfillProject({ ...args, listMedia: async () => { throw new Error('list down'); } });
    assert.equal(broken.failed, 1);
  } finally { await t.done(); }
});

test('studio-mcp calls onToolResult after an ok call, with the turn project, and an onToolResult error never reaches the turn', async () => {
  const seen = [];
  const mcp = createStudioMcp({ port: 1, log: () => {}, onToolResult: r => { seen.push(r); throw new Error('boom'); } });
  const handle = mcp.open({ project: P, tools: () => [{ type: 'function', function: { name: 'cover', parameters: { type: 'object' } } }], execute: async () => ({ ok: true, text: 'done', structured: { media_id: M('9') } }) });
  const token = handle.mcp.url.split('/').pop();
  let body;
  const res = { status: () => res, json: b => { body = b; return res; }, end: () => res };
  const req = { socket: { remoteAddress: '127.0.0.1' }, headers: { host: 'localhost:3106' }, get: h => ({ host: 'localhost:3106', 'x-studio-secret': mcp.secret })[h], params: { turn: token },
    body: { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'cover', arguments: { action: 'set' } } } };
  await mcp.handle(req, res);
  assert.equal(body.result.isError, false);
  assert.deepEqual(seen.map(s => [s.project, s.tool, s.args, s.structured]), [[P, 'cover', { action: 'set' }, { media_id: M('9') }]]);
});

test('createMediaMirror.backfill pages list_media and fetches through the delivery link', async () => {
  const t = await setup();
  try {
    const calls = [];
    const callTool = async (name, args) => {
      calls.push(name);
      if (name === 'list_media') return { structuredContent: { media: [{ media_id: M('d'), role: 'reference', node: 'prop_key', mime_type: 'image/png' }] } };
      return { _meta: { delivery_url: 'http://localhost:1/not-followed' } };
    };
    const mirror = createMediaMirror({ db: t.db, callTool, log: t.log });
    const out = await mirror.backfill(P);
    assert.deepEqual(calls, ['list_media', 'get_media_delivery']);
    assert.equal(out.found, 1);
    assert.equal(out.skipped, 1);   // the delivery link is refused by fetchImageCapped (not a dev-storage path), so no bytes
  } finally { await t.done(); }
});
