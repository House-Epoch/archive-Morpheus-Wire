import crypto from 'node:crypto';
import { execFileSync, spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import postgres from 'postgres';
import {
  DEFAULT_POLICY_FLAGS,
  insertPolicySnapshot,
  fetchLatestPolicySnapshot,
} from '../src/policy/flags-engine.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..');
const BACKUP_DIR = 'D:\\Luna Portal\\Repos\\_backups\\2026-11-17-R0-cold-backups';
const BASELINE_SQL_PATH = path.join(REPO_ROOT, 'migrations', '0001_v2_baseline.sql');

const LUNA_SECRETS_PATH = 'Z:\\Dropbox\\Luna Portal\\Access\\LUNA_SECRETS.env';
const MORPHEUS_WIRE_ENV_PATH = 'Z:\\Dropbox\\Luna Portal\\Access\\envs\\morpheus-wire.env';

const MW_REF = 'kvxxkubbdhexasypmvil';
const MW_POOLER_HOST = 'aws-0-us-west-1.pooler.supabase.com';
const MW_POOLER_PORT = 5432;
const MW_POOLER_USER = `postgres.${MW_REF}`;

const SPATIAL_REF = 'iozeexkqizcefbaxrdyl';
const LOCAL_DOCKER_CONTAINER = 'supabase_db_morpheuswire';
const LOCAL_VERIFY_DB_MW = 'r0_verify_restore';
const LOCAL_VERIFY_DB_SPATIAL = 'r0_verify_spatial_restore';

const V2_SCHEMAS = [
  'story_private',
  'spatial_private',
  'media_private',
  'runtime_private',
  'studio_private',
];

const V2_ROLES = [
  'role_story_app',
  'role_spatial_app',
  'role_media_app',
  'role_runtime_app',
  'role_studio_app',
];

const V2_BUCKETS = [
  'morpheus-sources',
  'morpheus-assets',
  'morpheus-deliveries',
  'morpheus-shadow',
];

const SEEDED_BASELINE_OWNER_AUTH_ID = '00000000-0000-4000-8000-000000000001';
const SEEDED_BASELINE_PROJECT_ID = 'proj_r3_staging_baseline';
const SEEDED_BASELINE_SNAPSHOT_ID = 'ps_r3_staging_baseline_1';

function parseEnvFile(filePath) {
  if (!fs.existsSync(filePath)) return {};
  const out = {};
  for (const line of fs.readFileSync(filePath, 'utf8').split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const m = trimmed.match(/^([A-Za-z0-9_]+)=(.*)$/);
    if (!m) continue;
    let val = m[2].trim();
    if (
      (val.startsWith('"') && val.endsWith('"'))
      || (val.startsWith("'") && val.endsWith("'"))
    ) {
      val = val.slice(1, -1);
    }
    out[m[1]] = val;
  }
  return out;
}

function loadCredentialsInMemory() {
  const secrets = parseEnvFile(LUNA_SECRETS_PATH);
  const mwEnv = parseEnvFile(MORPHEUS_WIRE_ENV_PATH);
  const mwDbPassword =
    secrets.MORPHEUS_HOMEPAGE_SUPABASE_DB_PASSWORD
    || mwEnv.MORPHEUSWIRE_SUPABASE_DB_PASSWORD
    || secrets.MORPHEUSWIRE_SUPABASE_DB_PASSWORD;
  if (!mwDbPassword) {
    throw new Error('Missing hosted morpheus-wire DB password in Access env files');
  }
  const mwSupabaseUrl = secrets.MORPHEUS_HOMEPAGE_SUPABASE_URL || `https://${MW_REF}.supabase.co`;
  const mwServiceSecretKey = secrets.MORPHEUS_HOMEPAGE_SUPABASE_SECRET_KEY || mwEnv.SUPABASE_SERVICE_ROLE_KEY || '';
  return {
    mwDbPassword,
    mwSupabaseUrl,
    mwServiceSecretKey,
  };
}

function readSupabaseCliTokenInMemory() {
  if (process.env.SUPABASE_ACCESS_TOKEN) {
    return process.env.SUPABASE_ACCESS_TOKEN.trim();
  }
  const psScript = `
$code = @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public class CredHelper {
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    public struct CREDENTIAL {
        public int Flags; public int Type; public string TargetName; public string Comment;
        public System.Runtime.InteropServices.ComTypes.FILETIME LastWritten;
        public int CredentialBlobSize; public IntPtr CredentialBlob;
        public int Persist; public int AttributeCount; public IntPtr Attributes;
        public string TargetAlias; public string UserName;
    }
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern bool CredRead(string target, int type, int reservedFlag, out IntPtr credentialPtr);
    [DllImport("advapi32.dll", SetLastError = true)]
    public static extern bool CredFree(IntPtr cred);
    public static string GetToken(string target) {
        IntPtr credPtr;
        if (!CredRead(target, 1, 0, out credPtr)) return "";
        try {
            CREDENTIAL cred = (CREDENTIAL)Marshal.PtrToStructure(credPtr, typeof(CREDENTIAL));
            byte[] bytes = new byte[cred.CredentialBlobSize];
            Marshal.Copy(cred.CredentialBlob, bytes, 0, cred.CredentialBlobSize);
            return Encoding.UTF8.GetString(bytes);
        } finally { CredFree(credPtr); }
    }
}
"@
Add-Type -TypeDefinition $code
[Console]::Out.Write(([CredHelper]::GetToken("Supabase CLI:supabase")).Trim())
`;
  const tok = execFileSync(
    'powershell.exe',
    ['-NoProfile', '-NonInteractive', '-Command', psScript],
    { encoding: 'utf8', maxBuffer: 1024 * 1024 },
  ).trim();
  if (!tok) {
    throw new Error('Unable to acquire Supabase CLI access token in memory');
  }
  return tok;
}

async function querySupabaseManagementApi(projectRef, token, sqlQuery) {
  const res = await fetch(`https://api.supabase.com/v1/projects/${projectRef}/database/query`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ query: sqlQuery }),
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`Management API query failed (${res.status}) for ${projectRef}: ${errText.slice(0, 300)}`);
  }
  return res.json();
}

async function sha256File(filePath) {
  return new Promise((resolve, reject) => {
    const hash = crypto.createHash('sha256');
    let bytes = 0;
    const rs = fs.createReadStream(filePath);
    rs.on('data', (chunk) => {
      bytes += chunk.length;
      hash.update(chunk);
    });
    rs.on('error', reject);
    rs.on('end', () => resolve({ bytes, sha256: hash.digest('hex') }));
  });
}

async function dockerExecPgDump({ password, args, outputPath }) {
  const fullArgs = [
    'exec',
    '-i',
    '-e',
    `PGPASSWORD=${password}`,
    '-e',
    'PGSSLMODE=require',
    LOCAL_DOCKER_CONTAINER,
    'pg_dump',
    '-h',
    MW_POOLER_HOST,
    '-p',
    String(MW_POOLER_PORT),
    '-U',
    MW_POOLER_USER,
    '-d',
    'postgres',
    '--no-owner',
    '--no-privileges',
    ...args,
  ];
  const outFd = fs.openSync(outputPath, 'w');
  try {
    await new Promise((resolve, reject) => {
      const child = spawn('docker', fullArgs, {
        stdio: ['ignore', outFd, 'pipe'],
      });
      let stderr = '';
      child.stderr.on('data', (d) => {
        stderr += d.toString();
      });
      child.on('error', reject);
      child.on('close', (code) => {
        if (code !== 0) {
          reject(new Error(`pg_dump exited with code ${code}: ${stderr.slice(-1000)}`));
        } else {
          if (stderr.trim()) {
            console.log(stderr.trim());
          }
          resolve();
        }
      });
    });
  } finally {
    fs.closeSync(outFd);
  }
  return sha256File(outputPath);
}

async function dockerExecPsqlStream({ database = 'postgres', prefixSql = '', inputFilePath, suffixSql = '', stopOnError = true }) {
  const args = [
    'exec',
    '-i',
    LOCAL_DOCKER_CONTAINER,
    'psql',
    '-U',
    'postgres',
    '-d',
    database,
    '-v',
    `ON_ERROR_STOP=${stopOnError ? '1' : '0'}`,
  ];
  return new Promise((resolve, reject) => {
    const child = spawn('docker', args, {
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (d) => {
      stdout += d.toString();
    });
    child.stderr.on('data', (d) => {
      stderr += d.toString();
    });
    child.on('error', reject);
    child.on('close', (code) => {
      if (code !== 0) {
        reject(new Error(`psql stream exited with code ${code}: ${stderr.slice(-1200)}`));
      } else {
        resolve(stdout);
      }
    });

    if (prefixSql) child.stdin.write(prefixSql);
    const rs = fs.createReadStream(inputFilePath);
    rs.on('error', (err) => {
      child.kill();
      reject(err);
    });
    rs.on('end', () => {
      if (suffixSql) child.stdin.write(suffixSql);
      child.stdin.end();
    });
    rs.pipe(child.stdin, { end: false });
  });
}

function dockerExecPsqlLocal({ database = 'postgres', sqlText = null, inputFilePath = null, stopOnError = true }) {
  const args = [
    'exec',
    '-i',
    LOCAL_DOCKER_CONTAINER,
    'psql',
    '-U',
    'postgres',
    '-d',
    database,
    '-v',
    `ON_ERROR_STOP=${stopOnError ? '1' : '0'}`,
  ];
  const input = inputFilePath ? fs.readFileSync(inputFilePath) : sqlText;
  return execFileSync('docker', args, {
    input,
    encoding: 'utf8',
    maxBuffer: 256 * 1024 * 1024,
  });
}

function connectHostedMwSql(password) {
  return postgres({
    host: MW_POOLER_HOST,
    port: MW_POOLER_PORT,
    database: 'postgres',
    username: MW_POOLER_USER,
    password,
    ssl: 'require',
    connect_timeout: 15,
    idle_timeout: 10,
    max: 1,
  });
}

function sqlLiteral(val, pgType = 'text') {
  if (val === null || val === undefined) return 'NULL';
  if (typeof val === 'boolean') return val ? 'TRUE' : 'FALSE';
  if (typeof val === 'number') {
    if (!Number.isFinite(val)) return 'NULL';
    return String(val);
  }
  if (Array.isArray(val)) {
    const jsonStr = JSON.stringify(val);
    if (pgType.endsWith('[]')) {
      const elemType = pgType.slice(0, -2);
      const elems = val.map((item) => sqlLiteral(item, elemType)).join(',');
      return `ARRAY[${elems}]::${pgType}`;
    }
    return `${quoteDollarOrSingle(jsonStr)}::jsonb`;
  }
  if (typeof val === 'object') {
    return `${quoteDollarOrSingle(JSON.stringify(val))}::jsonb`;
  }
  return quoteDollarOrSingle(String(val));
}

function quoteDollarOrSingle(str) {
  const escaped = str.replace(/'/g, "''");
  if (escaped.includes('\0')) {
    throw new Error('Null byte in SQL literal');
  }
  if (escaped.includes('\\') || escaped.includes('\n') || escaped.includes('\r')) {
    return `E'${escaped.replace(/\\/g, '\\\\').replace(/\n/g, '\\n').replace(/\r/g, '\\r')}'`;
  }
  return `'${escaped}'`;
}

function quoteIdent(ident) {
  return `"${String(ident).replace(/"/g, '""')}"`;
}

async function exportSpatialLangReadOnly(token) {
  // Strictly READ-ONLY SELECT queries against SpatialLang (iozeexkqizcefbaxrdyl)
  const tables = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT table_name FROM information_schema.tables
     WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
     ORDER BY table_name;`,
  );

  const columns = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT
       c.relname AS table_name,
       a.attname AS column_name,
       pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
       a.attnotnull AS not_null,
       pg_get_expr(ad.adbin, ad.adrelid) AS default_expr,
       a.attnum AS ordinal_position
     FROM pg_attribute a
     JOIN pg_class c ON c.oid = a.attrelid
     JOIN pg_namespace n ON n.oid = c.relnamespace
     LEFT JOIN pg_attrdef ad ON ad.adrelid = a.attrelid AND ad.adnum = a.attnum
     WHERE n.nspname = 'public'
       AND c.relkind = 'r'
       AND a.attnum > 0
       AND NOT a.attisdropped
     ORDER BY c.relname, a.attnum;`,
  );

  const constraints = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT
       c.relname AS table_name,
       con.conname AS constraint_name,
       con.contype AS constraint_type,
       pg_get_constraintdef(con.oid, true) AS definition
     FROM pg_constraint con
     JOIN pg_class c ON c.oid = con.conrelid
     JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public'
     ORDER BY con.contype DESC, c.relname, con.conname;`,
  );

  const indexes = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT
       tablename AS table_name,
       indexname AS index_name,
       indexdef
     FROM pg_indexes
     WHERE schemaname = 'public'
       AND indexname NOT IN (
         SELECT conname FROM pg_constraint con
         JOIN pg_namespace n ON n.oid = con.connamespace
         WHERE n.nspname = 'public' AND con.contype IN ('p','u','x')
       )
     ORDER BY tablename, indexname;`,
  );

  const sequences = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT sequence_name, data_type, start_value, increment
     FROM information_schema.sequences
     WHERE sequence_schema = 'public'
     ORDER BY sequence_name;`,
  );

  const enums = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT t.typname, array_agg(e.enumlabel ORDER BY e.enumsortorder) AS labels
     FROM pg_type t
     JOIN pg_namespace n ON n.oid = t.typnamespace
     JOIN pg_enum e ON e.enumtypid = t.oid
     WHERE n.nspname = 'public'
     GROUP BY t.typname
     ORDER BY t.typname;`,
  );

  const routines = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT p.proname, pg_get_functiondef(p.oid) AS def
     FROM pg_proc p
     JOIN pg_namespace n ON n.oid = p.pronamespace
     LEFT JOIN pg_depend d ON d.objid = p.oid AND d.deptype = 'e'
     WHERE n.nspname = 'public' AND d.objid IS NULL
     ORDER BY p.proname;`,
  );

  const triggers = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT c.relname AS table_name, t.tgname, pg_get_triggerdef(t.oid, true) AS def
     FROM pg_trigger t
     JOIN pg_class c ON c.oid = t.tgrelid
     JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public' AND NOT t.tgisinternal
     ORDER BY c.relname, t.tgname;`,
  );

  const policies = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT tablename, policyname, permissive, roles, cmd, qual, with_check
     FROM pg_policies
     WHERE schemaname = 'public'
     ORDER BY tablename, policyname;`,
  );

  const migrations = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT version, statements, name FROM supabase_migrations.schema_migrations ORDER BY version;`,
  );

  const buckets = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT id, name, public, file_size_limit, allowed_mime_types, created_at FROM storage.buckets ORDER BY id;`,
  );

  const storageObjects = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT id, bucket_id, name, owner, created_at, updated_at, metadata FROM storage.objects ORDER BY bucket_id, name;`,
  );

  const authUserCountRes = await querySupabaseManagementApi(
    SPATIAL_REF,
    token,
    `SELECT count(*)::int AS cnt FROM auth.users;`,
  );

  // Build schema.sql
  const schemaLines = [
    '-- Read-only R0 cold schema export for SpatialLang (iozeexkqizcefbaxrdyl)',
    '-- Captured via read-only Management API queries; source project untouched.',
    'CREATE SCHEMA IF NOT EXISTS public;',
    'CREATE SCHEMA IF NOT EXISTS supabase_migrations;',
    'CREATE TABLE IF NOT EXISTS supabase_migrations.schema_migrations (version text PRIMARY KEY, statements text[], name text);',
    '',
  ];

  for (const en of enums) {
    const labels = en.labels.map((l) => quoteDollarOrSingle(l)).join(', ');
    schemaLines.push(`DO $$ BEGIN CREATE TYPE public.${quoteIdent(en.typname)} AS ENUM (${labels}); EXCEPTION WHEN duplicate_object THEN NULL; END $$;`);
  }
  for (const seq of sequences) {
    schemaLines.push(`CREATE SEQUENCE IF NOT EXISTS public.${quoteIdent(seq.sequence_name)} AS ${seq.data_type} INCREMENT BY ${seq.increment} START WITH ${seq.start_value};`);
  }
  schemaLines.push('');

  const colsByTable = new Map();
  for (const col of columns) {
    if (!colsByTable.has(col.table_name)) colsByTable.set(col.table_name, []);
    colsByTable.get(col.table_name).push(col);
  }

  for (const t of tables) {
    const tCols = colsByTable.get(t.table_name) || [];
    const colDefs = tCols.map((c) => {
      const parts = [`  ${quoteIdent(c.column_name)} ${c.data_type}`];
      if (c.default_expr !== null && c.default_expr !== undefined) {
        parts.push(`DEFAULT ${c.default_expr}`);
      }
      if (c.not_null) {
        parts.push('NOT NULL');
      }
      return parts.join(' ');
    });
    schemaLines.push(`CREATE TABLE IF NOT EXISTS public.${quoteIdent(t.table_name)} (`);
    schemaLines.push(colDefs.join(',\n'));
    schemaLines.push(');');
    schemaLines.push('');
  }

  // Primary keys, unique, check first; then foreign keys (skip external auth.users FKs in scratch restore via comment or stub)
  for (const c of constraints.filter((x) => x.constraint_type !== 'f')) {
    schemaLines.push(
      `ALTER TABLE public.${quoteIdent(c.table_name)} ADD CONSTRAINT ${quoteIdent(c.constraint_name)} ${c.definition};`,
    );
  }
  schemaLines.push('');
  for (const c of constraints.filter((x) => x.constraint_type === 'f')) {
    schemaLines.push(
      `ALTER TABLE public.${quoteIdent(c.table_name)} ADD CONSTRAINT ${quoteIdent(c.constraint_name)} ${c.definition};`,
    );
  }
  schemaLines.push('');
  for (const idx of indexes) {
    schemaLines.push(`${idx.indexdef};`);
  }
  schemaLines.push('');
  for (const fn of routines) {
    schemaLines.push(`${fn.def};`);
  }
  schemaLines.push('');
  for (const trg of triggers) {
    schemaLines.push(`${trg.def};`);
  }
  schemaLines.push('');
  for (const t of tables) {
    schemaLines.push(`ALTER TABLE public.${quoteIdent(t.table_name)} ENABLE ROW LEVEL SECURITY;`);
  }
  for (const pol of policies) {
    const rolesClause = Array.isArray(pol.roles) && pol.roles.length > 0
      ? `TO ${pol.roles.map((r) => (r === 'public' ? 'PUBLIC' : quoteIdent(r))).join(', ')}`
      : '';
    const usingClause = pol.qual ? `USING (${pol.qual})` : '';
    const checkClause = pol.with_check ? `WITH CHECK (${pol.with_check})` : '';
    schemaLines.push(
      `CREATE POLICY ${quoteIdent(pol.policyname)} ON public.${quoteIdent(pol.tablename)} AS ${pol.permissive} FOR ${pol.cmd} ${rolesClause} ${usingClause} ${checkClause};`,
    );
  }

  // Export data rows for all tables
  const dataLines = [
    '-- Read-only R0 cold data export for SpatialLang (iozeexkqizcefbaxrdyl)',
    'SET session_replication_role = replica;',
    '',
  ];
  const rowCounts = {};

  for (const t of tables) {
    const tCols = colsByTable.get(t.table_name) || [];
    const colNames = tCols.map((c) => quoteIdent(c.column_name)).join(', ');
    const rows = await querySupabaseManagementApi(
      SPATIAL_REF,
      token,
      `SELECT * FROM public.${quoteIdent(t.table_name)};`,
    );
    rowCounts[t.table_name] = rows.length;
    for (const row of rows) {
      const vals = tCols.map((c) => sqlLiteral(row[c.column_name], c.data_type)).join(', ');
      dataLines.push(`INSERT INTO public.${quoteIdent(t.table_name)} (${colNames}) VALUES (${vals});`);
    }
    if (rows.length > 0) dataLines.push('');
  }

  for (const mig of migrations) {
    dataLines.push(
      `INSERT INTO supabase_migrations.schema_migrations (version, statements, name) VALUES (${sqlLiteral(mig.version)}, ${sqlLiteral(mig.statements, 'text[]')}, ${sqlLiteral(mig.name)}) ON CONFLICT DO NOTHING;`,
    );
  }
  dataLines.push('');
  dataLines.push('SET session_replication_role = origin;');

  const schemaPath = path.join(BACKUP_DIR, 'spatiallang.schema.sql');
  const dataPath = path.join(BACKUP_DIR, 'spatiallang.data.sql');
  const storageMetaPath = path.join(BACKUP_DIR, 'spatiallang.storage-meta.json');

  fs.writeFileSync(schemaPath, schemaLines.join('\n'), 'utf8');
  fs.writeFileSync(dataPath, dataLines.join('\n'), 'utf8');
  fs.writeFileSync(
    storageMetaPath,
    JSON.stringify(
      {
        project_ref: SPATIAL_REF,
        exported_at: new Date().toISOString(),
        read_only: true,
        auth_users_count: authUserCountRes[0]?.cnt ?? null,
        buckets,
        storage_objects_count: storageObjects.length,
        storage_objects: storageObjects,
      },
      null,
      2,
    ),
    'utf8',
  );

  return {
    tableCount: tables.length,
    tableNames: tables.map((t) => t.table_name),
    rowCounts,
    authUsersCount: authUserCountRes[0]?.cnt ?? 0,
    migrationsCount: migrations.length,
    bucketsCount: buckets.length,
    storageObjectsCount: storageObjects.length,
    artifacts: {
      'spatiallang.schema.sql': await sha256File(schemaPath),
      'spatiallang.data.sql': await sha256File(dataPath),
      'spatiallang.storage-meta.json': await sha256File(storageMetaPath),
    },
  };
}

function prepareScratchDbPrereqs(databaseName, { dropPublic = false } = {}) {
  dockerExecPsqlLocal({
    database: 'postgres',
    sqlText: `
      SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${databaseName}' AND pid <> pg_backend_pid();
      DROP DATABASE IF EXISTS ${quoteIdent(databaseName)};
      CREATE DATABASE ${quoteIdent(databaseName)};
    `,
  });

  // Minimal Supabase extension & auth/role stubs for offline local schema+data restore verification
  const prereqSql = `
    ${dropPublic ? 'DROP SCHEMA IF EXISTS public CASCADE;' : ''}
    CREATE SCHEMA IF NOT EXISTS extensions;
    CREATE EXTENSION IF NOT EXISTS pgcrypto SCHEMA extensions;
    CREATE EXTENSION IF NOT EXISTS "uuid-ossp" SCHEMA extensions;
    DO $$ BEGIN
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN CREATE ROLE anon NOLOGIN; END IF;
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF;
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN CREATE ROLE service_role NOLOGIN; END IF;
    END $$;
    CREATE SCHEMA IF NOT EXISTS auth;
    CREATE TABLE IF NOT EXISTS auth.users (id uuid PRIMARY KEY, email text, created_at timestamptz DEFAULT now());
    CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
      SELECT NULLIF(NULLIF(current_setting('request.jwt.claims', true), '')::jsonb->>'sub', '')::uuid;
    $$;
    CREATE OR REPLACE FUNCTION auth.role() RETURNS text LANGUAGE sql STABLE AS $$
      SELECT COALESCE(NULLIF(current_setting('request.jwt.claims', true), '')::jsonb->>'role', 'anon');
    $$;
    CREATE OR REPLACE FUNCTION auth.jwt() RETURNS jsonb LANGUAGE sql STABLE AS $$
      SELECT COALESCE(NULLIF(current_setting('request.jwt.claims', true), '')::jsonb, '{}'::jsonb);
    $$;
    CREATE SCHEMA IF NOT EXISTS storage;
    CREATE TABLE IF NOT EXISTS storage.buckets (id text PRIMARY KEY, name text, public boolean DEFAULT false);
    CREATE TABLE IF NOT EXISTS storage.objects (id uuid PRIMARY KEY, bucket_id text, name text, owner uuid, created_at timestamptz DEFAULT now());
  `;
  dockerExecPsqlLocal({ database: databaseName, sqlText: prereqSql });
}

function verifyRestoredScratchDb(databaseName, targetSchemas) {
  const schemaList = targetSchemas.map((s) => `'${s}'`).join(',');
  const tablesOut = dockerExecPsqlLocal({
    database: databaseName,
    sqlText: `
      SELECT table_schema || '.' || table_name
      FROM information_schema.tables
      WHERE table_schema IN (${schemaList}) AND table_type = 'BASE TABLE'
      ORDER BY table_schema, table_name;
    `,
  });
  const tableLines = tablesOut
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith('?') && !l.startsWith('---') && !l.startsWith('(') && l.includes('.'));

  const countSql = `
    SELECT table_schema || '.' || table_name AS fqname,
           (xpath('/row/cnt/text()', xml_count))[1]::text::int AS row_count
    FROM (
      SELECT table_schema, table_name,
             query_to_xml(format('SELECT count(*) AS cnt FROM %I.%I', table_schema, table_name), false, true, '') AS xml_count
      FROM information_schema.tables
      WHERE table_schema IN (${schemaList}) AND table_type = 'BASE TABLE'
    ) t
    ORDER BY fqname;
  `;
  const countsRaw = dockerExecPsqlLocal({
    database: databaseName,
    sqlText: `\\t\n\\a\n${countSql}`,
  });
  const rowCounts = {};
  for (const line of countsRaw.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || !trimmed.includes('|')) continue;
    const [fq, cnt] = trimmed.split('|');
    if (fq && cnt !== undefined && /^\d+$/.test(cnt.trim())) {
      rowCounts[fq.trim()] = Number(cnt.trim());
    }
  }
  return {
    tableCount: tableLines.length,
    tables: tableLines,
    rowCounts,
  };
}

async function runPhaseR0({ skipDump = process.argv.includes('--skip-dump') } = {}) {
  fs.mkdirSync(BACKUP_DIR, { recursive: true });
  const { mwDbPassword } = loadCredentialsInMemory();
  const token = readSupabaseCliTokenInMemory();
  const sql = connectHostedMwSql(mwDbPassword);

  try {
    console.log('[R0] Inspecting hosted morpheus-wire (kvxxkubbdhexasypmvil) read-only...');
    const mwTables = await sql`
      SELECT table_schema, table_name
      FROM information_schema.tables
      WHERE table_schema IN ('public', 'legacy_mwcp')
        AND table_type = 'BASE TABLE'
      ORDER BY table_schema, table_name
    `;
    const mwAuthUsers = await sql`SELECT count(*)::int AS cnt FROM auth.users`;
    const mwBuckets = await sql`SELECT id, name, public FROM storage.buckets ORDER BY id`;
    const mwObjCount = await sql`SELECT bucket_id, count(*)::int AS cnt FROM storage.objects GROUP BY bucket_id ORDER BY bucket_id`;

    const hostedMwRowCounts = {};
    for (const row of mwTables) {
      const [{ cnt }] = await sql.unsafe(
        `SELECT count(*)::bigint AS cnt FROM ${quoteIdent(row.table_schema)}.${quoteIdent(row.table_name)}`,
      );
      hostedMwRowCounts[`${row.table_schema}.${row.table_name}`] = Number(cnt);
    }

    const mwSchemaPath = path.join(BACKUP_DIR, 'morpheus-wire.schema.sql');
    const mwDataPath = path.join(BACKUP_DIR, 'morpheus-wire.data.sql');
    const mwCustomPath = path.join(BACKUP_DIR, 'morpheus-wire.custom.dump');
    const mwStoragePath = path.join(BACKUP_DIR, 'morpheus-wire.storage-meta.sql');

    let mwSchemaMeta;
    let mwDataMeta;
    let mwCustomMeta;
    let mwStorageMeta;
    if (
      skipDump
      && fs.existsSync(mwSchemaPath)
      && fs.existsSync(mwDataPath)
      && fs.existsSync(mwCustomPath)
      && fs.existsSync(mwStoragePath)
      && fs.statSync(mwDataPath).size > 0
      && fs.statSync(mwCustomPath).size > 0
    ) {
      console.log('[R0] --skip-dump: reusing existing non-empty morpheus-wire cold backup files...');
      mwSchemaMeta = await sha256File(mwSchemaPath);
      mwDataMeta = await sha256File(mwDataPath);
      mwCustomMeta = await sha256File(mwCustomPath);
      mwStorageMeta = await sha256File(mwStoragePath);
    } else {
      console.log(`[R0] Hosted morpheus-wire user tables: ${mwTables.length} (expected 80). Taking pg_dump cold backups...`);
      mwSchemaMeta = await dockerExecPgDump({
        password: mwDbPassword,
        args: ['--schema-only', '--schema=public', '--schema=legacy_mwcp', '--schema=supabase_migrations'],
        outputPath: mwSchemaPath,
      });
      mwDataMeta = await dockerExecPgDump({
        password: mwDbPassword,
        args: ['--data-only', '--schema=public', '--schema=legacy_mwcp', '--schema=supabase_migrations'],
        outputPath: mwDataPath,
      });
      mwCustomMeta = await dockerExecPgDump({
        password: mwDbPassword,
        args: ['-Fc', '--schema=public', '--schema=legacy_mwcp', '--schema=supabase_migrations'],
        outputPath: mwCustomPath,
      });
      mwStorageMeta = await dockerExecPgDump({
        password: mwDbPassword,
        args: ['--data-only', '--table=storage.buckets', '--table=storage.objects'],
        outputPath: mwStoragePath,
      });
    }

    console.log('[R0] Exporting SpatialLang (iozeexkqizcefbaxrdyl) read-only...');
    const spatialExport = await exportSpatialLangReadOnly(token);

    console.log(`[R0] Verifying local test restore of morpheus-wire into scratch DB "${LOCAL_VERIFY_DB_MW}"...`);
    prepareScratchDbPrereqs(LOCAL_VERIFY_DB_MW, { dropPublic: true });
    await dockerExecPsqlStream({ database: LOCAL_VERIFY_DB_MW, inputFilePath: mwSchemaPath, stopOnError: true });
    // Disable triggers during data load so auth.users FK checks on historical test rows don't block scratch verification
    await dockerExecPsqlStream({
      database: LOCAL_VERIFY_DB_MW,
      prefixSql: 'SET session_replication_role = replica;\n',
      inputFilePath: mwDataPath,
      suffixSql: '\nSET session_replication_role = origin;\n',
      stopOnError: true,
    });

    const mwRestored = verifyRestoredScratchDb(LOCAL_VERIFY_DB_MW, ['public', 'legacy_mwcp']);
    if (mwRestored.tableCount !== 80) {
      throw new Error(`morpheus-wire restore table count mismatch: expected 80, got ${mwRestored.tableCount}`);
    }
    for (const [fq, expectedCnt] of Object.entries(hostedMwRowCounts)) {
      const actualCnt = mwRestored.rowCounts[fq];
      if (actualCnt !== expectedCnt) {
        throw new Error(`morpheus-wire restore row count mismatch on ${fq}: hosted=${expectedCnt}, restored=${actualCnt}`);
      }
    }

    console.log(`[R0] Verifying local test restore of SpatialLang into scratch DB "${LOCAL_VERIFY_DB_SPATIAL}"...`);
    prepareScratchDbPrereqs(LOCAL_VERIFY_DB_SPATIAL);
    await dockerExecPsqlStream({
      database: LOCAL_VERIFY_DB_SPATIAL,
      inputFilePath: path.join(BACKUP_DIR, 'spatiallang.schema.sql'),
      stopOnError: true,
    });
    await dockerExecPsqlStream({
      database: LOCAL_VERIFY_DB_SPATIAL,
      inputFilePath: path.join(BACKUP_DIR, 'spatiallang.data.sql'),
      stopOnError: true,
    });

    const spatialRestored = verifyRestoredScratchDb(LOCAL_VERIFY_DB_SPATIAL, ['public']);
    if (spatialRestored.tableCount !== spatialExport.tableCount) {
      throw new Error(`SpatialLang restore table count mismatch: expected ${spatialExport.tableCount}, got ${spatialRestored.tableCount}`);
    }
    for (const [tbl, expectedCnt] of Object.entries(spatialExport.rowCounts)) {
      const actualCnt = spatialRestored.rowCounts[`public.${tbl}`];
      if (actualCnt !== expectedCnt) {
        throw new Error(`SpatialLang restore row count mismatch on ${tbl}: hosted=${expectedCnt}, restored=${actualCnt}`);
      }
    }

    const manifest = {
      manifest_version: 'r0-cold-backup.v1',
      generated_at: new Date().toISOString(),
      r0_verified: true,
      zero_errors: true,
      credentials_redacted: true,
      morpheus_wire: {
        project_ref: MW_REF,
        user_tables_total: mwTables.length,
        public_tables_count: mwTables.filter((t) => t.table_schema === 'public').length,
        legacy_mwcp_tables_count: mwTables.filter((t) => t.table_schema === 'legacy_mwcp').length,
        auth_users_count: mwAuthUsers[0].cnt,
        storage_buckets: mwBuckets,
        storage_objects_by_bucket: mwObjCount,
        row_counts: hostedMwRowCounts,
        artifacts: {
          'morpheus-wire.schema.sql': mwSchemaMeta,
          'morpheus-wire.data.sql': mwDataMeta,
          'morpheus-wire.custom.dump': mwCustomMeta,
          'morpheus-wire.storage-meta.sql': mwStorageMeta,
        },
        local_restore_verification: {
          container: LOCAL_DOCKER_CONTAINER,
          scratch_database: LOCAL_VERIFY_DB_MW,
          restored_table_count: mwRestored.tableCount,
          row_counts_exact_match: true,
          errors: 0,
        },
      },
      spatiallang: {
        project_ref: SPATIAL_REF,
        mutated: false,
        read_only_export: true,
        user_tables_total: spatialExport.tableCount,
        auth_users_count: spatialExport.authUsersCount,
        applied_migrations_count: spatialExport.migrationsCount,
        storage_buckets_count: spatialExport.bucketsCount,
        storage_objects_count: spatialExport.storageObjectsCount,
        row_counts: spatialExport.rowCounts,
        artifacts: spatialExport.artifacts,
        local_restore_verification: {
          container: LOCAL_DOCKER_CONTAINER,
          scratch_database: LOCAL_VERIFY_DB_SPATIAL,
          restored_table_count: spatialRestored.tableCount,
          row_counts_exact_match: true,
          errors: 0,
        },
      },
    };

    const manifestPath = path.join(BACKUP_DIR, 'R0-MANIFEST.json');
    fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2), 'utf8');
    console.log(`[R0] SUCCESS: R0 cold backup + local test restore verified 100% (0 errors). Manifest: ${manifestPath}`);
    return manifest;
  } finally {
    await sql.end({ timeout: 2 }).catch(() => {});
  }
}

async function runPhaseR3() {
  const manifestPath = path.join(BACKUP_DIR, 'R0-MANIFEST.json');
  if (!fs.existsSync(manifestPath)) {
    throw new Error(`HARD STOP: R0 manifest missing at ${manifestPath}. Run --phase r0 first.`);
  }
  const r0 = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  if (
    r0.r0_verified !== true
    || r0.zero_errors !== true
    || r0.morpheus_wire?.local_restore_verification?.restored_table_count !== 80
    || r0.morpheus_wire?.local_restore_verification?.row_counts_exact_match !== true
    || r0.spatiallang?.local_restore_verification?.row_counts_exact_match !== true
  ) {
    throw new Error('HARD STOP: R0 cold backup & local restore verification did not pass 100%. Refusing R3 cutover.');
  }

  const { mwDbPassword } = loadCredentialsInMemory();
  const baselineSql = fs.readFileSync(BASELINE_SQL_PATH, 'utf8');
  const sql = connectHostedMwSql(mwDbPassword);

  try {
    console.log(`[R3] R0 verified (${r0.morpheus_wire.user_tables_total} mw tables, ${r0.spatiallang.user_tables_total} spatial tables). Executing R3 cutover on hosted ${MW_REF} ONLY...`);

    const preAuthUsers = await sql`SELECT count(*)::int AS cnt FROM auth.users`;
    const preStorageObjects = await sql`SELECT count(*)::int AS cnt FROM storage.objects`;

    // 1. Clean-slate drop of legacy_mwcp and legacy public tables/views/routines/sequences/types (preserve auth.* & storage.*)
    await sql.begin(async (tx) => {
      await tx.unsafe(`DROP SCHEMA IF EXISTS legacy_mwcp CASCADE`);

      const pubViews = await tx`
        SELECT table_name FROM information_schema.views
        WHERE table_schema = 'public'
        ORDER BY table_name
      `;
      for (const v of pubViews) {
        await tx.unsafe(`DROP VIEW IF EXISTS ${quoteIdent('public')}.${quoteIdent(v.table_name)} CASCADE`);
      }

      const pubTables = await tx`
        SELECT tablename FROM pg_tables
        WHERE schemaname = 'public'
        ORDER BY tablename
      `;
      for (const t of pubTables) {
        await tx.unsafe(`DROP TABLE IF EXISTS ${quoteIdent('public')}.${quoteIdent(t.tablename)} CASCADE`);
      }

      // Drop user-defined functions/procedures in public not owned by an extension
      const pubProcs = await tx`
        SELECT p.oid::regprocedure::text AS sig, p.prokind
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        LEFT JOIN pg_depend d ON d.objid = p.oid AND d.deptype = 'e'
        WHERE n.nspname = 'public' AND d.objid IS NULL
        ORDER BY p.proname
      `;
      for (const fn of pubProcs) {
        const kind = fn.prokind === 'p' ? 'PROCEDURE' : 'FUNCTION';
        await tx.unsafe(`DROP ${kind} IF EXISTS ${fn.sig} CASCADE`);
      }

      // Drop user-defined sequences in public not owned by an extension
      const pubSeqs = await tx`
        SELECT c.relname AS seq_name
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_depend d ON d.objid = c.oid AND d.deptype = 'e'
        WHERE n.nspname = 'public' AND c.relkind = 'S' AND d.objid IS NULL
        ORDER BY c.relname
      `;
      for (const sq of pubSeqs) {
        await tx.unsafe(`DROP SEQUENCE IF EXISTS ${quoteIdent('public')}.${quoteIdent(sq.seq_name)} CASCADE`);
      }
    });

    // 2. Apply 0001_v2_baseline.sql cleanly
    console.log('[R3] Applying migrations/0001_v2_baseline.sql to hosted kvxxkubbdhexasypmvil...');
    await sql.unsafe(baselineSql);

    // 3. Verify 0 business tables left in public & auth/storage preserved
    const postPublicTables = await sql`
      SELECT table_name FROM information_schema.tables
      WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
    `;
    const postSchemas = await sql`
      SELECT schema_name FROM information_schema.schemata
      WHERE schema_name = ANY(${V2_SCHEMAS})
      ORDER BY schema_name
    `;
    const postRoles = await sql`
      SELECT rolname, rolsuper, rolcanlogin, rolbypassrls
      FROM pg_roles
      WHERE rolname = ANY(${V2_ROLES})
      ORDER BY rolname
    `;
    const postBuckets = await sql`
      SELECT id, name, public FROM storage.buckets
      WHERE id = ANY(${V2_BUCKETS})
      ORDER BY id
    `;
    const postAuthUsers = await sql`SELECT count(*)::int AS cnt FROM auth.users`;
    const postStorageObjects = await sql`SELECT count(*)::int AS cnt FROM storage.objects`;

    if (postPublicTables.length !== 0) {
      throw new Error(`Expected 0 tables in public after R3, found ${postPublicTables.length}`);
    }
    if (postSchemas.length !== 5) {
      throw new Error(`Expected 5 v2 private schemas, found ${postSchemas.length}`);
    }
    if (postRoles.length !== 5) {
      throw new Error(`Expected 5 v2 roles, found ${postRoles.length}`);
    }
    if (postBuckets.length !== 4 || postBuckets.some((b) => b.public !== false)) {
      throw new Error('Expected all 4 private buckets with public=false');
    }
    if (postAuthUsers[0].cnt !== preAuthUsers[0].cnt) {
      throw new Error(`auth.users count changed: ${preAuthUsers[0].cnt} -> ${postAuthUsers[0].cnt}`);
    }
    if (postStorageObjects[0].cnt !== preStorageObjects[0].cnt) {
      throw new Error(`storage.objects count changed: ${preStorageObjects[0].cnt} -> ${postStorageObjects[0].cnt}`);
    }

    // 4. Seed initial runtime_private.policy_snapshots with DARK_LAUNCH=true & CANDIDATE_EMERGENCY_STOP=true
    console.log('[R3] Seeding initial policy_snapshots (DARK_LAUNCH=true, CANDIDATE_EMERGENCY_STOP=true)...');
    const existingSeed = await fetchLatestPolicySnapshot(sql, {
      projectId: SEEDED_BASELINE_PROJECT_ID,
      ownerAuthId: SEEDED_BASELINE_OWNER_AUTH_ID,
    });
    const seededSnapshot = existingSeed ?? await insertPolicySnapshot(sql, {
      snapshotId: SEEDED_BASELINE_SNAPSHOT_ID,
      projectId: SEEDED_BASELINE_PROJECT_ID,
      ownerAuthId: SEEDED_BASELINE_OWNER_AUTH_ID,
      policyRevision: 1,
      flags: DEFAULT_POLICY_FLAGS,
      executionMode: 'shadow',
    });

    if (
      seededSnapshot.flags.DARK_LAUNCH !== true
      || seededSnapshot.flags.CANDIDATE_EMERGENCY_STOP !== true
      || seededSnapshot.flags.CANDIDATE_ENGINE_ENABLED !== false
    ) {
      throw new Error('Seeded policy snapshot failed safe DARK_LAUNCH=true / CANDIDATE_EMERGENCY_STOP=true verification');
    }

    const receipt = {
      receipt_version: 'r3-cutover.v1',
      executed_at: new Date().toISOString(),
      project_ref: MW_REF,
      spatiallang_untouched: SPATIAL_REF,
      public_tables_remaining: postPublicTables.length,
      v2_schemas: postSchemas.map((s) => s.schema_name),
      v2_roles: postRoles.map((r) => ({
        rolname: r.rolname,
        rolsuper: r.rolsuper,
        rolcanlogin: r.rolcanlogin,
        rolbypassrls: r.rolbypassrls,
      })),
      v2_private_buckets: postBuckets,
      auth_users_preserved: postAuthUsers[0].cnt,
      storage_objects_preserved: postStorageObjects[0].cnt,
      seeded_policy_snapshot: {
        snapshotId: seededSnapshot.snapshotId,
        projectId: seededSnapshot.projectId,
        policyRevision: seededSnapshot.policyRevision,
        executionMode: seededSnapshot.executionMode,
        policyDigest: seededSnapshot.policyDigest,
        flags: seededSnapshot.flags,
      },
    };

    const receiptPath = path.join(BACKUP_DIR, 'R3-CUTOVER-RECEIPT.json');
    fs.writeFileSync(receiptPath, JSON.stringify(receipt, null, 2), 'utf8');
    console.log(`[R3] SUCCESS: Hosted ${MW_REF} clean-slate 5-schema cutover complete. Receipt: ${receiptPath}`);
    return receipt;
  } finally {
    await sql.end({ timeout: 2 }).catch(() => {});
  }
}

async function main() {
  const phaseIdx = process.argv.indexOf('--phase');
  const phase = phaseIdx >= 0 ? process.argv[phaseIdx + 1] : 'r0';

  if (phase === 'r0') {
    await runPhaseR0();
  } else if (phase === 'r3') {
    await runPhaseR3();
  } else if (phase === 'all') {
    await runPhaseR0();
    await runPhaseR3();
  } else {
    throw new Error(`Unknown --phase "${phase}". Expected r0 | r3 | all`);
  }
}

const isCli = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isCli) {
  main().catch((err) => {
    console.error('[r0-r3-cutover] ERROR:', err.message);
    process.exit(1);
  });
}

export {
  runPhaseR0,
  runPhaseR3,
  loadCredentialsInMemory,
  readSupabaseCliTokenInMemory,
  querySupabaseManagementApi,
};
