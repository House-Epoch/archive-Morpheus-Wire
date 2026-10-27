// DEV FILE STORE - the in-memory store (memory.mjs) kept in one local JSONL file, so a local run keeps its projects and
// graphs across restarts. Local development only: index.mjs uses it for SA_DEV_STORE_FILE, never with Supabase or with a
// SERVICE_TOKEN set.
//
// The file is a journal of row changes, replayed in order at start:
//   {"t":"sa_nodes","k":["project_x","node_y"],"r":{...}}   the row of that key; a key not present joins the end of its
//                                                          table's order (as an insert does), a present one keeps its place
//   {"t":"sa_nodes","k":[...],"r":null}                    the row was deleted
//   {"i":12}                                               the last sh_observations id handed out
// Every change the memory store reports (onChange) is appended before the writer resumes: the lines of one synchronous
// burst go out in one append, from a microtask queued by the first of them. When superseded lines outweigh the live ones
// the file is compacted: the live rows, in table order, are written to <file>.tmp, which then replaces the file (rename).
// A torn last line (a crash during an append) is cut off at start. <file>.lock holds the owning pid, so a second process
// never writes the same file.
import { appendFileSync, closeSync, fsyncSync, mkdirSync, openSync, readFileSync, renameSync, statSync, truncateSync, unlinkSync, writeSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { createMemoryStore } from './memory.mjs';
import { TABLES } from './tables.mjs';

const NL = 0x0a;
const CHUNK = 4 * 1024 * 1024;
const rowLine = (t, ks, row) => '{"t":' + JSON.stringify(t) + ',"k":' + ks + ',"r":' + (row ? JSON.stringify(row) : 'null') + '}\n';
const idLine = n => '{"i":' + n + '}\n';
const isRecord = rec => rec !== null && typeof rec === 'object'
  && ((typeof rec.t === 'string' && Array.isArray(rec.k) && (rec.r === null || (typeof rec.r === 'object' && !Array.isArray(rec.r))))
    || (rec.t === undefined && Number.isInteger(rec.i)));
const sleepSync = ms => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
const alive = pid => { try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; } };

// The lock: <file>.lock with the owner's pid. A lock whose process is gone (a killed server) is taken over.
function takeLock(file, log) {
  const lockFile = file + '.lock';
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const fd = openSync(lockFile, 'wx');
      try { writeSync(fd, JSON.stringify({ pid: process.pid, at: new Date().toISOString() })); } finally { closeSync(fd); }
      if (attempt) log({ event: 'dev_store_stale_lock_taken', file });
      return lockFile;
    } catch (error) {
      if (error.code !== 'EEXIST') throw error;
    }
    let pid = null, young = false;
    try { pid = JSON.parse(readFileSync(lockFile, 'utf8')).pid; } catch { /* unreadable or being written */ }
    try { young = Date.now() - statSync(lockFile).mtimeMs < 5000; } catch { /* gone meanwhile */ }
    if ((Number.isInteger(pid) && alive(pid)) || (!Number.isInteger(pid) && young))
      throw new Error(`SA_DEV_STORE_FILE_LOCKED: ${file} is in use by ${Number.isInteger(pid) ? 'process ' + pid : 'another process'}. `
        + `Stop that Story Atom, or delete ${lockFile} if none is running on this file.`);
    try { unlinkSync(lockFile); } catch { /* another starter took it over first */ }
  }
  throw new Error(`SA_DEV_STORE_FILE_LOCKED: could not take ${lockFile}`);
}

// Replays the file. Returns the rows (table -> Map keyString -> row, in table order), the id counter, and byte counts.
function readJournal(file) {
  let buf;
  try { buf = readFileSync(file); } catch (error) { if (error.code === 'ENOENT') return null; throw error; }
  const tables = new Map(), sizes = new Map();
  let identity = 0, lines = 0, live = 0, unknown = 0, start = 0, tail = null;
  while (start < buf.length) {
    let end = buf.indexOf(NL, start);
    const complete = end !== -1;
    if (!complete) end = buf.length;
    if (end > start) {
      let rec;
      try { rec = JSON.parse(buf.toString('utf8', start, end)); } catch { rec = undefined; }
      if (!isRecord(rec)) {
        if (!complete) { tail = { at: start, valid: false }; break; }   // the cut end of an append: dropped below
        throw new Error(`SA_DEV_STORE_FILE_CORRUPT: line ${lines + 1} of ${file} is not a store record`);
      }
      if (!complete) tail = { at: start, valid: true };                 // a whole record that only lacks its newline
      lines++;
      if (rec.t === undefined) identity = Math.max(identity, rec.i);
      else if (!TABLES[rec.t]) unknown++;                               // a table this build no longer has
      else {
        const ks = JSON.stringify(rec.k), id = rec.t + '\n' + ks;
        let rows = tables.get(rec.t);
        if (!rows) tables.set(rec.t, rows = new Map());
        live -= sizes.get(id) ?? 0;
        if (rec.r) {
          rows.set(ks, rec.r);
          sizes.set(id, end - start + 1);
          live += end - start + 1;
          if (rec.t === 'sh_observations' && Number.isInteger(rec.r.id)) identity = Math.max(identity, rec.r.id);
        } else {
          rows.delete(ks);
          sizes.delete(id);
        }
      }
    }
    start = end + 1;
  }
  let bytes = buf.length;
  if (tail && !tail.valid) { truncateSync(file, tail.at); bytes = tail.at; }
  else if (tail) { appendFileSync(file, '\n'); bytes++; }
  return { tables, sizes, identity, lines, unknown, torn: !!tail && !tail.valid, bytes, live };
}

function renameRetry(from, to) {
  for (let attempt = 0; ; attempt++) {
    try { return renameSync(from, to); }
    catch (error) {
      // Windows: a scanner or indexer holding the file for a moment
      if (attempt >= 20 || !['EPERM', 'EBUSY', 'EACCES'].includes(error.code)) throw error;
      sleepSync(50);
    }
  }
}

/**
 * createFileStore({file, log, compactMinBytes}) → a memory store whose rows live in `file` (created when missing).
 * Extra methods: compact() rewrites the file now; close() writes what is pending and releases the lock (later writes throw).
 */
export function createFileStore({ file, log = () => {}, compactMinBytes = 8 * 1024 * 1024 }) {
  if (typeof file !== 'string' || !file.trim()) throw new Error('SA_DEV_STORE_FILE must be a file path');
  const path = resolve(file);
  mkdirSync(dirname(path), { recursive: true });
  const lockFile = takeLock(path, log);
  let mem, sizes, fileBytes, liveBytes, savedIdentity, pending = [], queued = false, closed = false;
  let retryTimer = null, compactTimer = null, compactPausedUntil = 0;
  const t0 = Date.now();

  const unlock = () => { try { unlinkSync(lockFile); } catch { /* already gone */ } };
  const onExit = () => { try { flush(); } finally { unlock(); } };
  // superseded bytes (replaced or deleted rows, old id lines) outweigh the live rows and the floor
  const due = () => fileBytes - liveBytes > Math.max(liveBytes, compactMinBytes);

  // The lines of one synchronous burst, written by one append before the writer's continuation runs.
  function flush() {
    queued = false;
    if (!mem || closed) return;
    const n = mem._identity();
    if (n !== savedIdentity) { pending.push(idLine(n)); fileBytes += idLine(n).length; savedIdentity = n; }
    if (!pending.length) return;
    try {
      appendFileSync(path, pending.join(''));
      pending = [];
    } catch (error) {
      log({ event: 'dev_store_write_failed', file: path, error: String(error?.message || error) });
      if (!retryTimer) { retryTimer = setTimeout(() => { retryTimer = null; flush(); }, 1000); retryTimer.unref?.(); }
      return;
    }
    // compaction waits a moment, so a burst of saves is not interrupted by it
    if (!compactTimer && Date.now() >= compactPausedUntil && due()) {
      compactTimer = setTimeout(() => { compactTimer = null; if (!closed && due()) compact(); }, 1000);
      compactTimer.unref?.();
    }
  }

  function onChange(t, ks, before, after) {
    if (closed) throw new Error('DEV_STORE_CLOSED');
    const line = rowLine(t, ks, after), id = t + '\n' + ks;
    liveBytes -= sizes.get(id) ?? 0;
    if (after) { sizes.set(id, line.length); liveBytes += line.length; } else sizes.delete(id);
    fileBytes += line.length;
    pending.push(line);
    if (!queued) { queued = true; queueMicrotask(flush); }
  }

  // Writes the live rows, in table order, to <file>.tmp and puts it in place of the file.
  function compact() {
    flush();
    if (pending.length) return false;   // the file cannot be written now; keep appending to it once it can
    const tmp = path + '.tmp', next = new Map();
    let bytes = 0, live = 0, chunk = [], size = 0, fd;
    const drain = () => { if (!chunk.length) return; const b = Buffer.from(chunk.join('')); writeSync(fd, b); bytes += b.length; chunk = []; size = 0; };
    const put = line => { chunk.push(line); size += line.length; if (size >= CHUNK) drain(); };
    try {
      fd = openSync(tmp, 'w');
      try {
        put(idLine(mem._identity()));
        for (const t of Object.keys(TABLES)) for (const [ks, row] of mem._entries(t)) {
          const line = rowLine(t, ks, row);
          next.set(t + '\n' + ks, line.length);
          live += line.length;
          put(line);
        }
        drain();
        fsyncSync(fd);
      } finally { closeSync(fd); }
      renameRetry(tmp, path);
    } catch (error) {
      try { unlinkSync(tmp); } catch { /* not created */ }
      compactPausedUntil = Date.now() + 60000;
      log({ event: 'dev_store_compact_failed', file: path, error: String(error?.message || error) });
      return false;
    }
    sizes = next; fileBytes = bytes; liveBytes = live; savedIdentity = mem._identity();
    log({ event: 'dev_store_compacted', file: path, bytes });
    return true;
  }

  try {
    const saved = readJournal(path);
    sizes = saved?.sizes ?? new Map();
    fileBytes = saved?.bytes ?? 0;
    liveBytes = saved?.live ?? 0;
    savedIdentity = saved?.identity ?? 0;
    mem = createMemoryStore({ onChange, identity: savedIdentity });
    let rows = 0;
    for (const [t, byKey] of saved?.tables ?? []) for (const [ks, row] of byKey) { mem._put(t, ks, row); rows++; }
    if (saved?.torn) log({ event: 'dev_store_torn_tail_dropped', file: path });
    if (saved?.unknown) log({ event: 'dev_store_unknown_tables_skipped', file: path, lines: saved.unknown });
    const compacted = due() ? compact() : false;
    log({ event: 'dev_store_loaded', file: path, rows, bytes: fileBytes, compacted, ms: Date.now() - t0 });
  } catch (error) {
    unlock();
    throw error;
  }
  process.on('exit', onExit);

  return {
    ...mem,
    kind: 'memory-file',
    compact() { if (closed) throw new Error('DEV_STORE_CLOSED'); return compact(); },
    close() {
      if (closed) return;
      try { flush(); } finally {
        closed = true;
        clearTimeout(retryTimer); clearTimeout(compactTimer);
        process.off('exit', onExit);
        unlock();
      }
    },
  };
}
