import crypto from 'node:crypto';
import { canonicalizeJcs, validateContract } from '@morpheus/contracts';
import { STATIC_BUILTIN_HANDLERS } from './builtins.mjs';

export const RUNTIME_HOOK_RELEASE = '1.0.0';

export const LIFECYCLE_BOUNDARIES = Object.freeze([
  'work.admission',
  'agent.session.attaching',
  'agent.session.attached',
  'agent.turn.preparing',
  'agent.context.selected',
  'agent.skill.bound',
  'agent.turn.starting',
  'agent.tool.requested',
  'command.precommit',
  'effect.prestart',
  'command.receiptCommitted',
  'receipt.delivered',
  'agent.turn.yielding',
  'agent.turn.ended',
  'agent.handoff.requested',
  'run.resuming',
  'run.cancelRequested',
  'agent.session.detaching',
  'run.completionEvaluated',
]);

const BUILTIN_SPECS = [
  {
    hookId: 'hk_work_admission',
    handlerId: 'morpheus.builtin.work_admission.guard',
    eventType: 'work.admission',
    phase: 'pre',
    requirement: 'required_guard',
    deadlineMs: 250,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_session_attaching',
    handlerId: 'morpheus.builtin.session_attaching.prepare',
    eventType: 'agent.session.attaching',
    phase: 'pre',
    requirement: 'required_prepare',
    deadlineMs: 5000,
    maxAttempts: 2,
  },
  {
    hookId: 'hk_session_attached',
    handlerId: 'morpheus.builtin.session_attached.record',
    eventType: 'agent.session.attached',
    phase: 'post',
    requirement: 'required_record',
    deadlineMs: 5000,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_turn_preparing',
    handlerId: 'morpheus.builtin.turn_preparing.prepare',
    eventType: 'agent.turn.preparing',
    phase: 'pre',
    requirement: 'required_prepare',
    deadlineMs: 5000,
    maxAttempts: 2,
  },
  {
    hookId: 'hk_context_selected',
    handlerId: 'morpheus.builtin.context_selected.record',
    eventType: 'agent.context.selected',
    phase: 'post',
    requirement: 'required_record',
    deadlineMs: 5000,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_skill_bound',
    handlerId: 'morpheus.builtin.skill_bound.guard',
    eventType: 'agent.skill.bound',
    phase: 'pre',
    requirement: 'required_guard',
    deadlineMs: 250,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_turn_starting',
    handlerId: 'morpheus.builtin.turn_starting.guard',
    eventType: 'agent.turn.starting',
    phase: 'pre',
    requirement: 'required_guard',
    deadlineMs: 250,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_tool_requested',
    handlerId: 'morpheus.builtin.tool_requested.guard',
    eventType: 'agent.tool.requested',
    phase: 'pre',
    requirement: 'required_guard',
    deadlineMs: 250,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_command_precommit',
    handlerId: 'morpheus.builtin.command_precommit.guard',
    eventType: 'command.precommit',
    phase: 'pre',
    requirement: 'required_guard',
    deadlineMs: 250,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_effect_prestart',
    handlerId: 'morpheus.builtin.effect_prestart.guard',
    eventType: 'effect.prestart',
    phase: 'pre',
    requirement: 'required_guard',
    deadlineMs: 250,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_receipt_committed',
    handlerId: 'morpheus.builtin.receipt_committed.record',
    eventType: 'command.receiptCommitted',
    phase: 'post',
    requirement: 'required_record',
    deadlineMs: 5000,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_receipt_delivered',
    handlerId: 'morpheus.builtin.receipt_delivered.delivery',
    eventType: 'receipt.delivered',
    phase: 'post',
    requirement: 'required_delivery',
    deadlineMs: 5000,
    maxAttempts: 3,
  },
  {
    hookId: 'hk_turn_yielding',
    handlerId: 'morpheus.builtin.turn_yielding.record',
    eventType: 'agent.turn.yielding',
    phase: 'pre',
    requirement: 'required_record',
    deadlineMs: 5000,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_turn_ended',
    handlerId: 'morpheus.builtin.turn_ended.advisory',
    eventType: 'agent.turn.ended',
    phase: 'post',
    requirement: 'advisory',
    deadlineMs: 1000,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_handoff_requested',
    handlerId: 'morpheus.builtin.handoff_requested.guard',
    eventType: 'agent.handoff.requested',
    phase: 'pre',
    requirement: 'required_guard',
    deadlineMs: 250,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_run_resuming',
    handlerId: 'morpheus.builtin.run_resuming.prepare',
    eventType: 'run.resuming',
    phase: 'pre',
    requirement: 'required_prepare',
    deadlineMs: 5000,
    maxAttempts: 2,
  },
  {
    hookId: 'hk_cancel_requested',
    handlerId: 'morpheus.builtin.cancel_requested.record',
    eventType: 'run.cancelRequested',
    phase: 'pre',
    requirement: 'required_record',
    deadlineMs: 5000,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_session_detaching',
    handlerId: 'morpheus.builtin.session_detaching.cleanup',
    eventType: 'agent.session.detaching',
    phase: 'post',
    requirement: 'required_record',
    deadlineMs: 2000,
    maxAttempts: 1,
  },
  {
    hookId: 'hk_completion_evaluated',
    handlerId: 'morpheus.builtin.completion_evaluated.guard',
    eventType: 'run.completionEvaluated',
    phase: 'post',
    requirement: 'required_guard',
    deadlineMs: 250,
    maxAttempts: 1,
  },
];

const UNSAFE_HANDLER_ID_RE = /([/\\]|https?:\/\/|file:\/\/|data:|eval\s*\(|new\s+Function|import\s*\(|;|\s)/i;
const SAFE_HANDLER_ID_RE = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/;

export function computeHookDefinitionDigest(spec) {
  return crypto
    .createHash('sha256')
    .update(
      canonicalizeJcs({
        hookId: spec.hookId,
        release: spec.release,
        handlerId: spec.handlerId,
        eventType: spec.eventType,
        phase: spec.phase,
        requirement: spec.requirement,
        deadlineMs: spec.deadlineMs,
        maxAttempts: spec.maxAttempts,
      }),
      'utf8',
    )
    .digest('hex');
}

function buildBuiltinDefinition(spec) {
  const base = {
    contract: 'runtime.hook_definition/1',
    hookId: spec.hookId,
    release: RUNTIME_HOOK_RELEASE,
    handlerId: spec.handlerId,
    eventType: spec.eventType,
    phase: spec.phase,
    requirement: spec.requirement,
    deadlineMs: spec.deadlineMs,
    maxAttempts: spec.maxAttempts,
  };
  const definitionDigest = computeHookDefinitionDigest(base);
  const full = { ...base, definitionDigest };
  const check = validateContract('runtime.hook_definition/1', full);
  if (!check.valid) {
    throw new Error(`Invalid built-in hook definition ${spec.hookId}: ${JSON.stringify(check.errors)}`);
  }
  return Object.freeze(full);
}

/**
 * Validates that a dependency graph of hook IDs is acyclic.
 */
function hasCycle(depsMap) {
  const state = new Map(); // 0=unvisited, 1=visiting, 2=done
  function dfs(id) {
    state.set(id, 1);
    for (const dep of depsMap.get(id) ?? []) {
      const s = state.get(dep) ?? 0;
      if (s === 1) return true;
      if (s === 0 && dfs(dep)) return true;
    }
    state.set(id, 2);
    return false;
  }
  for (const id of depsMap.keys()) {
    if ((state.get(id) ?? 0) === 0 && dfs(id)) return true;
  }
  return false;
}

/**
 * Creates a release-pinned HookRegistry with static handler allowlist enforcement (H03, H04).
 * Extra composition-root handlers can ONLY be supplied at construction time via `compositionHandlers`.
 */
export function createHookRegistry({ compositionHandlers = {} } = {}) {
  const allowlist = new Map(Object.entries(STATIC_BUILTIN_HANDLERS));
  for (const [handlerId, fn] of Object.entries(compositionHandlers)) {
    if (typeof fn !== 'function') {
      throw new Error(`Composition handler "${handlerId}" must be a function`);
    }
    if (!SAFE_HANDLER_ID_RE.test(handlerId) || UNSAFE_HANDLER_ID_RE.test(handlerId)) {
      throw new Error(`Unsafe composition handlerId "${handlerId}"`);
    }
    allowlist.set(handlerId, fn);
  }

  const definitions = new Map();
  const depsByHookId = new Map();

  for (const spec of BUILTIN_SPECS) {
    const def = buildBuiltinDefinition(spec);
    definitions.set(def.hookId, def);
    depsByHookId.set(def.hookId, []);
  }

  /**
   * Attempts to admit a hook definition. Strictly rejects untrusted payloads, unknown handlerIds,
   * URLs/paths/eval, forged required-hook overrides, or cyclic dependencies (H03).
   */
  function admitDefinition(candidate, { source = 'untrusted_payload', dependsOn = [] } = {}) {
    if (source !== 'composition_root') {
      return {
        admitted: false,
        code: 'untrusted_hook_registration_rejected',
        reason: `Hook registration from source "${source}" is forbidden; hooks are composition-root pinned only.`,
      };
    }

    if (!candidate || typeof candidate !== 'object') {
      return { admitted: false, code: 'invalid_hook_definition', reason: 'Definition must be an object' };
    }

    const handlerId = String(candidate.handlerId ?? '');
    if (UNSAFE_HANDLER_ID_RE.test(handlerId) || !SAFE_HANDLER_ID_RE.test(handlerId)) {
      return {
        admitted: false,
        code: 'unsafe_handler_id_rejected',
        reason: `Handler ID "${handlerId}" contains forbidden characters, URL, path, or script syntax`,
      };
    }

    if (!allowlist.has(handlerId)) {
      return {
        admitted: false,
        code: 'unknown_handler_id_rejected',
        reason: `Handler ID "${handlerId}" is not in the static composition allowlist`,
      };
    }

    // Cannot replace or downgrade an existing required built-in hook
    const existing = definitions.get(candidate.hookId);
    if (existing && existing.requirement.startsWith('required_')) {
      return {
        admitted: false,
        code: 'forged_required_hook_override_rejected',
        reason: `Cannot override required built-in hook "${candidate.hookId}"`,
      };
    }

    const full = {
      contract: 'runtime.hook_definition/1',
      ...candidate,
      release: candidate.release ?? RUNTIME_HOOK_RELEASE,
      definitionDigest: candidate.definitionDigest ?? computeHookDefinitionDigest({
        ...candidate,
        release: candidate.release ?? RUNTIME_HOOK_RELEASE,
      }),
    };

    const check = validateContract('runtime.hook_definition/1', full);
    if (!check.valid) {
      return {
        admitted: false,
        code: 'invalid_hook_definition_schema',
        reason: JSON.stringify(check.errors),
      };
    }

    const nextDeps = new Map(depsByHookId);
    nextDeps.set(full.hookId, [...dependsOn]);
    if (hasCycle(nextDeps)) {
      return {
        admitted: false,
        code: 'hook_dependency_cycle_rejected',
        reason: `Admitting "${full.hookId}" would introduce a hook dependency cycle`,
      };
    }

    definitions.set(full.hookId, Object.freeze(full));
    depsByHookId.set(full.hookId, [...dependsOn]);
    return { admitted: true, definition: definitions.get(full.hookId) };
  }

  function getHooksForBoundary(eventType, phase = null) {
    const matches = [];
    for (const def of definitions.values()) {
      if (def.eventType === eventType && (phase === null || def.phase === phase)) {
        matches.push(def);
      }
    }
    return matches;
  }

  function resolveHandler(handlerId) {
    if (!allowlist.has(handlerId)) {
      return null;
    }
    return allowlist.get(handlerId);
  }

  function listDefinitions() {
    return [...definitions.values()];
  }

  return {
    admitDefinition,
    getHooksForBoundary,
    resolveHandler,
    listDefinitions,
    hasHandler: (handlerId) => allowlist.has(handlerId),
  };
}
