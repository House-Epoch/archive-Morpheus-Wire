import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, describe, it } from 'node:test';
import { fileURLToPath } from 'node:url';

import * as contractsModule from '@morpheus/contracts';
import {
  ReleaseLockMismatchError,
  checkReleaseLock,
  lintRepository,
  loadReleaseLock,
  verifyReleaseLock,
} from '../src/ci/boundary-lint.mjs';

const RUNTIME_ROOT = path.resolve(fileURLToPath(new URL('..', import.meta.url)));
import { siblingRepo, PORTAL_ROOT } from './support/portal.mjs';
const REPOS_ROOT = path.join(PORTAL_ROOT, 'Repos');
const WORKTREES_ROOT = path.resolve(REPOS_ROOT, '..', 'Worktrees');

const T_STAGE2 = ['STAGE2', 'SA_ROOT'].join('_');
const T_SYNC_SCRIPT = ['sync', 'sdk', 'core'].join('-');
const T_SYNC_FILE = ['sync', 'core.mjs'].join('-');
const T_SIBLING_SA = ['..', 'story-atom', 'src', 'index.mjs'].join('/');
const T_SIBLING_SL = ['..', 'SpatialLang', 'src', 'scene.ts'].join('/');
const T_DEEP_CONTRACTS = ['@morpheus/contracts', 'src', 'registry', 'namespaces.mjs'].join('/');
const T_STORY_PRIVATE_TP = ['story_private', 'time_points'].join('.');
const T_PUBLIC_SA_NODES = ['public', 'sa_nodes'].join('.');
const T_STUDIO_PREFS = ['studio', 'prefs'].join('_');
const T_PUBLIC_STUDIO_WALLETS = ['public', ['studio', 'wallets'].join('_')].join('.');
const T_WALLET = ['morpheus', 'wallet'].join('_');
const T_REPLICATE = ['rep', 'licate'].join('');
const T_REPLICATE_API = ['https://api', 'rep' + 'licate', 'com/v1/predictions'].join('.');

const tempDirs = [];

function makeTempRepo(files) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'morpheus-boundary-lint-'));
  tempDirs.push(dir);
  for (const [rel, content] of Object.entries(files)) {
    const abs = path.join(dir, rel);
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    fs.writeFileSync(abs, content, 'utf8');
  }
  return dir;
}

after(() => {
  for (const dir of tempDirs) {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

describe('release lock verification (releases/lock.json)', () => {
  it('verifies pinned contracts 1.0.0, ModelRegistry JCS digest, and runtime 1.0.0', () => {
    const lock = loadReleaseLock();
    assert.equal(lock.contracts.version, '1.0.0');
    assert.equal(lock.contracts.modelRegistry.provider, 'higgsfield');
    assert.deepEqual(lock.contracts.modelRegistry.models, {
      image: 'nano_banana_2_1',
      video: 'seedance_2_5',
      tts: 'text2speech_v2',
    });

    const res = verifyReleaseLock({
      contractsModule,
      contractsDir: siblingRepo('morpheus-contracts', 'package.json'),
      runtimeDir: RUNTIME_ROOT,
      callmeshSha: lock.engines.callmesh.pinnedSha,
    });
    assert.equal(res.valid, true);
    assert.equal(res.contractVersion, '1.0.0');
    assert.equal(res.modelRegistryDigest, lock.contracts.modelRegistry.jcsSha256);
  });

  it('rejects mismatched contract version, engine version, ModelRegistry digest, or CallMesh SHA fail-closed', () => {
    assert.throws(
      () => verifyReleaseLock({
        contractsPackage: { name: '@morpheus/contracts', version: '0.9.0' },
        runtimePackage: { name: '@morpheus/runtime', version: '1.0.0' },
      }),
      (err) => {
        assert.ok(err instanceof ReleaseLockMismatchError);
        assert.equal(err.code, 'ERR_RELEASE_LOCK_MISMATCH');
        assert.ok(err.mismatches.some((m) => m.field === 'contractsPackage.version'));
        return true;
      }
    );

    assert.throws(
      () => verifyReleaseLock({
        contractsModule,
        runtimePackage: { name: '@morpheus/runtime', version: '0.1.0' },
      }),
      (err) => err instanceof ReleaseLockMismatchError
        && err.mismatches.some((m) => m.field === 'runtimePackage.version')
    );

    const tamperedContracts = {
      ...contractsModule,
      ModelRegistry: {
        ...contractsModule.ModelRegistry,
        models: {
          ...contractsModule.ModelRegistry.models,
          image: { ...contractsModule.ModelRegistry.models.image, modelId: 'flux_tampered' },
        },
      },
    };
    const digestCheck = checkReleaseLock({ contractsModule: tamperedContracts });
    assert.equal(digestCheck.valid, false);
    assert.ok(digestCheck.mismatches.some((m) => m.field === 'contractsModule.ModelRegistry.jcsSha256'));

    const callmeshCheck = checkReleaseLock({ callmeshSha: 'deadbeef' });
    assert.equal(callmeshCheck.valid, false);
    assert.ok(callmeshCheck.mismatches.some((m) => m.field === 'engines.callmesh.pinnedSha'));
  });
});

describe('synthetic AST/import, SQL, and legacy boundary violation detection', () => {
  it('admits only an exact RLS integration fixture/schema while source, siblings and lookalike paths remain forbidden', () => {
    const admitted = 'tests/project-access-and-storage.sql';
    const sqlText = `SELECT * FROM ${T_STORY_PRIVATE_TP};\n`;
    const dir = makeTempRepo({
      'package.json': JSON.stringify({ name: '@morpheus/runtime', version: '1.0.0', exports: { '.': './src/index.mjs' } }),
      'src/index.mjs': 'export const ok = true;\n',
      [admitted]: sqlText + 'SELECT * FROM ' + ['media_private', 'assets'].join('.') + ';\n',
      'tests/project-access-and-storage.sql.bypass.sql': sqlText,
      'tests/other.sql': sqlText,
      'src/access.sql': sqlText,
    });
    const report = lintRepository(dir, { repoId: 'morpheus-runtime' });
    const cross = report.violations.filter(row => row.rule === 'cross_schema_sql');
    assert.ok(!cross.some(row => row.fileLine === admitted + ':1'));
    assert.ok(cross.some(row => row.fileLine === admitted + ':2'));
    for (const file of ['tests/project-access-and-storage.sql.bypass.sql', 'tests/other.sql', 'src/access.sql']) {
      assert.ok(cross.some(row => row.file === file), file + ' must retain schema isolation');
    }
  });

  it('catches legacy SA root dynamic imports with exact file:line', () => {
    const dir = makeTempRepo({
      'package.json': JSON.stringify({
        name: '@morpheus/story-atom',
        version: '2.0.0',
        exports: { '.': './src/index.mjs' },
      }, null, 2),
      'src/index.mjs': 'export const ok = true;\n',
      'service/sa/shared/schema.mjs': [
        `// comment mentioning ${T_STAGE2} is ignored`,
        `export function loadDefs(root = process.env.${T_STAGE2}) {`,
        '  return root;',
        '}',
      ].join('\n'),
    });

    const report = lintRepository(dir, { repoId: 'story-atom', strictExports: true });
    assert.equal(report.ok, false);
    const hit = report.violations.find((v) => v.rule === 'stage2_sa_root');
    assert.ok(hit);
    assert.equal(hit.fileLine, 'service/sa/shared/schema.mjs:2');
  });

  it('catches legacy SDK sync script and copy artifact', () => {
    const dir = makeTempRepo({
      'package.json': JSON.stringify({
        name: '@morpheus/media',
        version: '2.0.0',
        exports: { '.': './src/index.mjs' },
        scripts: {
          test: 'node --test',
          [T_SYNC_SCRIPT]: `node scripts/${T_SYNC_FILE} ../morpheus-media-sdk`,
        },
      }, null, 2),
      'src/index.mjs': 'export const ok = true;\n',
      [`scripts/${T_SYNC_FILE}`]: 'console.log("copy");\n',
    });

    const report = lintRepository(dir, { repoId: 'morpheus-media' });
    assert.equal(report.ok, false);
    const syncHits = report.violations.filter((v) => v.rule === 'sync_sdk_core');
    assert.ok(syncHits.some((v) => v.file === 'package.json'));
    assert.ok(syncHits.some((v) => v.file === `scripts/${T_SYNC_FILE}`));
  });

  it('catches sibling relative ../ imports, deep package imports, and import cycles', () => {
    const dir = makeTempRepo({
      'package.json': JSON.stringify({
        name: '@morpheus/media',
        version: '2.0.0',
        exports: { '.': './src/index.mjs' },
      }, null, 2),
      'src/index.mjs': [
        `import { foo } from '${T_SIBLING_SA}';`,
        `import { bar } from '${T_SIBLING_SL}';`,
        `import { baz } from '${T_DEEP_CONTRACTS}';`,
        "import { a } from './a.mjs';",
        'export { foo, bar, baz, a };',
      ].join('\n'),
      'src/a.mjs': "import { b } from './b.mjs';\nexport const a = () => b();\n",
      'src/b.mjs': "import { a } from './a.mjs';\nexport const b = () => a();\n",
    });

    const report = lintRepository(dir, { repoId: 'morpheus-media' });
    assert.equal(report.ok, false);
    const siblingHits = report.violations.filter((v) => v.rule === 'sibling_import');
    assert.equal(siblingHits.length, 3);
    assert.equal(siblingHits[0].fileLine, 'src/index.mjs:1');
    assert.equal(siblingHits[1].fileLine, 'src/index.mjs:2');
    assert.equal(siblingHits[2].fileLine, 'src/index.mjs:3');

    const cycleHits = report.violations.filter((v) => v.rule === 'import_cycle');
    assert.equal(cycleHits.length, 1);
    assert.match(cycleHits[0].message, /src\/a\.mjs -> src\/b\.mjs -> src\/a\.mjs/);
  });

  it('catches cross-schema SQL, direct legacy public sa/prefs reads, and public business DDL', () => {
    const dir = makeTempRepo({
      'package.json': JSON.stringify({
        name: '@morpheus/media',
        version: '2.0.0',
        exports: { '.': './src/index.mjs' },
      }, null, 2),
      'src/bad-sql.mjs': [
        'export async function bad(sql) {',
        `  await sql\`SELECT * FROM ${T_STORY_PRIVATE_TP}\`;`,
        `  await sql\`SELECT * FROM ${T_PUBLIC_SA_NODES}\`;`,
        `  await rest.select('${T_STUDIO_PREFS}', { eq: { user_id: 'u1' } });`,
        '}',
      ].join('\n'),
      'migrations/001_bad_public.sql': [
        `CREATE TABLE IF NOT EXISTS ${T_PUBLIC_STUDIO_WALLETS} (`,
        '  user_id uuid PRIMARY KEY',
        ');',
      ].join('\n'),
    });

    const report = lintRepository(dir, { repoId: 'morpheus-media' });
    assert.equal(report.ok, false);
    assert.ok(report.violations.some((v) => v.rule === 'cross_schema_sql' && v.fileLine === 'src/bad-sql.mjs:2'));
    assert.ok(report.violations.some((v) => v.rule === 'legacy_public_table' && v.fileLine === 'src/bad-sql.mjs:3'));
    assert.ok(report.violations.some((v) => v.rule === 'legacy_public_table' && v.fileLine === 'src/bad-sql.mjs:4'));
    assert.ok(report.violations.some((v) => v.rule === 'public_business_ddl' && v.fileLine === 'migrations/001_bad_public.sql:1'));
    assert.ok(report.violations.some((v) => v.rule === 'legacy_wallet_or_replicate' && v.fileLine === 'migrations/001_bad_public.sql:1'));
  });

  it('catches wallet leakage, Replicate fallback, missing exports, and disallowed dependency direction', () => {
    const dir = makeTempRepo({
      'package.json': JSON.stringify({
        name: '@morpheus/contracts',
        version: '1.0.0',
        dependencies: {
          '@morpheus/runtime': 'file:../morpheus-runtime',
        },
      }, null, 2),
      'src/legacy-provider.mjs': [
        `export const WALLET = '${T_WALLET}';`,
        `export const FALLBACK = { provider: '${T_REPLICATE}', url: '${T_REPLICATE_API}' };`,
      ].join('\n'),
    });

    const report = lintRepository(dir, { repoId: 'morpheus-contracts' });
    assert.equal(report.ok, false);
    assert.ok(report.violations.some((v) => v.rule === 'missing_package_exports'));
    assert.ok(report.violations.some((v) => v.rule === 'disallowed_dependency'));
    assert.ok(report.violations.some((v) => v.rule === 'legacy_wallet_or_replicate' && v.fileLine === 'src/legacy-provider.mjs:1'));
    assert.ok(report.violations.some((v) => v.rule === 'legacy_wallet_or_replicate' && v.fileLine === 'src/legacy-provider.mjs:2'));
  });

  it('passes cleanly on a compliant v2 domain repo', () => {
    const dir = makeTempRepo({
      'package.json': JSON.stringify({
        name: '@morpheus/story-atom',
        version: '2.0.0',
        exports: { '.': './src/index.mjs' },
        dependencies: { '@morpheus/contracts': '1.0.0' },
      }, null, 2),
      'src/index.mjs': "import { validateContract } from '@morpheus/contracts';\nexport { validateContract };\n",
      'src/store.mjs': `export async function listPoints(sql) {\n  return sql\`SELECT * FROM ${T_STORY_PRIVATE_TP}\`;\n}\n`,
    });

    const report = lintRepository(dir, { repoId: 'story-atom', strictExports: true });
    assert.equal(report.ok, true, JSON.stringify(report.violations));
  });
});

describe('real Morpheus polyrepo & worktree scans', () => {
  it('passes cleanly on Repos/morpheus-contracts, Repos/morpheus-skills, and Repos/morpheus-runtime', () => {
    for (const repoName of ['morpheus-contracts', 'morpheus-skills', 'morpheus-runtime']) {
      const repoDir = siblingRepo(repoName, 'package.json');
      const report = lintRepository(repoDir, { strictExports: true });
      assert.equal(
        report.ok,
        true,
        `Expected ${repoName} to pass boundary-lint cleanly, got: ${JSON.stringify(report.violations)}`
      );
    }
  });

  it('accurately reports remaining Wave-2/3/4 legacy lines on sibling Repos (and isolated SpatialLang worktree)', () => {
    const storyAtomDir = siblingRepo('story-atom', 'package.json');
    const storyReport = lintRepository(storyAtomDir, { repoId: 'story-atom' });
    assert.equal(storyReport.ok, false);
    assert.ok(
      storyReport.violations.some((v) => v.rule === 'stage2_sa_root' && v.fileLine === 'service/sa/shared/schema.mjs:32'),
      'Expected exact legacy SA root site in story-atom/service/sa/shared/schema.mjs:32'
    );
    assert.ok(
      storyReport.violations.some((v) => v.rule === 'legacy_wallet_or_replicate' && v.file === 'service/sa/approval-confirmation.mjs'),
      'Expected legacy wallet site in story-atom'
    );

    const mediaDir = siblingRepo('morpheus-media', 'package.json');
    const mediaReport = lintRepository(mediaDir, { repoId: 'morpheus-media' });
    assert.equal(mediaReport.ok, false);
    assert.ok(
      mediaReport.violations.some((v) => v.rule === 'sync_sdk_core' && v.file === `scripts/${T_SYNC_FILE}`),
      'Expected legacy sync script detection in morpheus-media'
    );
    assert.ok(
      mediaReport.violations.some((v) => v.rule === 'legacy_wallet_or_replicate' && v.file === 'src/core/execution/jobs.js'),
      'Expected legacy wallet/replicate lines in morpheus-media/src/core/execution/jobs.js'
    );

    const studioDir = siblingRepo('cloud-studio', 'package.json');
    const studioReport = lintRepository(studioDir, { repoId: 'cloud-studio' });
    assert.equal(studioReport.ok, false);
    assert.ok(
      studioReport.violations.some((v) => v.rule === 'legacy_public_table' && v.fileLine === 'studio/db/money.mjs:106'),
      'Expected exact legacy prefs line in cloud-studio/studio/db/money.mjs:106'
    );
    assert.ok(
      studioReport.violations.some((v) => v.rule === 'legacy_wallet_or_replicate' && v.file === 'studio/provider-choice.mjs'),
      'Expected legacy wallet line in cloud-studio/studio/provider-choice.mjs'
    );

    const spatialDir = fs.existsSync(path.join(REPOS_ROOT, 'SpatialLang', 'src', 'engine'))
      ? siblingRepo('SpatialLang', 'package.json')
      : path.join(WORKTREES_ROOT, 'morpheus-v2-spatiallang');
    const spatialReport = lintRepository(spatialDir, { repoId: 'SpatialLang' });
    assert.equal(
      spatialReport.violations.some((v) => ['stage2_sa_root', 'sync_sdk_core', 'cross_schema_sql'].includes(v.rule)),
      false,
      'Expected SpatialLang v2 engine checkout off 99ed9317 to have zero legacy SA root, SDK sync, or cross-schema SQL'
    );
  });
});
