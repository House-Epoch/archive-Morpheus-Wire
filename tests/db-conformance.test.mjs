import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import postgres from 'postgres';
import fs from 'node:fs';
import {
  encryptByoSecret,
  decryptByoSecret,
  toMaskedConnectionDto,
  upsertUserConnection,
  listMaskedUserConnections,
  withDecryptedConnectionSecret,
} from '../src/security/byo-vault.mjs';

const DB_CONFIG = {
  host: process.env.MORPHEUS_PG_HOST || '127.0.0.1',
  port: Number(process.env.MORPHEUS_PG_PORT || 56322),
  database: process.env.MORPHEUS_PG_DATABASE || 'postgres',
  username: process.env.MORPHEUS_PG_USER || 'postgres',
  password: process.env.PGPASSWORD || 'postgres',
  connect_timeout: 5,
};

const USER_A = '11111111-1111-4111-8111-111111111111';
const USER_B = '22222222-2222-4222-8222-222222222222';
const TEST_PREFIX = `conformance_${crypto.randomUUID().slice(0, 8)}`;

let sql;

// The disposable qualification DB has no archived public corpus. Preserve the
// legacy gate only when an explicit pre-migration baseline/manifest is enrolled.
const baselineJson = process.env.MORPHEUS_LEGACY_PUBLIC_TABLES_JSON;
const baselineManifestPath = process.env.MORPHEUS_LEGACY_MANIFEST;
const baselineManifest = baselineManifestPath ? JSON.parse(fs.readFileSync(baselineManifestPath, 'utf8')) : null;
const legacyNames = baselineJson ? JSON.parse(baselineJson) : baselineManifest?.morpheus_wire?.row_counts
  ? Object.keys(baselineManifest.morpheus_wire.row_counts).filter(name => name.startsWith('public.')).map(name => name.slice(7)) : null;
const legacyCount = legacyNames?.length ?? baselineManifest?.morpheus_wire?.public_tables_count ?? null;
if (legacyNames !== null && (!Array.isArray(legacyNames) || legacyNames.some(name => typeof name !== 'string'))) throw new TypeError('Invalid legacy public table baseline');
if (legacyCount !== null && (!Number.isInteger(legacyCount) || legacyCount < 0)) throw new TypeError('Invalid legacy public table count');

async function setRoleAndJwt(tx, roleName, subUuid) {
  await tx.unsafe(`SET LOCAL ROLE ${roleName}`);
  if (subUuid === null) {
    await tx.unsafe(`RESET request.jwt.claims`);
  } else if (subUuid === '') {
    await tx`SELECT set_config('request.jwt.claims', '', true)`;
  } else {
    const claimsJson = JSON.stringify({ sub: subUuid, role: 'authenticated' });
    await tx`SELECT set_config('request.jwt.claims', ${claimsJson}, true)`;
  }
}

describe('Morpheus v2 5-Schema Supabase Baseline & BYO Vault Conformance', () => {
  before(async () => {
    sql = postgres(DB_CONFIG);
    const [{ ok }] = await sql`SELECT 1 AS ok`;
    assert.equal(ok, 1);
  });

  after(async () => {
    if (!sql) return;
    // Clean up any committed test rows created with TEST_PREFIX or test users
    await sql`DELETE FROM studio_private.user_connections WHERE owner_auth_id IN (${USER_A}::uuid, ${USER_B}::uuid)`;
    await sql`DELETE FROM studio_private.conversations WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM story_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM story_private.domain_command_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM story_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM story_private.projects WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM media_private.domain_effect_permits WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM media_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM runtime_private.test_credit_guard WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM runtime_private.policy_snapshots WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql.end();
  });

  it('has all 5 private schemas, 5 NOLOGIN NOBYPASSRLS roles and 4 private storage buckets', async () => {
    const schemas = await sql`
      SELECT schema_name
      FROM information_schema.schemata
      WHERE schema_name IN ('story_private','spatial_private','media_private','runtime_private','studio_private')
      ORDER BY schema_name
    `;
    assert.deepEqual(
      schemas.map((r) => r.schema_name),
      ['media_private', 'runtime_private', 'spatial_private', 'story_private', 'studio_private'],
    );

    const roles = await sql`
      SELECT rolname, rolsuper, rolcanlogin, rolcreatedb, rolcreaterole, rolbypassrls
      FROM pg_roles
      WHERE rolname IN ('role_story_app','role_spatial_app','role_media_app','role_runtime_app','role_studio_app')
      ORDER BY rolname
    `;
    assert.equal(roles.length, 5);
    for (const r of roles) {
      assert.equal(r.rolsuper, false, `${r.rolname} must be NOSUPERUSER`);
      assert.equal(r.rolcanlogin, false, `${r.rolname} must be NOLOGIN`);
      assert.equal(r.rolcreatedb, false, `${r.rolname} must be NOCREATEDB`);
      assert.equal(r.rolcreaterole, false, `${r.rolname} must be NOCREATEROLE`);
      assert.equal(r.rolbypassrls, false, `${r.rolname} must be NOBYPASSRLS`);
    }

    const buckets = await sql`
      SELECT id, name, public
      FROM storage.buckets
      WHERE id IN ('morpheus-sources','morpheus-assets','morpheus-deliveries','morpheus-shadow')
      ORDER BY id
    `;
    assert.equal(buckets.length, 4);
    for (const b of buckets) {
      assert.equal(b.public, false, `Bucket ${b.id} must be private (public=false)`);
    }

    // Verify zero billing wallet columns in media_private.corrections
    const corrCols = await sql`
      SELECT column_name
      FROM information_schema.columns
      WHERE table_schema = 'media_private' AND table_name = 'corrections'
    `;
    for (const c of corrCols) {
      assert.doesNotMatch(c.column_name, /(wallet|balance|ledger|credit_balance|billing)/i);
    }

    // Verify test_credit_guard rejects > 300 max_test_credits
    await sql.begin(async (tx) => {
      await assert.rejects(
        () =>
          tx.savepoint(
            (sp) => sp`
              INSERT INTO runtime_private.test_credit_guard (
                guard_id, harness_name, project_id, owner_auth_id, max_test_credits, used_test_credits
              ) VALUES (
                ${TEST_PREFIX + '_guard_bad'}, 'spike', ${TEST_PREFIX + '_p'}, ${USER_A}::uuid, 301, 0
              )
            `,
          ),
        (err) => err.code === '23514',
      );
    });
  });

  it('preserves enrolled legacy public tables (unproven on a fresh database without an archive baseline)',
    { skip: legacyCount === null ? 'No archived public-table baseline enrolled for this disposable database' : false }, async () => {
      const publicTables = await sql`SELECT table_name FROM information_schema.tables
        WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name`;
      assert.equal(publicTables.length, legacyCount, 'Enrolled legacy public tables must remain intact');
      if (legacyNames) assert.deepEqual(publicTables.map(row => row.table_name), [...legacyNames].sort());
    });

  it('denies cross-schema access (role_media_app denied SELECT on story_private.class_lexicon and studio_private.user_connections)', async () => {
    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_media_app', USER_A);

      await assert.rejects(
        () => tx.savepoint((sp) => sp`SELECT * FROM story_private.class_lexicon`),
        (err) => err.code === '42501',
      );

      await assert.rejects(
        () => tx.savepoint((sp) => sp`SELECT * FROM studio_private.user_connections`),
        (err) => err.code === '42501',
      );

      await assert.rejects(
        () => tx.savepoint((sp) => sp`SELECT * FROM runtime_private.policy_snapshots`),
        (err) => err.code === '42501',
      );
    });

    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', USER_A);
      await assert.rejects(
        () => tx.savepoint((sp) => sp`SELECT * FROM media_private.jobs`),
        (err) => err.code === '42501',
      );
    });
  });

  it('enforces RLS owner isolation (User B denied User A rows, unset JWT fails closed)', async () => {
    const convId = `${TEST_PREFIX}_conv_a`;
    const projId = `${TEST_PREFIX}_proj_a`;

    // Seed User A rows under role_studio_app and role_story_app
    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_studio_app', USER_A);
      await tx`
        INSERT INTO studio_private.conversations (conversation_id, project_id, owner_auth_id, title)
        VALUES (${convId}, ${projId}, ${USER_A}::uuid, 'User A Private Chat')
      `;
    });

    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', USER_A);
      await tx`
        INSERT INTO story_private.projects (project_id, owner_auth_id, title)
        VALUES (${projId}, ${USER_A}::uuid, 'User A Story')
      `;
      await tx`
        INSERT INTO story_private.class_lexicon (
          entity_id, project_id, canonical_name, display_label, entity_class, authorship
        ) VALUES (
          ${'ent_' + TEST_PREFIX + '_hero'}, ${projId}, 'aria', 'Aria', 'character', 'authored'
        )
      `;
    });

    // User B cannot see or write User A rows in studio_private
    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_studio_app', USER_B);
      const visible = await tx`SELECT * FROM studio_private.conversations WHERE conversation_id = ${convId}`;
      assert.equal(visible.length, 0);

      await assert.rejects(
        () =>
          tx.savepoint(
            (sp) => sp`
              INSERT INTO studio_private.conversations (conversation_id, project_id, owner_auth_id, title)
              VALUES (${TEST_PREFIX + '_forged'}, ${projId}, ${USER_A}::uuid, 'Forged')
            `,
          ),
        (err) => err.code === '42501',
      );
    });

    // User B cannot see or inject into User A project in story_private
    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', USER_B);
      const projs = await tx`SELECT * FROM story_private.projects WHERE project_id = ${projId}`;
      assert.equal(projs.length, 0);
      const lex = await tx`SELECT * FROM story_private.class_lexicon WHERE project_id = ${projId}`;
      assert.equal(lex.length, 0);

      await assert.rejects(
        () =>
          tx.savepoint(
            (sp) => sp`
              INSERT INTO story_private.class_lexicon (
                entity_id, project_id, canonical_name, display_label, entity_class, authorship
              ) VALUES (
                ${'ent_' + TEST_PREFIX + '_intruder'}, ${projId}, 'intruder', 'Intruder', 'character', 'authored'
              )
            `,
          ),
        (err) => err.code === '42501',
      );
    });

    // Unset or empty JWT claims fail closed with 0 rows and no JSON cast error
    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', null);
      const noneReset = await tx`SELECT * FROM story_private.projects WHERE project_id = ${projId}`;
      assert.equal(noneReset.length, 0);

      await setRoleAndJwt(tx, 'role_story_app', '');
      const noneEmpty = await tx`SELECT * FROM story_private.projects WHERE project_id = ${projId}`;
      assert.equal(noneEmpty.length, 0);
    });
  });

  it('commits atomic state + receipt + outbox under matching epoch and rejects stale epoch with SQLSTATE 40001', async () => {
    const projId = `${TEST_PREFIX}_proj_epoch`;
    const srcId = `${TEST_PREFIX}_src_1`;
    const eventId1 = crypto.randomUUID();
    const eventId2 = crypto.randomUUID();

    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', USER_A);
      await tx`
        INSERT INTO story_private.projects (project_id, owner_auth_id, title)
        VALUES (${projId}, ${USER_A}::uuid, 'Epoch Test')
      `;
      await tx`
        INSERT INTO story_private.sources (source_id, project_id, source_sha256, asset_id, tokenizer_ver)
        VALUES (${srcId}, ${projId}, 'sha256:abc', 'asset_src_1', 'gpt-tok-v1')
      `;
      await tx`
        INSERT INTO story_private.time_points (
          project_id, source_id, tp_id, ordinal, token_count, source_text,
          duration_seconds, duration_source, time_anchor_mode
        ) VALUES (
          ${projId}, ${srcId}, 'tp_0001', 1, 25, 'Rain hits the window.',
          3.5, 'model_estimate', 'model_estimate'
        )
      `;
      await tx`
        INSERT INTO story_private.domain_write_fences (
          project_id, owner_auth_id, boundary_id, active_implementation, epoch, lifecycle_state
        ) VALUES (
          ${projId}, ${USER_A}::uuid, 'story.commit', 'v2_primary', 1, 'active'
        )
      `;
    });

    // Valid epoch=1 atomic mutation + receipt + outbox
    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', USER_A);
      await tx`SELECT story_private.assert_domain_writer_epoch(${projId}, 'story.commit', 'v2_primary', 1)`;
      await tx`
        UPDATE story_private.time_points
        SET duration_seconds = 4.25,
            duration_source = 'measured_audio',
            time_anchor_mode = 'audio_anchor',
            audio_anchor_asset_id = 'asset_audio_1',
            revision = revision + 1
        WHERE project_id = ${projId} AND source_id = ${srcId} AND tp_id = 'tp_0001'
      `;
      await tx`
        INSERT INTO story_private.domain_command_receipts (
          owner_namespace, principal_id, project_id, owner_auth_id, request_id,
          request_digest_sha256, result_payload, owner_epoch
        ) VALUES (
          'story', ${USER_A}, ${projId}, ${USER_A}::uuid, 'req-1',
          'sha256:req1', '{"ok":true}'::jsonb, 1
        )
      `;
      await tx`
        INSERT INTO story_private.domain_outbox (
          event_id, project_id, owner_auth_id, aggregate_id, aggregate_rev, owner_epoch, payload_digest, payload
        ) VALUES (
          ${eventId1}::uuid, ${projId}, ${USER_A}::uuid, 'tp_0001', 2, 1, 'sha256:ev1', '{"tpId":"tp_0001"}'::jsonb
        )
      `;
    });

    // Advance epoch 1 -> 2 (canary/rollback switch)
    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', USER_A);
      await tx`
        UPDATE story_private.domain_write_fences
        SET active_implementation = 'candidate', epoch = 2
        WHERE project_id = ${projId} AND boundary_id = 'story.commit'
      `;
    });

    // Stale writer still asserting epoch=1 / v2_primary MUST fail with 40001 and roll back receipt/outbox
    await assert.rejects(
      () =>
        sql.begin(async (tx) => {
          await setRoleAndJwt(tx, 'role_story_app', USER_A);
          await tx`
            INSERT INTO story_private.domain_outbox (
              event_id, project_id, owner_auth_id, aggregate_id, aggregate_rev, owner_epoch, payload_digest, payload
            ) VALUES (
              ${eventId2}::uuid, ${projId}, ${USER_A}::uuid, 'tp_0001', 3, 1, 'sha256:ev2', '{"stale":true}'::jsonb
            )
          `;
          await tx`SELECT story_private.assert_domain_writer_epoch(${projId}, 'story.commit', 'v2_primary', 1)`;
        }),
      (err) => err.code === '40001' && /stale_authority_epoch/.test(err.message),
    );

    const [staleRow] = await sql`SELECT * FROM story_private.domain_outbox WHERE event_id = ${eventId2}::uuid`;
    assert.equal(staleRow, undefined, 'Stale transaction outbox write must have rolled back');
  });

  it('enforces media_private.domain_effect_permits quiescence barrier state transitions', async () => {
    const projId = `${TEST_PREFIX}_proj_permits`;
    const p1 = crypto.randomUUID();
    const p2 = crypto.randomUUID();
    const a1 = crypto.randomUUID();
    const a2 = crypto.randomUUID();

    await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_media_app', USER_A);

      await tx`
        INSERT INTO media_private.domain_effect_permits (
          permit_id, project_id, owner_auth_id, boundary_id, job_id, attempt_id,
          owner_epoch, dispatcher_gen, request_id, status
        ) VALUES (
          ${p1}::uuid, ${projId}, ${USER_A}::uuid, 'media.dispatch', 'job_1', ${a1}::uuid,
          1, 1, 'req-p1', 'issued'
        )
      `;
      await tx`UPDATE media_private.domain_effect_permits SET status = 'dispatching' WHERE permit_id = ${p1}::uuid`;
      await tx`UPDATE media_private.domain_effect_permits SET status = 'submitted' WHERE permit_id = ${p1}::uuid`;

      // Terminal submitted -> revoked_unsent MUST fail
      await assert.rejects(
        () =>
          tx.savepoint(
            (sp) => sp`UPDATE media_private.domain_effect_permits SET status = 'revoked_unsent' WHERE permit_id = ${p1}::uuid`,
          ),
        (err) => err.code === 'P0001' && /invalid_effect_permit_transition/.test(err.message),
      );

      // Quiescence cancellation path: issued -> revoked_unsent succeeds, then revoked_unsent -> dispatching fails
      await tx`
        INSERT INTO media_private.domain_effect_permits (
          permit_id, project_id, owner_auth_id, boundary_id, job_id, attempt_id,
          owner_epoch, dispatcher_gen, request_id, status
        ) VALUES (
          ${p2}::uuid, ${projId}, ${USER_A}::uuid, 'media.dispatch', 'job_2', ${a2}::uuid,
          1, 1, 'req-p2', 'issued'
        )
      `;
      await tx`UPDATE media_private.domain_effect_permits SET status = 'revoked_unsent' WHERE permit_id = ${p2}::uuid`;

      await assert.rejects(
        () =>
          tx.savepoint(
            (sp) => sp`UPDATE media_private.domain_effect_permits SET status = 'dispatching' WHERE permit_id = ${p2}::uuid`,
          ),
        (err) => err.code === 'P0001' && /invalid_effect_permit_transition/.test(err.message),
      );
    });
  });

  it('roundtrips encrypted BYO secrets in studio_private.user_connections with zero plaintext leak', async () => {
    const masterKey = crypto.randomBytes(32);
    const syntheticSecret = 'sk-synthetic-higgsfield-test-9876';

    // Persist encrypted credential under User A RLS context
    const savedDto = await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_studio_app', USER_A);
      return upsertUserConnection(tx, {
        ownerAuthId: USER_A,
        provider: 'higgsfield_api_key',
        authMode: 'api_key',
        plaintextSecret: syntheticSecret,
        masterKey,
      });
    });

    assert.deepEqual(savedDto, {
      provider: 'higgsfield_api_key',
      connected: true,
      keyHintLast4: '9876',
      status: 'connected',
    });
    assert.equal(JSON.stringify(savedDto).includes(syntheticSecret), false);

    // Verify Postgres stores only AES-256-GCM ciphertext/iv/tag and never plaintext
    const rawRows = await sql`
      SELECT ciphertext_b64, iv_b64, auth_tag_b64, key_hint_last4
      FROM studio_private.user_connections
      WHERE owner_auth_id = ${USER_A}::uuid AND provider = 'higgsfield_api_key'
    `;
    assert.equal(rawRows.length, 1);
    assert.ok(rawRows[0].ciphertext_b64 && rawRows[0].iv_b64 && rawRows[0].auth_tag_b64);
    assert.equal(rawRows[0].key_hint_last4, '9876');
    assert.equal(JSON.stringify(rawRows[0]).includes(syntheticSecret), false);

    // Verify masked DTO list projection leaks zero secret material
    const maskedList = await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_studio_app', USER_A);
      return listMaskedUserConnections(tx, USER_A);
    });
    assert.deepEqual(maskedList, [
      {
        provider: 'higgsfield_api_key',
        connected: true,
        keyHintLast4: '9876',
        status: 'connected',
      },
    ]);
    assert.equal(JSON.stringify(maskedList).includes(syntheticSecret), false);
    assert.equal(JSON.stringify(maskedList).includes(rawRows[0].ciphertext_b64), false);

    // Verify User B cannot read User A's encrypted BYO connection
    const userBList = await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_studio_app', USER_B);
      return listMaskedUserConnections(tx, USER_A);
    });
    assert.equal(userBList.length, 0);

    // Verify scoped decryption works for User A and fails on wrong AAD/user
    const adapterResult = await sql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_studio_app', USER_A);
      return withDecryptedConnectionSecret(
        tx,
        { ownerAuthId: USER_A, provider: 'higgsfield_api_key', masterKey },
        ({ masked, secret }) => ({
          masked,
          matched: secret === syntheticSecret,
        }),
      );
    });
    assert.equal(adapterResult.matched, true);
    assert.deepEqual(adapterResult.masked, savedDto);

    assert.throws(() =>
      decryptByoSecret({
        ciphertextB64: rawRows[0].ciphertext_b64,
        ivB64: rawRows[0].iv_b64,
        authTagB64: rawRows[0].auth_tag_b64,
        masterKey,
        ownerAuthId: USER_B, // wrong AAD principal must fail GCM auth
        provider: 'higgsfield_api_key',
      }),
    );

    // Verify pure helpers reject invalid master keys and mask short secrets
    assert.throws(() =>
      encryptByoSecret({ plaintextSecret: 'abc', masterKey: 'too-short' }),
    );
    const shortEnv = encryptByoSecret({ plaintextSecret: 'abcd', masterKey });
    assert.equal(shortEnv.keyHintLast4, null);
    assert.deepEqual(
      toMaskedConnectionDto({ provider: 'cli_subscription', key_hint_last4: null, status: 'connected' }),
      { provider: 'cli_subscription', connected: true, keyHintLast4: null, status: 'connected' },
    );
  });
});
