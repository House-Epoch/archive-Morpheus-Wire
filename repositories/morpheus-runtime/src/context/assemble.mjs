import crypto from 'node:crypto';
import { validateContract } from '@morpheus/contracts';
import { selectBoundedContext } from './select.mjs';

export const AGENT_ROLES = Object.freeze(['concierge', 'orchestrator', 'worker', 'engine']);

const DEFAULT_ROLE_TOOLS = Object.freeze({
  concierge: ['runtime.capabilities', 'catalog.list', 'skills.discover', 'skills.read', 'story.inspect', 'context.select', 'run.read', 'connections.list'],
  orchestrator: [
    'runtime.capabilities',
    'catalog.list',
    'skills.discover',
    'skills.read',
    'story.inspect',
    'context.select',
    'context.assemble',
    'run.start',
    'run.read',
    'run.readEvents',
    'run.resume',
    'run.requestCancel',
    'run.evaluateCompletion',
    'agent.prepareTurn',
    'agent.checkpoint',
    'agent.handoff',
    'hooks.list',
    'hooks.readReceipt',
  ],
  worker: [
    'skills.discover',
    'story.inspect',
    'context.select',
    'run.read',
    'agent.checkpoint',
    'agent.reportEvent',
    'story.patchCard',
    'story.resolveScene',
    'story.patchTimePoint',
    'media.submitPrepared',
    'media.generateAudioFirst',
    'media.attachSuppliedAudio',
    'media.prepareShot',
    'media.readJob',
    'media.reconcileJob',
    'spatial.checkScene',
    'skills.read',
  ],
  engine: [
    'skills.discover',
    'skills.read',
    'story.inspect',
    'context.select',
    'run.read',
    'agent.checkpoint',
    'agent.reportEvent',
    'media.submitPrepared',
    'media.generateAudioFirst',
    'media.attachSuppliedAudio',
    'media.prepareShot',
    'media.readJob',
    'media.reconcileJob',
    'spatial.checkScene',
  ],
});

/**
 * Checks whether any item in a packet's readSet has changed revision in the current store (H08).
 */
export function verifyReadSetFreshness(readSet = [], currentRevisions = {}) {
  const staleEntries = [];
  for (const entry of readSet) {
    const key = `${entry.id}:${entry.facet}`;
    const current = currentRevisions[key] ?? currentRevisions[entry.id];
    if (current !== undefined && Number(current) !== Number(entry.revision)) {
      staleEntries.push({
        id: entry.id,
        facet: entry.facet,
        expectedRevision: Number(entry.revision),
        observedRevision: Number(current),
      });
    }
  }
  return {
    fresh: staleEntries.length === 0,
    staleEntries,
  };
}

/**
 * Validates pinned skill bindings against release status rules (H10):
 * - 'active': allowed
 * - 'superseded': allowed ONLY when compatible with an existing run (retained pin)
 * - 'revoked': strictly blocked with explicit migration requirement (no nearest-version substitution)
 */
export function validateSkillBindings({
  skillBindings = [],
  skillStatuses = {},
  isExistingRun = false,
  requiredContract = null,
}) {
  const validated = [];
  const errors = [];

  for (const binding of skillBindings) {
    const check = validateContract('skills.binding/1', binding);
    if (!check.valid) {
      errors.push({
        code: 'invalid_skill_binding',
        bindingId: binding?.bindingId ?? null,
        detail: check.errors,
      });
      continue;
    }

    const status = skillStatuses[binding.bindingId] ?? skillStatuses[binding.releaseDigest] ?? 'active';
    if (status === 'revoked') {
      errors.push({
        code: 'skill_release_revoked',
        bindingId: binding.bindingId,
        releaseDigest: binding.releaseDigest,
        detail: `Skill binding "${binding.bindingId}" release is revoked; explicit migration required (no automatic nearest-version substitution).`,
      });
      continue;
    }

    if (status === 'superseded' && !isExistingRun) {
      errors.push({
        code: 'skill_release_superseded_for_new_run',
        bindingId: binding.bindingId,
        releaseDigest: binding.releaseDigest,
        detail: `Superseded skill binding "${binding.bindingId}" cannot be selected for a brand-new run.`,
      });
      continue;
    }

    if (
      requiredContract
      && Array.isArray(binding.compatibleContracts)
      && !binding.compatibleContracts.includes(requiredContract)
    ) {
      errors.push({
        code: 'skill_contract_incompatible',
        bindingId: binding.bindingId,
        requiredContract,
        detail: `Skill binding "${binding.bindingId}" does not declare compatibility with ${requiredContract}.`,
      });
      continue;
    }

    validated.push({ ...binding, status });
  }

  return {
    ok: errors.length === 0,
    validated,
    errors,
  };
}

/**
 * Resolves D12 job-scoped tool contracts for an explicit agent role.
 * Never grants raw SQL or direct provider dispatch tools.
 */
export function resolveJobScopedTools({ role, requestedTools = null, allowedToolsOverride = null }) {
  if (!AGENT_ROLES.includes(role)) {
    throw new Error(`Invalid agent role "${role}"; expected one of ${AGENT_ROLES.join(', ')}`);
  }
  const roleAllowed = new Set(DEFAULT_ROLE_TOOLS[role]);
  if (allowedToolsOverride !== null) {
    if (!Array.isArray(allowedToolsOverride)) throw new TypeError('A job tool selection must be a list');
    const selected = new Set(allowedToolsOverride);
    for (const name of roleAllowed) {
      if (!selected.has(name)) roleAllowed.delete(name);
    }
  }
  const forbidden = new Set(['raw_sql', 'direct_provider_dispatch', 'db_admin', 'exec_shell']);

  const candidateList = Array.isArray(requestedTools) && requestedTools.length > 0
    ? requestedTools
    : [...roleAllowed];

  const granted = [];
  const denied = [];
  for (const tool of candidateList) {
    if (forbidden.has(tool) || !roleAllowed.has(tool)) {
      denied.push(tool);
    } else if (!granted.includes(tool)) {
      granted.push(tool);
    }
  }

  return { granted, denied };
}

/**
 * Assembles a validated `runtime.agent_work_packet/1` with bounded context, D12 job-scoped tools,
 * and pinned skill/read-set metadata.
 */
export function assembleAgentWorkPacket({
  packetId = `pkt_${crypto.randomUUID()}`,
  projectId,
  runId,
  role,
  objective,
  requestedTools = null,
  allowedToolsOverride = null,
  allowedWriteFacets = [],
  skillBindings = [],
  skillStatuses = {},
  isExistingRun = false,
  requiredContract = null,
  contextItems = [],
  requiredContextIds = [],
  readRevision = 1,
  budget = {},
  acceptedReceiptRefs = [],
  checkpointId = null,
  pendingUncertainEffects = [],
  nextActionCandidates = [],
} = {}) {
  const toolResolution = resolveJobScopedTools({
    role,
    requestedTools,
    allowedToolsOverride,
  });

  if (toolResolution.denied.length > 0 && Array.isArray(requestedTools) && requestedTools.length > 0) {
    return {
      ok: false,
      code: 'disallowed_job_scoped_tool',
      deniedTools: toolResolution.denied,
      workPacket: null,
    };
  }

  const skillCheck = validateSkillBindings({
    skillBindings,
    skillStatuses,
    isExistingRun,
    requiredContract,
  });
  if (!skillCheck.ok) {
    return {
      ok: false,
      code: skillCheck.errors[0]?.code ?? 'skill_binding_rejected',
      errors: skillCheck.errors,
      workPacket: null,
    };
  }

  const contextSelection = selectBoundedContext({
    projectId,
    readRevision,
    items: contextItems,
    requiredItemIds: requiredContextIds,
    budget,
  });

  const workPacket = {
    contract: 'runtime.agent_work_packet/1',
    packetId,
    projectId,
    runId,
    role,
    objective,
    jobScopedTools: toolResolution.granted,
    allowedWriteFacets: [...allowedWriteFacets],
    skillBindingRefs: skillCheck.validated.map((b) => `${b.bindingId}@${b.releaseDigest}`),
  };

  const packetCheck = validateContract('runtime.agent_work_packet/1', workPacket);
  if (!packetCheck.valid) {
    return {
      ok: false,
      code: 'invalid_work_packet',
      errors: packetCheck.errors,
      workPacket: null,
    };
  }

  return {
    ok: true,
    code: null,
    workPacket,
    contextPacket: contextSelection.contextPacket,
    selectedItems: contextSelection.selectedItems,
    omittedIds: contextSelection.omittedIds,
    requiredOmittedIds: contextSelection.requiredOmittedIds,
    deeperReadHandles: contextSelection.deeperReadHandles,
    budget: contextSelection.budget,
    readSet: contextSelection.readSet,
    contextDigest: contextSelection.contextDigest,
    detectedDirectiveAttempts: contextSelection.detectedDirectiveAttempts,
    skillPins: skillCheck.validated,
    acceptedReceiptRefs: [...acceptedReceiptRefs],
    checkpointId,
    pendingUncertainEffects: [...pendingUncertainEffects],
    nextActionCandidates: [...nextActionCandidates],
  };
}
