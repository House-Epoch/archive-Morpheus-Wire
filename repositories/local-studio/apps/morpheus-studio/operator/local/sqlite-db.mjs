// Local Studio db adapter over node:sqlite (a single file, WAL). It satisfies the same contract as createSupabaseDb / createMemoryDb
// in ../store.mjs, so createSupabaseStore({ db }) runs unchanged on a local disk:
//   select(table, where, { order, limit }) / insert(table, rows) / upsert(table, row, onConflict) / update(table, where, patch) /
//   remove(table, where) / rpc(name, args) / storage.{ upload, download, remove }
// Rows are stored as JSON in one generic table (studio_rows) and gain an increasing `seq` (the AUTOINCREMENT key), as the identity
// column does in Postgres. Dates come back as ISO strings, like Supabase returns them. Objects are real files under the media root
// (media-store.mjs, %USERPROFILE%\Morpheus Studio\<project>\<kind>\<name>); studio_objects keeps their metadata and rel_path.
// Rows written before that (bytes in studio_objects, rel_path NULL) still download.
//
// createSqliteClient(db) wraps the same local SQLite db in the supabase-js builder shape (.from(table), .rpc(fn, args), .storage.from(bucket))
// so createRest({ client }), createSupabaseMoney, createSupabaseRunJournal, createSupabaseStateStore, createSupabaseLogSink and
// cachedMediaFile all persist 100% into ~/.morpheuswire/studio.sqlite3 with zero loose .jsonl/.json files.
import { DatabaseSync } from 'node:sqlite';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createMediaStore, localMediaRoot } from './media-store.mjs';

/** MORPHEUS_STUDIO_DB, else ~/.morpheuswire/studio.sqlite3. */
export function localDbPath(env = process.env) {
  return env.MORPHEUS_STUDIO_DB || path.join(os.homedir(), '.morpheuswire', 'studio.sqlite3');
}

/** A storage key is <user>/<project>/<leaf> (store.mjs attachmentKey). Any other shape has no project: its files go to 'unassigned'. */
const keyParts = key => {
  const parts = String(key).split('/');
  return parts.length === 3 ? { user: parts[0], project: parts[1], leaf: parts[2] } : { user: null, project: null, leaf: parts[parts.length - 1] };
};

const COLUMN = /^[A-Za-z_][A-Za-z0-9_]{0,63}$/;
const dbError = (code, status = 500, message = 'studio_store_' + code) => Object.assign(new Error(message), { status, code });
const compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const matches = (row, where) => Object.entries(where).every(([k, v]) => row[k] === v);
const ordered = (rows, order) => rows.sort((a, b) => order.reduce((r, [col, asc]) => r || compare(a[col], b[col]) * (asc ? 1 : -1), 0));
const bytesOf = async body => (body instanceof Blob ? Buffer.from(await body.arrayBuffer()) : typeof body === 'string' ? Buffer.from(body) : Buffer.from(body));

/**
 * The local db adapter. `file` is a path (or ':memory:'); the parent directory is created.
 * options.mediaRoot: where the media files go (default localMediaRoot(), %USERPROFILE%\Morpheus Studio). Tests pass a temp root.
 */
export function createSqliteDb(file, { mediaRoot = localMediaRoot() } = {}) {
  if (typeof file !== 'string' || !file) throw dbError('bad_path', 500, 'studio_store_bad_path');
  // POSIX: private dir (0700) and files (0600), the db holds connector refresh tokens. Windows: no chmod, the file lives under
  // %USERPROFILE%\.morpheuswire which the user-profile ACL already restricts to the owner.
  const posix = process.platform !== 'win32' && file !== ':memory:';
  if (file !== ':memory:') fs.mkdirSync(path.dirname(path.resolve(file)), posix ? { recursive: true, mode: 0o700 } : { recursive: true });
  let sql;
  try {
    sql = new DatabaseSync(file);
    sql.exec(`
      PRAGMA journal_mode = WAL;
      PRAGMA synchronous = NORMAL;
      PRAGMA busy_timeout = 5000;
      CREATE TABLE IF NOT EXISTS studio_rows (
        tbl  TEXT NOT NULL,
        seq  INTEGER PRIMARY KEY AUTOINCREMENT,
        data TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS studio_rows_tbl ON studio_rows (tbl, seq);
      CREATE INDEX IF NOT EXISTS studio_rows_tbl_user ON studio_rows (tbl, json_extract(data, '$.user_id'), json_extract(data, '$.project_id'));
      CREATE TABLE IF NOT EXISTS studio_objects (
        key          TEXT PRIMARY KEY,
        content_type TEXT,
        bytes        BLOB,
        at           TEXT
      );
    `);
    // Migration: the file columns. bytes stays for the legacy rows (rel_path NULL) and is NULL on every new row.
    const objectColumns = new Set(sql.prepare('PRAGMA table_info(studio_objects)').all().map(c => c.name));
    if (!objectColumns.has('rel_path')) sql.exec('ALTER TABLE studio_objects ADD COLUMN rel_path TEXT');
    if (!objectColumns.has('size')) sql.exec('ALTER TABLE studio_objects ADD COLUMN size INTEGER');
  } catch (error) {
    throw dbError(error.code || error.errcode || 'open', 500);
  }
  if (posix) {
    fs.chmodSync(file, 0o600);
    for (const side of [file + '-wal', file + '-shm']) {
      try { fs.chmodSync(side, 0o600); } catch (error) { if (error.code !== 'ENOENT') throw error; }
    }
  }

  // Run fn inside a transaction; every error is rethrown with a code (never swallowed).
  const tx = fn => {
    let began = false;
    try {
      sql.exec('BEGIN IMMEDIATE'); began = true;
      const out = fn();
      sql.exec('COMMIT');
      return out;
    } catch (error) {
      if (began) { try { sql.exec('ROLLBACK'); } catch { /* the original error is the one reported */ } }
      throw error.status ? error : dbError(error.errcode || error.code || 'error');
    }
  };
  const table = name => { if (typeof name !== 'string' || !name) throw dbError('bad_table', 400); return name; };
  const fromRow = r => {
    const parsed = JSON.parse(r.data);
    return { ...parsed, seq: parsed.wallet_seq ?? Number(r.seq) };
  };
  const toData = row => { const { seq, ...rest } = row; return JSON.stringify(rest); };

  // Rows of one table that may match `where`: scalar string/number filters are pushed down to json_extract, the rest is exact in JS.
  const candidates = (tbl, where) => {
    const clauses = ['tbl = ?'], args = [tbl];
    for (const [col, v] of Object.entries(where)) {
      if (!COLUMN.test(col)) throw dbError('bad_column', 400);
      if (col === 'seq') { if (typeof v === 'number') { clauses.push('seq = ?'); args.push(v); } continue; }
      if (typeof v === 'string' || typeof v === 'number') { clauses.push(`json_extract(data, '$.${col}') = ?`); args.push(v); }
    }
    return sql.prepare(`SELECT seq, data FROM studio_rows WHERE ${clauses.join(' AND ')} ORDER BY seq`).all(...args).map(fromRow).filter(r => matches(r, where));
  };
  const insertRow = (tbl, row) => Number(sql.prepare('INSERT INTO studio_rows (tbl, data) VALUES (?, ?)').run(tbl, toData(row)).lastInsertRowid);
  const writeRow = (seq, row) => sql.prepare('UPDATE studio_rows SET data = ? WHERE seq = ?').run(toData(row), seq);
  const normalise = v => JSON.parse(JSON.stringify(v));   // Dates -> ISO strings, undefined dropped, detached from caller

  // The media files: the project's folder is named after the latest studio_projects row, a file after its attachment row.
  const media = createMediaStore({
    root: mediaRoot,
    // The newest row's name, else the newest non-null name on any row of the project (a row written before the name was known).
    projectName: async projectId => {
      const rows = candidates('studio_projects', { project_id: projectId });
      const studioName = rows.at(-1)?.name ?? rows.findLast(r => typeof r.name === 'string' && r.name.trim())?.name ?? null;
      if (studioName && studioName !== projectId) return studioName;
      const saRows = candidates('sa_projects', { id: projectId });
      const saTitle = saRows.at(-1)?.title ?? saRows.at(-1)?.name ?? null;
      return (typeof saTitle === 'string' && saTitle.trim()) ? saTitle.trim() : studioName;
    },
  });
  const attachmentName = parts => {
    if (!parts.user || !parts.project) return null;
    return candidates('studio_attachments', { user_id: parts.user, project_id: parts.project, id: parts.leaf }).at(-1)?.name ?? null;
  };

  // ---- the operation-receipt functions (migration 20261025231536): the same rules, over studio_chat_entries rows -------------
  const scopeInvalid = () => dbError('22023', 500, 'studio_store_22023');
  const receiptScope = (a, requireSubmitting) => {
    const r = a.p_receipt, convId = r?.conversation_id;
    const conversation = convId === a.p_actor_id + ':' + a.p_project_id ? 'conversation_legacy' : convId;
    if (!r || r.actor_id !== a.p_actor_id || r.project_id !== a.p_project_id || r.project !== a.p_project_id || r.operation_key !== a.p_operation_key ||
        (requireSubmitting && r.status !== 'submitting') || convId == null || r.turn_id == null || r.action == null || r.target_identity == null || r.fingerprint == null ||
        a.p_operation_key !== [a.p_project_id, a.p_actor_id, convId, r.turn_id, r.action, r.target_identity].join('|') ||
        !candidates('studio_conversations', { user_id: a.p_actor_id, project_id: a.p_project_id, id: conversation }).length) throw scopeInvalid();
    return { receipt: r, convId, conversation };
  };
  const receiptRow = (a, conversation) => candidates('studio_chat_entries', { user_id: a.p_actor_id, project_id: a.p_project_id })
    .find(r => r.entry?.kind === 'operation_receipt' && r.entry.operation_key === a.p_operation_key && (conversation == null || r.conversation_id === conversation));
  const FINAL = ['name_conflict', 'unknown', 'readback_verified', 'invalid_target', 'already_present', 'version_or_kind_mismatch'];
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  // ---- the wallet functions (migration 20261024170100_studio_money.sql): atomic per-person ledger in studio_rows ------------
  const walletRow = user => {
    const [found] = candidates('studio_wallets', { user_id: user });
    if (found) return found;
    const row = { user_id: user, balance_c: 0, held_c: 0 };
    const seq = insertRow('studio_wallets', row);
    return { ...row, seq };
  };
  const nextWalletSeq = user => 1 + Math.max(0, ...candidates('studio_wallet_entries', { user_id: user }).map(r => Number(r.wallet_seq ?? r.seq) || 0));

  const rpcs = {
    studio_claim_operation_receipt: a => tx(() => {
      const { receipt, convId, conversation } = receiptScope(a, true);
      let entry = receiptRow(a, null), claimed = false;
      if (!entry) {
        const row = {
          user_id: a.p_actor_id, project_id: a.p_project_id, conversation_id: conversation, created_at: new Date().toISOString(),
          entry: normalise({
            role: 'system', kind: 'operation_receipt', operation_key: a.p_operation_key, actor_id: a.p_actor_id, project_id: a.p_project_id,
            conversation_id: convId, turn_id: receipt.turn_id, action: receipt.action, target_identity: receipt.target_identity, status: receipt.status, receipt,
          }),
        };
        insertRow('studio_chat_entries', row);
        entry = row; claimed = true;
      }
      const held = entry.entry.receipt;
      if (held.fingerprint !== receipt.fingerprint || held.action !== receipt.action || held.target_identity !== receipt.target_identity || held.conversation_id !== convId) throw scopeInvalid();
      return [{ claimed, receipt: held }];
    }),
    studio_put_operation_receipt: a => tx(() => {
      const { receipt, convId, conversation } = receiptScope(a, false);
      const row = receiptRow(a, conversation);
      if (!row) return [];
      const old = row.entry.receipt;
      if (['actor_id', 'project', 'turn_id', 'action', 'target_identity', 'fingerprint'].some(k => old[k] !== receipt[k]) || old.conversation_id !== convId) throw scopeInvalid();
      const from = row.entry.status, to = receipt.status;
      const allowed = (from === to && (same(receipt, old) || from === 'unknown')) || (from === 'submitting' && FINAL.includes(to)) || (from === 'unknown' && to === 'readback_verified');
      if (!allowed) throw scopeInvalid();
      const next = { ...row, entry: { ...row.entry, receipt: normalise(receipt), status: to } };
      writeRow(row.seq, next);
      return [{ receipt: next.entry.receipt }];
    }),
    studio_wallet_seed: ({ p_user, p_amount_c, p_ref }) => tx(() => {
      const w = walletRow(p_user);
      writeRow(w.seq, { ...w, balance_c: Number(w.balance_c) + p_amount_c });
      const at = new Date().toISOString(), wallet_seq = nextWalletSeq(p_user);
      insertRow('studio_wallet_entries', normalise({ user_id: p_user, wallet_seq, type: 'seed', amount_c: p_amount_c, ref: p_ref ?? null, at }));
      return { seq: wallet_seq, at, amount_c: p_amount_c, ref: p_ref ?? null };
    }),
    studio_wallet_hold: ({ p_user, p_hold_id, p_amount_c, p_ref }) => tx(() => {
      const w = walletRow(p_user);
      // No balance check: a hold never refuses for a short balance (the ledger may go negative; that is information).
      writeRow(w.seq, { ...w, held_c: Number(w.held_c) + p_amount_c });
      insertRow('studio_wallet_holds', normalise({ hold_id: p_hold_id, user_id: p_user, amount_c: p_amount_c, status: 'open', ref: p_ref ?? null }));
      const wallet_seq = nextWalletSeq(p_user);
      insertRow('studio_wallet_entries', normalise({ user_id: p_user, wallet_seq, type: 'hold', amount_c: p_amount_c, hold_id: p_hold_id, ref: p_ref ?? null, at: new Date().toISOString() }));
      return { hold_id: p_hold_id, amount_c: p_amount_c, seq: wallet_seq };
    }),
    studio_wallet_settle: ({ p_user, p_hold_id, p_actual_c }) => tx(() => {
      const [h] = candidates('studio_wallet_holds', { hold_id: p_hold_id, user_id: p_user, status: 'open' });
      if (!h) return null;
      if (p_actual_c < 0 || p_actual_c > Number(h.amount_c)) throw Object.assign(dbError('P0001', 400, 'invalid_amount'), { detail: 'invalid_amount' });
      const w = walletRow(p_user);
      writeRow(h.seq, { ...h, status: 'closed' });
      const back = Number(h.amount_c) - p_actual_c;
      writeRow(w.seq, { ...w, balance_c: Number(w.balance_c) - p_actual_c, held_c: Number(w.held_c) - Number(h.amount_c) });
      let wallet_seq = nextWalletSeq(p_user);
      if (p_actual_c > 0) insertRow('studio_wallet_entries', normalise({ user_id: p_user, wallet_seq: wallet_seq++, type: 'debit', amount_c: p_actual_c, hold_id: p_hold_id, at: new Date().toISOString() }));
      if (back > 0) insertRow('studio_wallet_entries', normalise({ user_id: p_user, wallet_seq: wallet_seq++, type: 'release', amount_c: back, hold_id: p_hold_id, at: new Date().toISOString() }));
      return { debited_c: p_actual_c, returned_c: back };
    }),
    studio_wallet_release: ({ p_user, p_hold_id }) => tx(() => {
      const [h] = candidates('studio_wallet_holds', { hold_id: p_hold_id, user_id: p_user, status: 'open' });
      if (!h) return null;
      writeRow(h.seq, { ...h, status: 'closed' });
      const w = walletRow(p_user);
      writeRow(w.seq, { ...w, held_c: Number(w.held_c) - Number(h.amount_c) });
      const wallet_seq = nextWalletSeq(p_user);
      insertRow('studio_wallet_entries', normalise({ user_id: p_user, wallet_seq, type: 'release', amount_c: Number(h.amount_c), hold_id: p_hold_id, at: new Date().toISOString() }));
      return { returned_c: Number(h.amount_c) };
    }),
  };

  return {
    async select(tbl, where = {}, { order = [], limit } = {}) {
      table(tbl);
      try {
        const rows = ordered(candidates(tbl, where), order);
        return limit ? rows.slice(0, limit) : rows;
      } catch (error) { throw error.status ? error : dbError(error.errcode || error.code || 'error'); }
    },
    async insert(tbl, rows) { table(tbl); tx(() => { for (const r of rows) insertRow(tbl, normalise(r)); }); },
    async upsert(tbl, row, onConflict) {
      table(tbl);
      tx(() => {
        const key = Object.fromEntries(onConflict.map(c => [c, row[c]]));
        const [found] = candidates(tbl, key);
        if (found) writeRow(found.seq, { ...found, ...normalise(row) });
        else insertRow(tbl, normalise(row));
      });
    },
    async update(tbl, where, patch) {
      table(tbl);
      tx(() => { for (const r of candidates(tbl, where)) writeRow(r.seq, { ...r, ...normalise(patch) }); });
    },
    async remove(tbl, where) {
      table(tbl);
      tx(() => { for (const r of candidates(tbl, where)) sql.prepare('DELETE FROM studio_rows WHERE seq = ?').run(r.seq); });
    },
    async rpc(name, args) {
      const fn = rpcs[name];
      if (!fn) throw dbError('PGRST202', 404);
      return fn(args || {});
    },
    storage: {
      // meta (optional): { name, kind, project_id } to name the file and pick its folder; otherwise the attachment row, else the key.
      async upload(key, body, contentType, meta = {}) {
        const bytes = await bytesOf(body);
        const parts = keyParts(key);
        const written = await media.write({
          projectId: meta.project_id ?? parts.project ?? 'unassigned',
          kind: meta.kind ?? 'sources',
          name: meta.name ?? attachmentName(parts) ?? parts.leaf,
          contentType, bytes,
        });
        const previous = sql.prepare('SELECT rel_path FROM studio_objects WHERE key = ?').get(key);
        try {
          tx(() => { sql.prepare('INSERT OR REPLACE INTO studio_objects (key, content_type, bytes, at, rel_path, size) VALUES (?, ?, NULL, ?, ?, ?)').run(key, contentType ?? null, new Date().toISOString(), written.rel_path, written.size); });
        } catch (error) {
          await media.remove(written.rel_path);   // the row did not land: the new file must not be left behind
          throw error;
        }
        if (previous?.rel_path && previous.rel_path !== written.rel_path) await media.remove(previous.rel_path);
      },
      async download(key) {
        const r = sql.prepare('SELECT bytes, rel_path FROM studio_objects WHERE key = ?').get(key);
        if (!r) return null;
        if (r.rel_path) return media.read(r.rel_path);
        return r.bytes ? Buffer.from(r.bytes) : null;   // a legacy row: the bytes are still in the table
      },
      // The row goes first, so a row never points at a deleted file; a failed file delete leaves an orphan, not a dangling row.
      async remove(key) {
        const previous = sql.prepare('SELECT rel_path FROM studio_objects WHERE key = ?').get(key);
        tx(() => { sql.prepare('DELETE FROM studio_objects WHERE key = ?').run(key); });
        if (previous?.rel_path) await media.remove(previous.rel_path);
      },
    },
    /**
     * One-shot, idempotent: legacy rows (bytes NOT NULL, rel_path NULL) become real files under kind 'sources'. Per row the file is written
     * and its size verified BEFORE the row is updated (bytes NULL, rel_path/size set) in one transaction; any failure removes the new file and
     * leaves the row untouched. A second run finds nothing to do. Returns { migrated, failed: [{ key, code }] }.
     */
    async migrateLegacyObjects() {
      const legacy = sql.prepare('SELECT key, content_type, bytes FROM studio_objects WHERE bytes IS NOT NULL AND rel_path IS NULL').all();
      const out = { migrated: 0, failed: [] };
      for (const r of legacy) {
        let written = null;
        try {
          const bytes = Buffer.from(r.bytes);
          const parts = keyParts(r.key);
          written = await media.write({
            projectId: parts.project ?? 'unassigned', kind: 'sources',
            name: attachmentName(parts) ?? parts.leaf, contentType: r.content_type ?? undefined, bytes,
          });
          const back = await media.read(written.rel_path);
          if (written.size !== bytes.length || back.length !== bytes.length) throw dbError('size_mismatch');
          tx(() => {
            const done = sql.prepare('UPDATE studio_objects SET bytes = NULL, rel_path = ?, size = ? WHERE key = ? AND rel_path IS NULL AND bytes IS NOT NULL').run(written.rel_path, written.size, r.key);
            if (!Number(done.changes)) throw dbError('row_changed');
          });
          out.migrated++;
        } catch (error) {
          if (written) await media.remove(written.rel_path);
          out.failed.push({ key: r.key, code: error.code || 'error' });
        }
      }
      return out;
    },
    close() { sql.close(); },
  };
}

// Tables whose 'at' column defaults to now() in the cloud schema (20261024170100_studio_money.sql).
const AT_DEFAULT = new Set(['studio_wallet_entries', 'studio_wallet_requests', 'studio_costs', 'studio_answers', 'studio_explore_usage']);

/**
 * Supabase-js compatible client adapter over createSqliteDb (`db`).
 * Satisfies both `createRest({ client })` in `db/client.mjs` (money, wallet, prefs, costs, answers, explore, images) and
 * `state-supabase.mjs` (`createSupabaseRunJournal`, `createSupabaseStateStore`, `createSupabaseLogSink`, `cachedMediaFile`)
 * so that 100% of Local Studio state lives in `~/.morpheuswire/studio.sqlite3`.
 */
export function createSqliteClient(db) {
  if (!db) throw dbError('bad_db', 500, 'studio_store_bad_db');
  const projectCols = (row, columns) => {
    if (!columns || columns === '*') return { ...row };
    const cols = String(columns).split(',').map(s => s.trim()).filter(Boolean);
    return Object.fromEntries(cols.filter(c => c in row).map(c => [c, row[c]]));
  };
  return {
    from(tbl) {
      return {
        select(columns = '*', opts = {}) {
          const eqFilter = {};
          const gteFilter = {};
          const orders = [];
          let limitVal;
          let rangeVal;
          const runSelect = async () => {
            try {
              let rows = await db.select(tbl, eqFilter, { order: orders });
              if (Object.keys(gteFilter).length) {
                rows = rows.filter(r => Object.entries(gteFilter).every(([k, v]) => r[k] !== undefined && String(r[k]) >= String(v)));
              }
              const total = rows.length;
              if (opts?.count === 'exact' && opts?.head === true) return { data: null, count: total, error: null };
              if (limitVal !== undefined) rows = rows.slice(0, limitVal);
              if (rangeVal) rows = rows.slice(rangeVal[0], rangeVal[1] + 1);
              return { data: rows.map(r => projectCols(r, columns)), count: total, error: null };
            } catch (error) {
              return { data: null, count: null, error: { message: error.detail || error.message || 'select_failed', code: error.code } };
            }
          };
          const q = {
            eq(col, val) { eqFilter[col] = val; return q; },
            gte(col, val) { gteFilter[col] = val; return q; },
            order(col, { ascending = true } = {}) { orders.push([col, ascending !== false]); return q; },
            limit(n) { limitVal = n; return q; },
            range(from, to) { rangeVal = [from, to]; return q; }, // Inclusive at both ends, like Supabase.
            async maybeSingle() {
              const r = await runSelect();
              return { data: r.data?.[0] ?? null, error: r.error };
            },
            then(resolve, reject) { return runSelect().then(resolve, reject); },
          };
          return q;
        },
        async insert(input) {
          try {
            const list = (Array.isArray(input) ? input : [input]).map(r => (
              AT_DEFAULT.has(tbl) && r.at === undefined ? { ...r, at: new Date().toISOString() } : { ...r }
            ));
            await db.insert(tbl, list);
            return { data: list, error: null };
          } catch (error) {
            return { data: null, error: { message: error.detail || error.message || 'insert_failed', code: error.code } };
          }
        },
        async upsert(input, { onConflict } = {}) {
          try {
            const list = (Array.isArray(input) ? input : [input]).map(r => (
              AT_DEFAULT.has(tbl) && r.at === undefined ? { ...r, at: new Date().toISOString() } : { ...r }
            ));
            const keys = String(onConflict || '').split(',').map(s => s.trim()).filter(Boolean);
            for (const row of list) {
              if (keys.length) await db.upsert(tbl, row, keys);
              else await db.insert(tbl, [row]);
            }
            return { data: list, error: null };
          } catch (error) {
            return { data: null, error: { message: error.detail || error.message || 'upsert_failed', code: error.code } };
          }
        },
        update(patch) {
          const eqFilter = {};
          const runUpdate = async () => {
            try {
              await db.update(tbl, eqFilter, patch);
              const rows = await db.select(tbl, eqFilter);
              return { data: rows, error: null };
            } catch (error) {
              return { data: null, error: { message: error.detail || error.message || 'update_failed', code: error.code } };
            }
          };
          const q = {
            eq(col, val) { eqFilter[col] = val; return q; },
            select() { return q; },
            then(resolve, reject) { return runUpdate().then(resolve, reject); },
          };
          return q;
        },
      };
    },
    async rpc(fn, args = {}) {
      try {
        const data = await db.rpc(fn, args);
        return { data: data ?? null, error: null };
      } catch (error) {
        return { data: null, error: { message: error.detail || error.message || 'rpc_failed', code: error.code } };
      }
    },
    storage: {
      from(bucket) {
        return {
          async upload(p, body, opts = {}) {
            try {
              await db.storage.upload(`${bucket}/${p}`, body, opts?.contentType);
              return { data: { path: p }, error: null };
            } catch (error) {
              return { data: null, error: { message: error.message || 'upload_failed', code: error.code } };
            }
          },
          async download(p) {
            try {
              const bytes = await db.storage.download(`${bucket}/${p}`);
              if (!bytes) return { data: null, error: { message: 'not_found' } };
              return { data: new Blob([bytes]), error: null };
            } catch (error) {
              return { data: null, error: { message: error.message || 'download_failed', code: error.code } };
            }
          },
        };
      },
    },
  };
}
