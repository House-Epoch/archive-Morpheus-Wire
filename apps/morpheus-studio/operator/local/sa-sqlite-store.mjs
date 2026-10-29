// STORY ATOM SQLITE STORE - the vendored memory store (vendor/story-atom/service/sa/store/memory.mjs, unchanged) with every row
// change written to one local SQLite file (node:sqlite, WAL). Same contract as memory.mjs / tables.mjs: every read, write, index
// and error is the memory store's own code, so the engine cannot tell it from the in-memory store. What this file adds is
// persistence: a reopened file gives back the same rows in the same table order and the same observation id counter.
//
// On disk (one file):
//   sa_rows(seq, tbl, k, data)  the live row of each (table, key). k is the memory store's key string. seq is the insertion
//                               order: an update keeps it, a delete drops it, and a key that comes back gets a new seq at the
//                               end (as a memory insert does). Rows load in seq order through _put (no change hook).
//   sa_meta(name, value)        identity: the last sh_observations id handed out.
// Limits: a row is stored as JSON, so an undefined field is dropped (file.mjs has the same limit). A failed SQLite write throws
// to the caller after the memory copy has already changed: reopen the store to reload what is on disk. One process per file.
import { DatabaseSync } from 'node:sqlite';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createMemoryStore } from '../../vendor/story-atom/service/sa/store/memory.mjs';
import { TABLES } from '../../vendor/story-atom/service/sa/store/tables.mjs';

/** ~/.morpheuswire/story-atom.sqlite3 (the operator's own studio.sqlite3 sits beside it). */
export function defaultStoryAtomDbPath() {
  return path.join(os.homedir(), '.morpheuswire', 'story-atom.sqlite3');
}

const SCHEMA = `
  CREATE TABLE IF NOT EXISTS sa_rows (
    seq  INTEGER PRIMARY KEY AUTOINCREMENT,
    tbl  TEXT NOT NULL,
    k    TEXT NOT NULL,
    data TEXT NOT NULL,
    UNIQUE (tbl, k)
  );
  CREATE TABLE IF NOT EXISTS sa_meta (
    name  TEXT PRIMARY KEY,
    value TEXT NOT NULL
  );
`;
const dbError = (code, message) => Object.assign(new Error(message ? `${code}: ${message}` : code), { code });

/**
 * createSqliteStore({ file }) -> the memory store's object (every contract method) plus:
 *   kind 'sqlite', file, close() (releases the database; later writes throw), and batched bulk writes (one SQLite transaction
 *   per call). Throws SA_SQLITE_UNKNOWN_TABLE when the file holds a table this build does not know.
 */
export function createSqliteStore({ file = defaultStoryAtomDbPath() } = {}) {
  if (typeof file !== 'string' || !file) throw dbError('SA_SQLITE_BAD_PATH');
  const abs = path.resolve(file);
  const posix = process.platform !== 'win32';
  fs.mkdirSync(path.dirname(abs), posix ? { recursive: true, mode: 0o700 } : { recursive: true });

  let db;
  try {
    db = new DatabaseSync(abs);
    db.exec('PRAGMA journal_mode = WAL; PRAGMA synchronous = NORMAL; PRAGMA busy_timeout = 5000;' + SCHEMA);
  } catch (error) {
    db?.close();
    throw dbError('SA_SQLITE_OPEN_FAILED', error.code || error.message);
  }
  // POSIX: the database file is owner-only (it holds the user's project text); a WAL/SHM side file is chmod'd only if it already
  // exists at open (SQLite creates it on first write, under the process umask). Windows: the user-profile ACL applies.
  if (posix) {
    fs.chmodSync(abs, 0o600);
    for (const side of [abs + '-wal', abs + '-shm']) {
      try { fs.chmodSync(side, 0o600); } catch (error) { if (error.code !== 'ENOENT') throw error; }
    }
  }

  const upsertRow = db.prepare('INSERT INTO sa_rows (tbl, k, data) VALUES (?, ?, ?) ON CONFLICT (tbl, k) DO UPDATE SET data = excluded.data');
  const deleteRow = db.prepare('DELETE FROM sa_rows WHERE tbl = ? AND k = ?');
  const setMeta = db.prepare('INSERT INTO sa_meta (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value');
  let closed = false;
  let inTx = false;

  // Reload: rows in seq order (table order per table), then the identity counter (the larger of the stored value and the
  // highest observation id on disk, so ids never repeat). A failed reload releases the database before it throws.
  let mem;
  try {
    const stored = db.prepare('SELECT tbl, k, data FROM sa_rows ORDER BY seq').all();
    const meta = new Map(db.prepare('SELECT name, value FROM sa_meta').all().map(r => [r.name, r.value]));
    let identity = Number(meta.get('identity') ?? 0);
    for (const r of stored) if (r.tbl === 'sh_observations') { const id = JSON.parse(r.data).id; if (Number.isInteger(id) && id > identity) identity = id; }

    mem = createMemoryStore({
      identity,
      onChange(table, key, _before, after) {
        if (closed) throw dbError('SA_SQLITE_CLOSED');
        if (after === null) deleteRow.run(table, key);
        else upsertRow.run(table, key, JSON.stringify(after));
        if (table === 'sh_observations') setMeta.run('identity', String(mem._identity()));
      },
    });
    for (const r of stored) {
      if (!TABLES[r.tbl]) throw dbError('SA_SQLITE_UNKNOWN_TABLE', `${r.tbl} in ${abs}; this build does not know it`);
      mem._put(r.tbl, r.k, JSON.parse(r.data));
    }
  } catch (error) {
    db.close();
    throw error;
  }

  // One transaction per batch call. The memory methods run their whole body before they return (no await inside), so the
  // batch is complete when the call returns. A row that already changed in memory is committed with the rest, so disk and memory agree.
  const batched = fn => (...args) => {
    if (inTx || closed) return fn(...args);
    db.exec('BEGIN');
    inTx = true;
    try { return fn(...args); } finally { inTx = false; db.exec('COMMIT'); }
  };

  const store = mem;
  store.kind = 'sqlite';
  store.file = abs;
  store.bulkUpsert = batched(mem.bulkUpsert);
  store.bulkRemove = batched(mem.bulkRemove);
  store.updateWhere = batched(mem.updateWhere);
  store.remove = batched(mem.remove);
  store.close = () => {
    if (closed) return;
    closed = true;
    db.close();
  };
  return store;
}
