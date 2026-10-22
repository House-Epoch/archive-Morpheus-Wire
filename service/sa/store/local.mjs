// LOCAL STORE - same contract as memory.mjs / supabase.mjs (see tables.mjs), persisted in a project folder.
// Layout under `dir` (normally <project>/.morpheus/storyatom):
//   snapshot.json   every table's rows at the last compaction
//   journal.jsonl   one line per write since then: {op:'put', table, row} | {op:'remove', table, where}
//   lock            pid of the one process allowed to write here
// Boot: load snapshot, replay journal, write a fresh snapshot, truncate journal. Each write appends one line
// synchronously before it resolves, so a crash loses nothing that was acknowledged.
import fs from 'node:fs';
import path from 'node:path';
import { createMemoryStore } from './memory.mjs';
import { TABLES, pickKey } from './tables.mjs';

const VOLATILE = new Set(['sh_observations']);   // per-call telemetry: kept in memory only, never journaled

function alive(pid) { try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; } }

function takeLock(file) {
  try {
    const held = Number(fs.readFileSync(file, 'utf8'));
    if (held && held !== process.pid && alive(held)) throw new Error('STORE_LOCKED');
  } catch (e) { if (e.message === 'STORE_LOCKED') throw e; }
  fs.writeFileSync(file, String(process.pid));
  const release = () => { try { if (Number(fs.readFileSync(file, 'utf8')) === process.pid) fs.unlinkSync(file); } catch {} };
  process.once('exit', release);
  return release;
}

export async function createLocalStore({ dir }) {
  if (!dir) throw new Error('STORE_DIR_REQUIRED');
  fs.mkdirSync(dir, { recursive: true });
  const snapFile = path.join(dir, 'snapshot.json'), journalFile = path.join(dir, 'journal.jsonl');
  const release = takeLock(path.join(dir, 'lock'));
  const mem = createMemoryStore();

  const put = async (table, row) => {
    const key = pickKey(table, row);
    if (!(await mem.update(table, key, row))) await mem.insert(table, row);
  };
  // 1. snapshot
  if (fs.existsSync(snapFile)) {
    const snap = JSON.parse(fs.readFileSync(snapFile, 'utf8'));
    for (const [table, rows] of Object.entries(snap.tables || {})) if (TABLES[table]) for (const row of rows) await mem.insert(table, row);
  }
  // 2. journal (a torn last line from a crash is skipped)
  let replayed = 0;
  if (fs.existsSync(journalFile)) {
    for (const line of fs.readFileSync(journalFile, 'utf8').split(/\r?\n/)) {
      if (!line) continue;
      let e; try { e = JSON.parse(line); } catch { continue; }
      if (!TABLES[e.table]) continue;
      if (e.op === 'put') await put(e.table, e.row);
      else if (e.op === 'remove') await mem.remove(e.table, e.where);
      replayed++;
    }
  }
  // 3. compact
  const compact = async () => {
    const tables = {};
    for (const t of Object.keys(TABLES)) if (!VOLATILE.has(t)) tables[t] = await mem.list(t, {}, { includeRetired: true });
    fs.writeFileSync(snapFile + '.tmp', JSON.stringify({ version: 1, saved_at: new Date().toISOString(), tables }));
    fs.renameSync(snapFile + '.tmp', snapFile);
    fs.writeFileSync(journalFile, '');
  };
  await compact();

  const log = entry => { if (!VOLATILE.has(entry.table)) fs.appendFileSync(journalFile, JSON.stringify(entry) + '\n'); };

  return {
    kind: 'local',
    dir,
    replayed,
    async insert(table, row) { const r = await mem.insert(table, row); log({ op: 'put', table, row: r }); return r; },
    get: (table, key, opts) => mem.get(table, key, opts),
    list: (table, where, opts) => mem.list(table, where, opts),
    async update(table, key, patch, match) { const r = await mem.update(table, key, patch, match); if (r) log({ op: 'put', table, row: r }); return r; },
    async remove(table, where) { const n = await mem.remove(table, where); if (n) log({ op: 'remove', table, where }); return n; },
    compact,
    close: async () => { await compact(); release(); },
  };
}
