// Supabase adapters for the Studio's money and records. Same function names and return shapes as the file backends.
//   createSupabaseWallet({ rest }) -> summary, seed, hold, settle, release, hasSeed, requestCredits, lastRequest
//   createSupabasePrefs({ rest }) -> get, set
//   createSupabaseCostLog({ rest }) -> record(entry)            table studio_costs
//   createSupabaseAnswerLog({ rest }) -> record(entry)          table studio_answers
//   createSupabaseExploreStore({ rest }) -> usedToday, save, read   tables studio_explore_usage, studio_explore_images
//   createSupabaseImageStore({ rest }) -> saveRecord, loadRecord, saveFile, fileOf   tables studio_image_jobs, studio_image_files
// Wallet holds, settles and releases run as studio_wallet_* functions (migration 20261024170100_studio_money.sql): one
// transaction each, with the person's wallet row locked, so two requests cannot overspend. Everything else is plain rows.
// Every row is owner-scoped by user_id. Bytes are stored as bytea (PostgREST hex form). Errors come from db/client.mjs (createRest).
import { randomUUID } from 'node:crypto';
import { createPrefsOver, PAYERS } from '../higgsfield.mjs';
import { credits, entryOf, okRef, okUser, toCents } from '../wallet.mjs';

const fail = (message, status) => Object.assign(new Error(message), { status });
const UNATTRIBUTED = 'unattributed';
const EXPLORE_ID = /^ex_[0-9a-f]{12}$/;
const IMAGE_ID = /^img_[0-9a-f]{32}$/;

// bytea over PostgREST: written as \x<hex>, read back as \x<hex>.
const toBytea = bytes => '\\x' + Buffer.from(bytes).toString('hex');
const fromBytea = value => {
  if (typeof value !== 'string' || !value.startsWith('\\x')) return null;
  return Buffer.from(value.slice(2), 'hex');
};

const isoOf = value => new Date(value).toISOString();

/**
 * Wallet over the studio_wallet_* functions. A function's raise of invalid_amount comes back as a 400, the same as
 * the file backend. A null result from hold, settle or release means the hold or the funds were not there.
 */
export function createSupabaseWallet({ rest, newHoldId = () => 'hold_' + randomUUID().replaceAll('-', '') }) {
  const call = async (fn, args) => {
    try { return await rest.rpc(fn, args); }
    catch (error) { throw error.detail === 'invalid_amount' ? fail('invalid_amount', 400) : error; }
  };
  const holdKey = (hold_id) => typeof hold_id === 'string' ? hold_id : null;

  return {
    async summary(user) {
      okUser(user);
      const [wallet] = await rest.select('studio_wallets', { eq: { user_id: user }, columns: 'balance_c,held_c' });
      const rows = await rest.select('studio_wallet_entries', {
        eq: { user_id: user }, order: 'seq.desc', limit: 20, columns: 'seq,at,type,amount_c,hold_id,ref',
      });
      const balance = Number(wallet?.balance_c ?? 0), held = Number(wallet?.held_c ?? 0);
      return {
        balance: credits(balance), available: credits(balance - held), held: credits(held),
        entries: rows.map(r => entryOf({ ...r, at: isoOf(r.at) })),
      };
    },
    async seed(user, amount, ref) {
      okUser(user);
      const c = toCents(amount, 1), r = okRef(ref);
      const row = await call('studio_wallet_seed', { p_user: user, p_amount_c: c, p_ref: r ?? null });
      return entryOf({ seq: row.seq, at: isoOf(row.at), type: 'seed', amount_c: c, ref: r });
    },
    async hold(user, amount, ref) {
      okUser(user);
      const c = toCents(amount, 1), r = okRef(ref);
      const hold_id = newHoldId();
      await call('studio_wallet_hold', { p_user: user, p_hold_id: hold_id, p_amount_c: c, p_ref: r ?? null });
      // No balance check: a hold never refuses for a short balance (cloud migration 20261109120000 drops that test in the database).
      return { hold_id, amount: credits(c) };
    },
    async settle(user, hold_id, actual) {
      okUser(user);
      const a = toCents(actual, 0);
      const key = holdKey(hold_id);
      const row = key === null ? null : await call('studio_wallet_settle', { p_user: user, p_hold_id: key, p_actual_c: a });
      if (row === null) throw fail('hold_not_open', 409);
      return { debited: credits(row.debited_c), returned: credits(row.returned_c) };
    },
    async release(user, hold_id) {
      okUser(user);
      const key = holdKey(hold_id);
      const row = key === null ? null : await call('studio_wallet_release', { p_user: user, p_hold_id: key });
      if (row === null) throw fail('hold_not_open', 409);
      return { returned: credits(row.returned_c) };
    },
    async hasSeed(user, ref) {
      okUser(user);
      if (typeof ref !== 'string') return false;
      const rows = await rest.select('studio_wallet_entries', { eq: { user_id: user, type: 'seed', ref }, limit: 1, columns: 'seq' });
      return rows.length > 0;
    },
    async requestCredits(user) {
      okUser(user);
      const at = new Date().toISOString();
      await rest.insert('studio_wallet_requests', [{ user_id: user, at }]);
      return { at };
    },
    async lastRequest(user) {
      okUser(user);
      const [row] = await rest.select('studio_wallet_requests', { eq: { user_id: user }, order: 'at.desc', limit: 1, columns: 'at' });
      return row ? isoOf(row.at) : null;
    },
  };
}

/** Prefs over studio_prefs: the same get and set as the file backend (higgsfield.mjs createPrefsOver). */
export function createSupabasePrefs({ rest }) {
  return createPrefsOver({
    async read(user) {
      const [row] = await rest.select('studio_prefs', { eq: { user_id: user }, columns: 'use_subscription,payer' });
      return row || null;
    },
    async write(user, next) {
      await rest.insert('studio_prefs', [{ user_id: user, use_subscription: next.use_subscription, payer: next.payer, updated_at: new Date().toISOString() }], { onConflict: 'user_id' });
    },
  });
}

/** The job cost log. Entries with no user are kept under 'unattributed'; the whole entry is kept as jsonb. */
export function createSupabaseCostLog({ rest }) {
  return {
    async record(entry) {
      const at = new Date().toISOString();
      const row = { ...entry, at: entry.at ?? at };
      await rest.insert('studio_costs', [{
        user_id: typeof entry.user === 'string' && entry.user ? entry.user : UNATTRIBUTED,
        kind: typeof entry.kind === 'string' && entry.kind ? entry.kind : 'unknown',
        project_id: typeof (entry.project_id ?? entry.project) === 'string' ? (entry.project_id ?? entry.project) : null,
        at: row.at,
        entry: row,
      }]);
    },
  };
}

/** Raw model answers. CONFIG.onAnswer carries no person, so these rows are 'unattributed' unless an entry names a user. */
export function createSupabaseAnswerLog({ rest }) {
  return {
    async record(entry) {
      await rest.insert('studio_answers', [{
        user_id: typeof entry.user === 'string' && entry.user ? entry.user : UNATTRIBUTED,
        at: entry.at ?? new Date().toISOString(),
        stage: entry.stage ?? null,
        api: entry.api ?? null,
        model: entry.model ?? null,
        response_id: entry.id ?? null,
        text: entry.text ?? null,
        calls: entry.calls ?? [],
      }]);
    },
  };
}

/**
 * Explore images. The daily cap counts this person's studio_explore_usage rows since the start of the UTC day,
 * which matches the file backend's cost.log rule. Rows are written after the image bytes, in that order.
 */
export function createSupabaseExploreStore({ rest }) {
  return {
    async usedToday(person) {
      const start = new Date();
      start.setUTCHours(0, 0, 0, 0);
      return rest.count('studio_explore_usage', { eq: { user_id: String(person) }, gte: { at: start.toISOString() } });
    },
    async save({ person, project, id, png, outputTokens, usd }) {
      if (!EXPLORE_ID.test(id)) throw fail('explore_failed', 500);
      const user_id = String(person);
      await rest.insert('studio_explore_images', [{ image_id: id, user_id, content_type: 'image/png', data: toBytea(png) }]);
      await rest.insert('studio_explore_usage', [{
        user_id, project_id: String(project ?? ''), image_id: id, output_tokens: outputTokens, usd,
      }]);
    },
    async read({ person, id }) {
      if (typeof id !== 'string' || !EXPLORE_ID.test(id)) return null;
      const [row] = await rest.select('studio_explore_images', { eq: { image_id: id, user_id: String(person) }, columns: 'content_type,data' });
      const bytes = row && fromBytea(row.data);
      return bytes ? { bytes, contentType: row.content_type } : null;
    },
  };
}

/** Image records and bytes. The record is kept whole as jsonb, the way the file backend keeps it. */
export function createSupabaseImageStore({ rest }) {
  return {
    async saveRecord(rec) {
      await rest.insert('studio_image_jobs', [{
        image_id: rec.id, user_id: rec.user, project_id: rec.project_id, status: rec.status, record: rec,
        updated_at: new Date().toISOString(),
      }], { onConflict: 'image_id' });
    },
    async loadRecord(user, id) {
      if (typeof id !== 'string' || !IMAGE_ID.test(id)) return null;
      const [row] = await rest.select('studio_image_jobs', { eq: { image_id: id, user_id: okUser(user) }, columns: 'record' });
      return row ? row.record : null;
    },
    async saveFile(user, id, ext, bytes, contentType) {
      await rest.insert('studio_image_files', [{
        image_id: id, user_id: okUser(user), file_name: id + ext, content_type: contentType || 'application/octet-stream', data: toBytea(bytes),
      }], { onConflict: 'image_id' });
    },
    async fileOf(user, rec) {
      const [row] = await rest.select('studio_image_files', { eq: { image_id: rec.id, user_id: okUser(user) }, columns: 'content_type,data' });
      const bytes = row && fromBytea(row.data);
      return bytes ? { bytes, contentType: row.content_type } : null;
    },
  };
}
