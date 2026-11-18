import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import postgres from 'postgres';
import {
  DEFAULT_POLICY_FLAGS,
  evaluateEffectPolicy,
  fetchLatestPolicySnapshot,
  insertPolicySnapshot,
} from '../src/policy/flags-engine.mjs';
import {
  loadCredentialsInMemory,
  BACKUP_DIR,
  readSupabaseCliTokenInMemory,
  querySupabaseManagementApi,
} from '../scripts/r0-r3-cutover.mjs';

const LOCAL_DB_CONFIG = {
  host: process.env.MORPHEUS_PG_HOST || '127.0.0.1',
  port: Number(process.env.MORPHEUS_PG_PORT || 56322),
  database: process.env.MORPHEUS_PG_DATABASE || 'postgres',
  username: process.env.MORPHEUS_PG_USER || 'postgres',
  password: process.env.PGPASSWORD || 'postgres',
  connect_timeout: 10,
};

const MW_REF = 'kvxxkubbdhexasypmvil';
const MW_POOLER_HOST = 'aws-0-us-west-1.pooler.supabase.com';
const SPATIAL_REF = 'iozeexkqizcefbaxrdyl';
const R0_MANIFEST_PATH = path.join(BACKUP_DIR, 'R0-MANIFEST.json');

const V2_SCHEMAS = [
  'media_private',
  'runtime_private',
  'spatial_private',
  'story_private',
  'studio_private',
];
const V2_ROLES = [
  'role_media_app',
  'role_runtime_app',
  'role_spatial_app',
  'role_story_app',
  'role_studio_app',
];
const V2_BUCKETS = [
  'morpheus-assets',
  'morpheus-deliveries',
  'morpheus-shadow',
  'morpheus-sources',
];

const SEEDED_OWNER_AUTH_ID = '00000000-0000-4000-8000-000000000001';
const SEEDED_PROJECT_ID = 'proj_r3_staging_baseline';

const USER_A = '11111111-1111-4111-8111-111111111111';
const USER_B = '22222222-2222-4222-8222-222222222222';
const TEST_PREFIX = `r3parity_${crypto.randomUUID().slice(0, 8)}`;

let localSql;
let hostedSql;
let hostedSupabaseUrl;
let hostedServiceKey;
const uploadedShadowPaths = [];

async function setRoleAndJwt(tx, roleName, subUuid) {
  await tx.unsafe(`SET LOCAL ROLE ${roleName}`);
  if (subUuid === null) {
    await tx.unsafe('RESET request.jwt.claims');
  } else if (subUuid === '') {
    await tx`SELECT set_config('request.jwt.claims', '', true)`;
  } else {
    const claimsJson = JSON.stringify({ sub: subUuid, role: 'authenticated' });
    await tx`SELECT set_config('request.jwt.claims', ${claimsJson}, true)`;
  }
}

async function cleanupTestRows(sqlConn) {
  if (!sqlConn) return;
  await sqlConn`DELETE FROM studio_private.conversations WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
  await sqlConn`DELETE FROM story_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
  await sqlConn`DELETE FROM story_private.domain_command_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
  await sqlConn`DELETE FROM story_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
  await sqlConn`DELETE FROM story_private.projects WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
  await sqlConn`DELETE FROM media_private.domain_effect_permits WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
  await sqlConn`DELETE FROM media_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
  await sqlConn`DELETE FROM runtime_private.policy_snapshots WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
}

// Hosted reads and writes run only when the operator opts in explicitly; a plain
// `node --test tests/*.test.mjs` must never touch the hosted project.
const RUN_HOSTED_QUALIFICATION = process.env.MORPHEUS_RUN_HOSTED_QUALIFICATION === '1';

describe('R3 Hosted Staging Cutover & Parity Qualification (T36 + T38)', { skip: RUN_HOSTED_QUALIFICATION ? false : 'hosted qualification requires MORPHEUS_RUN_HOSTED_QUALIFICATION=1' }, () => {
  before(async () => {
    const creds = loadCredentialsInMemory();
    hostedSupabaseUrl = creds.mwSupabaseUrl;
    hostedServiceKey = creds.mwServiceSecretKey;

    localSql = postgres(LOCAL_DB_CONFIG);
    hostedSql = postgres({
      host: MW_POOLER_HOST,
      port: 5432,
      database: 'postgres',
      username: `postgres.${MW_REF}`,
      password: creds.mwDbPassword,
      ssl: 'require',
      connect_timeout: 15,
      max: 1,
    });

    const [{ ok: okLocal }] = await localSql`SELECT 1 AS ok`;
    const [{ ok: okHosted }] = await hostedSql`SELECT 1 AS ok`;
    assert.equal(okLocal, 1);
    assert.equal(okHosted, 1);
  });

  after(async () => {
    await cleanupTestRows(localSql).catch(() => {});
    await cleanupTestRows(hostedSql).catch(() => {});

    if (hostedSupabaseUrl && hostedServiceKey && uploadedShadowPaths.length > 0) {
      await fetch(`${hostedSupabaseUrl}/storage/v1/object/morpheus-shadow`, {
        method: 'DELETE',
        headers: {
          apikey: hostedServiceKey,
          Authorization: `Bearer ${hostedServiceKey}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ prefixes: uploadedShadowPaths }),
      }).catch(() => {});
    }

    if (localSql) await localSql.end({ timeout: 2 }).catch(() => {});
    if (hostedSql) await hostedSql.end({ timeout: 2 }).catch(() => {});
  });

  it('T36.1: hosted runtime_private.policy_snapshots has DARK_LAUNCH=true & CANDIDATE_EMERGENCY_STOP=true and blocks live/authoritative effects', async () => {
    const seeded = await fetchLatestPolicySnapshot(hostedSql, {
      projectId: SEEDED_PROJECT_ID,
      ownerAuthId: SEEDED_OWNER_AUTH_ID,
    });
    assert.ok(seeded, 'Hosted seeded baseline policy snapshot must exist');
    assert.equal(seeded.flags.DARK_LAUNCH, true);
    assert.equal(seeded.flags.CANDIDATE_EMERGENCY_STOP, true);
    assert.equal(seeded.flags.CANDIDATE_ENGINE_ENABLED, false);
    assert.equal(seeded.executionMode, 'shadow');

    // Fresh DARK_LAUNCH=true snapshot evaluation (even if candidate engine enabled & emergency stop false)
    const freshTs = Date.now();
    const darkEnabledFlags = {
      ...DEFAULT_POLICY_FLAGS,
      CANDIDATE_ENGINE_ENABLED: true,
      CANDIDATE_EMERGENCY_STOP: false,
      SHADOW_REPLAY_ENABLED: true,
      DARK_LAUNCH: true,
    };

    const pinnedDark = await insertPolicySnapshot(hostedSql, {
      snapshotId: `${TEST_PREFIX}_ps_dark`,
      projectId: `${TEST_PREFIX}_proj_t36`,
      ownerAuthId: USER_A,
      policyRevision: 1,
      flags: darkEnabledFlags,
      executionMode: 'shadow',
      createdAt: new Date(freshTs).toISOString(),
    });

    const commonCtx = {
      lane: 'candidate',
      mode: 'authoritative',
      contractsCompatible: true,
      desiredRoute: 'candidate',
      domainActiveImplementation: 'candidate',
      pinnedAuthorityEpoch: 1,
      domainActiveEpoch: 1,
      claimedWorkerFence: 1,
      currentWorkerFence: 1,
      claimedWorker: 'r3-parity-worker',
      currentWorker: 'r3-parity-worker',
      actorAuthorized: true,
      providerAuthorized: true,
      storeClass: 'authoritative',
      providerTransport: 'gateway',
    };

    // Authoritative commit and providerCall MUST be denied under DARK_LAUNCH=true
    const authDecision = evaluateEffectPolicy({
      pinnedSnapshot: pinnedDark,
      liveSnapshot: pinnedDark,
      context: commonCtx,
      effectKind: 'authoritativeCommit',
      nowMs: freshTs + 50,
    });
    assert.equal(authDecision.allowed, false);
    assert.equal(authDecision.wireContract.policySnapshot.DARK_LAUNCH, true);
    assert.equal(authDecision.wireContract.policySnapshot.CANARY_ENABLED, false);
    assert.equal(authDecision.decisions.providerCall.allowed, false);

    // Shadow replay mode permits only pureCompute + sandboxCommit with fixture transport (zero live writes / paid calls)
    const shadowDecision = evaluateEffectPolicy({
      pinnedSnapshot: pinnedDark,
      liveSnapshot: pinnedDark,
      context: {
        ...commonCtx,
        mode: 'shadow',
        storeClass: 'sandbox',
        providerTransport: 'fixture',
      },
      effectKind: 'sandboxCommit',
      nowMs: freshTs + 50,
    });
    assert.equal(shadowDecision.allowed, true);
    assert.equal(shadowDecision.decisions.authoritativeCommit.allowed, false);
    assert.equal(shadowDecision.decisions.providerCall.allowed, false);
  });

  it('T36.2: hosted morpheus-shadow bucket is strictly private and isolated from morpheus-assets & morpheus-deliveries', async () => {
    assert.ok(hostedSupabaseUrl && hostedServiceKey, 'Hosted Storage API credentials required');

    // Verify all 4 v2 buckets exist and have public=false
    const bucketRes = await fetch(`${hostedSupabaseUrl}/storage/v1/bucket`, {
      headers: { apikey: hostedServiceKey, Authorization: `Bearer ${hostedServiceKey}` },
    });
    assert.equal(bucketRes.status, 200);
    const allBuckets = await bucketRes.json();
    const byId = new Map(allBuckets.map((b) => [b.id, b]));
    for (const id of V2_BUCKETS) {
      assert.ok(byId.has(id), `Bucket ${id} must exist on hosted`);
      assert.equal(byId.get(id).public, false, `Bucket ${id} must be private`);
    }

    // Upload a zero-cost shadow probe object into morpheus-shadow
    const shadowObjPath = `r3-t36/${TEST_PREFIX}-shadow.json`;
    const payload = JSON.stringify({ test: TEST_PREFIX, darkLaunch: true });
    const upRes = await fetch(`${hostedSupabaseUrl}/storage/v1/object/morpheus-shadow/${shadowObjPath}`, {
      method: 'POST',
      headers: {
        apikey: hostedServiceKey,
        Authorization: `Bearer ${hostedServiceKey}`,
        'Content-Type': 'application/json',
        'x-upsert': 'true',
      },
      body: payload,
    });
    assert.equal(upRes.status, 200);
    uploadedShadowPaths.push(shadowObjPath);

    // Public unauthenticated URL MUST fail closed
    const pubRes = await fetch(`${hostedSupabaseUrl}/storage/v1/object/public/morpheus-shadow/${shadowObjPath}`);
    assert.ok(pubRes.status >= 400, `Public fetch on private morpheus-shadow must fail, got ${pubRes.status}`);

    // Signed URL readback succeeds
    const signRes = await fetch(`${hostedSupabaseUrl}/storage/v1/object/sign/morpheus-shadow/${shadowObjPath}`, {
      method: 'POST',
      headers: {
        apikey: hostedServiceKey,
        Authorization: `Bearer ${hostedServiceKey}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ expiresIn: 60 }),
    });
    assert.equal(signRes.status, 200);
    const signJson = await signRes.json();
    assert.ok(signJson.signedURL, 'Signed URL must be issued for morpheus-shadow');
    const signedFetch = await fetch(`${hostedSupabaseUrl}/storage/v1${signJson.signedURL}`);
    assert.equal(signedFetch.status, 200);
    assert.equal(await signedFetch.text(), payload);

    // Confirm zero cross-bucket leakage into morpheus-assets or morpheus-deliveries
    const crossRows = await hostedSql`
      SELECT bucket_id, name FROM storage.objects
      WHERE bucket_id IN ('morpheus-assets', 'morpheus-deliveries')
        AND name = ${shadowObjPath}
    `;
    assert.equal(crossRows.length, 0);
  });

  it('T38.1: hosted kvxxkubbdhexasypmvil matches local 5-schema, 5-role, 4-bucket v2 DDL parity with zero public business tables', async () => {
    const queryParity = async (conn) => {
      const schemas = await conn`
        SELECT schema_name FROM information_schema.schemata
        WHERE schema_name = ANY(${V2_SCHEMAS})
        ORDER BY schema_name
      `;
      const tables = await conn`
        SELECT table_schema, table_name FROM information_schema.tables
        WHERE table_schema = ANY(${V2_SCHEMAS}) AND table_type = 'BASE TABLE'
        ORDER BY table_schema, table_name
      `;
      const columns = await conn`
        SELECT table_schema, table_name, column_name, data_type, is_nullable
        FROM information_schema.columns
        WHERE table_schema = ANY(${V2_SCHEMAS})
        ORDER BY table_schema, table_name, ordinal_position
      `;
      const roles = await conn`
        SELECT rolname, rolsuper, rolcanlogin, rolcreatedb, rolcreaterole, rolbypassrls
        FROM pg_roles
        WHERE rolname = ANY(${V2_ROLES})
        ORDER BY rolname
      `;
      const buckets = await conn`
        SELECT id, name, public FROM storage.buckets
        WHERE id = ANY(${V2_BUCKETS})
        ORDER BY id
      `;
      return { schemas, tables, columns, roles, buckets };
    };

    const local = await queryParity(localSql);
    const hosted = await queryParity(hostedSql);

    assert.deepEqual(
      hosted.schemas.map((s) => s.schema_name),
      V2_SCHEMAS,
    );
    assert.deepEqual(hosted.schemas, local.schemas);
    assert.deepEqual(hosted.tables, local.tables);
    assert.deepEqual(hosted.columns, local.columns);
    assert.deepEqual(hosted.roles, local.roles);
    assert.deepEqual(hosted.buckets, local.buckets);

    for (const r of hosted.roles) {
      assert.equal(r.rolsuper, false);
      assert.equal(r.rolcanlogin, false);
      assert.equal(r.rolcreatedb, false);
      assert.equal(r.rolcreaterole, false);
      assert.equal(r.rolbypassrls, false);
    }

    // Hosted public schema has 0 business tables & legacy_mwcp is absent
    const hostedPublicTables = await hostedSql`
      SELECT table_name FROM information_schema.tables
      WHERE table_schema IN ('public', 'legacy_mwcp') AND table_type = 'BASE TABLE'
    `;
    assert.equal(hostedPublicTables.length, 0, 'Hosted public/legacy_mwcp must have 0 tables');

    // Hosted auth.users & storage.objects preserved
    const [{ cnt: authCnt }] = await hostedSql`SELECT count(*)::int AS cnt FROM auth.users`;
    const [{ cnt: objCnt }] = await hostedSql`SELECT count(*)::int AS cnt FROM storage.objects`;
    assert.ok(authCnt >= 8, `auth.users preserved (found ${authCnt})`);
    assert.ok(objCnt >= 26739, `storage.objects preserved (found ${objCnt})`);
  });

  it('T38.2: local and hosted enforce identical cross-schema denial, RLS tenant isolation, fence epoch & permit barriers', async () => {
    const runBehaviorParity = async (conn, envLabel) => {
      // 1. Cross-schema access denied (SQLSTATE 42501)
      await conn.begin(async (tx) => {
        await setRoleAndJwt(tx, 'role_media_app', USER_A);
        await assert.rejects(
          () => tx.savepoint((sp) => sp`SELECT * FROM story_private.class_lexicon`),
          (err) => err.code === '42501',
          `${envLabel}: role_media_app must be denied story_private`,
        );
        await assert.rejects(
          () => tx.savepoint((sp) => sp`SELECT * FROM studio_private.user_connections`),
          (err) => err.code === '42501',
          `${envLabel}: role_media_app must be denied studio_private`,
        );
      });

      // 2. RLS owner isolation + unset JWT fail-closed
      const projId = `${TEST_PREFIX}_${envLabel}_proj`;
      const convId = `${TEST_PREFIX}_${envLabel}_conv`;

      await conn.begin(async (tx) => {
        await setRoleAndJwt(tx, 'role_story_app', USER_A);
        await tx`
          INSERT INTO story_private.projects (project_id, owner_auth_id, title)
          VALUES (${projId}, ${USER_A}::uuid, 'Parity Test Project')
        `;
      });

      await conn.begin(async (tx) => {
        await setRoleAndJwt(tx, 'role_studio_app', USER_A);
        await tx`
          INSERT INTO studio_private.conversations (conversation_id, project_id, owner_auth_id, title)
          VALUES (${convId}, ${projId}, ${USER_A}::uuid, 'Parity Chat')
        `;
      });

      await conn.begin(async (tx) => {
        await setRoleAndJwt(tx, 'role_story_app', USER_B);
        const visibleProj = await tx`SELECT * FROM story_private.projects WHERE project_id = ${projId}`;
        assert.equal(visibleProj.length, 0);
        await assert.rejects(
          () => tx.savepoint((sp) => sp`
            INSERT INTO story_private.projects (project_id, owner_auth_id, title)
            VALUES (${projId + '_forged'}, ${USER_A}::uuid, 'Forged')
          `),
          (err) => err.code === '42501',
        );
      });

      await conn.begin(async (tx) => {
        await setRoleAndJwt(tx, 'role_story_app', null);
        const unsetRows = await tx`SELECT * FROM story_private.projects WHERE project_id = ${projId}`;
        assert.equal(unsetRows.length, 0);
      });

      // 3. Domain write fence epoch assertion (matching succeeds, stale rejects 40001)
      await conn.begin(async (tx) => {
        await setRoleAndJwt(tx, 'role_story_app', USER_A);
        await tx`
          INSERT INTO story_private.domain_write_fences (
            project_id, owner_auth_id, boundary_id, active_implementation, store_generation, epoch, lifecycle_state
          ) VALUES (
            ${projId}, ${USER_A}::uuid, 'story', 'v2_primary', 1, 2, 'active'
          )
        `;
        await tx`SELECT story_private.assert_domain_writer_epoch(${projId}, 'story', 'v2_primary', 2)`;
        await assert.rejects(
          () => tx.savepoint((sp) => sp`SELECT story_private.assert_domain_writer_epoch(${projId}, 'story', 'v2_primary', 1)`),
          (err) => err.code === '40001',
        );
      });

      // 4. Media permit state transition enforcement
      const permitId = crypto.randomUUID();
      await conn.begin(async (tx) => {
        await setRoleAndJwt(tx, 'role_media_app', USER_A);
        await tx`
          INSERT INTO media_private.domain_effect_permits (
            permit_id, project_id, owner_auth_id, boundary_id, job_id, attempt_id, owner_epoch, dispatcher_gen, request_id, status
          ) VALUES (
            ${permitId}::uuid, ${projId}, ${USER_A}::uuid, 'media', 'job_1', ${crypto.randomUUID()}::uuid, 1, 1, 'req_1', 'issued'
          )
        `;
        await tx`UPDATE media_private.domain_effect_permits SET status = 'dispatching' WHERE permit_id = ${permitId}::uuid`;
        await tx`UPDATE media_private.domain_effect_permits SET status = 'revoked_unsent' WHERE permit_id = ${permitId}::uuid`;
        await assert.rejects(
          () => tx.savepoint((sp) => sp`
            UPDATE media_private.domain_effect_permits SET status = 'submitted' WHERE permit_id = ${permitId}::uuid
          `),
          (err) => err.code === 'P0001',
        );
      });
    };

    await runBehaviorParity(localSql, 'local');
    await runBehaviorParity(hostedSql, 'hosted');
  });

  it('T38.3: SpatialLang (iozeexkqizcefbaxrdyl) remained 100% untouched relative to R0 manifest', async () => {
    assert.ok(fs.existsSync(R0_MANIFEST_PATH), 'R0-MANIFEST.json must exist');
    const r0 = JSON.parse(fs.readFileSync(R0_MANIFEST_PATH, 'utf8'));
    assert.equal(r0.r0_verified, true);
    assert.equal(r0.spatiallang.mutated, false);

    const token = readSupabaseCliTokenInMemory();
    const tables = await querySupabaseManagementApi(
      SPATIAL_REF,
      token,
      `SELECT table_name FROM information_schema.tables
       WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
       ORDER BY table_name;`,
    );
    assert.equal(tables.length, r0.spatiallang.user_tables_total);
    assert.deepEqual(
      tables.map((t) => t.table_name),
      Object.keys(r0.spatiallang.row_counts).sort(),
    );
  });
});
