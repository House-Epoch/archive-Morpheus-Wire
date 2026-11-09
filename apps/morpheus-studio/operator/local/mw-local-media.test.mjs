import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readdir, readFile, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { guardCloudClient } from './cloud-write-guard.mjs';
import { localMediaRoot } from './media-store.mjs';
import { createMwLocalMedia } from './mw-local-media.mjs';
import { createSqliteDb, localDbPath } from './sqlite-db.mjs';

const quiet = () => {};
const P = 'project_julie';
const MID = 'media_' + 'a'.repeat(32);

// A PNG signature and IHDR only: enough for the image header read (64 x 32).
function pngBytes(w = 64, h = 32) {
  const b = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(b, 0);
  b.writeUInt32BE(13, 8);
  b.write('IHDR', 12, 'ascii');
  b.writeUInt32BE(w, 16);
  b.writeUInt32BE(h, 20);
  return new Uint8Array(b);
}

// fn(env, db): a temp dir, with MORPHEUS_STUDIO_DB and MORPHEUS_STUDIO_MEDIA inside it (never the real %USERPROFILE%).
async function withDb(fn) {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'mw-local-media-'));
  const env = { MORPHEUS_STUDIO_DB: path.join(dir, 'db', 'studio.sqlite3'), MORPHEUS_STUDIO_MEDIA: path.join(dir, 'Morpheus Studio') };
  const db = createSqliteDb(localDbPath(env), { mediaRoot: localMediaRoot(env) });
  try { await fn(env, db); }
  finally { db.close(); await rm(dir, { recursive: true, force: true }); }
}

// The raw studio_objects row for a key, read on a second connection (the file-backed SQLite row, rel_path included).
function rawObject(env, key) {
  const raw = new DatabaseSync(localDbPath(env));
  try {
    const row = raw.prepare('SELECT key, content_type, size, rel_path FROM studio_objects WHERE key = ?').get(key);
    return row ? { ...row } : null;
  } finally { raw.close(); }
}

// A spy cloud client: records every call that reaches it.
function spyClient() {
  const reached = [];
  return { reached, tools: [], instructions: '', call: async (name, args) => { reached.push({ name, args }); return { structuredContent: { cloud: true } }; } };
}

test('saveMedia with bytes: the file lands in the D9 folder and the SQLite object row holds its rel_path', async () => {
  await withDb(async (env, db) => {
    await db.insert('studio_projects', [{ project_id: P, name: 'Julie Opening' }]);
    const media = createMwLocalMedia({ db, log: quiet });
    const bytes = pngBytes(64, 32);
    const out = await media.saveMedia({ project_id: P, kind: 'cast', filename: 'Julie Sketch.png', mime_type: 'image/png', bytes, idempotency_key: 'k-1' });
    assert.match(out.media_id, /^media_[0-9a-f]{32}$/);
    assert.deepEqual({ width: out.width, height: out.height, status: out.status }, { width: 64, height: 32, status: 'ready' });

    const row = rawObject(env, 'local/' + P + '/' + out.media_id);
    assert.ok(row, 'a studio_objects row under the local media key');
    assert.equal(row.content_type, 'image/png');
    assert.equal(row.size, bytes.length);
    assert.equal(row.rel_path, 'Julie Opening/cast/julie-sketch.png');

    const file = path.join(localMediaRoot(env), ...row.rel_path.split('/'));
    assert.ok(file.startsWith(path.resolve(env.MORPHEUS_STUDIO_MEDIA) + path.sep), 'the file is inside MORPHEUS_STUDIO_MEDIA');
    assert.deepEqual(new Uint8Array(await readFile(file)), bytes);
  });
});

test('saveMedia with the same idempotency key returns the same media and writes no second file', async () => {
  await withDb(async (env, db) => {
    const media = createMwLocalMedia({ db, log: quiet });
    const args = { project_id: P, filename: 'frame.png', mime_type: 'image/png', bytes: pngBytes(), idempotency_key: 'same-key' };
    const first = await media.saveMedia(args);
    const second = await media.saveMedia({ ...args, bytes: pngBytes(8, 8) });
    assert.equal(second.media_id, first.media_id);
    assert.equal((await db.select('local_media', { project_id: P })).length, 1);
    const files = await readdir(path.join(localMediaRoot(env), P, 'sources'));
    assert.deepEqual(files, ['frame.png'], 'one file on disk for the one media');
  });
});

test('saveMedia refuses a reserve with no bytes and a bad project id, and writes nothing', async () => {
  await withDb(async (env, db) => {
    const media = createMwLocalMedia({ db, log: quiet });
    await assert.rejects(media.saveMedia({ project_id: P, filename: 'x.png', mime_type: 'image/png', size: 10 }), e => e.code === 'local_upload_needs_bytes');
    await assert.rejects(media.saveMedia({ project_id: '../escape', filename: 'x.png', bytes: pngBytes() }), e => e.code === 'bad_project');
    assert.equal((await db.select('local_media')).length, 0);
  });
});

test('finalize (media_id, no bytes) confirms a stored item and records the link when a node is given', async () => {
  await withDb(async (env, db) => {
    const media = createMwLocalMedia({ db, log: quiet });
    const saved = await media.saveMedia({ project_id: P, kind: 'locations', filename: 'hall.png', bytes: pngBytes(), mime_type: 'image/png' });
    assert.deepEqual(await media.saveMedia({ project_id: P, idempotency_key: 'f-1', media_id: saved.media_id }), { media_id: saved.media_id, width: 64, height: 32, status: 'ready' });
    await assert.rejects(media.saveMedia({ project_id: P, media_id: MID }), e => e.code === 'media_unknown');

    await media.saveMedia({ project_id: P, media_id: saved.media_id, node: 'character_julie', kind: 'cast' });
    const links = await db.select('node_media_links', { project_id: P });
    assert.equal(links.length, 1);
    assert.deepEqual([links[0].node, links[0].media_id, links[0].role], ['character_julie', saved.media_id, 'exploration_base']);
  });
});

test('linkNodeMedia records the link in node_media_links, once per link, and returns { linked, node, media_id }', async () => {
  await withDb(async (env, db) => {
    const media = createMwLocalMedia({ db, log: quiet });
    const saved = await media.saveMedia({ project_id: P, filename: 'julie.png', bytes: pngBytes(), mime_type: 'image/png' });
    const args = { project_id: P, media_id: saved.media_id, node: 'character_julie', role: 'reference', workspace_id: 'workspace_main', idempotency_key: 'link-1' };
    assert.deepEqual(await media.linkNodeMedia(args), { linked: true, node: 'character_julie', media_id: saved.media_id });
    assert.deepEqual(await media.linkNodeMedia({ ...args, idempotency_key: 'link-2' }), { linked: true, node: 'character_julie', media_id: saved.media_id });

    const rows = await db.select('node_media_links', { project_id: P, node: 'character_julie' });
    assert.equal(rows.length, 1, 'a repeat of the same link is one row');
    assert.equal(rows[0].media_id, saved.media_id);
    assert.equal(rows[0].role, 'reference');
    assert.equal(rows[0].workspace_id, 'workspace_main');
    assert.equal(rows[0].time_point, null);
  });
});

test('linkNodeMedia refuses an unknown media, a bad media id and a missing node', async () => {
  await withDb(async (env, db) => {
    const media = createMwLocalMedia({ db, log: quiet });
    await assert.rejects(media.linkNodeMedia({ project_id: P, media_id: MID, node: 'character_julie' }), e => e.code === 'media_unknown');
    await assert.rejects(media.linkNodeMedia({ project_id: P, media_id: 'not-a-media', node: 'character_julie' }), e => e.code === 'bad_media');
    await assert.rejects(media.linkNodeMedia({ project_id: P, media_id: MID }), e => e.code === 'bad_node');
    assert.equal((await db.select('node_media_links')).length, 0);
  });
});

test('an object stored under the mirror key (media-mirror.mjs) can be linked without a local_media row', async () => {
  await withDb(async (env, db) => {
    await db.storage.upload('local/' + P + '/' + MID, pngBytes(), 'image/png', { name: 'mirrored', kind: 'cover', project_id: P });
    const media = createMwLocalMedia({ db, log: quiet });
    assert.deepEqual(await media.linkNodeMedia({ project_id: P, media_id: MID, node: 'workspace_main', role: 'cover' }), { linked: true, node: 'workspace_main', media_id: MID });
  });
});

test('through the guard: link_node_media is stored locally, a reserve with no bytes fails closed, and no write reaches the cloud', async () => {
  await withDb(async (env, db) => {
    const client = spyClient();
    const guarded = guardCloudClient({ service: 'mw', client, local: createMwLocalMedia({ db, log: quiet }), log: quiet });
    const saved = await guarded.call('reserve_media_upload', { project_id: P, filename: 'x.png', mime_type: 'image/png', size: 4 });
    assert.equal(saved.isError, true);
    assert.equal(saved.content[0].text, 'local_write_failed: reserve_media_upload could not be stored locally.');

    const direct = await createMwLocalMedia({ db, log: quiet }).saveMedia({ project_id: P, filename: 'y.png', bytes: pngBytes(), mime_type: 'image/png' });
    const linked = await guarded.call('link_node_media', { project_id: P, media_id: direct.media_id, node: 'character_julie', role: 'reference' });
    assert.equal(linked.isError, undefined);
    assert.equal(linked.structuredContent.linked, true);
    assert.equal(linked.structuredContent.local, true);
    assert.deepEqual(client.reached, []);
    assert.equal((await db.select('node_media_links', { node: 'character_julie' })).length, 1);
  });
});


test('asMcpClient + readMedia: list_media, get_media_delivery, list_node_media, and get_workspace_audio answer 100% from local SQLite with zero cloud network calls', async () => {
  await withDb(async (_env, db) => {
    const mwLocal = createMwLocalMedia({ db, log: quiet });
    const guarded = guardCloudClient({ service: 'mw', client: mwLocal.asMcpClient({ port: 3116 }), local: mwLocal, log: quiet });

    const saved = await mwLocal.saveMedia({ project_id: P, kind: 'cast', filename: 'julie.png', bytes: pngBytes(128, 64), mime_type: 'image/png' });
    await guarded.call('link_node_media', { project_id: P, media_id: saved.media_id, node: 'character_julie', role: 'reference' });

    const listed = await guarded.call('list_media', { project_id: P, limit: 10, offset: 0 });
    assert.equal(listed.isError, undefined);
    assert.equal(listed.structuredContent.media.length, 1);
    assert.equal(listed.structuredContent.media[0].media_id, saved.media_id);

    const delivery = await guarded.call('get_media_delivery', { project_id: P, media_id: saved.media_id });
    assert.equal(delivery.isError, undefined);
    assert.equal(delivery.structuredContent.url, `http://127.0.0.1:3116/dev-storage/local/${P}/${saved.media_id}`);

    const links = await guarded.call('list_node_media', { project_id: P, node: 'character_julie' });
    assert.equal(links.isError, undefined);
    assert.equal(links.structuredContent.links.length, 1);
    assert.equal(links.structuredContent.links[0].media_id, saved.media_id);

    const audio = await guarded.call('get_workspace_audio', { project_id: P, workspace_id: 'workspace_main' });
    assert.equal(audio.isError, undefined);
    assert.equal(audio.structuredContent.a1, null);
  });
});

test('plan_trailer hydrates from saStore and returns an arrangement object with picks, and local waves execute through guardCloudClient', async () => {
  await withDb(async (_env, db) => {
    const fakeSaStore = {
      list: async (table) => {
        if (table === 'sa_time_points') {
          return [1, 2, 3, 4].map(i => ({
            id: `time_point_000${i}`,
            order: i,
            location: 'location_bar',
            action: `Action ${i}`,
            text: `Moment ${i}`,
            cast: ['character_evan'],
            dialogue: [],
          }));
        }
        if (table === 'sa_nodes') {
          return [
            { id: 'character_evan', kind: 'characters', name: 'Evan Mercer', fields: { appearance: 'Dark wool coat' } },
            { id: 'location_bar', kind: 'locations', name: 'The Last Light Bar', fields: { description: 'Amber neon dive bar' } },
          ];
        }
        return [];
      },
    };
    const mwLocal = createMwLocalMedia({
      db,
      saStore: () => fakeSaStore,
      providerFetch: async () => new Response('offline', { status: 503 }),
      port: 3116,
      log: quiet,
    });
    const guarded = guardCloudClient({ service: 'mw', client: mwLocal.asMcpClient({ port: 3116 }), local: mwLocal, log: quiet });

    const plan = await guarded.call('plan_trailer', { project_id: P, workspace_id: 'workspace_trailer', target_seconds: 15 });
    assert.equal(plan.isError, undefined);
    assert.equal(plan.structuredContent.board_count, 1);
    assert.equal(Array.isArray(plan.structuredContent.arrangement.picks), true);
    assert.deepEqual(plan.structuredContent.arrangement.picks[0].time_points, ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004']);

    const refWave = await guarded.call('request_wave_approval', { project_id: P, workspace_id: 'workspace_trailer', wave: 'references' });
    assert.equal(refWave.isError, undefined);
    assert.equal(refWave.structuredContent.state, 'complete');
    assert.equal(refWave.structuredContent.items.length, 2);

    const sbWave = await guarded.call('request_wave_approval', { project_id: P, workspace_id: 'workspace_trailer', wave: 'storyboards' });
    assert.equal(sbWave.isError, undefined);
    assert.equal(sbWave.structuredContent.state, 'complete');
    assert.equal(sbWave.structuredContent.items.length, 5); // 4 frames + 1 2x2 board grid
    assert.equal(sbWave.structuredContent.local, true);
  });
});
