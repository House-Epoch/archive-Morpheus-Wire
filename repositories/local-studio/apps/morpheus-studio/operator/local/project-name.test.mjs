import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { createSqliteDb } from './sqlite-db.mjs';
import { createSupabaseStore } from '../store.mjs';
import { TOOLS } from '../tools.mjs';

const tmp = async fn => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'studio-name-'));
  try { await fn(path.join(dir, 'studio.sqlite3'), path.join(dir, 'media')); } finally { await rm(dir, { recursive: true, force: true }); }
};
const projectsTool = TOOLS.find(t => t.name === 'projects');

test('connected create (SA answers) persists the name into the studio_projects row', async () => {
  await tmp(async (file, mediaRoot) => {
    const db = createSqliteDb(file, { mediaRoot });
    const store = createSupabaseStore({ db });
    const sa = async () => ({ structuredContent: { project_id: 'project_d5c6f799b8c74ec7be7725119e14f7fc', name: 'Power Rangers Sample Run' } });
    const ctx = { person: { id: 'local' }, project: null, store, local: true, sa };
    try {
    await projectsTool.handler(ctx, { action: 'create', name: ' Power Rangers Sample Run ' });
    const [row] = await db.select('studio_projects', { project_id: 'project_d5c6f799b8c74ec7be7725119e14f7fc' });
    assert.equal(row.name, 'Power Rangers Sample Run');
    await db.storage.upload('u/project_d5c6f799b8c74ec7be7725119e14f7fc/a1', Buffer.from('x'), 'image/png', { name: 'pic' });
    assert.ok(fs.existsSync(path.join(mediaRoot, 'Power Rangers Sample Run', 'sources')), 'folder named after the project');
    } finally { db.close(); }
  });
});

test('projectName falls back to the newest non-null name across the project rows', async () => {
  await tmp(async (file, mediaRoot) => {
    const db = createSqliteDb(file, { mediaRoot });
    await db.insert('studio_projects', [{ user_id: 'u', project_id: 'p1', name: 'Old Name' }, { user_id: 'u2', project_id: 'p1', name: 'Newer Name' }, { user_id: 'u3', project_id: 'p1', name: null }]);
    await db.storage.upload('u/p1/a1', Buffer.from('x'), 'image/png', { name: 'pic' });
    assert.ok(fs.existsSync(path.join(mediaRoot, 'Newer Name', 'sources')));
    assert.ok(!fs.existsSync(path.join(mediaRoot, 'p1')));
    db.close();
  });
});

test('migrateLegacyObjects converts a legacy blob row once and is idempotent', async () => {
  await tmp(async (file, mediaRoot) => {
    let db = createSqliteDb(file, { mediaRoot });
    await db.insert('studio_projects', [{ user_id: 'u', project_id: 'p1', name: 'Legacy Show' }]);
    await db.insert('studio_attachments', [{ user_id: 'u', project_id: 'p1', id: 'a1', name: 'frame' }]);
    db.close();
    const raw = new DatabaseSync(file);
    raw.prepare('INSERT INTO studio_objects (key, content_type, bytes, at) VALUES (?, ?, ?, ?)').run('u/p1/a1', 'image/png', Buffer.from('legacy-bytes'), 'now');
    raw.close();
    db = createSqliteDb(file, { mediaRoot });
    assert.deepEqual(await db.migrateLegacyObjects(), { migrated: 1, failed: [] });
    const check = new DatabaseSync(file);
    const row = { ...check.prepare('SELECT bytes, rel_path, size FROM studio_objects WHERE key = ?').get('u/p1/a1') };
    check.close();
    assert.equal(row.bytes, null);
    assert.equal(row.size, 12);
    assert.match(row.rel_path, /^Legacy Show\/sources\/frame/);
    assert.equal(fs.readFileSync(path.join(mediaRoot, ...row.rel_path.split('/'))).toString(), 'legacy-bytes');
    assert.equal((await db.storage.download('u/p1/a1')).toString(), 'legacy-bytes');
    assert.deepEqual(await db.migrateLegacyObjects(), { migrated: 0, failed: [] });
    assert.equal(fs.readdirSync(path.join(mediaRoot, 'Legacy Show', 'sources')).length, 1);
    db.close();
  });
});
