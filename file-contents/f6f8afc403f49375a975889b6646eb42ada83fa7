import crypto from 'node:crypto';
import {
  computeRequestDigest,
  scanForForbiddenByoOrWalletFields,
  validateContract,
} from '@morpheus/contracts';
import {
  createSpanContext,
  sanitizeTelemetryPayload,
  redactSecretString,
} from '../observability/trace-and-report.mjs';
import {
  selectBoundedContext,
  assembleAgentWorkPacket,
} from '../context/index.mjs';
import {
  createHookRegistry,
  createHookDispatcher,
} from '../hooks/index.mjs';
import {
  withRuntimeTx,
  findOrClaimCommandReceiptInTx,
  saveCommandReceiptInTx,
  startRun,
  readRun,
  readRunEvents,
  evaluateRunCompletion,
  describeHostCapabilities,
  attachAgentSession,
  readAgentSession,
  prepareAgentTurn,
  reportAgentEvent,
  detachAgentSession,
  saveCheckpoint,
  handoffAgent,
  resumeRun,
  requestCancelRun,
} from '../application/runs/index.mjs';
import {
  setByoConnection,
  listByoConnections,
  verifyByoConnection,
  removeByoConnection,
} from './connections.mjs';
import {
  OPERATION_BY_NAME,
  getCatalog,
  getRuntimeCapabilities,
} from './catalog.mjs';
import {
  buildGuidedHarnessQueue,
  evaluateHarnessSubmission,
  synthesizeEngineMadeCards,
  extractIntakeScript,
  estimateVideoQualityTable,
  issueVideoQualityApproval,
  verifyVideoQualityGate,
  createApiSpendTracker,
  createV2ProjectStore,
  checkSpatialPrevisGrounding,
  buildDeliveryScorecard,
} from '../concierge/index.mjs';

function makeResult({
  requestId,
  outcome,
  requestDigestSha256 = null,
  revision = 0,
  data = null,
  error = null,
}) {
  const res = {
    contract: 'runtime.result/1',
    requestId,
    outcome,
    ...(requestDigestSha256 ? { requestDigestSha256 } : {}),
    revision,
    data: data !== null ? sanitizeTelemetryPayload(data) : null,
    error: error
      ? {
          code: String(error.code ?? 'runtime_error'),
          jsonPath: error.jsonPath ? String(error.jsonPath) : '$',
          message: redactSecretString(String(error.message ?? 'Error')),
          retryable: Boolean(error.retryable),
        }
      : null,
  };
  const scan = scanForForbiddenByoOrWalletFields(res.data);
  if (!scan.valid) {
    throw new Error(`Response failed BYO/wallet safety scan: ${JSON.stringify(scan.violations)}`);
  }
  const check = validateContract('runtime.result/1', res);
  if (!check.valid) {
    throw new Error(`Invalid runtime.result/1: ${JSON.stringify(check.errors)}`);
  }
  return res;
}

/**
 * Creates the ONE single command dispatcher powering HTTP, SDK, CLI, and MCP.
 */
export function createRuntimeDispatcher({
  sql = null,
  hookRegistry = createHookRegistry(),
  hookDispatcher = null,
  domainHandlers = {},
  adapters = {},
  v2Ports = {},
  projectStore = null,
  spendTracker = null,
  masterKey = null,
  skillsCatalog = [],
  onTelemetryEvent = null,
} = {}) {
  const hooks = hookDispatcher ?? createHookDispatcher({
    registry: hookRegistry,
    sql,
    onTelemetryEvent,
  });

  const memoryIdempotency = new Map();
  const memoryVault = sql ? null : new Map();
  const effectiveMasterKey = masterKey ?? (sql ? null : crypto.randomBytes(32));
  const activeProjectStore = projectStore ?? createV2ProjectStore();
  const activeSpendTracker = spendTracker ?? createApiSpendTracker();

  async function checkOrRecordIdempotency({
    operationSpec,
    authContext,
    command,
    requestDigestSha256,
    executeFn,
  }) {
    if (operationSpec.idempotencyScope === 'read_only') {
      const data = await executeFn();
      return { replayed: false, conflict: false, data };
    }

    const principalId = authContext.principalId ?? authContext.ownerAuthId;
    if (!sql) {
      const key = `${operationSpec.owner}:${principalId}:${command.projectId}:${command.requestId}`;
      const existing = memoryIdempotency.get(key);
      if (existing) {
        if (existing.requestDigestSha256 !== requestDigestSha256) {
          return { replayed: false, conflict: true };
        }
        return { replayed: true, conflict: false, data: existing.result };
      }
      const data = await executeFn();
      memoryIdempotency.set(key, { requestDigestSha256, result: data });
      return { replayed: false, conflict: false, data };
    }

    // For operations that already manage their own DB tx (or simple writes),
    // check command receipt first, run executeFn, then persist command receipt atomically where possible.
    const existingClaim = await withRuntimeTx(sql, authContext.ownerAuthId, (tx) =>
      findOrClaimCommandReceiptInTx(tx, {
        ownerNamespace: operationSpec.owner,
        principalId,
        projectId: command.projectId,
        ownerAuthId: authContext.ownerAuthId,
        requestId: command.requestId,
        requestDigestSha256,
      }),
    );

    if (existingClaim.status === 'conflict') {
      return { replayed: false, conflict: true };
    }
    if (existingClaim.status === 'replay') {
      return { replayed: true, conflict: false, data: existingClaim.existing.result };
    }

    const data = await executeFn();

    await withRuntimeTx(sql, authContext.ownerAuthId, (tx) =>
      saveCommandReceiptInTx(tx, {
        receiptId: existingClaim.receiptId,
        projectId: command.projectId,
        ownerAuthId: authContext.ownerAuthId,
        operation: command.operation,
        requestId: command.requestId,
        requestDigestSha256,
        result: data,
      }),
    );

    return { replayed: false, conflict: false, data };
  }

  async function executeOperation(command, authContext, spanContext) {
    const { operation, projectId, requestId, payload } = command;
    const ownerAuthId = authContext.ownerAuthId;
    const principalId = authContext.principalId ?? ownerAuthId;
    const activeAdapters = { ...adapters, ...(authContext.adapters ?? {}) };

    switch (operation) {
      case 'runtime.capabilities':
        return { outcome: 'applied', data: getRuntimeCapabilities() };

      case 'catalog.list':
        return {
          outcome: 'applied',
          data: {
            kind: payload.kind ?? 'tools',
            items: getCatalog(payload.kind ?? 'tools', { hookRegistry, skillsCatalog }),
          },
        };

      case 'connections.set': {
        const dto = await setByoConnection({
          sql,
          memoryVault,
          ownerAuthId,
          provider: payload.provider,
          authMode: payload.authMode ?? payload.auth_mode ?? null,
          plaintextSecret: payload.plaintextSecret ?? payload.plaintext_secret ?? null,
          cliCommandRef: payload.cliCommandRef ?? payload.cli_command_ref ?? null,
          masterKey: payload.masterKey ?? effectiveMasterKey,
          keyVersion: payload.keyVersion ?? 1,
        });
        return { outcome: 'applied', data: dto };
      }

      case 'connections.list': {
        const list = await listByoConnections({ sql, memoryVault, ownerAuthId });
        return { outcome: 'applied', data: { connections: list } };
      }

      case 'connections.verify': {
        const verified = await verifyByoConnection({
          sql,
          memoryVault,
          ownerAuthId,
          provider: payload.provider,
          masterKey: payload.masterKey ?? effectiveMasterKey,
          verifyProbeFn: activeAdapters.verifyProbeFn ?? null,
        });
        return {
          outcome: verified.verified ? 'applied' : 'blocked',
          data: verified,
          ...(verified.verified
            ? {}
            : { error: { code: 'connection_verification_failed', message: verified.error ?? 'Invalid connection' } }),
        };
      }

      case 'connections.remove': {
        const removed = await removeByoConnection({
          sql,
          memoryVault,
          ownerAuthId,
          provider: payload.provider,
        });
        return { outcome: 'applied', data: removed };
      }

      case 'context.select': {
        const selection = selectBoundedContext({
          projectId,
          readRevision: payload.readRevision ?? 1,
          items: payload.items ?? [],
          requiredItemIds: payload.requiredItemIds ?? [],
          budget: payload.budget ?? {},
          pageSize: payload.pageSize ?? 10,
        });
        return { outcome: 'prepared', data: selection };
      }

      case 'context.assemble': {
        const assembled = assembleAgentWorkPacket({
          projectId,
          runId: payload.runId ?? `run_${crypto.randomUUID()}`,
          role: payload.role ?? 'worker',
          objective: payload.objective ?? 'Morpheus context assembly',
          requestedTools: payload.requestedTools ?? null,
          allowedToolsOverride: payload.allowedToolsOverride ?? null,
          allowedWriteFacets: payload.allowedWriteFacets ?? [],
          skillBindings: payload.skillBindings ?? [],
          skillStatuses: payload.skillStatuses ?? {},
          isExistingRun: Boolean(payload.isExistingRun),
          requiredContract: payload.requiredContract ?? null,
          contextItems: payload.contextItems ?? [],
          requiredContextIds: payload.requiredContextIds ?? [],
          readRevision: payload.readRevision ?? 1,
          budget: payload.budget ?? {},
          acceptedReceiptRefs: payload.acceptedReceiptRefs ?? [],
          checkpointId: payload.checkpointId ?? null,
          pendingUncertainEffects: payload.pendingUncertainEffects ?? [],
          nextActionCandidates: payload.nextActionCandidates ?? [],
        });
        return assembled.ok
          ? { outcome: 'prepared', data: assembled }
          : { outcome: 'blocked', data: null, error: { code: assembled.code, message: assembled.code } };
      }

      case 'agent.describeHost':
        return { outcome: 'applied', data: describeHostCapabilities(payload) };

      case 'agent.attachSession': {
        const attached = await attachAgentSession({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          sessionId: payload.sessionId,
          agentName: payload.agentName ?? 'agent',
          provider: payload.provider ?? 'external',
          hostGeneration: payload.hostGeneration ?? 1,
          requestedMode: payload.requestedMode ?? 'external',
          hostCapabilities: payload.hostCapabilities ?? null,
          requireResume: Boolean(payload.requireResume),
          spanContext,
        });
        return attached.ok
          ? { outcome: 'applied', data: attached.session }
          : {
              outcome: 'blocked',
              data: { fallbackPath: attached.fallbackPath },
              error: { code: attached.code, message: `Session attach blocked: ${attached.code}` },
            };
      }

      case 'agent.readSession': {
        const session = await readAgentSession({
          sql,
          projectId,
          ownerAuthId,
          sessionId: payload.sessionId,
        });
        return session
          ? { outcome: 'applied', data: session }
          : { outcome: 'blocked', data: null, error: { code: 'session_not_found', message: 'Session not found' } };
      }

      case 'agent.prepareTurn': {
        const turn = await prepareAgentTurn({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          sessionId: payload.sessionId ?? null,
          expectedGeneration: payload.expectedGeneration,
          role: payload.role,
          objective: payload.objective,
          requestedTools: payload.requestedTools ?? null,
          allowedToolsOverride: payload.allowedToolsOverride ?? null,
          allowedWriteFacets: payload.allowedWriteFacets ?? [],
          skillBindings: payload.skillBindings ?? [],
          skillStatuses: payload.skillStatuses ?? {},
          isExistingRun: Boolean(payload.isExistingRun),
          requiredContract: payload.requiredContract ?? null,
          contextItems: payload.contextItems ?? [],
          requiredContextIds: payload.requiredContextIds ?? [],
          readRevision: payload.readRevision ?? 1,
          currentRevisions: payload.currentRevisions ?? null,
          budget: payload.budget ?? {},
          acceptedReceiptRefs: payload.acceptedReceiptRefs ?? [],
          checkpointId: payload.checkpointId ?? null,
          pendingUncertainEffects: payload.pendingUncertainEffects ?? [],
          nextActionCandidates: payload.nextActionCandidates ?? [],
          pinnedSnapshot: payload.pinnedSnapshot ?? null,
          liveSnapshot: payload.liveSnapshot ?? null,
          policyContext: payload.policyContext ?? null,
          spanContext,
        });
        return turn.ok
          ? { outcome: 'prepared', data: turn }
          : { outcome: 'blocked', data: null, error: { code: turn.code, message: `prepareTurn blocked: ${turn.code}` } };
      }

      case 'agent.reportEvent': {
        const ev = await reportAgentEvent({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          sessionId: payload.sessionId,
          kind: payload.kind,
          detail: payload.detail ?? {},
          spanContext,
        });
        return { outcome: 'applied', data: ev };
      }

      case 'agent.checkpoint': {
        const chk = await saveCheckpoint({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          principalId,
          requestId,
          runId: payload.runId,
          stepId: payload.stepId,
          sessionId: payload.sessionId ?? null,
          expectedGeneration: payload.expectedGeneration ?? null,
          checkpointId: payload.checkpointId,
          acceptedReceiptRefs: payload.acceptedReceiptRefs ?? [],
          remainingAttempts: payload.remainingAttempts ?? 2,
          nextActionCandidates: payload.nextActionCandidates ?? [],
          readSet: payload.readSet ?? [],
          pendingUncertainEffects: payload.pendingUncertainEffects ?? [],
          notes: payload.notes ?? '',
          spanContext,
        });
        return chk.ok
          ? { outcome: chk.outcome, data: chk }
          : { outcome: chk.outcome ?? 'blocked', data: chk, error: { code: chk.code, message: chk.code } };
      }

      case 'agent.handoff': {
        const hf = await handoffAgent({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          principalId,
          runId: payload.runId,
          stepId: payload.stepId,
          fromSessionId: payload.fromSessionId,
          toSessionId: payload.toSessionId,
          fromAgent: payload.fromAgent ?? 'worker-a',
          toAgent: payload.toAgent ?? 'worker-b',
          toRole: payload.toRole ?? 'worker',
          toProvider: payload.toProvider ?? 'external',
          expectedFromGeneration: payload.expectedFromGeneration,
          checkpointId: payload.checkpointId ?? null,
          objective: payload.objective ?? 'Continue run step',
          acceptedReceiptRefs: payload.acceptedReceiptRefs ?? [],
          remainingAttempts: payload.remainingAttempts ?? 2,
          nextActionCandidates: payload.nextActionCandidates ?? [],
          readSet: payload.readSet ?? [],
          currentRevisions: payload.currentRevisions ?? null,
          skillBindings: payload.skillBindings ?? [],
          skillStatuses: payload.skillStatuses ?? {},
          contextItems: payload.contextItems ?? [],
          requiredContextIds: payload.requiredContextIds ?? [],
          readRevision: payload.readRevision ?? 1,
          budget: payload.budget ?? {},
          requestedTools: payload.requestedTools ?? null,
          allowedWriteFacets: payload.allowedWriteFacets ?? [],
          pendingUncertainEffects: payload.pendingUncertainEffects ?? [],
          pinnedSnapshot: payload.pinnedSnapshot ?? null,
          liveSnapshot: payload.liveSnapshot ?? null,
          policyContext: payload.policyContext ?? null,
          reconcileFn: activeAdapters.reconcileFn ?? activeAdapters.reconcileEffectFn ?? null,
          spanContext,
        });
        return hf.ok
          ? { outcome: 'applied', data: hf }
          : { outcome: hf.outcome ?? 'blocked', data: hf, error: { code: hf.code, message: hf.code } };
      }

      case 'agent.detachSession': {
        const det = await detachAgentSession({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          sessionId: payload.sessionId,
          ownedTempHandles: payload.ownedTempHandles ?? [],
          spanContext,
        });
        return det.ok
          ? { outcome: 'applied', data: det.session }
          : { outcome: 'blocked', data: null, error: { code: det.code, message: det.code } };
      }

      case 'run.start': {
        const started = await startRun({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          objective: payload.objective,
          mode: payload.mode ?? 'offline',
          policySnapshotId: payload.policySnapshotId ?? null,
          policyFlags: payload.policyFlags,
          steps: payload.steps ?? [],
          spanContext,
        });
        return { outcome: 'applied', data: started };
      }

      case 'run.read': {
        const runData = await readRun({
          sql,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          objective: payload.objective ?? 'Morpheus execution run',
        });
        return runData
          ? { outcome: 'applied', data: runData }
          : { outcome: 'blocked', data: null, error: { code: 'run_not_found', message: 'Run not found in project scope' } };
      }

      case 'run.readEvents': {
        const events = await readRunEvents({
          sql,
          projectId,
          ownerAuthId,
          runId: payload.runId ?? null,
          after: payload.after ?? 0,
          limit: payload.limit ?? 50,
          telemetryEvents: payload.telemetryEvents ?? [],
        });
        return { outcome: 'applied', data: events };
      }

      case 'run.resume': {
        const resumed = await resumeRun({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          role: payload.role ?? 'worker',
          objective: payload.objective ?? null,
          uncertainEffects: payload.uncertainEffects ?? [],
          reconcileEffectFn: activeAdapters.reconcileEffectFn ?? null,
          skillBindings: payload.skillBindings ?? [],
          skillStatuses: payload.skillStatuses ?? {},
          currentRevisions: payload.currentRevisions ?? null,
          contextItems: payload.contextItems ?? [],
          requiredContextIds: payload.requiredContextIds ?? [],
          readRevision: payload.readRevision ?? 1,
          budget: payload.budget ?? {},
          pinnedSnapshot: payload.pinnedSnapshot ?? null,
          policyContext: payload.policyContext ?? null,
          spanContext,
        });
        return resumed.ok
          ? { outcome: 'applied', data: resumed }
          : { outcome: resumed.outcome ?? 'blocked', data: resumed, error: { code: resumed.code, message: resumed.code } };
      }

      case 'run.requestCancel': {
        const cancelled = await requestCancelRun({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          reason: payload.reason ?? 'user_requested',
          hostStopFn: activeAdapters.hostStopFn ?? null,
          domainCancelFn: activeAdapters.domainCancelFn ?? null,
          inFlightJobs: payload.inFlightJobs ?? [],
          ownedTempHandles: payload.ownedTempHandles ?? [],
          cleanupFn: activeAdapters.cleanupFn ?? null,
          spanContext,
        });
        return cancelled.ok
          ? { outcome: cancelled.outcome, data: cancelled }
          : { outcome: cancelled.outcome ?? 'blocked', data: cancelled, error: { code: cancelled.code, message: cancelled.code } };
      }

      case 'run.evaluateCompletion': {
        const evaluated = await evaluateRunCompletion({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          requiredReceipts: payload.requiredReceipts ?? [],
          spanContext,
        });
        return evaluated.ok
          ? { outcome: 'applied', data: evaluated }
          : {
              outcome: 'blocked',
              data: evaluated,
              error: { code: evaluated.code ?? 'run_incomplete', message: `Run status is ${evaluated.status}` },
            };
      }

      case 'hooks.list':
        return { outcome: 'applied', data: { hooks: hooks.listDefinitions() } };

      case 'hooks.readReceipt': {
        const receipt = await hooks.readReceipt({
          projectId,
          ownerAuthId,
          receiptId: payload.receiptId,
        });
        return receipt
          ? { outcome: 'applied', data: receipt }
          : { outcome: 'blocked', data: null, error: { code: 'hook_receipt_not_found', message: 'Receipt not found' } };
      }

      case 'diagnostics.explain':
        return {
          outcome: 'applied',
          data: {
            projectId,
            traceId: spanContext.traceId,
            spanId: spanContext.spanId,
            detail: sanitizeTelemetryPayload(payload),
          },
        };

      default: {
        const handler = domainHandlers[operation];
        if (typeof handler === 'function') {
          const domainOut = await handler(command, authContext, { spanContext, hookDispatcher: hooks });
          return {
            outcome: domainOut?.outcome ?? 'applied',
            data: domainOut?.data ?? domainOut,
            error: domainOut?.error ?? null,
            revision: domainOut?.revision ?? 0,
          };
        }

        const activePorts = { ...v2Ports, ...(authContext.v2Ports ?? {}) };
        const state = activeProjectStore.getProject(projectId);

        switch (operation) {
          case 'concierge.guidedQueue': {
            const mergedState = {
              ...state,
              ...(payload.projectState && typeof payload.projectState === 'object' ? payload.projectState : {}),
              projectId,
            };
            return { outcome: 'applied', data: buildGuidedHarnessQueue(mergedState) };
          }

          case 'concierge.harnessSubmit': {
            const evalRes = evaluateHarnessSubmission(state, payload);
            if (!evalRes.ok) {
              if (evalRes.status === 'pending') {
                const next = {
                  ...state,
                  pendingSubmissions: [...(state.pendingSubmissions ?? []), evalRes],
                };
                activeProjectStore.saveProject(projectId, next);
                return { outcome: 'applied', data: evalRes };
              }
              return {
                outcome: 'blocked',
                data: evalRes,
                error: { code: evalRes.code ?? 'harness_submission_refused', message: evalRes.message ?? 'Harness submission refused' },
              };
            }
            return { outcome: 'applied', data: evalRes };
          }

          case 'concierge.synthesizeCards': {
            const synthesized = typeof activePorts.story?.synthesizeCards === 'function'
              ? await activePorts.story.synthesizeCards({ projectId, state, payload })
              : synthesizeEngineMadeCards({ ...state, ...(payload.medium ? { medium: payload.medium } : {}) });
            activeProjectStore.saveProject(projectId, {
              ...state,
              medium: payload.medium ?? state.medium,
              cards: synthesized.cards,
              inverse_links: synthesized.inverse_links,
            });
            return { outcome: 'applied', data: synthesized };
          }

          case 'concierge.intakeScript': {
            const extracted = await extractIntakeScript({
              ...payload,
              docxExtractor: activePorts.docxExtractor ?? activeAdapters.docxExtractor ?? null,
              pdfExtractor: activePorts.pdfExtractor ?? activeAdapters.pdfExtractor ?? null,
            });
            let portResult = null;
            if (typeof activePorts.story?.onIntake === 'function') {
              portResult = await activePorts.story.onIntake({ projectId, extracted, payload, state });
            }
            const nextSources = [...(state.sources ?? []), {
              sourceId: `src_${extracted.sha256.slice(0, 12)}`,
              fileName: extracted.fileName,
              format: extracted.format,
              sha256: extracted.sha256,
              wordCount: extracted.wordCount,
              estimatedTimePoints: extracted.estimatedTimePoints,
              text: extracted.text,
              ingestedAt: new Date().toISOString(),
            }];
            activeProjectStore.saveProject(projectId, {
              ...state,
              ...(portResult && typeof portResult === 'object' ? portResult : {}),
              sources: nextSources,
            });
            return { outcome: 'applied', data: { ...extracted, sourceCount: nextSources.length, ...(portResult ? { portResult } : {}) } };
          }

          case 'story.comprehend': {
            if (typeof activePorts.story?.comprehend === 'function') {
              const out = await activePorts.story.comprehend({ projectId, payload, state, spendTracker: activeSpendTracker });
              if (out?.nextState) {
                activeProjectStore.saveProject(projectId, { ...state, ...out.nextState, comprehended: true });
              } else {
                activeProjectStore.saveProject(projectId, {
                  ...state,
                  comprehended: true,
                  lexicon: out?.lexicon ?? state.lexicon,
                  timePoints: out?.timePoints ?? state.timePoints,
                  scenes: out?.scenes ?? state.scenes,
                  progressions: out?.progressions ?? state.progressions,
                });
              }
              return { outcome: 'applied', data: out };
            }
            const sourceText = payload.text ?? state.sources?.[state.sources.length - 1]?.text ?? '';
            const sentences = String(sourceText).split(/(?<=[.!?])\s+|\n+/).map((s) => s.trim()).filter(Boolean);
            const tps = (sentences.length > 0 ? sentences : ['Opening beat']).slice(0, 24).map((line, i) => ({
              tp_id: `tp_${String(i + 1).padStart(4, '0')}`,
              ordinal: i + 1,
              source_text: line,
              duration_seconds: Math.max(2, Math.min(12, Math.round(line.split(/\s+/).length / 3) || 4)),
              duration_source: 'model_estimate',
              timeAnchorMode: 'opus_context',
              action_summary: line,
            }));
            const lexicon = Array.isArray(payload.lexicon) && payload.lexicon.length > 0
              ? payload.lexicon
              : state.lexicon.length > 0
                ? state.lexicon
                : [
                    { entity_id: 'ent_01J00000000000000000000001', canonical_name: 'protagonist', entity_class: 'character' },
                    { entity_id: 'ent_01J00000000000000000000002', canonical_name: 'main_setting', entity_class: 'location' },
                  ];
            const scenes = state.scenes.length > 0
              ? state.scenes
              : [{ sceneId: 'scene_01', title: 'Scene 1', location: lexicon.find((e) => e.entity_class === 'location')?.canonical_name ?? 'main_setting', tpIds: tps.map((t) => t.tp_id) }];
            activeProjectStore.saveProject(projectId, {
              ...state,
              comprehended: true,
              lexicon,
              timePoints: tps,
              scenes,
            });
            return { outcome: 'applied', data: { projectId, comprehended: true, lexicon, timePoints: tps, scenes } };
          }

          case 'story.patchTimePoint': {
            if (typeof activePorts.story?.patchTimePoint === 'function') {
              const out = await activePorts.story.patchTimePoint({ projectId, payload, state });
              return { outcome: 'applied', data: out };
            }
            const tpId = payload.tpId ?? payload.tp_id;
            const patch = payload.patch ?? payload;
            const existingTps = Array.isArray(state.timePoints) ? state.timePoints : [];
            const idx = existingTps.findIndex((t) => t.tp_id === tpId);
            const updatedTp = {
              ...(idx >= 0 ? existingTps[idx] : { tp_id: tpId, ordinal: existingTps.length + 1 }),
              ...(patch.duration_seconds !== undefined ? { duration_seconds: Number(patch.duration_seconds) } : {}),
              ...(patch.duration_source !== undefined ? { duration_source: patch.duration_source } : {}),
              ...(patch.timeAnchorMode !== undefined ? { timeAnchorMode: patch.timeAnchorMode } : {}),
              ...(patch.audio_anchor_asset_id !== undefined ? { audio_anchor_asset_id: patch.audio_anchor_asset_id } : {}),
            };
            const nextTps = idx >= 0
              ? existingTps.map((t, i) => (i === idx ? updatedTp : t))
              : [...existingTps, updatedTp];
            activeProjectStore.saveProject(projectId, { ...state, timePoints: nextTps });
            return { outcome: 'applied', data: { projectId, timePoint: updatedTp, timePoints: nextTps } };
          }

          case 'story.patchCard': {
            if (typeof activePorts.story?.patchCard === 'function') {
              const out = await activePorts.story.patchCard({ projectId, payload, state });
              return { outcome: 'applied', data: out };
            }
            const cardId = payload.card_id ?? payload.cardId ?? payload.name;
            const nextCards = (state.cards ?? []).map((c) =>
              c.card_id === cardId || c.name === cardId ? { ...c, ...(payload.patch ?? payload) } : c,
            );
            activeProjectStore.saveProject(projectId, { ...state, cards: nextCards });
            return { outcome: 'applied', data: { projectId, cards: nextCards } };
          }

          case 'spatial.buildPrevis':
          case 'spatial.patchScene':
          case 'spatial.checkScene':
          case 'spatial.renderCapture': {
            const methodMap = {
              'spatial.buildPrevis': 'buildPrevis',
              'spatial.patchScene': 'patchScene',
              'spatial.checkScene': 'checkScene',
              'spatial.renderCapture': 'renderCapture',
            };
            const fn = activePorts.spatial?.[methodMap[operation]];
            if (typeof fn !== 'function') {
              return {
                outcome: 'blocked',
                data: null,
                error: { code: 'spatial_port_not_configured', message: `SpatialLang adapter port (${methodMap[operation]}) is not configured` },
              };
            }
            const out = await fn({ projectId, payload, state });
            const nextSpatial = {
              ...(state.spatial ?? {}),
              ...(out?.worldBundle ? { worldBundle: out.worldBundle } : {}),
              ...(out?.checkReport ? { checkReport: out.checkReport } : {}),
              ...(out?.locationGrid ? { locationGrid: out.locationGrid } : {}),
              ...(out?.blockingStills ? { blockingStills: out.blockingStills } : {}),
              ...(out?.previsMp4s ? { previsMp4s: out.previsMp4s } : {}),
              ...(out?.mediaAssets ? { mediaAssets: { ...(state.spatial?.mediaAssets ?? {}), ...out.mediaAssets } } : {}),
            };
            activeProjectStore.saveProject(projectId, { ...state, spatial: nextSpatial });
            return { outcome: 'applied', data: out };
          }

          case 'references.prepare':
          case 'references.restamp':
          case 'references.validateOrthogonality':
          case 'references.applyPatch': {
            if (operation === 'references.prepare' && typeof activePorts.media?.prepareReferences === 'function') {
              const out = await activePorts.media.prepareReferences({ projectId, payload, state });
              activeProjectStore.saveProject(projectId, {
                ...state,
                styleSheet: out?.styleSheet ?? state.styleSheet,
                references: out?.references ?? state.references,
              });
              return { outcome: 'applied', data: out };
            }
            if (operation === 'references.restamp' && typeof activePorts.media?.restampReference === 'function') {
              const out = await activePorts.media.restampReference({ projectId, payload, state });
              return { outcome: 'applied', data: out };
            }
            if (operation === 'references.validateOrthogonality' && typeof activePorts.skills?.validateOrthogonality === 'function') {
              const out = await activePorts.skills.validateOrthogonality({ projectId, payload, state });
              activeProjectStore.saveProject(projectId, {
                ...state,
                conflictAlerts: out?.alerts ?? state.conflictAlerts,
              });
              return { outcome: 'applied', data: out };
            }
            if (operation === 'references.applyPatch' && typeof (activePorts.skills?.applyPatch ?? activePorts.story?.applyPatch) === 'function') {
              const fn = activePorts.skills?.applyPatch ?? activePorts.story?.applyPatch;
              const out = await fn({ projectId, payload, state });
              return { outcome: 'applied', data: out };
            }
            return {
              outcome: 'blocked',
              data: null,
              error: { code: 'domain_port_not_configured', message: `Domain port for "${operation}" is not configured` },
            };
          }

          case 'concierge.videoQualityEstimate': {
            const ledger = activeSpendTracker.getLedgerSummary({ projectId });
            const shotDurations = Array.isArray(payload.shotDurations)
              ? payload.shotDurations
              : (state.timePoints ?? []).map((t) => Number(t.duration_seconds || 4));
            const table = estimateVideoQualityTable({
              projectId,
              durationSeconds: payload.durationSeconds ?? null,
              shotDurations,
              modelId: payload.modelId ?? 'seedance_2_5',
              usdPerCredit: payload.usdPerCredit ?? 0.05,
              remainingUsd: ledger.remaining_usd,
            });
            return { outcome: 'applied', data: table };
          }

          case 'concierge.videoQualityApprove': {
            const shotDurations = (state.timePoints ?? []).map((t) => Number(t.duration_seconds || 4));
            const summed = shotDurations.reduce((a, b) => a + b, 0);
            const durationSeconds = Number(payload.durationSeconds ?? (summed > 0 ? summed : 8));
            const approval = issueVideoQualityApproval({
              projectId,
              resolution: payload.resolution,
              durationSeconds,
              ownerAuthId,
              usdPerCredit: payload.usdPerCredit ?? 0.05,
            });
            const budgetCheck = activeSpendTracker.checkBudget({
              estimatedUsd: approval.estimated_usd,
              projectId,
            });
            if (!budgetCheck.allowed) {
              return {
                outcome: 'blocked',
                data: budgetCheck,
                error: { code: 'budget_cap_exceeded', message: budgetCheck.message },
              };
            }
            activeProjectStore.saveProject(projectId, { ...state, videoQualityGate: approval });
            return { outcome: 'applied', data: approval };
          }

          case 'concierge.spendStatus':
            return { outcome: 'applied', data: activeSpendTracker.getLedgerSummary({ projectId }) };

          case 'concierge.spendRecord': {
            try {
              const rec = activeSpendTracker.record({
                provider: payload.provider,
                model: payload.model ?? 'unknown',
                operation: payload.operation ?? 'api_call',
                usd: payload.usd ?? 0,
                projectId,
                requestId,
                keyHintLast4: payload.keyHintLast4 ?? null,
                metadata: payload.metadata ?? {},
              });
              return { outcome: 'applied', data: rec };
            } catch (err) {
              return {
                outcome: 'blocked',
                data: err?.detail ?? activeSpendTracker.getLedgerSummary({ projectId }),
                error: { code: err?.code ?? 'budget_cap_exceeded', message: err?.message ?? 'Spend cap exceeded' },
              };
            }
          }

          case 'media.compileShot': {
            const kind = String(payload.kind ?? payload.medium ?? state.medium ?? 'film_cut');
            if (kind !== 'comic_book') {
              const gate3d = checkSpatialPrevisGrounding(state);
              if (!gate3d.ok) {
                return {
                  outcome: 'blocked',
                  data: gate3d,
                  error: { code: gate3d.code, message: gate3d.message },
                };
              }
            }
            const compileFn = activePorts.media?.compileShot ?? activePorts.skills?.compilePrompt;
            if (typeof compileFn !== 'function') {
              return {
                outcome: 'blocked',
                data: null,
                error: { code: 'media_compile_port_not_configured', message: 'Media/skills compileShot port is not configured' },
              };
            }
            const compiled = await compileFn({ projectId, payload, state });
            activeProjectStore.saveProject(projectId, {
              ...state,
              production: {
                ...(state.production ?? {}),
                compiledShots: [...(state.production?.compiledShots ?? []), compiled],
              },
            });
            return { outcome: 'applied', data: compiled };
          }

          case 'media.prepareShot': {
            const kind = String(payload.kind ?? payload.medium ?? state.medium ?? 'film_cut');
            const isVideo = kind === 'clip' || kind === 'film_cut' || kind === 'trailer' || kind === 'music_video' || payload.mediaKind === 'video';
            const isStoryboard = kind === 'storyboard' || payload.mediaKind === 'storyboard';
            if (isVideo || isStoryboard) {
              const gate3d = checkSpatialPrevisGrounding(state);
              if (!gate3d.ok) {
                return {
                  outcome: 'blocked',
                  data: gate3d,
                  error: { code: gate3d.code, message: gate3d.message },
                };
              }
            }
            if (isVideo) {
              const gateCheck = verifyVideoQualityGate({
                projectId,
                resolution: payload.resolution ?? state.videoQualityGate?.resolution,
                durationSeconds: payload.durationSeconds ?? payload.duration_seconds,
                approvalToken: payload.approvalToken ?? payload.approval_token ?? state.videoQualityGate?.approval_token,
                storedApproval: state.videoQualityGate,
              });
              if (!gateCheck.ok) {
                return {
                  outcome: 'blocked',
                  data: gateCheck,
                  error: { code: gateCheck.code, message: gateCheck.message },
                };
              }
            }
            const estimatedUsd = Number(payload.estimatedUsd ?? payload.estimated_usd ?? 0);
            const budgetCheck = activeSpendTracker.checkBudget({ estimatedUsd, projectId });
            if (!budgetCheck.allowed) {
              return {
                outcome: 'blocked',
                data: budgetCheck,
                error: { code: 'budget_cap_exceeded', message: budgetCheck.message },
              };
            }
            const dispatchFn = activePorts.media?.dispatchGeneration ?? activePorts.media?.prepareShot;
            if (typeof dispatchFn !== 'function') {
              return {
                outcome: 'blocked',
                data: null,
                error: { code: 'media_dispatch_port_not_configured', message: 'Media dispatch port is not configured' },
              };
            }
            const dispatched = await dispatchFn({ projectId, payload, state, spendTracker: activeSpendTracker });
            return { outcome: 'applied', data: dispatched };
          }

          case 'media.comicBalloonPatch': {
            if (typeof activePorts.media?.applyComicBalloonPatch === 'function') {
              const out = await activePorts.media.applyComicBalloonPatch({ projectId, payload, state });
              return { outcome: 'applied', data: out };
            }
            const existingPatches = Array.isArray(state.production?.balloonPatches) ? state.production.balloonPatches : [];
            const patchId = payload.patch_id ?? `patch_${crypto.randomUUID().slice(0, 8)}`;
            const nextPatch = { ...payload, patch_id: patchId, projectId };
            const nextPatches = [...existingPatches.filter((p) => p.patch_id !== patchId), nextPatch];
            activeProjectStore.saveProject(projectId, {
              ...state,
              production: { ...(state.production ?? {}), balloonPatches: nextPatches },
            });
            return { outcome: 'applied', data: { projectId, patch: nextPatch, balloonPatches: nextPatches } };
          }

          case 'media.comicFlipbook': {
            if (typeof activePorts.media?.buildFlipbook === 'function') {
              const out = await activePorts.media.buildFlipbook({ projectId, payload, state });
              activeProjectStore.saveProject(projectId, {
                ...state,
                production: { ...(state.production ?? {}), flipbook: out?.flipbook ?? out },
              });
              return { outcome: 'applied', data: out };
            }
            return {
              outcome: 'blocked',
              data: null,
              error: { code: 'media_flipbook_port_not_configured', message: 'Media flipbook port is not configured' },
            };
          }

          case 'delivery.scorecard': {
            if (typeof activePorts.media?.getDeliveryScorecard === 'function') {
              const out = await activePorts.media.getDeliveryScorecard({
                projectId,
                state,
                spendSummary: activeSpendTracker.getLedgerSummary({ projectId }),
              });
              return { outcome: 'applied', data: out };
            }
            const scorecard = buildDeliveryScorecard(state, activeSpendTracker.getLedgerSummary({ projectId }));
            return { outcome: 'applied', data: scorecard };
          }

          default:
            return {
              outcome: 'blocked',
              data: null,
              error: {
                code: 'domain_handler_not_configured',
                message: `No domain handler configured for "${operation}"`,
              },
            };
        }
      }
    }
  }

  async function dispatch(rawCommand, authContext = {}) {
    const spanContext = authContext.spanContext ?? createSpanContext();
    const requestId = rawCommand?.requestId ?? `req_${crypto.randomUUID()}`;

    const cmdCheck = validateContract('runtime.command/1', rawCommand);
    if (!cmdCheck.valid) {
      return makeResult({
        requestId,
        outcome: 'blocked',
        error: {
          code: 'invalid_command_contract',
          jsonPath: cmdCheck.errors[0]?.jsonPath ?? '$',
          message: cmdCheck.errors[0]?.message ?? 'Command does not satisfy runtime.command/1',
        },
      });
    }

    const operationSpec = OPERATION_BY_NAME[rawCommand.operation] ?? null;

    // 1. work.admission (<250ms pure guard)
    const admission = await hooks.dispatchBoundary({
      boundary: 'work.admission',
      projectId: rawCommand.projectId,
      ownerAuthId: authContext.ownerAuthId,
      runId: rawCommand.payload?.runId ?? 'run_none',
      input: { command: rawCommand, authContext, operationSpec },
      spanContext,
    });
    if (!admission.ok) {
      return makeResult({
        requestId,
        outcome: 'blocked',
        error: {
          code: admission.denialCode ?? 'work_admission_denied',
          message: admission.blockDetail?.detail?.reason ?? 'Work admission guard rejected command',
        },
      });
    }

    // 2. agent.tool.requested (<250ms D12 jobScopedTools & project scope guard)
    const toolGuard = await hooks.dispatchBoundary({
      boundary: 'agent.tool.requested',
      projectId: rawCommand.projectId,
      ownerAuthId: authContext.ownerAuthId,
      runId: rawCommand.payload?.runId ?? 'run_none',
      input: { command: rawCommand, authContext },
      spanContext,
    });
    if (!toolGuard.ok) {
      return makeResult({
        requestId,
        outcome: 'blocked',
        error: {
          code: toolGuard.denialCode ?? 'tool_request_denied',
          message: toolGuard.blockDetail?.detail?.reason ?? 'Tool request guard rejected command',
        },
      });
    }

    const requestDigestSha256 = computeRequestDigest(rawCommand);

    // 3. command.precommit (<250ms pure revision/generation guard)
    const precommit = await hooks.dispatchBoundary({
      boundary: 'command.precommit',
      projectId: rawCommand.projectId,
      ownerAuthId: authContext.ownerAuthId,
      runId: rawCommand.payload?.runId ?? 'run_none',
      input: {
        command: rawCommand,
        currentRevisions: authContext.currentRevisions ?? rawCommand.payload?.currentRevisions ?? null,
        expectedGeneration: rawCommand.payload?.expectedGeneration,
        actualGeneration: authContext.actualGeneration,
        currentAggregateRevision: authContext.currentAggregateRevision,
      },
      spanContext,
    });
    if (!precommit.ok) {
      return makeResult({
        requestId,
        requestDigestSha256,
        outcome: precommit.denialCode?.includes('conflict') || precommit.denialCode?.includes('stale')
          ? 'conflict'
          : 'blocked',
        error: {
          code: precommit.denialCode ?? 'precommit_guard_failed',
          message: precommit.blockDetail?.detail?.reason ?? 'Precommit guard rejected command',
        },
      });
    }

    // 4. effect.prestart for external_effect operations
    if (operationSpec.effectClass === 'external_effect') {
      const effectGuard = await hooks.dispatchBoundary({
        boundary: 'effect.prestart',
        projectId: rawCommand.projectId,
        ownerAuthId: authContext.ownerAuthId,
        runId: rawCommand.payload?.runId ?? 'run_none',
        input: {
          pinnedSnapshot: authContext.pinnedSnapshot ?? rawCommand.payload?.pinnedSnapshot ?? null,
          liveSnapshot: authContext.liveSnapshot ?? rawCommand.payload?.liveSnapshot ?? null,
          policyContext: authContext.policyContext ?? rawCommand.payload?.policyContext ?? null,
          effectKind: 'providerCall',
        },
        spanContext,
      });
      if (!effectGuard.ok) {
        return makeResult({
          requestId,
          requestDigestSha256,
          outcome: 'blocked',
          error: {
            code: effectGuard.denialCode ?? 'effect_policy_denied',
            message: effectGuard.blockDetail?.detail?.reason ?? 'Policy denied external effect',
          },
        });
      }
    }

    // 5. Execute with transactional idempotency
    try {
      const idem = await checkOrRecordIdempotency({
        operationSpec,
        authContext,
        command: rawCommand,
        requestDigestSha256,
        executeFn: () => executeOperation(rawCommand, authContext, spanContext),
      });

      if (idem.conflict) {
        return makeResult({
          requestId,
          requestDigestSha256,
          outcome: 'conflict',
          error: {
            code: 'idempotency_digest_mismatch',
            message: `Request ID "${requestId}" already committed with a different semantic digest`,
          },
        });
      }

      const execOut = idem.data;
      return makeResult({
        requestId,
        requestDigestSha256,
        outcome: idem.replayed ? 'unchanged' : (execOut.outcome ?? 'applied'),
        revision: execOut.revision ?? 0,
        data: execOut.data ?? null,
        error: execOut.error ?? null,
      });
    } catch (err) {
      return makeResult({
        requestId,
        requestDigestSha256,
        outcome: 'failed',
        error: {
          code: err?.code ?? 'command_execution_failed',
          message: err?.message ?? 'Unhandled runtime command error',
          retryable: false,
        },
      });
    }
  }

  return {
    dispatch,
    hooks,
    registry: hookRegistry,
    v2Context: {
      projectStore: activeProjectStore,
      spendTracker: activeSpendTracker,
      v2Ports,
    },
  };
}
