import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createSqliteDb, localDbPath } from './sqlite-db.mjs';

const P = 'project_julie_opening';
const W = 'workspace_main';
const tmp = async fn => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'studio-sqlite-'));
  try { await fn(path.join(dir, 'nested', 'studio.sqlite3')); } finally { await rm(dir, { recursive: true, force: true }); }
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
  await tmp(async file => {
    let db = createSqliteDb(file);
    await db.storage.upload('u/p/att', Buffer.from([0, 1, 2, 255]), 'application/octet-stream');
    assert.deepEqual([...await db.storage.download('u/p/att')], [0, 1, 2, 255]);
    await db.storage.upload('u/p/att', new Blob(['hello']), 'text/plain');
    assert.equal((await db.storage.download('u/p/att')).toString(), 'hello');
    assert.equal(await db.storage.download('nope'), null);
    db.close();
    db = createSqliteDb(file);
    assert.equal((await db.storage.download('u/p/att')).toString(), 'hello');
    await db.storage.remove('u/p/att');
    assert.equal(await db.storage.download('u/p/att'), null);
    db.close();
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
  await tmp(async file => {
    let db = createSqliteDb(file);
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
    db = createSqliteDb(file);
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

test('posix: db dir is 0700 and db, -wal, -shm files are 0600', { skip: process.platform === 'win32' && 'chmod modes do not apply on Windows (user-profile ACL)' }, async () => {
  await tmp(async file => {
    const db = createSqliteDb(file);
    await db.insert('t', [{ a: 1 }]);
    assert.equal(fs.statSync(path.dirname(file)).mode & 0o777, 0o700);
    for (const f of [file, file + '-wal', file + '-shm']) assert.equal(fs.statSync(f).mode & 0o777, 0o600, f);
    db.close();
  });
});
