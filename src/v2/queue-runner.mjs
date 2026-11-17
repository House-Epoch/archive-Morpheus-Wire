import crypto from 'node:crypto';
import { resolveModelForKind, validateModelSelection } from '@morpheus/contracts';
import { reserveQualificationCredits } from '@morpheus/runtime/policy';
import { SHADOW_BUCKET, sha256Hex } from './asset-store.mjs';

export const DEFAULT_NEEDS_CHECK_THRESHOLD_MS = 15 * 60 * 1000;

function makeError(code, message, status = 400) {
  const err = new Error(message || code);
  err.code = code;
  err.status = status;
  return err;
}

function inferKindForModel(modelId) {
  for (const kind of ['image', 'video', 'tts']) {
    const spec = resolveModelForKind(kind);
    if (spec.modelId === modelId) return kind;
  }
  const check = validateModelSelection({ provider: 'higgsfield', modelId });
  if (!check.valid) throw makeError(check.code, check.detail, 400);
  return check.spec.kind;
}

/**
 * Wraps `@morpheus/runtime/policy`'s `reserveQualificationCredits` for `runtime_private.test_credit_guard`
 * so `morpheus-media` delegates cross-domain qualification credit enforcement cleanly.
 */
export function createRuntimeTestCreditGuard(sql) {
  if (!sql) {
    throw makeError('sql_required', 'Postgres sql client is required for runtime test credit guard', 500);
  }
  return {
    async reserveCredits({ guardId, projectId, ownerAuthId, credits }) {
      return reserveQualificationCredits(sql, {
        guardId,
        projectId,
        ownerAuthId,
        requestedCredits: credits,
      });
    },
  };
}

/**
 * Split dispatch/collect queue runner for `morpheus-media` v2.
 * Separates `allowNewDispatch` from `allowReconcileAndCollect` (`S-07`, `N05`).
 *
 * @param {{
 *   store: ReturnType<import('./media-store.mjs').createMediaStore>,
 *   assetStore: ReturnType<import('./asset-store.mjs').createAssetStore>,
 *   provider: ReturnType<import('./higgsfield-port.mjs').createHiggsfieldProviderPort>,
 *   storyLinkPort?: { linkMediaAsset: (args: Record<string, unknown>) => Promise<unknown>, isAvailable?: () => Promise<boolean> | boolean },
 *   testCreditGuard?: { reserveCredits: (args: { guardId: string, projectId: string, ownerAuthId: string, credits: number }) => Promise<{ allowed: boolean, code?: string | null, reason?: string }> } | null,
 *   needsCheckThresholdMs?: number,
 *   isShadowMode?: boolean,
 *   now?: () => Date,
 *   log?: (ev: Record<string, unknown>) => void,
 * }} deps
 */
export function createQueueRunner({
  store,
  assetStore,
  provider,
  storyLinkPort = null,
  testCreditGuard = null,
  needsCheckThresholdMs = DEFAULT_NEEDS_CHECK_THRESHOLD_MS,
  isShadowMode = false,
  now = () => new Date(),
  log = () => {},
}) {
  if (!store || !assetStore || !provider) {
    throw makeError('queue_runner_deps_missing', 'store, assetStore, and provider are required', 500);
  }

  let busy = false;
  let timer = null;

  async function tryLinkToStory(linkInput) {
    if (!storyLinkPort || typeof storyLinkPort.linkMediaAsset !== 'function') {
      return { linked: true, skippedPort: true };
    }
    if (typeof storyLinkPort.isAvailable === 'function') {
      const ok = await storyLinkPort.isAvailable();
      if (!ok) return { linked: false, reason: 'story_atom_unavailable' };
    }
    try {
      await storyLinkPort.linkMediaAsset(linkInput);
      return { linked: true };
    } catch (err) {
      return { linked: false, reason: err?.code ?? err?.message ?? 'story_atom_link_failed' };
    }
  }

  async function ingestAndCollect(ctx, attempt, pollResult, summary) {
    const firstOutput = pollResult.outputs?.[0];
    if (!firstOutput?.url) {
      throw makeError('provider_output_missing', `Completed job "${attempt.job_id}" returned zero outputs`, 502);
    }

    const downloaded = await provider.downloadOutput({ url: firstOutput.url });
    const computedSha = sha256Hex(downloaded.bytes);
    if (firstOutput.sha256 && firstOutput.sha256 !== computedSha) {
      throw makeError('provider_output_sha256_mismatch', 'Downloaded output SHA-256 mismatched provider receipt', 422);
    }

    const bucket = isShadowMode ? SHADOW_BUCKET : 'morpheus-assets';
    const assetRole = isShadowMode ? 'ShadowArtifact' : 'DeliveryDerivative';
    const assetId = `ast_${attempt.job_id}_${attempt.attempt_id.slice(0, 8)}`;
    const ext = downloaded.mimeType === 'video/mp4'
      ? 'mp4'
      : downloaded.mimeType === 'audio/mpeg'
        ? 'mp3'
        : 'png';
    const objectPath = `${ctx.projectId}/jobs/${attempt.job_id}/${attempt.attempt_id}.${ext}`;

    await assetStore.putObject({
      bucket,
      objectPath,
      bytes: downloaded.bytes,
      mimeType: downloaded.mimeType,
      assetRole,
      expectedSha256: computedSha,
      isShadowMode,
    });

    const assetReceipt = await assetStore.verifyAndLink({
      assetId,
      projectId: ctx.projectId,
      bucket,
      objectPath,
      expectedSha256: computedSha,
      mimeType: downloaded.mimeType,
      isShadowMode,
    });

    await store.registerAsset(ctx, {
      requestId: `reg_asset_${attempt.attempt_id}`,
      assetId,
      assetRole,
      bucketId: bucket,
      objectPath,
      sha256: assetReceipt.sha256,
      mimeType: assetReceipt.mimeType,
      byteSize: assetReceipt.byteLength,
    });

    const linkTarget = {
      projectId: ctx.projectId,
      jobId: attempt.job_id,
      shotPacketId: attempt.shot_packet_id ?? null,
      assetId,
      bucket,
      objectPath,
      sha256: assetReceipt.sha256,
      mimeType: assetReceipt.mimeType,
    };
    const linkResult = await tryLinkToStory(linkTarget);

    await store.markAttemptCollected(ctx, {
      requestId: `collect_${attempt.attempt_id}`,
      jobId: attempt.job_id,
      attemptId: attempt.attempt_id,
      assetId,
      assetSha256: assetReceipt.sha256,
      linkedToStory: linkResult.linked,
      linkTarget,
    });

    if (linkResult.linked) {
      summary.collected++;
    } else {
      summary.collectedUnlinked++;
      log({
        event: 'media_collected_unlinked',
        jobId: attempt.job_id,
        assetId,
        reason: linkResult.reason,
      });
    }
  }

  async function reconcileAttempt(ctx, attempt, connection, summary, reqSuffix) {
    const submitRequestId = `submit_${attempt.attempt_id}`;
    const poll = await provider.pollJob({
      ownerAuthId: ctx.ownerAuthId,
      connection,
      providerJobId: attempt.provider_job_id,
      requestId: submitRequestId,
    });

    if (attempt.attempt_status === 'dispatch_uncertain') {
      if (poll.status === 'not_found') {
        const failRes = await store.recordAttemptFailure(ctx, {
          requestId: `reconcile_not_found_${attempt.attempt_id}_${reqSuffix}`,
          jobId: attempt.job_id,
          attemptId: attempt.attempt_id,
          reason: 'uncertain_dispatch_not_found',
          retryable: true,
        });
        summary.reconciledUncertain++;
        if (failRes.result.job.status === 'gave_up') {
          summary.gaveUpJobs.push(failRes.result.shotMaterials);
        }
        return;
      }

      if (poll.status === 'queued' || poll.status === 'in_progress' || poll.status === 'submitted') {
        if (poll.providerJobId) {
          await store.markAttemptSubmitted(ctx, {
            requestId: `reconcile_adopt_${attempt.attempt_id}`,
            jobId: attempt.job_id,
            attemptId: attempt.attempt_id,
            leaseToken: attempt.lease_token,
            providerJobId: poll.providerJobId,
          });
          summary.reconciledUncertain++;
        }
        return;
      }

      if (poll.status === 'completed') {
        if (poll.providerJobId && !attempt.provider_job_id) {
          await store.markAttemptSubmitted(ctx, {
            requestId: `reconcile_adopt_${attempt.attempt_id}`,
            jobId: attempt.job_id,
            attemptId: attempt.attempt_id,
            leaseToken: attempt.lease_token,
            providerJobId: poll.providerJobId,
          });
        }
        await ingestAndCollect(ctx, attempt, poll, summary);
        summary.reconciledUncertain++;
        return;
      }

      if (poll.status === 'failed' || poll.status === 'canceled' || poll.status === 'cancelled' || poll.status === 'nsfw') {
        const failRes = await store.recordAttemptFailure(ctx, {
          requestId: `reconcile_fail_${attempt.attempt_id}_${reqSuffix}`,
          jobId: attempt.job_id,
          attemptId: attempt.attempt_id,
          reason: poll.failureReason || `provider_${poll.status}`,
          retryable: poll.status !== 'nsfw',
        });
        summary.reconciledUncertain++;
        if (failRes.result.job.status === 'gave_up') {
          summary.gaveUpJobs.push(failRes.result.shotMaterials);
        }
        return;
      }

      // Still unknown: ensure needs_check_at remains persisted
      if (!attempt.needs_check_at) {
        await store.markAttemptNeedsCheck(ctx, {
          requestId: `reconcile_keep_uncertain_${attempt.attempt_id}_${reqSuffix}`,
          jobId: attempt.job_id,
          attemptId: attempt.attempt_id,
          uncertaintyReason: attempt.uncertainty_reason || 'provider_status_unknown',
          needsCheckAt: now().toISOString(),
          status: 'dispatch_uncertain',
        });
        summary.needsCheckFlagged++;
      }
      return;
    }

    // Active submitted attempt polling
    if (poll.status === 'completed') {
      await ingestAndCollect(ctx, attempt, poll, summary);
      return;
    }

    if (poll.status === 'failed' || poll.status === 'canceled' || poll.status === 'cancelled' || poll.status === 'nsfw') {
      const failRes = await store.recordAttemptFailure(ctx, {
        requestId: `poll_fail_${attempt.attempt_id}`,
        jobId: attempt.job_id,
        attemptId: attempt.attempt_id,
        reason: poll.failureReason || `provider_${poll.status}`,
        retryable: poll.status !== 'nsfw',
      });
      summary.failed++;
      if (failRes.result.job.status === 'gave_up') {
        summary.gaveUpJobs.push(failRes.result.shotMaterials);
      }
      return;
    }

    // Still in progress or unknown -> check >15m needs_check_at threshold
    const createdAtMs = new Date(attempt.attempt_created_at).getTime();
    const ageMs = now().getTime() - createdAtMs;
    if (ageMs >= needsCheckThresholdMs && !attempt.needs_check_at) {
      await store.markAttemptNeedsCheck(ctx, {
        requestId: `needs_check_${attempt.attempt_id}`,
        jobId: attempt.job_id,
        attemptId: attempt.attempt_id,
        uncertaintyReason: 'exceeded_15m_polling_threshold',
        needsCheckAt: now().toISOString(),
        status: 'submitted',
      });
      summary.needsCheckFlagged++;
    }
  }

  async function flushPendingOutboxLinks(ctx, pendingOutbox, summary) {
    for (const ev of pendingOutbox) {
      const linkTarget = ev.payload?.linkTarget ?? {
        projectId: ctx.projectId,
        jobId: ev.payload?.jobId,
        assetId: ev.payload?.assetId,
        sha256: ev.payload?.assetSha256,
      };
      const linkRes = await tryLinkToStory(linkTarget);
      if (linkRes.linked) {
        await store.markOutboxLinkDelivered(ctx, {
          requestId: `flush_outbox_${ev.event_id}`,
          eventId: ev.event_id,
          jobId: ev.payload?.jobId ?? ev.aggregate_id,
        });
        summary.linksRecovered++;
      } else {
        summary.linksStillPending++;
      }
    }
  }

  async function dispatchQueuedJob(ctx, job, opts, summary, reqSuffix) {
    const {
      qualificationGuardId = null,
      creditCostPerJob = 1,
      resolveJobPayload = null,
    } = opts;

    if (qualificationGuardId) {
      if (!testCreditGuard || typeof testCreditGuard.reserveCredits !== 'function') {
        throw makeError(
          'test_credit_guard_port_missing',
          'testCreditGuard port is required when qualificationGuardId is configured',
          500,
        );
      }
      const guardRes = await testCreditGuard.reserveCredits({
        guardId: qualificationGuardId,
        projectId: ctx.projectId,
        ownerAuthId: ctx.ownerAuthId,
        credits: creditCostPerJob,
      });
      if (!guardRes.allowed) {
        summary.creditGuardBlocked++;
        summary.creditGuardReason = guardRes.code || guardRes.reason || 'test_credit_guard_exceeded';
        return { stopDispatching: true };
      }
    }

    const connection = await store.resolveSelectedHiggsfieldConnection(ctx);
    const attemptId = crypto.randomUUID();
    const claimRes = await store.claimJobAttempt(ctx, {
      requestId: `claim_${job.job_id}_${attemptId}`,
      jobId: job.job_id,
      attemptId,
    });
    const attempt = claimRes.result;

    const permitRes = await store.issueEffectPermit(ctx, {
      requestId: `permit_${attempt.attempt_id}`,
      jobId: job.job_id,
      attemptId: attempt.attempt_id,
    });
    const permitId = permitRes.result.permit_id;

    await store.transitionEffectPermit(ctx, {
      requestId: `permit_dispatching_${attempt.attempt_id}`,
      permitId,
      nextStatus: 'dispatching',
    });

    const kind = inferKindForModel(job.model_id);
    const payload = typeof resolveJobPayload === 'function'
      ? await resolveJobPayload(job)
      : { prompt: `Execute ${job.medium} job ${job.job_id}` };

    const submitRequestId = `submit_${attempt.attempt_id}`;
    const submitRes = await provider.submitJob({
      ownerAuthId: ctx.ownerAuthId,
      connection,
      requestId: submitRequestId,
      modelId: job.model_id,
      kind,
      payload,
    });

    if (submitRes.status === 'submitted') {
      await store.transitionEffectPermit(ctx, {
        requestId: `permit_submitted_${attempt.attempt_id}`,
        permitId,
        nextStatus: 'submitted',
      });
      await store.markAttemptSubmitted(ctx, {
        requestId: `mark_submitted_${attempt.attempt_id}`,
        jobId: job.job_id,
        attemptId: attempt.attempt_id,
        leaseToken: attempt.lease_token,
        providerJobId: submitRes.providerJobId,
      });
      summary.dispatched++;
      return { stopDispatching: false };
    }

    if (submitRes.status === 'dispatch_uncertain') {
      await store.transitionEffectPermit(ctx, {
        requestId: `permit_uncertain_${attempt.attempt_id}`,
        permitId,
        nextStatus: 'dispatch_uncertain',
      });
      await store.markAttemptNeedsCheck(ctx, {
        requestId: `mark_uncertain_${attempt.attempt_id}`,
        jobId: job.job_id,
        attemptId: attempt.attempt_id,
        uncertaintyReason: submitRes.uncertaintyReason,
        needsCheckAt: now().toISOString(),
        status: 'dispatch_uncertain',
      });
      summary.dispatchUncertain++;
      return { stopDispatching: false };
    }

    // auth_failed or rejected before execution
    await store.transitionEffectPermit(ctx, {
      requestId: `permit_revoked_${attempt.attempt_id}`,
      permitId,
      nextStatus: 'revoked_unsent',
    });
    const failRes = await store.recordAttemptFailure(ctx, {
      requestId: `submit_rejected_${attempt.attempt_id}_${reqSuffix}`,
      jobId: job.job_id,
      attemptId: attempt.attempt_id,
      reason: submitRes.code || 'provider_rejected',
      retryable: false,
    });
    summary.rejected++;
    if (failRes.result.job.status === 'gave_up') {
      summary.gaveUpJobs.push(failRes.result.shotMaterials);
    }
    return { stopDispatching: false };
  }

  /**
   * Executes one split-gate queue tick:
   * - `allowReconcileAndCollect` runs outbox link recovery + active/uncertain polling + collection.
   * - `allowNewDispatch` controls claiming and submitting queued jobs.
   */
  async function tick(ctx, opts = {}) {
    if (busy) return { skipped: 'busy' };
    busy = true;
    try {
      const {
        allowNewDispatch = true,
        allowReconcileAndCollect = true,
        limit = 25,
      } = opts;

      const summary = {
        dispatchAllowed: Boolean(allowNewDispatch),
        reconcileCollectAllowed: Boolean(allowReconcileAndCollect),
        collected: 0,
        collectedUnlinked: 0,
        linksRecovered: 0,
        linksStillPending: 0,
        reconciledUncertain: 0,
        needsCheckFlagged: 0,
        dispatched: 0,
        dispatchUncertain: 0,
        rejected: 0,
        failed: 0,
        blockedNewDispatches: 0,
        creditGuardBlocked: 0,
        creditGuardReason: null,
        gaveUpJobs: [],
      };

      const reqSuffix = crypto.randomUUID().slice(0, 8);
      const scan = await store.scanQueue(ctx, { limit });

      if (allowReconcileAndCollect) {
        if (scan.pendingUnlinkedOutbox.length > 0) {
          await flushPendingOutboxLinks(ctx, scan.pendingUnlinkedOutbox, summary);
        }

        if (scan.activeAttempts.length > 0) {
          const connection = await store.resolveSelectedHiggsfieldConnection(ctx);
          for (const attempt of scan.activeAttempts) {
            await reconcileAttempt(ctx, attempt, connection, summary, reqSuffix);
          }
        }
      }

      if (!allowNewDispatch) {
        summary.blockedNewDispatches = scan.queuedJobs.length;
        return summary;
      }

      for (const job of scan.queuedJobs) {
        const res = await dispatchQueuedJob(ctx, job, opts, summary, reqSuffix);
        if (res.stopDispatching) break;
      }

      return summary;
    } finally {
      busy = false;
    }
  }

  return {
    tick,
    start(ctx, opts = {}, intervalMs = 5000) {
      if (!timer) {
        timer = setInterval(() => {
          void tick(ctx, opts).catch((err) => log({ event: 'queue_tick_failed', code: err?.code ?? err?.message }));
        }, intervalMs);
        timer.unref?.();
      }
    },
    stop() {
      if (timer) {
        clearInterval(timer);
        timer = null;
      }
    },
  };
}
