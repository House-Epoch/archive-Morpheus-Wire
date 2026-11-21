// Static checks on the Studio money migration: the house rules for every table and function. The SQL itself is checked
// against a real Postgres as a separate step (see the run report).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const FILE = path.join(ROOT, 'supabase', 'migrations', '20261024170100_studio_money.sql');
const sql = await readFile(FILE, 'utf8');
const tables = [...sql.matchAll(/create table if not exists public\.(\w+) \(/g)].map(m => m[1]);
const blockOf = name => {
  const start = sql.indexOf(`create table if not exists public.${name} (`);
  return sql.slice(start, sql.indexOf('\n);', start));
};

test('every table is studio_ prefixed, created idempotently, and has created_at and updated_at', () => {
  assert.ok(tables.length >= 10, 'expected the studio tables');
  for (const t of tables) {
    assert.match(t, /^studio_/, t);
    assert.match(blockOf(t), /created_at timestamptz not null default now\(\)/, t);
    assert.match(blockOf(t), /updated_at timestamptz not null default now\(\)/, t);
  }
  assert.doesNotMatch(sql, /create table public\./);
  assert.doesNotMatch(sql, /create index (?!if not exists)/);
});

test('every table is owner-scoped by user_id text', () => {
  for (const t of tables) {
    assert.match(blockOf(t), /user_id text (not null|primary key)/, t);
  }
});

test('row-level security is enabled on every table and there are no policies', () => {
  for (const t of tables) assert.match(sql, new RegExp(`alter table public\\.${t} enable row level security;`), t);
  assert.doesNotMatch(sql, /create policy/i);
});

test('grants go to service_role only: anon and authenticated are revoked, never granted', () => {
  assert.match(sql, /revoke all on public\.studio_wallets[\s\S]*?from anon, authenticated;/);
  assert.doesNotMatch(sql, /grant[^;]*to\s+(anon|authenticated|public)\b/i);
  for (const t of tables) assert.match(sql, new RegExp(`public\\.${t}[,\\s][^;]*to service_role;|public\\.${t}\\s+to service_role`), t);
});

test('the wallet functions are SECURITY INVOKER, not definer, and only service_role can run them', () => {
  assert.doesNotMatch(sql, /security definer/i);
  const fns = [...sql.matchAll(/create or replace function public\.(studio_wallet_\w+)\(/g)].map(m => m[1]);
  assert.deepEqual(fns.sort(), ['studio_wallet_hold', 'studio_wallet_release', 'studio_wallet_seed', 'studio_wallet_settle']);
  assert.equal((sql.match(/security invoker/g) || []).length, fns.length);
  for (const f of fns) assert.match(sql, new RegExp(`revoke all on function public\\.${f}\\([^)]*\\) from public, anon, authenticated;`), f);
  for (const f of fns) assert.match(sql, new RegExp(`grant execute on function public\\.${f}\\([^)]*\\) to service_role;`), f);
});

test('the hold is one conditional update, so the balance check and the reservation cannot be split', () => {
  const hold = sql.slice(sql.indexOf('create or replace function public.studio_wallet_hold'), sql.indexOf('create or replace function public.studio_wallet_settle'));
  assert.match(hold, /update public\.studio_wallets set held_c = held_c \+ p_amount_c[\s\S]*?where user_id = p_user and balance_c - held_c >= p_amount_c;/);
  assert.match(hold, /if not found then\s+return null;/);
});

test('the Studio migrations sort stores, money, runs, after the published homepage migrations they depend on', async () => {
  const names = (await readdir(path.join(ROOT, 'supabase', 'migrations'))).sort();
  const studio = names.filter(n => n.startsWith('20261024'));
  assert.deepEqual(studio, ['20261024170000_studio_stores.sql', '20261024170100_studio_money.sql', '20261024170200_studio_runs.sql']);
  // TASK-216: the conversation migrations come after the stores, money and runs they change.
  assert.deepEqual(names.filter(n => n.startsWith('20261025')), ['20261025230525_studio_conversations_and_scoped_state.sql', '20261025231536_studio_operation_receipt_legacy_alias.sql']);
  assert.deepEqual(names.filter(n => n.startsWith('20261028')), ['20261028183000_studio_project_cover_and_style_state.sql']);
  assert.equal(names.at(-2), '20261101065422_editor_transcript_media_cleanup.sql');
  assert.equal(names.at(-1), '20261109120000_studio_wallet_no_balance_refusal.sql');
});

// Owner decision (2026-11-09): no balance stop on a hold. The follow-up migration drops the held <= balance check and the
// available-amount test in studio_wallet_hold; the function stays SECURITY INVOKER and service_role only.
test('the no-refusal migration: a hold never tests the balance, and the held amount may exceed it (held >= 0 only)', async () => {
  const later = await readFile(path.join(ROOT, 'supabase', 'migrations', '20261109120000_studio_wallet_no_balance_refusal.sql'), 'utf8');
  assert.match(later, /drop constraint if exists studio_wallets_held_range;/);
  assert.match(later, /add constraint studio_wallets_held_range check \(held_c >= 0\);/);
  const hold = later.slice(later.indexOf('create or replace function public.studio_wallet_hold'));
  assert.doesNotMatch(hold, /balance_c - held_c/);
  assert.doesNotMatch(later, /security definer/i);
  assert.equal((hold.match(/security invoker/g) || []).length, 1);
});
