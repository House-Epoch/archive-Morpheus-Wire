#!/usr/bin/env node
// One-command v2 proof against a DISPOSABLE local Postgres database.
//
//   MORPHEUS_PG_PORT=57632 node scripts/test-v2-disposable.mjs [test files...]
//
// Creates a uniquely named database on the given local server, applies the
// Runtime migration chain (../morpheus-runtime/migrations/*.sql) in order,
// runs the v2 test files with MORPHEUS_PG_* pointed at it, then drops the
// database. It refuses any non-loopback host. Nothing hosted is touched.
import postgres from 'postgres';
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const host = process.env.MORPHEUS_PG_HOST || '127.0.0.1';
if (!['127.0.0.1', 'localhost', '::1'].includes(host)) throw new Error(`refusing non-loopback database host ${host}`);
const port = Number(process.env.MORPHEUS_PG_PORT || 57632);
const password = process.env.PGPASSWORD || 'postgres';
const dbName = `media_v2_${Date.now()}_${crypto.randomBytes(3).toString('hex')}`;
const migrationsDir = path.resolve(root, '..', 'morpheus-runtime', 'migrations');
const files = process.argv.slice(2).length ? process.argv.slice(2) : (await fs.readdir(path.join(root, 'tests')))
  .filter((f) => /^v2-.*\.test\.mjs$/.test(f)).map((f) => path.join('tests', f));

const admin = postgres({ host, port, database: 'postgres', username: 'postgres', password, onnotice: () => {}, max: 1 });
await admin.unsafe(`CREATE DATABASE ${dbName}`);
let status = 1;
try {
  const sql = postgres({ host, port, database: dbName, username: 'postgres', password, onnotice: () => {}, max: 1 });
  try {
    // A bare Postgres (not a full Supabase stack) has no storage schema. The
    // migrations only seed bucket rows and an RLS policy on storage.objects;
    // provide that minimal shape so the media_private/RLS proofs can run.
    // Storage byte behaviour is proven separately against the real local
    // Supabase Storage API (local-parity-storage tests).
    const [{ has }] = await sql`SELECT to_regclass('storage.buckets') IS NOT NULL AS has`;
    if (!has) {
      await sql.unsafe(`CREATE SCHEMA IF NOT EXISTS storage;
        CREATE TABLE storage.buckets (id text PRIMARY KEY, name text NOT NULL, public boolean DEFAULT false,
          file_size_limit bigint, allowed_mime_types text[], created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now());
        CREATE TABLE storage.objects (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bucket_id text REFERENCES storage.buckets(id),
          name text, owner uuid, metadata jsonb, created_at timestamptz DEFAULT now());
        ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;`);
      console.log('[disposable-db] created minimal storage schema shim (bare Postgres)');
    }
    for (const f of (await fs.readdir(migrationsDir)).filter((f) => f.endsWith('.sql')).sort()) {
      await sql.unsafe(await fs.readFile(path.join(migrationsDir, f), 'utf8'));
      console.log(`[disposable-db] applied ${f}`);
    }
  } finally { await sql.end(); }
  const env = { ...process.env, MORPHEUS_PG_HOST: host, MORPHEUS_PG_PORT: String(port), MORPHEUS_PG_DATABASE: dbName, MEDIA_DISPOSABLE_DB: dbName };
  const run = spawnSync(process.execPath, ['--preserve-symlinks', '--test', '--test-concurrency=1', ...files], { cwd: root, env, stdio: 'inherit' });
  status = run.status ?? 1;
} finally {
  await admin.unsafe(`DROP DATABASE IF EXISTS ${dbName} WITH (FORCE)`);
  await admin.end();
  console.log(`[disposable-db] dropped ${dbName}`);
}
process.exit(status);
