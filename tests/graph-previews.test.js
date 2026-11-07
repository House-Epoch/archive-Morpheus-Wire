import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { fixture, media, users, PROJECT } from './helpers.js';
import { makeRepo } from './stack.js';
import { repository } from '../src/core/db.js';
import { chatThumbnailPath, PORTAL_INLINE_PREVIEWS } from '../src/core/chat-preview.js';

// The graph shows every linked picture on its first open: a preview is made when the picture becomes ready, and a graph read
// never makes more than a few inline, so a fresh batch of pictures cannot stall it.
const png = color => sharp({ create: { width: 640, height: 360, channels: 3, background: color } }).png().toBuffer();
const stored = async (db, path) => (await db.query("select 1 from storage.objects where bucket_id='mwcp-media' and name=$1", [path])).rows.length === 1;

let n = 0;
// A ready image whose original bytes are stored. viaRepo: finalized through the repository (the ingest path), else by SQL directly.
async function readyImage(db, repo, { viaRepo = false, bytes } = {}) {
  const body = bytes ?? await png('#' + (0x100000 + (++n * 7919) % 0xefffff).toString(16));
  const m = await media(db, 'reserve_media_upload', { project_id: PROJECT, filename: 'image.png', mime_type: 'image/png', size: body.length, idempotency_key: 'reserve-graph-' + (++n) });
  await repo.store(m.object_path, body, 'image/png');
  const finalize = { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'finalize-graph-' + n };
  if (viaRepo) await repo.media(users[0], 'finalize_media_upload', finalize);
  else await media(db, 'finalize_media_upload', finalize);
  return m;
}

test('a picture that becomes ready gets its graph preview without anyone opening the graph', async t => {
  const db = await fixture(); t.after(() => db.close());
  const repo = makeRepo(db);
  const m = await readyImage(db, repo, { viaRepo: true });
  await repo.previewsIdle();
  assert.equal(await stored(db, chatThumbnailPath(m.object_path)), true, 'the WebP preview exists after ingest');
  const portal = await repo.portal(users[0], PROJECT);
  assert.match(portal.previews[m.media_id], /chat-preview\.webp$/);
  assert.deepEqual(portal.previews_pending, []);
});

test('a provider output (ingest_finalize) is warmed too, and a failed preview never fails the ingest', async () => {
  const calls = [], uploads = [], logs = [];
  const original = await png('#123456');
  const objects = new Map([['p/a.png', original]]);
  const db = {
    rpc: async (name, args) => {
      calls.push([name, args.p_action]);
      if (args.p_action === 'media_capability') return { data: { media_id: args.p.media_id, object_path: args.p.media_id === 'media_gone' ? 'p/gone.png' : 'p/a.png', mime_type: 'image/png', status: 'ready', variant: 'clean' }, error: null };
      return { data: { media_id: args.p.media_id, status: 'ready' }, error: null };
    },
    storage: { from: () => ({
      download: async path => objects.has(path) ? { data: new Blob([objects.get(path)]), error: null } : { data: null, error: Error('missing') },
      upload: async (path, bytes) => { uploads.push(path); objects.set(path, bytes); return { error: null }; },
    }) },
  };
  const repo = repository(db, { log: e => logs.push(e) });
  await repo.execution(users[0], 'ingest_finalize', { project_id: PROJECT, media_id: 'media_a', job_id: 'job_x' });
  const gone = await repo.execution(users[0], 'ingest_finalize', { project_id: PROJECT, media_id: 'media_gone', job_id: 'job_y' });
  assert.equal(gone.status, 'ready', 'the ingest answer is unchanged when its preview cannot be made');
  await new Promise(r => setImmediate(r));
  await repo.previewsIdle();
  assert.deepEqual(uploads, ['p/a.png.chat-preview.webp']);
  assert.ok(calls.some(([name, action]) => name === 'mwcp_media_gateway' && action === 'media_capability'));
  assert.deepEqual(logs.map(e => [e.event, e.media_id]), [['chat_preview_failed', 'media_gone']]);
  await repo.execution(users[0], 'read', { project_id: PROJECT, job_id: 'job_x' });
  assert.equal(calls.filter(([, action]) => action === 'media_capability').length, 2, 'only ready actions warm');
});

test('a graph read over 100 new pictures with no previews answers fast, makes a few and reports the rest pending', async t => {
  const db = await fixture(); t.after(() => db.close());
  const repo = makeRepo(db);
  const body = await png('#3a7');
  const items = [];
  for (let i = 0; i < 100; i++) items.push(await readyImage(db, repo, { bytes: body }));
  const started = performance.now();
  const first = await repo.portal(users[0], PROJECT);
  const ms = performance.now() - started;
  assert.ok(ms < 2000, 'the read answered in ' + Math.round(ms) + ' ms');
  assert.equal(Object.keys(first.previews).length, PORTAL_INLINE_PREVIEWS);
  assert.equal(first.previews_pending.length, 100 - PORTAL_INLINE_PREVIEWS);
  assert.deepEqual(new Set([...Object.keys(first.previews), ...first.previews_pending]), new Set(items.map(m => m.media_id)));
  assert.equal(first.media.length, 100);
  assert.ok(first.media.every(m => !('object_path' in m)), 'storage paths never leave the service');
  await repo.previewsIdle();
  const second = await repo.portal(users[0], PROJECT);
  assert.equal(Object.keys(second.previews).length, 100);
  assert.deepEqual(second.previews_pending, []);
});

test('a picture whose preview cannot be made is not reported pending again', async t => {
  const db = await fixture(); t.after(() => db.close());
  const repo = makeRepo(db);
  const body = await png('#a37');
  for (let i = 0; i < PORTAL_INLINE_PREVIEWS; i++) await readyImage(db, repo, { bytes: body });
  // Its storage object exists (finalize checks it) but the bytes cannot be read back.
  const m = await media(db, 'reserve_media_upload', { project_id: PROJECT, filename: 'image.png', mime_type: 'image/png', size: 10, idempotency_key: 'reserve-broken-1' });
  await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2::jsonb)", [m.object_path, JSON.stringify({ size: 10, mimetype: 'image/png' })]);
  await media(db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'finalize-broken-1' });
  const first = await repo.portal(users[0], PROJECT);
  assert.deepEqual(first.previews_pending, [m.media_id], 'the fifth missing preview waits for the background');
  await repo.previewsIdle();
  const second = await repo.portal(users[0], PROJECT);
  assert.equal(Object.keys(second.previews).length, PORTAL_INLINE_PREVIEWS);
  assert.deepEqual(second.previews_pending, [], 'a failed preview is not polled for');
  assert.equal(second.previews[m.media_id], undefined);
});

test('the backfill finds only the pictures with no preview, makes them, and a second run finds none', async t => {
  const db = await fixture(); t.after(() => db.close());
  const repo = makeRepo(db);
  const body = await png('#37a');
  const made = await readyImage(db, repo, { viaRepo: true, bytes: body });
  await repo.previewsIdle();
  const old = [await readyImage(db, repo, { bytes: body }), await readyImage(db, repo, { bytes: body })];
  assert.deepEqual((await repo.missingPreviews(users[0], PROJECT)).map(m => m.media_id).sort(), old.map(m => m.media_id).sort());
  assert.deepEqual(await repo.missingPreviews(users[1], PROJECT), [], 'another owner sees none of them');
  repo.warmPreviews(await repo.missingPreviews(users[0], PROJECT));
  await repo.previewsIdle();
  assert.deepEqual(await repo.missingPreviews(users[0], PROJECT), []);
  assert.equal(made.media_id.length > 0, true);
});
