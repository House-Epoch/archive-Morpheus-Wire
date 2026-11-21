// Studio dev wallet: an append-only per-person ledger of credits, kept in hundredths of a credit (amount_c).
//   summary(user) -> { balance, available, held, entries }  (entries: latest 20, newest first)
//   seed(user, amount, ref) -> entry, hold(user, amount, ref) -> { hold_id, amount } (402 insufficient_credits),
//   settle(user, hold_id, actual) -> { debited, returned }, release(user, hold_id) -> { returned } (409 hold_not_open),
//   hasSeed(user, ref) -> boolean.
//   File wallet only: requestCredits(user) -> { at } (appends {at, user} to wallet/_requests.jsonl), lastRequest(user) -> at | null.
// All amounts in the API are credits. Two tiny backends (readRows/appendRows) share one core. The Supabase wallet (db/money.mjs)
// has the same return shapes, and its holds, settles and releases run as studio_wallet_* functions in one transaction each.
import { appendFile, mkdir, readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import path from 'node:path';

export const LABELS = { seed: 'Test credits added', hold: 'Held for an image', debit: 'Image', release: 'Returned' };

const USER = /^[A-Za-z0-9_-]{1,80}$/;
const MAX_C = 1e6 * 100;
const fail = (message, status) => Object.assign(new Error(message), { status });
export const okUser = user => { if (typeof user !== 'string' || !USER.test(user)) throw fail('invalid_user', 400); return user; };
export const credits = c => Math.round(c) / 100;

/** Credits (finite number) -> hundredths; `min` is the smallest accepted value in hundredths. */
export function toCents(amount, min) {
  if (typeof amount !== 'number' || !Number.isFinite(amount)) throw fail('invalid_amount', 400);
  const c = Math.round(amount * 100);
  if (c < min || c > MAX_C) throw fail('invalid_amount', 400);
  return c;
}
export function okRef(ref) {
  if (ref === undefined || ref === null) return undefined;
  if (typeof ref !== 'string' || ref.length > 200) throw fail('invalid_ref', 400);
  return ref;
}

/** One promise chain per key: read+append for one person never interleaves. */
function serializer() {
  const chains = new Map();
  return (key, task) => {
    const run = (chains.get(key) || Promise.resolve()).catch(() => undefined).then(task);
    chains.set(key, run);
    run.finally(() => { if (chains.get(key) === run) chains.delete(key); }).catch(() => undefined);
    return run;
  };
}

/** Derives balances and open holds from the rows. */
function derive(rows) {
  let seeds = 0, debits = 0, seq = 0;
  const holds = new Map(), closed = new Set();
  for (const r of rows) {
    if (r.seq > seq) seq = r.seq;
    if (r.type === 'seed') seeds += r.amount_c;
    else if (r.type === 'hold') holds.set(r.hold_id, r.amount_c);
    else if (r.type === 'debit') { debits += r.amount_c; closed.add(r.hold_id); }
    else if (r.type === 'release') closed.add(r.hold_id);
  }
  let held = 0;
  const open = new Map();
  for (const [id, c] of holds) if (!closed.has(id)) { held += c; open.set(id, c); }
  const balance = seeds - debits;
  return { balance, held, available: balance - held, open, seq };
}

export const entryOf = r => {
  const e = { seq: r.seq, at: r.at, type: r.type, label: LABELS[r.type], amount: credits(r.amount_c) };
  if (r.hold_id) e.hold_id = r.hold_id;
  if (r.ref) e.ref = r.ref;
  return e;
};

function createWallet({ readRows, appendRows }) {
  const serial = serializer();
  const write = (user, rows, base) => {
    const at = new Date().toISOString();
    const full = rows.map((r, i) => {
      const row = { seq: base + i + 1, at, type: r.type, amount_c: r.amount_c };
      if (r.hold_id) row.hold_id = r.hold_id;
      if (r.ref) row.ref = r.ref;
      return row;
    });
    return appendRows(user, full).then(() => full);
  };
  return {
    async summary(user) {
      okUser(user);
      return serial(user, async () => {
        const rows = await readRows(user), d = derive(rows);
        return { balance: credits(d.balance), available: credits(d.available), held: credits(d.held), entries: rows.slice(-20).reverse().map(entryOf) };
      });
    },
    async seed(user, amount, ref) {
      okUser(user);
      const c = toCents(amount, 1), r = okRef(ref);
      return serial(user, async () => {
        const d = derive(await readRows(user));
        const [row] = await write(user, [{ type: 'seed', amount_c: c, ref: r }], d.seq);
        return entryOf(row);
      });
    },
    async hold(user, amount, ref) {
      okUser(user);
      const c = toCents(amount, 1), r = okRef(ref);
      return serial(user, async () => {
        const d = derive(await readRows(user));
        // No balance check: a hold never refuses for a short balance (the ledger may go negative; that is information).
        const hold_id = 'hold_' + randomUUID().replaceAll('-', '');
        await write(user, [{ type: 'hold', amount_c: c, hold_id, ref: r }], d.seq);
        return { hold_id, amount: credits(c) };
      });
    },
    async settle(user, hold_id, actual) {
      okUser(user);
      const a = toCents(actual, 0);
      return serial(user, async () => {
        const d = derive(await readRows(user));
        const held = typeof hold_id === 'string' ? d.open.get(hold_id) : undefined;
        if (held === undefined) throw fail('hold_not_open', 409);
        if (a > held) throw fail('invalid_amount', 400);
        const rows = [];
        if (a > 0) rows.push({ type: 'debit', amount_c: a, hold_id });
        if (held - a > 0) rows.push({ type: 'release', amount_c: held - a, hold_id });
        await write(user, rows, d.seq);
        return { debited: credits(a), returned: credits(held - a) };
      });
    },
    async release(user, hold_id) {
      okUser(user);
      return serial(user, async () => {
        const d = derive(await readRows(user));
        const held = typeof hold_id === 'string' ? d.open.get(hold_id) : undefined;
        if (held === undefined) throw fail('hold_not_open', 409);
        await write(user, [{ type: 'release', amount_c: held, hold_id }], d.seq);
        return { returned: credits(held) };
      });
    },
    async hasSeed(user, ref) {
      okUser(user);
      return serial(user, async () => (await readRows(user)).some(r => r.type === 'seed' && r.ref === ref));
    },
  };
}

export function createFileWallet(dir) {
  const file = user => path.join(dir, 'wallet', okUser(user) + '.jsonl');
  const requestsFile = path.join(dir, 'wallet', '_requests.jsonl');
  const serial = serializer();
  const core = createWallet({
    async readRows(user) {
      let text;
      try { text = await readFile(file(user), 'utf8'); }
      catch (error) { if (error.code === 'ENOENT') return []; throw error; }
      const out = [];
      for (const line of text.split('\n')) {
        if (!line.trim()) continue;
        try {
          const r = JSON.parse(line);
          if (r && typeof r === 'object' && LABELS[r.type] && Number.isInteger(r.seq) && Number.isInteger(r.amount_c)) out.push(r);
        } catch { /* a partial or corrupt line is skipped */ }
      }
      return out;
    },
    async appendRows(user, rows) {
      const f = file(user);
      await mkdir(path.dirname(f), { recursive: true });
      await appendFile(f, rows.map(r => JSON.stringify(r) + '\n').join(''));
    },
  });
  return {
    ...core,
    /** Records that the person asked for credits (one JSON line {at, user} in wallet/_requests.jsonl) -> { at }. */
    async requestCredits(user) {
      okUser(user);
      return serial(':requests', async () => {
        const at = new Date().toISOString();
        await mkdir(path.dirname(requestsFile), { recursive: true });
        await appendFile(requestsFile, JSON.stringify({ at, user }) + '\n');
        return { at };
      });
    },
    /** Latest request time (ISO string) for the person, or null. */
    async lastRequest(user) {
      okUser(user);
      return serial(':requests', async () => {
        let text;
        try { text = await readFile(requestsFile, 'utf8'); }
        catch (error) { if (error.code === 'ENOENT') return null; throw error; }
        let latest = null;
        for (const line of text.split('\n')) {
          if (!line.trim()) continue;
          try {
            const r = JSON.parse(line);
            if (r && r.user === user && typeof r.at === 'string' && (latest === null || r.at > latest)) latest = r.at;
          } catch { /* a partial or corrupt line is skipped */ }
        }
        return latest;
      });
    },
  };
}

export function createMemoryWallet() {
  const ledgers = new Map();
  return createWallet({
    async readRows(user) { return structuredClone(ledgers.get(user) || []); },
    async appendRows(user, rows) { ledgers.set(user, [...(ledgers.get(user) || []), ...structuredClone(rows)]); },
  });
}
