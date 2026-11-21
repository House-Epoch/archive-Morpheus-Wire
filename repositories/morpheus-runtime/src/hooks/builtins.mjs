import { evaluateEffectPolicy } from '../policy/index.mjs';
import {
  AGENT_ROLES,
  verifyReadSetFreshness,
  validateSkillBindings,
} from '../context/index.mjs';

const UNTRUSTED_COMMAND_RE = /(eval\s*\(|new\s+Function|https?:\/\/|file:\/\/|import\s*\(|child_process|\.\.[/\\])/i;

function makeBlock(diagnosticCode, reason, repairHint = null) {
  return {
    outcome: 'block',
    diagnosticCodes: [diagnosticCode],
    detail: { reason, ...(repairHint ? { repairHint } : {}) },
  };
}

function makeContinue(diagnosticCodes = [], detail = {}) {
  return {
    outcome: 'continue',
    diagnosticCodes,
    detail,
  };
}

function makeObserved(diagnosticCodes = [], detail = {}) {
  return {
    outcome: 'observed',
    diagnosticCodes,
    detail,
  };
}

/**
 * Pure <250ms guard for `work.admission`.
 */
export function guardWorkAdmission(ctx) {
  const { command, authContext, operationSpec } = ctx;
  if (!command || !command.projectId || !command.operation || !command.requestId) {
    return makeBlock('invalid_command_envelope', 'Missing projectId, operation, or requestId');
  }
  if (!authContext || !authContext.ownerAuthId) {
    return makeBlock('unauthenticated_caller', 'Authenticated ownerAuthId is required');
  }
  if (authContext.projectId && authContext.projectId !== command.projectId) {
    return makeBlock('cross_project_denied', 'Caller projectId does not match command projectId');
  }
  if (!operationSpec) {
    return makeBlock('unknown_operation', `Operation "${command.operation}" is not in the Morpheus command catalog`);
  }
  const payloadStr = JSON.stringify(command.payload ?? {});
  if (command.payload?.hookDefinition || command.payload?.registerHook || command.payload?.overrideRequiredHook) {
    return makeBlock('untrusted_hook_injection_rejected', 'Command payloads cannot register or override lifecycle hooks');
  }
  if (command.payload?.handlerId && UNTRUSTED_COMMAND_RE.test(String(command.payload.handlerId))) {
    return makeBlock('untrusted_handler_rejected', 'Payload-supplied handlerId failed static safety check');
  }
  if (/register\s+hook|override\s+required\s+hook/i.test(payloadStr)) {
    return makeBlock('untrusted_lifecycle_directive_blocked', 'Untrusted payload directive cannot alter runtime hooks');
  }
  return makeContinue(['work_admitted'], { operation: command.operation, effectClass: operationSpec.effectClass });
}

/**
 * Prepare handler for `agent.session.attaching`.
 */
export function prepareSessionAttaching(ctx) {
  const { hostCapabilities, requestedMode = 'external' } = ctx;
  if (hostCapabilities && requestedMode === 'managed') {
    if (hostCapabilities.supportsResume === false && ctx.requireResume) {
      return {
        outcome: 'defer',
        diagnosticCodes: ['host_capability_mismatch_resume'],
        detail: {
          fallbackPath: 'external_work_packet',
          hostId: hostCapabilities.hostId,
          reason: 'Host lacks native resume capability; use explicit external work-packet continuity without silent provider swap.',
        },
      };
    }
  }
  return makeContinue(['session_attach_prepared'], {
    generation: ctx.nextGeneration ?? 1,
    supportsNativeHooks: Boolean(hostCapabilities?.supportsNativeHooks),
  });
}

/**
 * Record handler for `agent.session.attached`.
 */
export function recordSessionAttached(ctx) {
  return makeContinue(['session_attached_recorded'], {
    sessionId: ctx.sessionId ?? null,
    generation: ctx.generation ?? 1,
    state: ctx.state ?? 'attached',
  });
}

/**
 * Prepare handler for `agent.turn.preparing`.
 */
export function prepareAgentTurn(ctx) {
  const { role, objective } = ctx;
  if (!AGENT_ROLES.includes(role)) {
    return makeBlock('invalid_agent_role', `Role "${role}" must be one of ${AGENT_ROLES.join(', ')}`);
  }
  if (!objective || typeof objective !== 'string') {
    return makeBlock('missing_turn_objective', 'agent.prepareTurn requires a non-empty objective');
  }
  return makeContinue(['turn_prepared'], { role });
}

/**
 * Record handler for `agent.context.selected`.
 */
export function recordContextSelected(ctx) {
  const { readRevision, contextDigest, requiresBoundedFollowupReads, readSet, currentRevisions } = ctx;
  if (!Number.isInteger(readRevision) || readRevision < 1) {
    return makeBlock('unversioned_context_rejected', 'Consequential work cannot use unversioned "latest" context');
  }
  if (currentRevisions && Array.isArray(readSet)) {
    const freshness = verifyReadSetFreshness(readSet, currentRevisions);
    if (!freshness.fresh) {
      return makeBlock('stale_context_revision', 'Context readSet revision is stale relative to owner store', {
        action: 'recompute_context_packet',
        staleEntries: freshness.staleEntries,
      });
    }
  }
  return makeContinue(
    requiresBoundedFollowupReads ? ['context_selected_with_bounded_overflow'] : ['context_selected'],
    { contextDigest: contextDigest ?? null, readRevision },
  );
}

/**
 * Pure <250ms guard for `agent.skill.bound`.
 */
export function guardSkillBound(ctx) {
  const { skillBindings = [], skillStatuses = {}, isExistingRun = false, requiredContract = null } = ctx;
  if (skillBindings.length === 0) {
    return makeContinue(['no_skill_binding_required']);
  }
  const check = validateSkillBindings({ skillBindings, skillStatuses, isExistingRun, requiredContract });
  if (!check.ok) {
    const first = check.errors[0];
    return makeBlock(first.code, first.detail, {
      action: 'explicit_skill_migration',
      bindingId: first.bindingId,
    });
  }
  return makeContinue(['skill_bindings_verified'], { count: check.validated.length });
}

/**
 * Pure <250ms guard for `agent.turn.starting`.
 */
export function guardTurnStarting(ctx) {
  const { session, expectedGeneration, pinnedSnapshot, liveSnapshot, policyContext } = ctx;
  if (session) {
    if (session.status === 'lost' || session.status === 'ended' || session.status === 'replaced') {
      return makeBlock('stale_or_lost_session', `Session "${session.session_id ?? session.sessionId}" is ${session.status}`);
    }
    const actualGen = Number(session.host_generation ?? session.generation ?? 0);
    if (expectedGeneration !== undefined && actualGen !== Number(expectedGeneration)) {
      return makeBlock('stale_session_generation', `Expected generation ${expectedGeneration}, observed ${actualGen}`);
    }
  }
  if (pinnedSnapshot && policyContext) {
    const decision = evaluateEffectPolicy({
      pinnedSnapshot,
      liveSnapshot: liveSnapshot ?? pinnedSnapshot,
      context: policyContext,
      effectKind: ctx.effectKind ?? 'pureCompute',
      requiredCapabilities: ctx.requiredCapabilities ?? [],
    });
    if (!decision.allowed) {
      return makeBlock(decision.denialCode ?? 'policy_denied', decision.reasons.join('; '));
    }
  }
  return makeContinue(['turn_starting_allowed']);
}

/**
 * Pure <250ms guard for `agent.tool.requested`.
 */
export function guardToolRequested(ctx) {
  const { command, authContext } = ctx;
  const toolName = command?.operation;
  if (!toolName) {
    return makeBlock('missing_tool_name', 'Tool name / operation is required');
  }
  const allowedTools = authContext?.jobScopedTools;
  if (Array.isArray(allowedTools) && !allowedTools.includes(toolName)) {
    return makeBlock('tool_not_in_job_scope', `Operation "${toolName}" is outside D12 jobScopedTools`);
  }
  if (authContext?.projectId && command?.projectId && authContext.projectId !== command.projectId) {
    return makeBlock('cross_project_tool_denied', 'Cross-project tool invocation is denied');
  }
  return makeContinue(['tool_request_allowed'], { toolName });
}

/**
 * Pure <250ms guard for `command.precommit`.
 */
export function guardCommandPrecommit(ctx) {
  const { command, currentRevisions, expectedGeneration, actualGeneration } = ctx;
  if (expectedGeneration !== undefined && actualGeneration !== undefined && Number(expectedGeneration) !== Number(actualGeneration)) {
    return makeBlock('stale_session_generation', `Stale writer generation ${expectedGeneration} != ${actualGeneration}`);
  }
  if (Array.isArray(command?.readSet) && currentRevisions) {
    const freshness = verifyReadSetFreshness(command.readSet, currentRevisions);
    if (!freshness.fresh) {
      return makeBlock('stale_read_set_revision', 'Owner facet revision changed after packet selection', {
        staleEntries: freshness.staleEntries,
      });
    }
  }
  if (
    command?.expectedRevision !== undefined
    && ctx.currentAggregateRevision !== undefined
    && Number(command.expectedRevision) !== Number(ctx.currentAggregateRevision)
  ) {
    return makeBlock(
      'expected_revision_conflict',
      `Expected revision ${command.expectedRevision}, actual ${ctx.currentAggregateRevision}`,
    );
  }
  return makeContinue(['precommit_verified']);
}

/**
 * Pure <250ms guard for `effect.prestart`.
 */
export function guardEffectPrestart(ctx) {
  const { pinnedSnapshot, liveSnapshot, policyContext, effectKind = 'providerCall', requiredCapabilities = [] } = ctx;
  if (pinnedSnapshot && policyContext) {
    const decision = evaluateEffectPolicy({
      pinnedSnapshot,
      liveSnapshot: liveSnapshot ?? pinnedSnapshot,
      context: policyContext,
      effectKind,
      requiredCapabilities,
      nowMs: ctx.nowMs ?? Date.now(),
    });
    if (!decision.allowed) {
      return makeBlock(decision.denialCode ?? 'effect_policy_denied', decision.reasons.join('; '));
    }
  }
  return makeContinue(['effect_prestart_verified']);
}

/**
 * Record handler for `command.receiptCommitted`.
 */
export function recordReceiptCommitted(ctx) {
  if (!ctx.receiptId && !ctx.requestId) {
    return makeBlock('missing_committed_receipt', 'Committed command receipt reference is required');
  }
  return makeContinue(['receipt_committed'], {
    receiptId: ctx.receiptId ?? ctx.requestId,
    outboxEventId: ctx.outboxEventId ?? null,
  });
}

/**
 * Delivery handler for `receipt.delivered`.
 */
export function deliverReceiptOutbox(ctx) {
  return makeContinue(['receipt_delivery_attempted'], {
    eventId: ctx.eventId ?? null,
    delivered: Boolean(ctx.delivered ?? true),
  });
}

/**
 * Record handler for `agent.turn.yielding`.
 */
export function recordTurnYielding(ctx) {
  if (!ctx.checkpointId || !ctx.stepId) {
    return makeBlock('incomplete_yield_checkpoint', 'Checkpoint ID and step ID are required before yielding');
  }
  return makeContinue(['turn_yield_checkpointed'], {
    checkpointId: ctx.checkpointId,
    stepId: ctx.stepId,
  });
}

/**
 * Advisory observer for `agent.turn.ended` / `agent.session.lost`.
 * Never certifies production completion (H13).
 */
export function observeTurnEnded(ctx) {
  return makeObserved(['turn_end_observed'], {
    sessionId: ctx.sessionId ?? null,
    exitCode: ctx.exitCode ?? null,
    note: 'Host turn end is an observation only, not run completion.',
  });
}

/**
 * Pure <250ms guard for `agent.handoff.requested`.
 */
export function guardHandoffRequested(ctx) {
  const { checkpointId, fromGeneration, currentGeneration } = ctx;
  if (!checkpointId) {
    return makeBlock('missing_handoff_checkpoint', 'Handoff requires a durable checkpointId');
  }
  if (Number(fromGeneration) !== Number(currentGeneration)) {
    return makeBlock('stale_handoff_generation', `Handoff fromGeneration=${fromGeneration} mismatches active ${currentGeneration}`);
  }
  return makeContinue(['handoff_guard_passed'], { checkpointId, fromGeneration });
}

/**
 * Prepare handler for `run.resuming`.
 */
export function prepareRunResuming(ctx) {
  const { uncertainEffects = [], skillBindings = [], skillStatuses = {} } = ctx;
  const skillCheck = validateSkillBindings({
    skillBindings,
    skillStatuses,
    isExistingRun: true,
  });
  if (!skillCheck.ok) {
    const first = skillCheck.errors[0];
    return makeBlock(first.code, first.detail);
  }
  return makeContinue(
    uncertainEffects.length > 0 ? ['resume_reconcile_required'] : ['resume_prepared'],
    { uncertainEffectCount: uncertainEffects.length },
  );
}

/**
 * Record handler for `run.cancelRequested`.
 */
export function recordCancelRequested(ctx) {
  return makeContinue(['cancel_intent_recorded'], {
    runId: ctx.runId ?? null,
    requestedState: 'cancel_requested',
  });
}

/**
 * Cleanup record handler for `agent.session.detaching` / `cleanup.requested`.
 */
export function recordSessionDetaching(ctx) {
  return makeContinue(['lease_cleanup_recorded'], {
    sessionId: ctx.sessionId ?? null,
    ownedHandlesCount: Array.isArray(ctx.ownedTempHandles) ? ctx.ownedTempHandles.length : 0,
  });
}

/**
 * Pure <250ms guard for `run.completionEvaluated` (H13).
 */
export function guardCompletionEvaluated(ctx) {
  const { steps = [], requiredReceipts = [] } = ctx;
  const incompleteSteps = steps.filter((s) => s.status !== 'succeeded').map((s) => s.step_id ?? s.stepId);
  const missingReceipts = requiredReceipts.filter((r) => !r.verified).map((r) => r.receiptId ?? r.id);

  if (incompleteSteps.length > 0 || missingReceipts.length > 0) {
    return makeBlock('run_incomplete_receipts_missing', 'Cannot mark run completed with unfinished steps or unverified receipts', {
      incompleteSteps,
      missingReceipts,
    });
  }
  return makeContinue(['completion_verified']);
}

export const STATIC_BUILTIN_HANDLERS = Object.freeze({
  'morpheus.builtin.work_admission.guard': guardWorkAdmission,
  'morpheus.builtin.session_attaching.prepare': prepareSessionAttaching,
  'morpheus.builtin.session_attached.record': recordSessionAttached,
  'morpheus.builtin.turn_preparing.prepare': prepareAgentTurn,
  'morpheus.builtin.context_selected.record': recordContextSelected,
  'morpheus.builtin.skill_bound.guard': guardSkillBound,
  'morpheus.builtin.turn_starting.guard': guardTurnStarting,
  'morpheus.builtin.tool_requested.guard': guardToolRequested,
  'morpheus.builtin.command_precommit.guard': guardCommandPrecommit,
  'morpheus.builtin.effect_prestart.guard': guardEffectPrestart,
  'morpheus.builtin.receipt_committed.record': recordReceiptCommitted,
  'morpheus.builtin.receipt_delivered.delivery': deliverReceiptOutbox,
  'morpheus.builtin.turn_yielding.record': recordTurnYielding,
  'morpheus.builtin.turn_ended.advisory': observeTurnEnded,
  'morpheus.builtin.handoff_requested.guard': guardHandoffRequested,
  'morpheus.builtin.run_resuming.prepare': prepareRunResuming,
  'morpheus.builtin.cancel_requested.record': recordCancelRequested,
  'morpheus.builtin.session_detaching.cleanup': recordSessionDetaching,
  'morpheus.builtin.completion_evaluated.guard': guardCompletionEvaluated,
});
