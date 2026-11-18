import crypto from 'node:crypto';
import {
  computeRequestDigest,
  evaluateIdempotency,
  projectMaskedUserConnection,
  scanForForbiddenByoOrWalletFields,
  validateContract,
  validateModelSelection,
} from '@morpheus/contracts';

export const MEDIA_OWNER_NAMESPACE = 'morpheus-media';
export const DEFAULT_BOUNDARY_ID = 'media.primary';
export const ALLOWED_ASSET_ROLES = Object.freeze([
  'CleanOriginal',
  'DeliveryDerivative',
  'SourceUpload',
  'WorldBundle',
  'SpatialCapture',
  'AudioMaster',
  'FinalDelivery',
  'ShadowArtifact',
]);

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function makeError(code, message, status = 400, detail = undefined) {
  const err = new Error(message || code);
  err.code = code;
  err.status = status;
  if (detail !== undefined) err.detail = detail;
  return err;
}

function assertValidCtx(ctx) {
  if (!ctx || typeof ctx !== 'object') {
    throw makeError('invalid_context', 'Command context is required', 400);
  }
  if (!ctx.ownerAuthId || !UUID_RE.test(String(ctx.ownerAuthId))) {
    throw makeError('unauthorized_missing_owner', 'Valid UUID ownerAuthId is required', 401);
  }
  if (!ctx.projectId || typeof ctx.projectId !== 'string') {
    throw makeError('invalid_project_id', 'projectId is required', 400);
  }
}

function mapPgError(err) {
  const msg = String(err?.message ?? '');
  if (msg.includes('stale_authority_epoch')) {
    return makeError('stale_authority_epoch', 'Writer epoch or implementation does not match active fence', 409);
  }
  if (msg.includes('fence_missing')) {
    return makeError('fence_missing', 'No domain write fence registered for project/boundary', 409);
  }
  if (msg.includes('fence_lifecycle_blocked:')) {
    return makeError('fence_lifecycle_blocked', msg, 409);
  }
  if (msg.includes('invalid_effect_permit_transition:')) {
    return makeError('invalid_effect_permit_transition', msg, 409);
  }
  if (err?.code === '42501') {
    return makeError('rls_or_permission_denied', 'Database role or tenant RLS policy denied access', 403);
  }
  return err;
}

/**
 * Executes a callback inside a scoped Postgres transaction as `role_media_app`
 * with fail-closed `request.jwt.claims` bound to `ctx.ownerAuthId`.
 * @param {import('postgres').Sql} sql
 * @param {{ ownerAuthId: string }} ctx
 * @param {(tx: import('postgres').Sql) => Promise<unknown>} fn
 */
export async function withMediaRoleTx(sql, ctx, fn) {
  if (!ctx?.ownerAuthId || !UUID_RE.test(String(ctx.ownerAuthId))) {
    throw makeError('unauthorized_missing_owner', 'Valid UUID ownerAuthId is required', 401);
  }
  try {
    return await sql.begin(async (tx) => {
      await tx.unsafe('SET LOCAL ROLE role_media_app');
      const claims = JSON.stringify({ sub: String(ctx.ownerAuthId), role: 'authenticated' });
      await tx`SELECT set_config('request.jwt.claims', ${claims}, true)`;
      return await fn(tx);
    });
  } catch (err) {
    throw mapPgError(err);
  }
}

/**
 * Validates and projects a runtime-injected AccountSelectionPort connection handle
 * into a masked `studio.user_connection/1` DTO with zero wallet/secret fields.
 * @param {unknown} accountSelectionPort
 * @param {{ ownerAuthId: string, projectId: string }} ctx
 */
export async function resolveMaskedHiggsfieldAccount(accountSelectionPort, ctx) {
  if (!accountSelectionPort || typeof accountSelectionPort.getSelectedHiggsfieldConnection !== 'function') {
    throw makeError(
      'account_selection_port_missing',
      'Runtime-injected AccountSelectionPort is required (zero cross-schema user SQL allowed)',
      500,
    );
  }
  const rawConn = await accountSelectionPort.getSelectedHiggsfieldConnection({
    ownerAuthId: ctx.ownerAuthId,
    projectId: ctx.projectId,
  });
  if (!rawConn) {
    throw makeError('higgsfield_connection_required', 'No BYO Higgsfield connection configured for owner', 403);
  }
  const safety = scanForForbiddenByoOrWalletFields(rawConn);
  if (!safety.valid) {
    throw makeError(
      'forbidden_byo_or_wallet_field',
      'AccountSelectionPort handle leaked secret or wallet fields',
      500,
      safety.violations,
    );
  }
  const masked = projectMaskedUserConnection(rawConn);
  if (masked.provider !== 'higgsfield_api_key' && masked.provider !== 'higgsfield_connector') {
    throw makeError('unsupported_byo_provider', `Expected Higgsfield BYO provider, got ${masked.provider}`, 400);
  }
  if (!masked.connected || masked.status !== 'connected') {
    throw makeError('higgsfield_connection_disconnected', `Higgsfield connection status is ${masked.status}`, 403);
  }
  const validation = validateContract('studio.user_connection/1', masked);
  if (!validation.valid) {
    throw makeError('invalid_user_connection_dto', 'Masked BYO connection failed contract validation', 500, validation.errors);
  }
  return masked;
}

/**
 * Creates a `media_private`-only Postgres store.
 * Strictly isolated to `media_private` with runtime-injected BYO connection ports.
 *
 * @param {{
 *   sql: import('postgres').Sql,
 *   accountSelectionPort?: { getSelectedHiggsfieldConnection: (args: { ownerAuthId: string, projectId: string }) => Promise<unknown> },
 *   boundaryId?: string,
 *   callerImpl?: 'v2_primary' | 'candidate',
 *   now?: () => Date,
 * }} deps
 */
export function createMediaStore({
  sql,
  accountSelectionPort = null,
  boundaryId = DEFAULT_BOUNDARY_ID,
  callerImpl = 'v2_primary',
  now = () => new Date(),
}) {
  if (!sql) {
    throw makeError('sql_required', 'Postgres sql client is required', 500);
  }

  async function runFencedCommand(ctx, {
    requestId,
    operation,
    payload = {},
    expectedRevision = null,
    readSet = null,
    limits = null,
    expectedEpoch = 1,
    aggregateId,
    aggregateRev = 1,
    eventType = operation,
  }, mutateFn) {
    assertValidCtx(ctx);
    if (!requestId || typeof requestId !== 'string') {
      throw makeError('request_id_required', 'requestId is required for idempotent commands', 400);
    }
    const principalId = String(ctx.principalId ?? ctx.ownerAuthId);
    const commandEnvelope = {
      operation,
      contractVersion: '1',
      payload,
      expectedRevision,
      readSet,
      limits,
    };
    const requestDigest = computeRequestDigest(commandEnvelope);

    return withMediaRoleTx(sql, ctx, async (tx) => {
      await tx`
        SELECT media_private.assert_domain_writer_epoch(
          ${ctx.projectId},
          ${ctx.boundaryId ?? boundaryId},
          ${ctx.callerImpl ?? callerImpl},
          ${Number(ctx.expectedEpoch ?? expectedEpoch)}
        )
      `;

      const [existing] = await tx`
        SELECT request_digest_sha256, result_payload
        FROM media_private.domain_command_receipts
        WHERE owner_namespace = ${MEDIA_OWNER_NAMESPACE}
          AND principal_id = ${principalId}
          AND project_id = ${ctx.projectId}
          AND request_id = ${requestId}
      `;
      if (existing) {
        const decision = evaluateIdempotency(
          {
            requestDigestSha256: existing.request_digest_sha256,
            resultPayload: existing.result_payload,
          },
          commandEnvelope,
        );
        if (decision.status === 'conflict') {
          throw makeError(
            'idempotency_conflict',
            `Request ${requestId} was previously committed with a different payload digest`,
            409,
          );
        }
        return { replayed: true, result: decision.receipt };
      }

      const outcome = await mutateFn(tx);
      const resultPayload = outcome.result;
      const outboxPayload = {
        eventType,
        operation,
        requestId,
        projectId: ctx.projectId,
        ...(outcome.outboxDetail ?? resultPayload),
      };
      const payloadDigest = computeRequestDigest({
        operation: eventType,
        contractVersion: '1',
        payload: outboxPayload,
      });

      await tx`
        INSERT INTO media_private.domain_command_receipts (
          owner_namespace, principal_id, project_id, owner_auth_id,
          request_id, request_digest_sha256, result_payload, owner_epoch
        ) VALUES (
          ${MEDIA_OWNER_NAMESPACE},
          ${principalId},
          ${ctx.projectId},
          ${ctx.ownerAuthId}::uuid,
          ${requestId},
          ${requestDigest},
          ${tx.json(resultPayload)},
          ${Number(ctx.expectedEpoch ?? expectedEpoch)}
        )
      `;

      const eventId = outcome.eventId ?? crypto.randomUUID();
      await tx`
        INSERT INTO media_private.domain_outbox (
          event_id, project_id, owner_auth_id, aggregate_id,
          aggregate_rev, owner_epoch, payload_digest, payload, delivered_at
        ) VALUES (
          ${eventId}::uuid,
          ${ctx.projectId},
          ${ctx.ownerAuthId}::uuid,
          ${String(outcome.aggregateId ?? aggregateId)},
          ${Number(outcome.aggregateRev ?? aggregateRev)},
          ${Number(ctx.expectedEpoch ?? expectedEpoch)},
          ${payloadDigest},
          ${tx.json(outboxPayload)},
          NULL
        )
      `;

      return { replayed: false, eventId, result: resultPayload };
    });
  }

  return {
    /**
     * Resolves the owner's masked BYO Higgsfield handle via the runtime-injected port.
     */
    async resolveSelectedHiggsfieldConnection(ctx) {
      assertValidCtx(ctx);
      return resolveMaskedHiggsfieldAccount(accountSelectionPort, ctx);
    },

    /**
     * Initializes or advances a write fence for tests/provisioning under `role_media_app`.
     */
    async ensureWriteFence(ctx, {
      activeImplementation = callerImpl,
      epoch = 1,
      lifecycleState = 'active',
      storeGeneration = 1,
    } = {}) {
      assertValidCtx(ctx);
      return withMediaRoleTx(sql, ctx, async (tx) => {
        const [row] = await tx`
          INSERT INTO media_private.domain_write_fences (
            project_id, owner_auth_id, boundary_id, active_implementation,
            store_generation, epoch, lifecycle_state, updated_at
          ) VALUES (
            ${ctx.projectId},
            ${ctx.ownerAuthId}::uuid,
            ${ctx.boundaryId ?? boundaryId},
            ${activeImplementation},
            ${storeGeneration},
            ${epoch},
            ${lifecycleState},
            now()
          )
          ON CONFLICT (project_id, boundary_id) DO UPDATE SET
            active_implementation = EXCLUDED.active_implementation,
            store_generation = EXCLUDED.store_generation,
            epoch = EXCLUDED.epoch,
            lifecycle_state = EXCLUDED.lifecycle_state,
            updated_at = now()
          RETURNING *
        `;
        return row;
      });
    },

    /**
     * Registers a verified asset in `media_private.assets`.
     * Enforces CleanOriginal immutability: existing CleanOriginal rows cannot be mutated.
     */
    async getWriteContext(ctx) {
      assertValidCtx(ctx);
      return withMediaRoleTx(sql, ctx, async (tx) => {
        const [fence] = await tx`
          SELECT epoch, store_generation, active_implementation, lifecycle_state
          FROM media_private.domain_write_fences
          WHERE project_id = ${ctx.projectId} AND boundary_id = ${ctx.boundaryId ?? boundaryId}
        `;
        if (!fence) throw makeError('fence_missing', 'Media project must be provisioned before writing', 409);
        if (fence.active_implementation !== callerImpl || fence.lifecycle_state !== 'active') {
          throw makeError('stale_authority_epoch', 'Media writer is not active for this project', 409);
        }
        return { ...ctx, boundaryId: ctx.boundaryId ?? boundaryId, callerImpl, expectedEpoch: Number(fence.epoch), storeGeneration: Number(fence.store_generation) };
      });
    },

    async assertWriteContext(ctx) {
      assertValidCtx(ctx);
      if (!Number.isSafeInteger(ctx.expectedEpoch) || ctx.expectedEpoch < 1) {
        throw makeError('expected_authority_epoch_required', 'A pinned media owner epoch is required', 409);
      }
      return withMediaRoleTx(sql, ctx, async (tx) => {
        await tx`
          SELECT media_private.assert_domain_writer_epoch(
            ${ctx.projectId}, ${ctx.boundaryId ?? boundaryId},
            ${ctx.callerImpl ?? callerImpl}, ${ctx.expectedEpoch}
          )
        `;
        return { allowed: true };
      });
    },

    async registerAsset(ctx, params) {
      const {
        requestId,
        assetId,
        assetRole,
        bucketId,
        objectPath,
        sha256,
        mimeType,
        byteSize,
        exifNormalized = false,
        width = null,
        height = null,
        durationSeconds = null,
        metadata = {},
      } = params;
      if (!ALLOWED_ASSET_ROLES.includes(assetRole)) {
        throw makeError('invalid_asset_role', `Unsupported asset_role "${assetRole}"`, 400);
      }
      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.register_asset/1',
        payload: { assetId, assetRole, bucketId, objectPath, sha256, mimeType, byteSize, exifNormalized, width, height, durationSeconds, metadata },
        aggregateId: assetId,
      }, async (tx) => {
        const [existing] = await tx`
          SELECT asset_id, asset_role, sha256
          FROM media_private.assets
          WHERE asset_id = ${assetId}
        `;
        if (existing) {
          if (existing.asset_role === 'CleanOriginal' || assetRole === 'CleanOriginal') {
            throw makeError(
              'clean_original_immutable',
              `CleanOriginal asset "${assetId}" is immutable and cannot be overwritten`,
              409,
            );
          }
          throw makeError('asset_already_exists', `Asset "${assetId}" already exists`, 409);
        }

        const [row] = await tx`
          INSERT INTO media_private.assets (
            asset_id, project_id, owner_auth_id, asset_role, bucket_id,
            object_path, sha256, mime_type, byte_size, exif_normalized,
            width, height, duration_seconds, metadata
          ) VALUES (
            ${assetId},
            ${ctx.projectId},
            ${ctx.ownerAuthId}::uuid,
            ${assetRole},
            ${bucketId},
            ${objectPath},
            ${sha256},
            ${mimeType},
            ${Number(byteSize)},
            ${Boolean(exifNormalized)},
            ${width},
            ${height},
            ${durationSeconds},
            ${tx.json(metadata)}
          )
          RETURNING *
        `;
        return { result: row, aggregateId: assetId };
      });
    },

    async getAsset(ctx, assetId) {
      assertValidCtx(ctx);
      return withMediaRoleTx(sql, ctx, async (tx) => {
        const [row] = await tx`
          SELECT * FROM media_private.assets
          WHERE project_id = ${ctx.projectId} AND asset_id = ${assetId}
        `;
        return row ?? null;
      });
    },

    /**
     * Inserts or updates a shot packet needed as FK parent for jobs when testing/preparing.
     */
    async putShotPacket(ctx, params) {
      const {
        requestId,
        shotPacketId,
        outputWorkspaceId,
        shotId,
        presentationPlanRevision = 1,
        method = 'storyboard_guided',
        tpSpan = ['tp_0001', 'tp_0002'],
        derivedDurationSeconds = 4,
        timingMode = 'native_audio',
        styleDigest,
        orderedSlots = [],
        compiledPromptText,
        dependencyDigest,
      } = params;
      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.put_shot_packet/1',
        payload: { shotPacketId, shotId, presentationPlanRevision, dependencyDigest },
        aggregateId: shotPacketId,
      }, async (tx) => {
        const [row] = await tx`
          INSERT INTO media_private.shot_packets (
            shot_packet_id, project_id, owner_auth_id, output_workspace_id,
            shot_id, presentation_plan_revision, method, tp_span,
            derived_duration_seconds, timing_mode, style_digest,
            ordered_slots, compiled_prompt_text, dependency_digest
          ) VALUES (
            ${shotPacketId},
            ${ctx.projectId},
            ${ctx.ownerAuthId}::uuid,
            ${outputWorkspaceId},
            ${shotId},
            ${Number(presentationPlanRevision)},
            ${method},
            ${tpSpan},
            ${Number(derivedDurationSeconds)},
            ${timingMode},
            ${styleDigest},
            ${tx.json(orderedSlots)},
            ${compiledPromptText},
            ${dependencyDigest}
          )
          ON CONFLICT (shot_packet_id) DO UPDATE SET
            derived_duration_seconds = EXCLUDED.derived_duration_seconds,
            compiled_prompt_text = EXCLUDED.compiled_prompt_text,
            dependency_digest = EXCLUDED.dependency_digest
          RETURNING *
        `;
        return { result: row, aggregateId: shotPacketId };
      });
    },

    /**
     * Enqueues a 100% BYO Higgsfield-only media job plus initial RetryEpisode.
     * Requires a connected masked BYO Higgsfield handle from `AccountSelectionPort`.
     */
    async createJob(ctx, params) {
      const {
        requestId,
        jobId,
        modelId,
        kind,
        medium,
        shotPacketId = null,
        inputFingerprint,
        provider = 'higgsfield',
        skipAccountCheck = false,
        preparedCommand = null,
      } = params;

      const modelCheck = validateModelSelection({ provider, modelId, kind });
      if (!modelCheck.valid) {
        throw makeError(modelCheck.code, modelCheck.detail, 400);
      }

      const maskedConnection = skipAccountCheck
        ? null
        : await resolveMaskedHiggsfieldAccount(accountSelectionPort, ctx);

      if (shotPacketId) {
        const contractCheck = validateContract('media.prepared_job/1', {
          contract: 'media.prepared_job/1',
          jobId,
          projectId: ctx.projectId,
          provider: 'higgsfield',
          modelId,
          shotPacketId,
          requestDigestSha256: inputFingerprint,
        });
        if (!contractCheck.valid) {
          throw makeError('invalid_prepared_job', 'Prepared job contract validation failed', 400, contractCheck.errors);
        }
      }

      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.create_job/1',
        payload: { jobId, provider: 'higgsfield', modelId, medium, shotPacketId, inputFingerprint, preparedCommand },
        aggregateId: jobId,
      }, async (tx) => {
        const [job] = await tx`
          INSERT INTO media_private.jobs (
            job_id, project_id, owner_auth_id, provider, model_id,
            medium, shot_packet_id, input_fingerprint, status, prepared_command
          ) VALUES (
            ${jobId},
            ${ctx.projectId},
            ${ctx.ownerAuthId}::uuid,
            'higgsfield',
            ${modelId},
            ${medium},
            ${shotPacketId},
            ${inputFingerprint},
            'queued',
            ${preparedCommand === null ? null : tx.json(preparedCommand)}
          )
          RETURNING *
        `;

        const episodeId = crypto.randomUUID();
        const [episode] = await tx`
          INSERT INTO media_private.retry_episodes (
            episode_id, project_id, owner_auth_id, job_id,
            attempt_count, max_retries, status, last_reason
          ) VALUES (
            ${episodeId}::uuid,
            ${ctx.projectId},
            ${ctx.ownerAuthId}::uuid,
            ${jobId},
            0,
            2,
            'active',
            NULL
          )
          RETURNING *
        `;

        return {
          result: {
            job,
            retryEpisode: episode,
            byoConnection: maskedConnection,
          },
          aggregateId: jobId,
        };
      });
    },

    /**
     * Claims the next attempt lease for a queued/retrying job.
     * Single-winner concurrency guard: rejects if an active unexpired lease or active in-flight attempt exists.
     */
    async claimJobAttempt(ctx, {
      requestId,
      jobId,
      attemptId = crypto.randomUUID(),
      leaseToken = crypto.randomUUID(),
      leaseTtlMs = 30_000,
    }) {
      const currentNow = now();
      const leaseExpiresAt = new Date(currentNow.getTime() + Number(leaseTtlMs)).toISOString();

      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.claim_job_attempt/1',
        payload: { jobId, attemptId, leaseToken },
        aggregateId: jobId,
      }, async (tx) => {
        const [job] = await tx`
          SELECT * FROM media_private.jobs
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
          FOR UPDATE
        `;
        if (!job) {
          throw makeError('job_not_found', `Job "${jobId}" not found`, 404);
        }

        const [activeAttempt] = await tx`
          SELECT attempt_id, status, lease_expires_at
          FROM media_private.job_attempts
          WHERE project_id = ${ctx.projectId}
            AND job_id = ${jobId}
            AND (
              status IN ('submitted', 'dispatching', 'dispatch_uncertain')
              OR (status = 'claimed' AND lease_expires_at > now())
            )
          LIMIT 1
        `;
        if (activeAttempt) {
          throw makeError(
            'attempt_lease_conflict',
            `Job "${jobId}" already has active attempt ${activeAttempt.attempt_id} (${activeAttempt.status})`,
            409,
          );
        }
        if (!['queued', 'retry_queued', 'running'].includes(job.status)) {
          throw makeError('job_not_claimable', `Job "${jobId}" status is "${job.status}"`, 409);
        }

        const [attempt] = await tx`
          INSERT INTO media_private.job_attempts (
            attempt_id, project_id, owner_auth_id, job_id,
            lease_token, lease_expires_at, status
          ) VALUES (
            ${attemptId}::uuid,
            ${ctx.projectId},
            ${ctx.ownerAuthId}::uuid,
            ${jobId},
            ${leaseToken}::uuid,
            ${leaseExpiresAt}::timestamptz,
            'claimed'
          )
          RETURNING *
        `;

        await tx`
          UPDATE media_private.jobs
          SET status = 'running', updated_at = now()
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
        `;

        return { result: attempt, aggregateId: jobId };
      });
    },

    /**
     * Linearizes effect permit lifecycle in Postgres (`media_private.domain_effect_permits`).
     */
    async issueEffectPermit(ctx, {
      requestId,
      jobId,
      attemptId,
      dispatcherGen = 1,
      permitId = crypto.randomUUID(),
    }) {
      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.issue_effect_permit/1',
        payload: { permitId, jobId, attemptId, dispatcherGen },
        aggregateId: jobId,
      }, async (tx) => {
        const [permit] = await tx`
          INSERT INTO media_private.domain_effect_permits (
            permit_id, project_id, owner_auth_id, boundary_id,
            job_id, attempt_id, owner_epoch, dispatcher_gen, request_id, status
          ) VALUES (
            ${permitId}::uuid,
            ${ctx.projectId},
            ${ctx.ownerAuthId}::uuid,
            ${ctx.boundaryId ?? boundaryId},
            ${jobId},
            ${attemptId}::uuid,
            ${Number(ctx.expectedEpoch ?? 1)},
            ${Number(dispatcherGen)},
            ${requestId},
            'issued'
          )
          RETURNING *
        `;
        return { result: permit, aggregateId: jobId };
      });
    },

    async transitionEffectPermit(ctx, {
      requestId,
      permitId,
      nextStatus,
    }) {
      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.transition_effect_permit/1',
        payload: { permitId, nextStatus },
        aggregateId: permitId,
      }, async (tx) => {
        const [permit] = await tx`
          UPDATE media_private.domain_effect_permits
          SET status = ${nextStatus}, updated_at = now()
          WHERE project_id = ${ctx.projectId} AND permit_id = ${permitId}::uuid
          RETURNING *
        `;
        if (!permit) {
          throw makeError('permit_not_found', `Effect permit "${permitId}" not found`, 404);
        }
        return { result: permit, aggregateId: permit.job_id };
      });
    },

    async markAttemptSubmitted(ctx, {
      requestId,
      jobId,
      attemptId,
      leaseToken,
      providerJobId,
    }) {
      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.mark_attempt_submitted/1',
        payload: { jobId, attemptId, providerJobId },
        aggregateId: jobId,
      }, async (tx) => {
        const [attempt] = await tx`
          UPDATE media_private.job_attempts
          SET status = 'submitted',
              provider_job_id = ${providerJobId},
              needs_check_at = NULL,
              uncertainty_reason = NULL,
              updated_at = now()
          WHERE project_id = ${ctx.projectId}
            AND job_id = ${jobId}
            AND attempt_id = ${attemptId}::uuid
            AND (${leaseToken ?? null}::uuid IS NULL OR lease_token = ${leaseToken ?? null}::uuid)
          RETURNING *
        `;
        if (!attempt) {
          throw makeError('attempt_lease_invalid', 'Attempt not found or lease token mismatch', 409);
        }
        await tx`
          UPDATE media_private.jobs
          SET status = 'submitted', updated_at = now()
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
        `;
        return { result: attempt, aggregateId: jobId };
      });
    },

    /**
     * Persists `needs_check_at` and `uncertainty_reason` on `media_private.job_attempts`
     * so crash/restart reconciliation never loses ambiguous dispatch or >15m stalled polling state.
     */
    async markAttemptNeedsCheck(ctx, {
      requestId,
      jobId,
      attemptId,
      uncertaintyReason,
      needsCheckAt = now().toISOString(),
      status = 'dispatch_uncertain',
      providerJobId = null,
    }) {
      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.mark_attempt_needs_check/1',
        payload: { jobId, attemptId, uncertaintyReason, needsCheckAt, status, providerJobId },
        aggregateId: jobId,
      }, async (tx) => {
        const [attempt] = await tx`
          UPDATE media_private.job_attempts
          SET status = ${status},
              needs_check_at = ${needsCheckAt}::timestamptz,
              uncertainty_reason = ${uncertaintyReason},
              provider_job_id = COALESCE(${providerJobId}, provider_job_id),
              updated_at = now()
          WHERE project_id = ${ctx.projectId}
            AND job_id = ${jobId}
            AND attempt_id = ${attemptId}::uuid
          RETURNING *
        `;
        if (!attempt) {
          throw makeError('attempt_not_found', `Attempt "${attemptId}" not found`, 404);
        }
        await tx`
          UPDATE media_private.jobs
          SET status = ${status === 'dispatch_uncertain' ? 'dispatch_uncertain' : 'submitted'},
              updated_at = now()
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
        `;
        return { result: attempt, aggregateId: jobId };
      });
    },

    /**
     * Marks an attempt & job collected; if Story Atom linking is deferred (`linkedToStory = false`),
     * marks job `collected_unlinked` and leaves an undelivered `media.asset_collected_unlinked` outbox event.
     */
    async markAttemptCollected(ctx, {
      requestId,
      jobId,
      attemptId,
      assetId,
      assetSha256,
      linkedToStory = false,
      linkTarget = null,
    }) {
      const nextJobStatus = linkedToStory ? 'completed' : 'collected_unlinked';
      const eventType = linkedToStory ? 'media.asset_linked' : 'media.asset_collected_unlinked';
      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.mark_attempt_collected/1',
        payload: { jobId, attemptId, assetId, assetSha256, linkedToStory, linkTarget },
        aggregateId: jobId,
        eventType,
      }, async (tx) => {
        const [attempt] = await tx`
          UPDATE media_private.job_attempts
          SET status = 'completed',
              needs_check_at = NULL,
              uncertainty_reason = NULL,
              updated_at = now()
          WHERE project_id = ${ctx.projectId}
            AND job_id = ${jobId}
            AND attempt_id = ${attemptId}::uuid
          RETURNING *
        `;
        if (!attempt) {
          throw makeError('attempt_not_found', `Attempt "${attemptId}" not found`, 404);
        }

        const [job] = await tx`
          UPDATE media_private.jobs
          SET status = ${nextJobStatus}, updated_at = now()
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
          RETURNING *
        `;

        await tx`
          UPDATE media_private.retry_episodes
          SET status = 'succeeded', updated_at = now()
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId} AND status = 'active'
        `;

        return {
          result: {
            job,
            attempt,
            assetId,
            assetSha256,
            linkedToStory,
          },
          outboxDetail: {
            jobId,
            attemptId,
            assetId,
            assetSha256,
            linkedToStory,
            linkTarget,
          },
          aggregateId: jobId,
        };
      });
    },

    /**
     * Records an attempt failure and advances the cumulative `RetryEpisode` on the same pinned model.
     * Enforces 1 initial + 2 max retries (`attempt_count <= 2`); beyond 2 retries transitions to `gave_up`.
     */
    async recordAttemptFailure(ctx, {
      requestId,
      jobId,
      attemptId,
      reason,
      retryable = true,
      providerJobId = null,
    }) {
      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.record_attempt_failure/1',
        payload: { jobId, attemptId, reason, retryable, ...(providerJobId ? { providerJobId } : {}) },
        aggregateId: jobId,
      }, async (tx) => {
        const [job] = await tx`
          SELECT * FROM media_private.jobs
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
          FOR UPDATE
        `;
        if (!job) {
          throw makeError('job_not_found', `Job "${jobId}" not found`, 404);
        }

        const [attempt] = await tx`
          UPDATE media_private.job_attempts
          SET status = 'failed',
              provider_job_id = COALESCE(${providerJobId}, provider_job_id),
              uncertainty_reason = ${reason},
              updated_at = now()
          WHERE project_id = ${ctx.projectId}
            AND job_id = ${jobId}
            AND attempt_id = ${attemptId}::uuid
          RETURNING *
        `;
        if (!attempt) {
          throw makeError('attempt_not_found', `Attempt "${attemptId}" not found`, 404);
        }

        const [episode] = await tx`
          SELECT * FROM media_private.retry_episodes
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
          ORDER BY created_at DESC
          LIMIT 1
          FOR UPDATE
        `;
        if (!episode) {
          throw makeError('retry_episode_missing', `RetryEpisode missing for job "${jobId}"`, 500);
        }

        const canRetry = retryable && episode.attempt_count < episode.max_retries;
        let updatedEpisode;
        let nextJobStatus;

        if (canRetry) {
          const nextCount = episode.attempt_count + 1;
          [updatedEpisode] = await tx`
            UPDATE media_private.retry_episodes
            SET attempt_count = ${nextCount},
                status = 'active',
                last_reason = ${reason},
                updated_at = now()
            WHERE project_id = ${ctx.projectId} AND episode_id = ${episode.episode_id}::uuid
            RETURNING *
          `;
          nextJobStatus = 'retry_queued';
        } else {
          [updatedEpisode] = await tx`
            UPDATE media_private.retry_episodes
            SET status = 'gave_up',
                last_reason = ${reason},
                updated_at = now()
            WHERE project_id = ${ctx.projectId} AND episode_id = ${episode.episode_id}::uuid
            RETURNING *
          `;
          nextJobStatus = 'gave_up';
        }

        const [updatedJob] = await tx`
          UPDATE media_private.jobs
          SET status = ${nextJobStatus}, updated_at = now()
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
          RETURNING *
        `;

        let shotPacket = null;
        if (updatedJob.shot_packet_id) {
          const [sp] = await tx`
            SELECT * FROM media_private.shot_packets
            WHERE project_id = ${ctx.projectId} AND shot_packet_id = ${updatedJob.shot_packet_id}
          `;
          shotPacket = sp ?? null;
        }
        const attempts = await tx`
          SELECT attempt_id, status, provider_job_id, needs_check_at, uncertainty_reason, created_at
          FROM media_private.job_attempts
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
          ORDER BY created_at ASC
        `;

        const retryDto = {
          contract: 'media.retry_episode/1',
          episodeId: updatedEpisode.episode_id,
          jobId,
          pinnedModelId: updatedJob.model_id,
          initialAttemptCount: 1,
          retriesUsed: updatedEpisode.attempt_count,
          maxRetries: 2,
          autoModelFallback: false,
          terminalState: updatedEpisode.status,
        };
        const retryCheck = validateContract('media.retry_episode/1', retryDto);
        if (!retryCheck.valid) {
          throw makeError('invalid_retry_episode', 'RetryEpisode contract invariant violated', 500, retryCheck.errors);
        }

        const shotMaterials = nextJobStatus === 'gave_up'
          ? {
              jobId,
              modelId: updatedJob.model_id,
              shotPacketId: updatedJob.shot_packet_id,
              compiledPromptText: shotPacket?.compiled_prompt_text ?? null,
              orderedSlots: shotPacket?.ordered_slots ?? [],
              inputFingerprint: updatedJob.input_fingerprint,
              attempts,
              lastReason: reason,
            }
          : null;

        return {
          result: {
            job: updatedJob,
            attempt,
            retryEpisode: retryDto,
            shotMaterials,
          },
          aggregateId: jobId,
        };
      });
    },

    /**
     * Marks a `collected_unlinked` job completed and records outbox delivery in one transaction.
     */
    async markOutboxLinkDelivered(ctx, {
      requestId,
      eventId,
      jobId,
    }) {
      return runFencedCommand(ctx, {
        requestId,
        operation: 'media.mark_outbox_link_delivered/1',
        payload: { eventId, jobId },
        aggregateId: jobId,
      }, async (tx) => {
        const [ev] = await tx`
          UPDATE media_private.domain_outbox
          SET delivered_at = now()
          WHERE project_id = ${ctx.projectId}
            AND event_id = ${eventId}::uuid
            AND delivered_at IS NULL
          RETURNING *
        `;
        if (jobId) {
          await tx`
            UPDATE media_private.jobs
            SET status = 'completed', updated_at = now()
            WHERE project_id = ${ctx.projectId} AND job_id = ${jobId} AND status = 'collected_unlinked'
          `;
        }
        return {
          result: { delivered: Boolean(ev), eventId, jobId },
          aggregateId: jobId ?? eventId,
        };
      });
    },

    /**
     * Records an incoming cross-domain event in `media_private.domain_inbox`
     * with duplicate replay vs. conflicting-digest quarantine (`T16`).
     */
    async recordInboxEvent(ctx, { producerDomain, eventId, payload }) {
      assertValidCtx(ctx);
      const payloadDigest = computeRequestDigest({
        operation: `${producerDomain}.inbox`,
        contractVersion: '1',
        payload,
      });

      return withMediaRoleTx(sql, ctx, async (tx) => {
        const [existing] = await tx`
          SELECT producer_domain, event_id, payload_digest, status, applied_at
          FROM media_private.domain_inbox
          WHERE producer_domain = ${producerDomain} AND event_id = ${eventId}::uuid
        `;
        if (existing) {
          if (existing.payload_digest === payloadDigest) {
            return { outcome: 'duplicate_replayed', row: existing };
          }
          const [quarantined] = await tx`
            UPDATE media_private.domain_inbox
            SET status = 'quarantined_conflict'
            WHERE producer_domain = ${producerDomain} AND event_id = ${eventId}::uuid
            RETURNING *
          `;
          return { outcome: 'quarantined_conflict', row: quarantined };
        }

        const [inserted] = await tx`
          INSERT INTO media_private.domain_inbox (
            producer_domain, event_id, project_id, owner_auth_id, payload_digest, status
          ) VALUES (
            ${producerDomain},
            ${eventId}::uuid,
            ${ctx.projectId},
            ${ctx.ownerAuthId}::uuid,
            ${payloadDigest},
            'applied'
          )
          RETURNING *
        `;
        return { outcome: 'applied', row: inserted };
      });
    },

    async scanQueue(ctx, { limit = 25 } = {}) {
      assertValidCtx(ctx);
      return withMediaRoleTx(sql, ctx, async (tx) => {
        const activeAttempts = await tx`
          SELECT j.job_id, j.model_id, j.medium, j.shot_packet_id, j.input_fingerprint,
                 j.status AS job_status,
                 a.attempt_id, a.provider_job_id, a.status AS attempt_status,
                 a.needs_check_at, a.uncertainty_reason, a.lease_token, a.lease_expires_at,
                 a.created_at AS attempt_created_at
          FROM media_private.jobs j
          JOIN media_private.job_attempts a
            ON a.job_id = j.job_id AND a.project_id = j.project_id
          WHERE j.project_id = ${ctx.projectId}
            AND j.prepared_command IS NULL
            AND a.status IN ('claimed', 'dispatching', 'submitted', 'dispatch_uncertain')
          ORDER BY a.created_at ASC
          LIMIT ${Number(limit)}
        `;

        const queuedJobs = await tx`
          SELECT j.*
          FROM media_private.jobs j
          WHERE j.project_id = ${ctx.projectId}
            AND j.prepared_command IS NULL
            AND j.status IN ('queued', 'retry_queued')
          ORDER BY j.created_at ASC
          LIMIT ${Number(limit)}
        `;

        const pendingUnlinkedOutbox = await tx`
          SELECT event_id, aggregate_id, payload, payload_digest
          FROM media_private.domain_outbox
          WHERE project_id = ${ctx.projectId}
            AND delivered_at IS NULL
            AND payload->>'eventType' = 'media.asset_collected_unlinked'
          ORDER BY aggregate_rev ASC, event_id ASC
          LIMIT ${Number(limit)}
        `;

        return { activeAttempts, queuedJobs, pendingUnlinkedOutbox };
      });
    },

    async freezeExecutionPacket(ctx, { requestId, packetId, packet, manifest, styleDigest, metadata = {} }) {
      const checked = validateContract('media.shot_packet/1', packet);
      if (!checked.valid || packet.projectId !== ctx.projectId) throw makeError('invalid_shot_packet', 'A valid owner-bound packet is required', 422);
      return runFencedCommand(ctx, { requestId, operation: 'media.freeze_execution_packet/1', payload: { packetId, packet, manifest, styleDigest, metadata }, aggregateId: packetId }, async tx => {
        const [row] = await tx`
          INSERT INTO media_private.shot_packets (shot_packet_id,project_id,owner_auth_id,output_workspace_id,shot_id,presentation_plan_revision,method,tp_span,derived_duration_seconds,timing_mode,style_digest,ordered_slots,compiled_prompt_text,dependency_digest,dispatch_manifest,packet_metadata)
          VALUES (${packetId},${ctx.projectId},${ctx.ownerAuthId}::uuid,${packet.outputWorkspaceId},${packet.shotId},${packet.presentationPlanRevision},${packet.method},${packet.tpSpan},${packet.duration_seconds},${packet.timeAnchorMode === 'opus_context' ? 'native_audio' : 'audio_driven'},${styleDigest},${tx.json(packet.orderedSlots)},${packet.compiledPromptText},${packet.dependencyDigest},${tx.json(manifest)},${tx.json(metadata)})
          RETURNING *`;
        return { result: row, aggregateId: packetId };
      });
    },

    async getExecutionPacket(ctx, packetId) {
      assertValidCtx(ctx);
      return withMediaRoleTx(sql, ctx, async tx => {
        const [row] = await tx`SELECT * FROM media_private.shot_packets WHERE project_id=${ctx.projectId} AND shot_packet_id=${packetId}`;
        return row ?? null;
      });
    },

    async putExecutionCommand(ctx, { requestId, jobId, command }) {
      return runFencedCommand(ctx, { requestId, operation: 'media.put_execution_command/1', payload: { jobId, command }, aggregateId: jobId }, async tx => {
        const [row] = await tx`UPDATE media_private.jobs SET prepared_command=${tx.json(command)}, updated_at=now()
          WHERE project_id=${ctx.projectId} AND job_id=${jobId} AND prepared_command IS NULL RETURNING *`;
        if (!row) throw makeError('execution_command_immutable', 'Execution command already exists or job is unavailable', 409);
        return { result: row, aggregateId: jobId };
      });
    },

    async recordExecutionIntent(ctx, { requestId, jobId, attemptId, leaseToken, preparedRequest, materialized, providerRequestId, connectionProvider }) {
      return runFencedCommand(ctx, { requestId, operation: 'media.record_execution_intent/1', payload: { jobId, attemptId, preparedRequest, materialized, providerRequestId, connectionProvider }, aggregateId: jobId }, async tx => {
        await tx`SELECT job_id FROM media_private.jobs WHERE project_id=${ctx.projectId} AND job_id=${jobId} FOR UPDATE`;
        const [row] = await tx`UPDATE media_private.job_attempts SET prepared_request=${tx.json({preparedRequest,materialized})},provider_request_id=${providerRequestId},connection_provider=${connectionProvider},status='dispatch_uncertain',needs_check_at=now(),uncertainty_reason='intent_persisted_before_send',updated_at=now()
          WHERE project_id=${ctx.projectId} AND job_id=${jobId} AND attempt_id=${attemptId}::uuid AND lease_token=${leaseToken}::uuid AND status='claimed' AND lease_expires_at>now() RETURNING *`;
        if (!row) throw makeError('attempt_lease_invalid', 'Prepared attempt no longer owns an unexpired lease', 409);
        await tx`UPDATE media_private.jobs SET status='needs_check',updated_at=now() WHERE project_id=${ctx.projectId} AND job_id=${jobId}`;
        return { result: row, aggregateId: jobId };
      });
    },

    async recordExecutionBlocked(ctx, { requestId, jobId, attemptId, reason }) {
      return runFencedCommand(ctx, { requestId, operation: 'media.record_execution_blocked/1', payload: { jobId, attemptId, reason }, aggregateId: jobId }, async tx => {
        await tx`SELECT job_id FROM media_private.jobs WHERE project_id=${ctx.projectId} AND job_id=${jobId} FOR UPDATE`;
        const [latest]=await tx`SELECT attempt_id FROM media_private.job_attempts WHERE project_id=${ctx.projectId} AND job_id=${jobId} ORDER BY created_at DESC LIMIT 1`;
        if(latest?.attempt_id!==attemptId)throw makeError('stale_execution_attempt', 'An older preparation cannot block a newer lease', 409);
        const [row] = await tx`UPDATE media_private.job_attempts SET status='blocked',uncertainty_reason=${reason},needs_check_at=NULL,updated_at=now() WHERE project_id=${ctx.projectId} AND job_id=${jobId} AND attempt_id=${attemptId}::uuid RETURNING *`;
        if (!row) throw makeError('attempt_not_found', 'Attempt unavailable', 404);
        await tx`UPDATE media_private.jobs SET status='blocked',updated_at=now() WHERE project_id=${ctx.projectId} AND job_id=${jobId}`;
        return { result: row, aggregateId: jobId };
      });
    },

    async requeueUnsentExecution(ctx, { requestId, jobId, attemptId }) {
      return runFencedCommand(ctx, { requestId, operation: 'media.requeue_unsent_execution/1', payload: { jobId, attemptId }, aggregateId: jobId }, async tx => {
        const [job] = await tx`SELECT * FROM media_private.jobs WHERE project_id=${ctx.projectId} AND job_id=${jobId} FOR UPDATE`;
        const [attempt] = await tx`SELECT * FROM media_private.job_attempts WHERE project_id=${ctx.projectId} AND job_id=${jobId} AND attempt_id=${attemptId}::uuid`;
        // A blocked preparation/rejection without provider identity or output is
        // a known no-send result. Uncertain or accepted attempts never enter it.
        if(job?.status!=='blocked'||attempt?.status!=='blocked'||attempt.provider_job_id||attempt.output_asset_id)throw makeError('retry_requires_known_unsent', 'Only a known unsent blocked attempt can be requeued', 409);
        const [updated]=await tx`UPDATE media_private.jobs SET status='queued',updated_at=now() WHERE project_id=${ctx.projectId} AND job_id=${jobId} RETURNING *`;
        return {result:updated,aggregateId:jobId};
      });
    },

    async recordExecutionOutput(ctx, { requestId, jobId, attemptId, assetId, permitId = null }) {
      return runFencedCommand(ctx, { requestId, operation: 'media.record_execution_output/1', payload: { jobId, attemptId, assetId, permitId }, aggregateId: jobId }, async tx => {
        const [row] = await tx`UPDATE media_private.job_attempts SET output_asset_id=${assetId},prepared_request=coalesce(prepared_request,'{}'::jsonb)||${tx.json({permitId})} WHERE project_id=${ctx.projectId} AND job_id=${jobId} AND attempt_id=${attemptId}::uuid RETURNING *`;
        if (!row) throw makeError('attempt_not_found', 'Attempt unavailable', 404);
        return { result: row, aggregateId: jobId };
      });
    },

    async saveExecutionReceipt(ctx, { requestId, jobId, attemptId, receipt }) {
      const safe = { status: receipt.status, providerJobId: receipt.providerJobId ?? null, permitId: receipt.permitId ?? null, code: receipt.code ?? receipt.uncertaintyReason ?? null };
      return runFencedCommand(ctx, { requestId, operation: 'media.save_execution_receipt/1', payload: { jobId, attemptId, receipt: safe }, aggregateId: jobId }, async tx => {
        const [row] = await tx`UPDATE media_private.job_attempts SET prepared_request=coalesce(prepared_request,'{}'::jsonb)||${tx.json({submissionReceipt:safe})} WHERE project_id=${ctx.projectId} AND job_id=${jobId} AND attempt_id=${attemptId}::uuid RETURNING *`;
        if (!row) throw makeError('attempt_not_found', 'Attempt unavailable', 404);
        return { result: row, aggregateId: jobId };
      });
    },

    async getJobState(ctx, jobId) {
      assertValidCtx(ctx);
      return withMediaRoleTx(sql, ctx, async (tx) => {
        const [job] = await tx`
          SELECT * FROM media_private.jobs
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
        `;
        if (!job) return null;
        const attempts = await tx`
          SELECT * FROM media_private.job_attempts
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
          ORDER BY created_at ASC
        `;
        const [retryEpisode] = await tx`
          SELECT * FROM media_private.retry_episodes
          WHERE project_id = ${ctx.projectId} AND job_id = ${jobId}
          ORDER BY created_at DESC
          LIMIT 1
        `;
        return { job, attempts, retryEpisode: retryEpisode ?? null };
      });
    },
  };
}
