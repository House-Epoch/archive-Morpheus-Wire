// In-memory stand-in for the createRest client in db/client.mjs, for tests only. Same method shapes (select, count, insert,
// rpc), with rows kept in arrays. rpc() applies the rules of the studio_wallet_* functions in the migration
// (20261024170100_studio_money.sql) one call at a time, so each call is atomic here.
// This checks the JavaScript mapping, not the SQL. The SQL is checked against a real Postgres as a separate step.
const now = () => new Date().toISOString();
// Tables whose 'at' column has a default of now() in the migration.
const AT_DEFAULT = new Set(['studio_wallet_entries', 'studio_wallet_requests', 'studio_costs', 'studio_answers', 'studio_explore_usage']);
const raise = message => Object.assign(new Error(message), { status: 400, code: 'P0001', detail: message });

export function createFakeRest() {
  const tables = { studio_wallets: [], studio_wallet_entries: [], studio_wallet_holds: [], studio_wallet_requests: [], studio_prefs: [], studio_costs: [], studio_answers: [], studio_explore_usage: [], studio_explore_images: [], studio_image_jobs: [], studio_image_files: [] };
  const rows = name => { if (!tables[name]) throw new Error('unknown table ' + name); return tables[name]; };
  const same = (a, b) => a === b || (a !== undefined && a !== null && b !== undefined && b !== null && String(a) === String(b));
  const matches = (row, { eq = {}, gte = {} } = {}) =>
    Object.entries(eq).every(([k, v]) => same(row[k], v)) && Object.entries(gte).every(([k, v]) => row[k] !== undefined && String(row[k]) >= String(v));

  const wallet = user => {
    let w = rows('studio_wallets').find(r => r.user_id === user);
    if (!w) { w = { user_id: user, balance_c: 0, held_c: 0 }; rows('studio_wallets').push(w); }
    return w;
  };
  const nextSeq = user => 1 + Math.max(0, ...rows('studio_wallet_entries').filter(r => r.user_id === user).map(r => r.seq));
  const ledger = (user, row) => rows('studio_wallet_entries').push({ user_id: user, seq: nextSeq(user), at: now(), ...row });
  const openHold = (user, id) => rows('studio_wallet_holds').find(h => h.hold_id === id && h.user_id === user && h.status === 'open');

  const rpcs = {
    studio_wallet_seed({ p_user, p_amount_c, p_ref }) {
      const w = wallet(p_user);
      w.balance_c += p_amount_c;
      const at = now(), seq = nextSeq(p_user);
      rows('studio_wallet_entries').push({ user_id: p_user, seq, type: 'seed', amount_c: p_amount_c, ref: p_ref ?? null, at });
      return { seq, at, amount_c: p_amount_c, ref: p_ref ?? null };
    },
    studio_wallet_hold({ p_user, p_hold_id, p_amount_c, p_ref }) {
      const w = wallet(p_user);
      if (!(w.balance_c - w.held_c >= p_amount_c)) return null;
      w.held_c += p_amount_c;
      rows('studio_wallet_holds').push({ hold_id: p_hold_id, user_id: p_user, amount_c: p_amount_c, status: 'open', ref: p_ref ?? null });
      const seq = nextSeq(p_user);
      rows('studio_wallet_entries').push({ user_id: p_user, seq, type: 'hold', amount_c: p_amount_c, hold_id: p_hold_id, ref: p_ref ?? null, at: now() });
      return { hold_id: p_hold_id, amount_c: p_amount_c, seq };
    },
    studio_wallet_settle({ p_user, p_hold_id, p_actual_c }) {
      const h = openHold(p_user, p_hold_id);
      if (!h) return null;
      if (p_actual_c < 0 || p_actual_c > h.amount_c) throw raise('invalid_amount');
      const w = wallet(p_user);
      h.status = 'closed';
      const back = h.amount_c - p_actual_c;
      w.balance_c -= p_actual_c;
      w.held_c -= h.amount_c;
      if (p_actual_c > 0) ledger(p_user, { type: 'debit', amount_c: p_actual_c, hold_id: p_hold_id });
      if (back > 0) ledger(p_user, { type: 'release', amount_c: back, hold_id: p_hold_id });
      return { debited_c: p_actual_c, returned_c: back };
    },
    studio_wallet_release({ p_user, p_hold_id }) {
      const h = openHold(p_user, p_hold_id);
      if (!h) return null;
      h.status = 'closed';
      wallet(p_user).held_c -= h.amount_c;
      ledger(p_user, { type: 'release', amount_c: h.amount_c, hold_id: p_hold_id });
      return { returned_c: h.amount_c };
    },
  };

  return {
    tables,
    async select(table, { eq, gte, order, limit, columns = '*' } = {}) {
      let out = rows(table).filter(r => matches(r, { eq, gte }));
      if (order) {
        const [col, dir] = order.split('.');
        out = [...out].sort((a, b) => (String(a[col]) < String(b[col]) ? -1 : String(a[col]) > String(b[col]) ? 1 : 0) * (dir === 'desc' ? -1 : 1));
      }
      if (limit !== undefined) out = out.slice(0, limit);
      const cols = columns === '*' ? null : columns.split(',');
      return out.map(r => (cols ? Object.fromEntries(cols.filter(c => c in r).map(c => [c, r[c]])) : { ...r }));
    },
    async count(table, { eq, gte } = {}) {
      return rows(table).filter(r => matches(r, { eq, gte })).length;
    },
    async insert(table, list, { onConflict } = {}) {
      const target = rows(table);
      for (const input of list) {
        const row = AT_DEFAULT.has(table) && input.at === undefined ? { ...input, at: now() } : input;
        const at = target.findIndex(r => onConflict && r[onConflict] === row[onConflict]);
        if (at >= 0) target[at] = { ...target[at], ...row };
        else target.push({ ...row, ...(table === 'studio_costs' || table === 'studio_answers' || table === 'studio_explore_usage' ? { id: target.length + 1 } : {}) });
      }
      return list.map(r => ({ ...r }));
    },
    async rpc(fn, args) {
      if (!rpcs[fn]) throw new Error('unknown function ' + fn);
      return rpcs[fn](args);
    },
  };
}
