// LOCAL MODE: the same SQL contract as cloud, run in an embedded Postgres (PGlite) persisted in the project folder,
// with media bytes as real files on disk. Only storage differs from cloud; every gateway is the real migration SQL.
//   <project>/.morpheus/morpheus/pg/      PGlite data directory
//   <project>/.morpheus/morpheus/media/   stored media objects (same object paths the cloud bucket uses)
import { PGlite } from '@electric-sql/pglite';
import { readFileSync, readdirSync, mkdirSync, existsSync, writeFileSync, readFileSync as read, statSync, cpSync, rmSync, renameSync } from 'node:fs';
import { dirname, join, resolve, sep } from 'node:path';
import { homedir } from 'node:os';
import { createHash } from 'node:crypto';
import { repository } from './db.js';

export const LOCAL_USER = 'user_local';
const MIGRATIONS_DIR = new URL('../../migrations/', import.meta.url);

// Supabase-provided pieces the migrations expect (roles, auth.uid, storage tables). Same stand-ins the test suite uses.
const PLATFORM = "create role anon;create role authenticated;create role service_role bypassrls;create schema auth;create schema storage;"
  + "grant usage on schema public,auth,storage to anon,authenticated,service_role;create table auth.users(id uuid primary key);"
  + "revoke all on auth.users from public,anon,authenticated,service_role;create table public.beta_terms_acceptances(id uuid default gen_random_uuid(),user_id uuid,terms_version text);"
  + "create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;"
  + "create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);"
  + "create table storage.objects(id uuid default gen_random_uuid(),bucket_id text,name text,metadata jsonb);alter table storage.objects enable row level security;grant select on storage.objects to service_role;";

export function localDirOf(env = process.env) {
  if (env.MW_LOCAL_DIR) return resolve(env.MW_LOCAL_DIR);
  if (env.MW_MODE === 'local' && env.MW_PROJECT_DIR) return join(resolve(env.MW_PROJECT_DIR), '.morpheus', 'morpheus');
  return null;
}

const migrationFiles = () => readdirSync(MIGRATIONS_DIR).filter(f => f.endsWith('.sql')).sort();

/** Bring a database up to the current migrations (platform stand-ins on first use). Returns the names applied now. */
async function migrate(db) {
  const fresh = !(await db.query("select 1 from pg_namespace where nspname='storage'")).rows.length;
  if (fresh) await db.exec(PLATFORM);
  await db.exec('create table if not exists public.local_migrations(name text primary key, applied_at timestamptz default now())');
  const done = new Set((await db.query('select name from public.local_migrations')).rows.map(r => r.name));
  const applied = [];
  for (const f of migrationFiles()) {
    const name = f.replace(/\.sql$/, '');
    if (done.has(name)) continue;
    await db.exec(readFileSync(new URL(f, MIGRATIONS_DIR), 'utf8'));
    await db.query('insert into public.local_migrations(name) values($1)', [name]);
    applied.push(name);
  }
  return applied;
}

export const defaultTemplateRoot = () => process.env.MW_TEMPLATE_DIR || join(homedir(), '.morpheus-wire', 'templates');

/**
 * A fully migrated, never-used database for this exact migration set, built once per machine. New projects copy it
 * instead of running every migration through the embedded Postgres (tens of seconds) on first open.
 */
export async function ensureTemplate(root = defaultTemplateRoot()) {
  const hash = createHash('sha256');
  for (const f of migrationFiles()) hash.update(f).update(readFileSync(new URL(f, MIGRATIONS_DIR)));
  const target = join(root, 'pg-template-' + hash.digest('hex').slice(0, 16));
  if (existsSync(join(target, '.ready'))) return target;
  const building = target + '.building-' + process.pid;
  rmSync(building, { recursive: true, force: true });
  mkdirSync(building, { recursive: true });
  const db = new PGlite(building);
  await db.waitReady;
  await migrate(db);
  await db.close();
  writeFileSync(join(building, '.ready'), new Date().toISOString());
  try { renameSync(building, target); } catch { rmSync(building, { recursive: true, force: true }); }   // another process won the race
  return target;
}

/** Open (and on first use create) the local database; applies any migration not yet applied. */
export async function openLocalDb(dir, { templateRoot = defaultTemplateRoot() } = {}) {
  const pgDir = join(dir, 'pg');
  const empty = !existsSync(pgDir) || !readdirSync(pgDir).length;
  if (empty && templateRoot) {
    const template = await ensureTemplate(templateRoot);
    cpSync(template, pgDir, { recursive: true, filter: src => !src.endsWith('.ready') });
  }
  mkdirSync(pgDir, { recursive: true });
  const db = new PGlite(pgDir);
  await db.waitReady;
  const applied = await migrate(db);
  return { db, applied, from_template: empty && Boolean(templateRoot) };
}

const RPC = {
  mwcp_media_gateway: a => ['select public.mwcp_media_gateway($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],
  mwcp_execution: a => ['select public.mwcp_execution($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],
  mwcp_waves_gateway: a => ['select public.mwcp_waves_gateway($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],
  mwcp_assembly_gateway: a => ['select public.mwcp_assembly_gateway($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],   // durable assembly receipts (v18) in local mode
  mwcp_queue_scan: a => ['select public.mwcp_queue_scan($1) result', [a.p_limit]],
  mwcp_outbox_gateway: a => ['select public.mwcp_outbox_gateway($1,$2::jsonb) result', [a.p_action, JSON.stringify(a.p)]],
  mwcp_press_gateway: a => ['select public.mwcp_press_gateway($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],
  mwcp_execution_review: a => ['select public.mwcp_execution_review($1,$2) result', [a.p_owner, a.p_job]],
  mwcp_wave_review: a => ['select public.mwcp_wave_review($1,$2) result', [a.p_owner, a.p_wave]],
  mwcp_wave_approve: a => ['select public.mwcp_wave_approve($1,$2,$3,$4) result', [a.p_owner, a.p_wave, a.p_manifest_hash, a.p_expected_version]],
  mwcp_execution_approve: a => ['select public.mwcp_execution_approve($1,$2,$3,$4) result', [a.p_owner, a.p_job, a.p_manifest_hash, a.p_expected_version]],
  mwcp_oauth: a => ['select public.mwcp_oauth($1,$2::jsonb) result', [a.action, JSON.stringify(a.p)]],
  mwcp_token_context: a => ['select public.mwcp_token_context($1,$2) result', [a.p_hash, a.p_resource]],
  mwcp_portal_snapshot: a => ['select public.mwcp_portal_snapshot($1,$2) result', [a.p_owner, a.p_project]],
  mwcp_provider: a => ['select public.mwcp_provider($1,$2::jsonb) result', [a.action, JSON.stringify(a.p)]],
};

/**
 * A Supabase-shaped client over the local database and the media folder, handed to the normal repository().
 * baseUrl() is this server's loopback address; media URLs point at its /local-media route.
 */
export function localClient(db, mediaDir, baseUrl) {
  mkdirSync(mediaDir, { recursive: true });
  const fileOf = p => { const f = resolve(mediaDir, p); if (!f.startsWith(resolve(mediaDir) + sep)) throw Error('invalid object path'); return f; };
  const url = p => baseUrl() + '/local-media/' + p.split('/').map(encodeURIComponent).join('/');
  return {
    rpc: async (name, args) => {
      try {
        if (!RPC[name]) throw Error('unknown rpc ' + name);
        const [sql, params] = RPC[name](args);
        const data = await db.transaction(async tx => { await tx.exec('set local role service_role'); return (await tx.query(sql, params)).rows[0].result; });
        return { data, error: null };
      } catch (error) { return { data: null, error }; }
    },
    auth: { getUser: async () => ({ data: { user: { id: '00000000-0000-4000-8000-000000000001', email_confirmed_at: new Date(0).toISOString(), app_metadata: { user_id: LOCAL_USER } } }, error: null }) },
    from: table => {
      if (!['mwcp_media', 'beta_terms_acceptances'].includes(table)) throw Error('unexpected relation ' + table);
      const filters = [];
      const b = { select: () => b, eq: (k, v) => { filters.push([k, v]); return b; },
        limit: async n => ({ data: (await db.query('select ' + (table === 'mwcp_media' ? 'media_id' : 'id') + ' from public.' + table
          + (filters.length ? ' where ' + filters.map(([k], i) => k + '=$' + (i + 1)).join(' and ') : '') + ' limit ' + Number(n), filters.map(([, v]) => v))).rows, error: null }) };
      return b;
    },
    storage: { from: () => ({
      createSignedUploadUrl: async p => ({ data: { token: 'local', signedUrl: url(p) }, error: null }),
      createSignedUrl: async p => ({ data: { signedUrl: url(p) }, error: null }),
      createSignedUrls: async ps => ({ data: ps.map(p => ({ path: p, signedUrl: url(p) })), error: null }),
      upload: async (p, body, { contentType }) => { await putObject(db, mediaDir, p, Buffer.from(body), contentType); return { data: { path: p }, error: null }; },
      download: async p => { try { return { data: new Blob([read(fileOf(p))]), error: null }; } catch { return { data: null, error: Error('object missing') }; } },
    }) },
  };
}

/** Write bytes and record the object the way Supabase Storage does (size + mimetype metadata, checked by finalize). */
export async function putObject(db, mediaDir, objectPath, bytes, contentType) {
  const f = resolve(mediaDir, objectPath);
  if (!f.startsWith(resolve(mediaDir) + sep)) throw Error('invalid object path');
  mkdirSync(dirname(f), { recursive: true });
  writeFileSync(f, bytes);
  await db.query("delete from storage.objects where bucket_id='mwcp-media' and name=$1", [objectPath]);
  await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2::jsonb)", [objectPath, JSON.stringify({ size: bytes.length, mimetype: contentType || 'application/octet-stream' })]);
}

export function mediaFile(mediaDir, objectPath) {
  const f = resolve(mediaDir, objectPath);
  if (!f.startsWith(resolve(mediaDir) + sep) || !existsSync(f) || !statSync(f).isFile()) return null;
  return f;
}

/** Everything local mode needs: the db, a repository() over it, and the media folder. */
export async function openLocal(dir, baseUrl) {
  const { db, applied, from_template } = await openLocalDb(dir);
  const mediaDir = join(dir, 'media');
  const repo = repository(localClient(db, mediaDir, baseUrl));
  return { db, repo, mediaDir, applied, from_template, close: () => db.close() };
}
