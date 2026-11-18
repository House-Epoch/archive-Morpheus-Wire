import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, realpath} from 'node:fs/promises';
import {createRequire} from 'node:module';
import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';

const packages = {
  '@morpheus/contracts': ['@morpheus/contracts'],
  '@morpheus/runtime': ['@morpheus/runtime/hosts', '@morpheus/runtime/policy', '@morpheus/runtime/agent-host/callmesh'],
  '@morpheus/skills': ['@morpheus/skills/foundry'],
  '@storyatom/story-atom': ['@storyatom/story-atom/v2-store', '@storyatom/story-atom/v2-comprehension', '@storyatom/story-atom/navigator', '@storyatom/story-atom/navigator/browser'],
  '@morpheus/media': ['@morpheus/media/v2', '@morpheus/media/v2/higgsfield-port'],
  '@spatiallang/engine': ['@spatiallang/engine', '@spatiallang/engine/hosts/node'],
};

export async function verifyInstalledRelease(directory = fileURLToPath(new URL('../', import.meta.url))) {
  const root = await realpath(directory);
  const resolve = createRequire(path.join(root, 'package.json')).resolve;
  const vendor = path.join(root, 'vendor', 'morpheus');
  const release = JSON.parse(await readFile(path.join(vendor, 'release.json'), 'utf8'));
  const lock = JSON.parse(await readFile(path.join(root, 'package-lock.json'), 'utf8'));
  assert.deepEqual(release.map(item => item.name).sort(), Object.keys(packages).sort(), 'Installed release package set differs');
  for (const item of release) {
    assert.equal(path.basename(item.file), item.file);
    const archive = await readFile(path.join(vendor, item.file));
    const digest = algorithm => createHash(algorithm).update(archive);
    const label = 'Release mismatch for ' + item.name;
    assert.equal(digest('sha256').digest('hex'), item.sha256, label);
    const installed = lock.packages['node_modules/' + item.name];
    assert.equal(installed.integrity, 'sha512-' + digest('sha512').digest('base64'), label);
    assert.equal(installed.resolved, 'file:vendor/morpheus/' + item.file, label);
    assert.equal(installed.version, item.version, label);
    const metadata = JSON.parse(await readFile(path.join(root, 'node_modules', item.name, 'package.json'), 'utf8'));
    assert.equal(metadata.name, item.name, label);
    assert.equal(metadata.version, item.version, label);
    for (const specifier of packages[item.name]) {
      const filename = await realpath(resolve(specifier));
      assert.ok(filename.startsWith(path.join(root, 'node_modules') + path.sep), 'Unpackaged export ' + specifier);
      if (!specifier.includes('/navigator')) {
        const loaded = await import(pathToFileURL(filename).href);
        if (specifier.endsWith('/agent-host/callmesh')) loaded.verifyPinnedCallMeshVendor();
      }
    }
  }
  const contractModule = await import(pathToFileURL(resolve('@morpheus/contracts')).href);
  const runtimeRoot = path.dirname(resolve('@morpheus/runtime/package.json'));
  const baseline = JSON.parse(await readFile(path.join(runtimeRoot,'releases','lock.json'), 'utf8'));
  const contracts = contractModule.CONTRACT_DEFINITIONS.length;
  assert.equal(contracts, baseline.contracts.namespaceCount, 'Runtime and Contracts catalog differ');
  assert.equal(createHash('sha256').update(contractModule.canonicalizeJcs(contractModule.ModelRegistry)).digest('hex'), baseline.contracts.modelRegistry.jcsSha256,
    'Runtime and Contracts model registry digests differ');
  return {contracts, packages: release.length, exports: Object.values(packages).flat().length,
    checks: ['archive_sha256', 'npm_integrity', 'installed_public_exports', 'callmesh_vendor_manifest']};
}

// Only the publicly configured owner connection is used for each catalog probe.
// PostgreSQL exposes these type/nullability descriptors without reading application rows.
const requiredColumns = {
  story: [['comprehension_attempts', 'result', 'jsonb'], ['comprehension_proposals', 'adopted_at', 'timestamptz']],
  studio: [['workspace_views', 'document', 'jsonb'], ['workspace_views', 'revision', 'int8']],
  runtime: [['policy_snapshots', 'snapshot_id', 'text'], ['outbox_delivery_cursors', 'project_id', 'text', false]],
  media: [['assets', 'metadata', 'jsonb'], ['shot_packets', 'dispatch_manifest', 'jsonb'],
    ['jobs', 'prepared_command', 'jsonb'], ['job_attempts', 'prepared_request', 'jsonb']],
  spatial: [['world_bundles', 'bundle_asset_id', 'text', true]],
};

export async function checkOwnerSchema(owner, sql) {
  const schema = owner + '_private';
  const required = requiredColumns[owner];
  if (!required) throw new Error('Unknown schema owner ' + owner);
  const names = [...new Set(required.map(([table]) => table))];
  const rows = await sql`SELECT c.relname AS table_name, a.attname AS column_name, t.typname AS type,
    NOT a.attnotnull AS nullable FROM pg_catalog.pg_attribute a
    JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_catalog.pg_type t ON t.oid = a.atttypid
    WHERE n.nspname = ${schema} AND c.relname IN ${sql(names)}
      AND a.attnum > 0 AND NOT a.attisdropped`;
  for (const [table, column, type, nullable] of required) {
    const field = rows.find(row => row.table_name === table && row.column_name === column);
    if (field?.type !== type || (nullable !== undefined && field.nullable !== nullable)) {
      throw new Error('Incompatible owner migration at ' + [schema, table, column].join('.') +
        '. Apply the matching Runtime release migrations before starting Studio.');
    }
  }
  if (owner === 'runtime') {
    const [key] = await sql`SELECT string_agg(a.attname, ',' ORDER BY k.position) AS columns
      FROM pg_catalog.pg_constraint c
      CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY AS k(attnum, position)
      JOIN pg_catalog.pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
      WHERE c.conrelid = 'runtime_private.outbox_delivery_cursors'::regclass AND c.contype = 'p'`;
    if (key?.columns !== 'owner_auth_id,project_id,consumer_name,producer_domain') {
      throw new Error('Runtime delivery requires an account- and project-scoped cursor. Apply migration 0008 before starting Studio.');
    }
  }
}
