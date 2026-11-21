import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { createSqliteClient, createSqliteDb, localDbPath } from './sqlite-db.mjs';

const P = 'project_julie_opening';
const W = 'workspace_main';
// fn(file, mediaRoot): the storage tests pass mediaRoot to createSqliteDb, so no media file ever lands in the real %USERPROFILE%.
const tmp = async fn => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'studio-sqlite-'));
  try { await fn(path.join(dir, 'nested', 'studio.sqlite3'), path.join(dir, 'media')); } finally { await rm(dir, { recursive: true, force: true }); }
};
const rawRow = (file, key) => {
  const raw = new DatabaseSync(file);
  try {
    const row = raw.prepare('SELECT content_type, bytes, rel_path, size FROM studio_objects WHERE key = ?').get(key);
    return row ? { ...row } : null;   // node:sqlite rows have a null prototype: copy to a plain object for deepEqual
  }
  finally { raw.close(); }
};

test('localDbPath: env override, else ~/.morpheuswire/studio.sqlite3', () => {
  assert.equal(localDbPath({ MORPHEUS_STUDIO_DB: 'X:/a.db' }), 'X:/a.db');
  assert.equal(localDbPath({}), path.join(os.homedir(), '.morpheuswire', 'studio.sqlite3'));
});

test('adapter: insert/select with seq, order, limit, equality filters', async () => {
  await tmp(async file => {
    const db = createSqliteDb(file);
    assert.ok(fs.existsSync(path.dirname(file)), 'parent dir created');
    await db.insert('t', [{ k: 'a', n: 2, flag: true }, { k: 'b', n: 1, flag: false }, { k: 'c', n: 3, flag: true, when: new Date('2026-01-02T03:04:05Z') }]);
    await db.insert('other', [{ k: 'a' }]);
    await db.insert('t', []);
    const all = await db.select('t');
    assert.deepEqual(all.map(r => r.k), ['a', 'b', 'c']);
    assert.ok(all[0].seq < all[1].seq && all[1].seq < all[2].seq);
    assert.equal(all[2].when, '2026-01-02T03:04:05.000Z');
    assert.deepEqual((await db.select('t', {}, { order: [['n', true]] })).map(r => r.k), ['b', 'a', 'c']);
    assert.deepEqual((await db.select('t', {}, { order: [['n', false]], limit: 2 })).map(r => r.k), ['c', 'a']);
    assert.deepEqual((await db.select('t', { flag: true })).map(r => r.k), ['a', 'c']);
    assert.deepEqual((await db.select('t', { k: 'b', n: 1 })).map(r => r.k), ['b']);
    assert.deepEqual(await db.select('t', { k: 'zzz' }), []);
    assert.equal((await db.select('other')).length, 1);
    assert.deepEqual(await db.select('missing_table'), []);
    db.close();
  });
});

test('adapter: upsert merges on conflict columns, update and remove by filter', async () => {
  await tmp(async file => {
    const db = createSqliteDb(file);
    await db.upsert('p', { user_id: 'u1', project_id: 'a', name: 'One', keep: 1 }, ['user_id', 'project_id']);
    await db.upsert('p', { user_id: 'u1', project_id: 'a', name: 'Uno' }, ['user_id', 'project_id']);
    await db.upsert('p', { user_id: 'u2', project_id: 'a', name: 'Two' }, ['user_id', 'project_id']);
    const rows = await db.select('p', {}, { order: [['seq', true]] });
    assert.equal(rows.length, 2);
    assert.deepEqual([rows[0].name, rows[0].keep], ['Uno', 1]);
    await db.update('p', { user_id: 'u1' }, { name: 'Changed' });
    assert.equal((await db.select('p', { user_id: 'u1' }))[0].name, 'Changed');
    assert.equal((await db.select('p', { user_id: 'u2' }))[0].name, 'Two');
    await db.remove('p', { user_id: 'u1' });
    assert.deepEqual((await db.select('p')).map(r => r.user_id), ['u2']);
    await db.update('p', { user_id: 'nobody' }, { name: 'x' });
    await db.remove('p', { user_id: 'nobody' });
    db.close();
  });
});

test('adapter: storage upload/download/remove, replace, missing key is null, bytes survive reopen', async () => {
  await tmp(async (file, media) => {
    let db = createSqliteDb(file, { mediaRoot: media });
    await db.storage.upload('u/p/att', Buffer.from([0, 1, 2, 255]), 'application/octet-stream');
    assert.deepEqual([...await db.storage.download('u/p/att')], [0, 1, 2, 255]);
    await db.storage.upload('u/p/att', new Blob(['hello']), 'text/plain');
    assert.equal((await db.storage.download('u/p/att')).toString(), 'hello');
    assert.equal(await db.storage.download('nope'), null);
    db.close();
    db = createSqliteDb(file, { mediaRoot: media });
    assert.equal((await db.storage.download('u/p/att')).toString(), 'hello');
    await db.storage.remove('u/p/att');
    assert.equal(await db.storage.download('u/p/att'), null);
    db.close();
  });
});

const DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';

test('storage files: a readable file under <project name>\\sources, the row keeps rel_path and size with bytes NULL, download round-trips', async () => {
  await tmp(async (file, media) => {
    const db = createSqliteDb(file, { mediaRoot: media });
    await db.upsert('studio_projects', { user_id: 'u1', project_id: P, name: 'Julie Opening' }, ['user_id', 'project_id']);
    const att = 'att_0123456789abcdef';
    await db.upsert('studio_attachments', { user_id: 'u1', project_id: P, id: att, name: "There's something about Julie.docx", type: DOCX }, ['user_id', 'project_id', 'id']);
    const key = `u1/${P}/${att}`;
    await db.storage.upload(key, Buffer.from('docx bytes here'), DOCX);
    const rel = 'Julie Opening/sources/there-s-something-about-julie.docx';
    assert.equal(fs.readFileSync(path.join(media, ...rel.split('/'))).toString(), 'docx bytes here');
    assert.deepEqual(rawRow(file, key), { content_type: DOCX, bytes: null, rel_path: rel, size: 15 });
    assert.equal((await db.storage.download(key)).toString(), 'docx bytes here');
    assert.equal(await db.storage.download(`u1/${P}/att_missing`), null);
    db.close();
  });
});

test('storage files: meta picks the kind folder and the name; a taken name gets -2; concurrent uploads never share a name', async () => {
  await tmp(async (file, media) => {
    const db = createSqliteDb(file, { mediaRoot: media });
    await db.upsert('studio_projects', { user_id: 'u1', project_id: P, name: 'Julie Opening' }, ['user_id', 'project_id']);
    await db.storage.upload(`u1/${P}/cast_a`, Buffer.from('a'), 'image/png', { kind: 'cast', name: 'Julie age 30' });
    await db.storage.upload(`u1/${P}/cast_b`, Buffer.from('b'), 'image/png', { kind: 'cast', name: 'Julie age 30' });
    const folder = path.join(media, 'Julie Opening', 'cast');
    assert.deepEqual(fs.readdirSync(folder).sort(), ['julie-age-30-2.png', 'julie-age-30.png']);
    assert.equal(fs.readFileSync(path.join(folder, 'julie-age-30.png')).toString(), 'a');
    assert.equal((await db.storage.download(`u1/${P}/cast_b`)).toString(), 'b');
    await Promise.all(Array.from({ length: 5 }, (_, i) => db.storage.upload(`u1/${P}/race_${i}`, Buffer.from(String(i)), 'image/png', { kind: 'cast', name: 'Race' })));
    assert.equal(fs.readdirSync(folder).filter(f => f.startsWith('race')).length, 5);
    db.close();
  });
});

test('storage files: re-upload replaces the file; remove deletes the file and the row; removing a missing key is a no-op', async () => {
  await tmp(async (file, media) => {
    const db = createSqliteDb(file, { mediaRoot: media });
    const key = `u1/${P}/att_hero`;
    await db.storage.upload(key, Buffer.from('v1'), 'image/png', { kind: 'cover', name: 'Hero', project_id: P });
    const folder = path.join(media, P, 'cover');   // no studio_projects row: the folder falls back to the project id
    await db.storage.upload(key, Buffer.from('v2'), 'image/png', { kind: 'cover', name: 'Hero v2', project_id: P });
    assert.deepEqual(fs.readdirSync(folder), ['hero-v2.png']);
    assert.equal((await db.storage.download(key)).toString(), 'v2');
    await db.storage.remove(key);
    assert.deepEqual(fs.readdirSync(folder), []);
    assert.equal(rawRow(file, key), null);
    assert.equal(await db.storage.download(key), null);
    await db.storage.remove(key);
    await db.storage.remove('never/was/here');
    db.close();
  });
});

test('storage files: a key without a project segment is filed under unassigned; the attachment name is used when the row exists', async () => {
  await tmp(async (file, media) => {
    const db = createSqliteDb(file, { mediaRoot: media });
    await db.storage.upload('u1/editor/media/em_1.mp4', Buffer.from('clip'), 'video/mp4', { kind: 'video', name: 'Clip One' });
    assert.equal(fs.readFileSync(path.join(media, 'unassigned', 'video', 'clip-one.mp4')).toString(), 'clip');
    await db.upsert('studio_attachments', { user_id: 'u1', project_id: P, id: 'att_named', name: 'Scene Notes.txt', type: 'text/plain' }, ['user_id', 'project_id', 'id']);
    await db.storage.upload(`u1/${P}/att_named`, Buffer.from('notes'), 'text/plain');
    assert.equal(fs.readFileSync(path.join(media, P, 'sources', 'scene-notes.txt')).toString(), 'notes');
    db.close();
  });
});

test('storage files: legacy blob rows still download; a row whose path escapes the media root or whose file is gone is refused', async () => {
  await tmp(async (file, media) => {
    const db = createSqliteDb(file, { mediaRoot: media });
    const raw = new DatabaseSync(file);
    raw.prepare('INSERT INTO studio_objects (key, content_type, bytes, at) VALUES (?, ?, ?, ?)').run('u1/p/att_legacy', 'text/plain', Buffer.from('old bytes'), '2026-01-01T00:00:00.000Z');
    raw.prepare('INSERT INTO studio_objects (key, content_type, bytes, at, rel_path, size) VALUES (?, ?, NULL, ?, ?, ?)').run('u1/p/att_escape', 'text/plain', '2026-01-01T00:00:00.000Z', '../escape.txt', 3);
    raw.prepare('INSERT INTO studio_objects (key, content_type, bytes, at, rel_path, size) VALUES (?, ?, NULL, ?, ?, ?)').run('u1/p/att_gone', 'text/plain', '2026-01-01T00:00:00.000Z', 'Julie/sources/none.txt', 3);
    raw.close();
    assert.equal((await db.storage.download('u1/p/att_legacy')).toString(), 'old bytes');
    assert.equal(rawRow(file, 'u1/p/att_legacy').rel_path, null);
    await assert.rejects(db.storage.download('u1/p/att_escape'), e => e.code === 'bad_path' && e.status === 400);
    await assert.rejects(db.storage.download('u1/p/att_gone'), e => e.code === 'missing');
    await db.storage.upload('u1/p/att_legacy', Buffer.from('new'), 'text/plain');
    assert.equal(rawRow(file, 'u1/p/att_legacy').bytes, null);
    assert.equal((await db.storage.download('u1/p/att_legacy')).toString(), 'new');
    db.close();
  });
});

test('storage files: a database from before the file columns gains rel_path and size, and its blob rows still download', async () => {
  await tmp(async (file, media) => {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const old = new DatabaseSync(file);
    old.exec(`CREATE TABLE studio_objects (key TEXT PRIMARY KEY, content_type TEXT, bytes BLOB, at TEXT);`);
    old.prepare('INSERT INTO studio_objects (key, content_type, bytes, at) VALUES (?, ?, ?, ?)').run('u1/p/att_old', 'text/plain', Buffer.from('from before'), '2026-01-01T00:00:00.000Z');
    old.close();
    const db = createSqliteDb(file, { mediaRoot: media });
    assert.equal((await db.storage.download('u1/p/att_old')).toString(), 'from before');
    db.close();
    const check = new DatabaseSync(file);
    const cols = check.prepare('PRAGMA table_info(studio_objects)').all().map(c => c.name);
    check.close();
    assert.ok(cols.includes('rel_path') && cols.includes('size'));
    const again = createSqliteDb(file, { mediaRoot: media });   // the migration is idempotent
    assert.equal((await again.storage.download('u1/p/att_old')).toString(), 'from before');
    again.close();
  });
});

test('adapter: errors carry status and code; unknown rpc is PGRST202', async () => {
  await tmp(async file => {
    const db = createSqliteDb(file);
    await assert.rejects(db.rpc('nope', {}), e => e.code === 'PGRST202' && e.status === 404);
    await assert.rejects(db.select('', {}), e => e.status === 400 && e.code === 'bad_table');
    await assert.rejects(db.select('t', { 'a;drop': 1 }), e => e.status === 400 && e.code === 'bad_column');
    assert.throws(() => createSqliteDb(''), e => e.code === 'bad_path');
    db.close();
  });
});

test('adapter: many sequential async inserts keep distinct increasing seq', async () => {
  await tmp(async file => {
    const db = createSqliteDb(file);
    await Promise.all(Array.from({ length: 200 }, (_, i) => db.insert('n', [{ i }])));
    const rows = await db.select('n', {}, { order: [['seq', true]] });
    assert.equal(rows.length, 200);
    assert.equal(new Set(rows.map(r => r.seq)).size, 200);
    db.close();
  });
});

// ---- the Studio store over this adapter ---------------------------------------------------------------------------------------
test('createSupabaseStore over sqlite: projects, chat, conversations, source, attachment, comic order; persists across reopen', async () => {
  const { createSupabaseStore } = await import('../store.mjs');
  await tmp(async (file, media) => {
    let db = createSqliteDb(file, { mediaRoot: media });
    let s = createSupabaseStore({ db });

    // projects
    assert.deepEqual(await s.getProjects('u1'), {});
    const proj = await s.setProject('u1', P, { name: 'Julie opening' });
    assert.equal(proj.name, 'Julie opening');
    await s.setProject('u1', P, { making: 'comic' });
    assert.equal((await s.getProjects('u1'))[P].name, 'Julie opening');
    assert.equal((await s.getProjects('u1'))[P].making, 'comic');
    assert.deepEqual(await s.getProjects('u2'), {});

    // legacy chat
    assert.deepEqual(await s.readChat('u1', P), []);
    await s.appendChat('u1', P, [{ role: 'user', text: 'hello' }, { role: 'assistant', text: 'hi' }]);
    await s.appendChat('u1', P, [{ role: 'user', text: 'again' }]);
    assert.deepEqual((await s.readChat('u1', P)).map(e => e.text), ['hello', 'hi', 'again']);
    assert.deepEqual(await s.readChat('u2', P), []);

    // conversations
    const conv = await s.createConversation('u1', P);
    assert.match(conv.id, /^conversation_[a-f0-9]{32}$/);
    await s.appendChat('u1', P, [{ role: 'user', text: 'in conv' }], conv.id);
    assert.deepEqual((await s.readChat('u1', P, conv.id)).map(e => e.text), ['in conv']);
    assert.deepEqual((await s.readChat('u1', P)).map(e => e.text), ['hello', 'hi', 'again']);
    const list = await s.listConversations('u1', P);
    assert.ok(list.some(c => c.id === conv.id) && list.some(c => c.id === 'conversation_legacy'));
    await assert.rejects(s.readChat('u1', P, 'conversation_' + '0'.repeat(32)), e => e.status === 404 || /conversation_not_found/.test(e.message));
    await s.clearChat('u1', P, conv.id);
    assert.deepEqual(await s.readChat('u1', P, conv.id), []);

    // source
    assert.equal(await s.getSource('u1', P), null);
    const src = await s.putSource('u1', P, { name: 'script.txt', text: 'INT. ROOM - DAY\nJulie waits.' });
    assert.equal(src.name, 'script.txt');
    assert.match((await s.getSource('u1', P)).text, /Julie waits/);

    // attachment (text) with bytes in storage
    const att = await s.putAttachment('u1', P, { name: 'a.txt', type: 'text/plain', bytes: Buffer.from('First draft of the scene.') });
    assert.match(att.id, /^att_[0-9a-f]{16}$/);
    const got = await s.getAttachment('u1', P, att.id);
    assert.equal(Buffer.from(got.bytes).toString('utf8'), 'First draft of the scene.');
    assert.deepEqual(await s.getAttachmentText('u1', P, att.id), { name: 'a.txt', text: 'First draft of the scene.', words: 5 });
    assert.equal(await s.getAttachment('u2', P, att.id), null);
    await s.attachMedia('u1', P, att.id, { media_id: 'media_' + 'a'.repeat(32) });
    assert.equal((await s.getAttachment('u1', P, att.id)).media_id, 'media_' + 'a'.repeat(32));
    assert.equal((await s.latestDocumentAttachment('u1', P)).id, att.id);

    // comic order
    assert.equal(await s.getComicOrder('u1', P, W), null);
    assert.deepEqual(await s.setComicOrder('u1', P, W, ['media_b', 'media_a']), ['media_b', 'media_a']);
    assert.deepEqual(await s.setComicOrder('u1', P, W, ['media_a']), ['media_a']);
    assert.deepEqual(await s.getComicOrder('u1', P, W), ['media_a']);

    // held notes + graph plan
    assert.deepEqual(await s.readGraphPlan('u1', P), null);
    await s.writeGraphPlan('u1', P, { op: 'add', turns: 2 });
    assert.deepEqual(await s.readGraphPlan('u1', P), { op: 'add', turns: 2 });

    db.close();

    // reopen the same file: everything is still there
    db = createSqliteDb(file, { mediaRoot: media });
    s = createSupabaseStore({ db });
    assert.equal((await s.getProjects('u1'))[P].name, 'Julie opening');
    assert.deepEqual((await s.readChat('u1', P)).map(e => e.text), ['hello', 'hi', 'again']);
    assert.ok((await s.listConversations('u1', P)).some(c => c.id === conv.id));
    assert.match((await s.getSource('u1', P)).text, /Julie waits/);
    assert.equal(Buffer.from((await s.getAttachment('u1', P, att.id)).bytes).toString('utf8'), 'First draft of the scene.');
    assert.deepEqual(await s.getComicOrder('u1', P, W), ['media_a']);
    assert.deepEqual(await s.readGraphPlan('u1', P), { op: 'add', turns: 2 });
    db.close();
  });
});

test('operation receipts over sqlite: claim is exclusive, put follows the transition rules, get reads it back', async () => {
  const { createSupabaseStore } = await import('../store.mjs');
  await tmp(async file => {
    const db = createSqliteDb(file);
    const s = createSupabaseStore({ db });
    const conv = await s.createConversation('u1', P);
    const key = [P, 'u1', conv.id, 'turn-a', 'create_prop', 'Hero'].join('|');
    const receipt = { operation_key: key, project: P, project_id: P, actor_id: 'u1', conversation_id: conv.id, turn_id: 'turn-a', action: 'create_prop', target_identity: 'Hero', status: 'submitting', fingerprint: 'fp1' };
    const first = await s.operationReceipts.claim(key, receipt);
    assert.equal(first.owner, true);
    const second = await s.operationReceipts.claim(key, receipt);
    assert.equal(second.owner, false);
    assert.equal((await s.operationReceipts.get(key)).status, 'submitting');
    const done = await s.operationReceipts.put(key, { ...receipt, status: 'readback_verified' });
    assert.equal(done.status, 'readback_verified');
    assert.equal((await s.operationReceipts.get(key)).status, 'readback_verified');
    await assert.rejects(s.operationReceipts.put(key, { ...receipt, status: 'submitting' }));
    await assert.rejects(s.operationReceipts.claim(key, { ...receipt, fingerprint: 'other' }));
    // the receipt row is invisible to nobody else's key
    assert.equal(await s.operationReceipts.get([P, 'u2', conv.id, 'turn-a', 'create_prop', 'Hero'].join('|')), null);
    db.close();
  });
});

test('wallet hold over sqlite: a hold larger than the balance is taken (no balance refusal), and the balance is unchanged', async () => {
  await tmp(async file => {
    const db = createSqliteDb(file);
    await db.rpc('studio_wallet_seed', { p_user: 'u1', p_amount_c: 1000, p_ref: null });
    const held = await db.rpc('studio_wallet_hold', { p_user: 'u1', p_hold_id: 'hold_over_balance', p_amount_c: 5000, p_ref: null });
    assert.notEqual(held, null, 'a hold never returns null for a short balance');
    const [w] = await db.select('studio_wallets', { user_id: 'u1' });
    assert.equal(Number(w.balance_c), 1000);
    assert.equal(Number(w.held_c), 5000);
    db.close();
  });
});

test('posix: db dir is 0700 and db, -wal, -shm files are 0600', { skip: process.platform === 'win32' && 'chmod modes do not apply on Windows (user-profile ACL)' }, async () => {
  await tmp(async file => {
    const db = createSqliteDb(file);
    await db.insert('t', [{ a: 1 }]);
    assert.equal(fs.statSync(path.dirname(file)).mode & 0o777, 0o700);
    for (const f of [file, file + '-wal', file + '-shm']) assert.equal(fs.statSync(f).mode & 0o777, 0o600, f);
    db.close();
  });
});


test('createSqliteClient: 100% SQLite persistence for money (wallet, prefs, costs, answers, explore, images), run journal, skill state, investigator log, and comic cache with zero loose files', async () => {
  const { createSqliteClient } = await import('./sqlite-db.mjs');
  const { createRest } = await import('../db/client.mjs');
  const { createMoney } = await import('../money.mjs');
  const { createSupabaseRunJournal, createSupabaseStateStore, createSupabaseLogSink, cachedMediaFile } = await import('../state-supabase.mjs');

  await tmp(async (file, media) => {
    const emptyDataDir = path.join(path.dirname(file), 'unused-file-dir');
    const db = createSqliteDb(file, { mediaRoot: media });
    const client = createSqliteClient(db);
    const rest = createRest({ client });
    const money = createMoney({ backend: 'supabase', dir: emptyDataDir, rest });

    // 1. Wallet (seed, hold, settle, release, requestCredits)
    await money.wallet.seed('local', 50, 'init-seed');
    assert.equal(await money.wallet.hasSeed('local', 'init-seed'), true);
    const hold = await money.wallet.hold('local', 10, 'img-1');
    assert.equal((await money.wallet.summary('local')).available, 40);
    const settled = await money.wallet.settle('local', hold.hold_id, 3.5);
    assert.deepEqual(settled, { debited: 3.5, returned: 6.5 });
    const summary = await money.wallet.summary('local');
    assert.equal(summary.balance, 46.5);
    assert.equal(summary.held, 0);
    assert.deepEqual(summary.entries.map(e => e.seq), [4, 3, 2, 1]);
    const reqAt = await money.wallet.requestCredits('local');
    assert.equal(await money.wallet.lastRequest('local'), reqAt.at);

    // 2. Prefs, Costs, Answers, Explore, Images
    await money.prefs.set('local', { use_subscription: true, payer: 'higgsfield' });
    assert.equal((await money.prefs.get('local')).payer, 'higgsfield');
    await money.costs.record({ user: 'local', kind: 'tool', project: P, usd: 0.02 });
    await money.answers.record({ user: 'local', stage: 'chat', model: 'gpt-6-luna', text: 'ok' });
    const exId = 'ex_0123456789ab';
    await money.explore.save({ person: 'local', project: P, id: exId, png: Buffer.from('PNG_DATA'), outputTokens: 100, usd: 0.01 });
    assert.equal(await money.explore.usedToday('local'), 1);
    assert.equal((await money.explore.read({ person: 'local', id: exId })).bytes.toString(), 'PNG_DATA');
    const imgId = 'img_' + 'a'.repeat(32);
    await money.images.saveRecord({ id: imgId, user: 'local', project_id: P, status: 'done' });
    await money.images.saveFile('local', imgId, '.png', Buffer.from('IMG_BYTES'), 'image/png');
    assert.equal((await money.images.loadRecord('local', imgId)).status, 'done');
    assert.equal((await money.images.fileOf('local', { id: imgId })).bytes.toString(), 'IMG_BYTES');

    // 3. Run Journal, Skill State, Investigator Log, Comic Media Cache
    const journal = createSupabaseRunJournal({ client });
    const runId = 'pg_0123abcd-0123-4567-89ab-0123456789ab';
    await journal.save({ id: runId, user: 'local', project: P, status: 'done', events: [], seen: {} });
    assert.equal((await journal.get(runId)).status, 'done');
    assert.equal(await journal.triedBuild('local', P), true);

    const stateStore = createSupabaseStateStore({ client, user: 'local', project: P, name: 'graph-note.mesh' });
    await stateStore.save({ runs: 3, active: false });
    assert.deepEqual(await stateStore.load(), { runs: 3, active: false });

    const sink = createSupabaseLogSink({ client, user: 'local', project: P });
    await sink({ type: 'flag_in', id: 'n1' });
    assert.equal(sink.errors, 0);
    assert.equal((await db.select('studio_investigator_log', { user_id: 'local', project_id: P })).length, 1);

    const scratchDir = path.join(path.dirname(file), 'scratch-comic');
    const cached = await cachedMediaFile({
      client, user: 'local', project: P, media_id: 'media_page1', mime_type: 'image/png', dir: scratchDir,
      download: async () => ({ bytes: Buffer.from('COMIC_PNG'), mime_type: 'image/png' }),
    });
    assert.equal(fs.readFileSync(cached, 'utf8'), 'COMIC_PNG');

    // 4. Verify zero loose files were created in emptyDataDir
    assert.equal(fs.existsSync(emptyDataDir), false, 'no file-backend directory created when using SQLite client');
    db.close();
  });
});

test('client: range pages rows, inclusive at both ends like Supabase (project deletion reads this way)', async () => {
  await tmp(async file => {
    const db = createSqliteDb(file);
    await db.insert('t', Array.from({ length: 5 }, (_, n) => ({ user_id: 'u', project_id: 'p', n })));
    await db.insert('t', [{ user_id: 'u', project_id: 'other', n: 9 }]);
    const client = createSqliteClient(db);
    const page = async (from, to) => (await client.from('t').select('*').eq('user_id', 'u').eq('project_id', 'p').order('n').range(from, to)).data.map(r => r.n);
    assert.deepEqual(await page(0, 1), [0, 1]);
    assert.deepEqual(await page(2, 3), [2, 3]);
    assert.deepEqual(await page(4, 5), [4]);
    assert.deepEqual(await page(6, 7), []);
    db.close();
  });
});
