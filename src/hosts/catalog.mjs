import {
  CONTRACT_DEFINITIONS,
  validateContract,
} from '@morpheus/contracts';
import { checkReleaseLock } from '../ci/boundary-lint.mjs';

export const MORPHEUS_SURFACES = Object.freeze([
  'domain_api',
  'http_api',
  'sdk',
  'cli',
  'mcp',
  'studio_bridge',
  'tool',
  'hook',
  'agent_harness',
  'qualification_harness',
  'skill',
  'playbook',
  'workflow_definition',
  'prompt_template',
  'event_stream',
  'diagnostics_replay',
]);

export const OPERATION_CATALOG = Object.freeze([
  {
    operation: 'runtime.capabilities',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.result/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'catalog.list',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.result/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'connections.set',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator'],
    inputSchemaRef: 'studio.user_connection/1',
    outputSchemaRef: 'studio.user_connection/1',
    idempotencyScope: 'owner_provider',
  },
  {
    operation: 'connections.list',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'studio.user_connection/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'connections.verify',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.result/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'connections.remove',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'studio.user_connection/1',
    idempotencyScope: 'owner_provider',
  },
  {
    operation: 'context.select',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'story.context_packet/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'context.assemble',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.agent_work_packet/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'agent.describeHost',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.agent_host_capabilities/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'agent.attachSession',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.agent_session/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'agent.readSession',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.agent_session/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'agent.prepareTurn',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.agent_work_packet/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'agent.reportEvent',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.agent_event/1',
    outputSchemaRef: 'runtime.agent_event/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'agent.checkpoint',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.agent_checkpoint/1',
    outputSchemaRef: 'runtime.agent_checkpoint/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'agent.handoff',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['orchestrator'],
    inputSchemaRef: 'runtime.agent_handoff/1',
    outputSchemaRef: 'runtime.agent_handoff/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'agent.detachSession',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.agent_session/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'run.start',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.run/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'run.read',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.run/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'run.readEvents',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.handoff_event/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'run.resume',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.run/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'run.requestCancel',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.result/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'run.evaluateCompletion',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.run/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'hooks.list',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.hook_definition/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'hooks.readReceipt',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.hook_result/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'diagnostics.explain',
    owner: 'morpheus-runtime',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'runtime.failure_report/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'story.patchCard',
    owner: 'story-atom',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['worker', 'orchestrator'],
    inputSchemaRef: 'story.card_patch/1',
    outputSchemaRef: 'runtime.result/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'story.resolveScene',
    owner: 'story-atom',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'story.resolved_scene/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'story.patchTimePoint',
    owner: 'story-atom',
    contractVersion: '1.0.0',
    effectClass: 'write_domain',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['worker', 'orchestrator'],
    inputSchemaRef: 'story.time_point/1',
    outputSchemaRef: 'runtime.result/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'media.prepareShot',
    owner: 'morpheus-media',
    contractVersion: '1.0.0',
    effectClass: 'external_effect',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['worker', 'engine', 'orchestrator'],
    inputSchemaRef: 'media.shot_packet/1',
    outputSchemaRef: 'media.prepared_job/1',
    idempotencyScope: 'project_request',
  },
  {
    operation: 'spatial.checkScene',
    owner: 'SpatialLang',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['worker', 'engine', 'orchestrator'],
    inputSchemaRef: 'spatial.scene_request/1',
    outputSchemaRef: 'spatial.check_report/1',
    idempotencyScope: 'read_only',
  },
  {
    operation: 'skills.read',
    owner: 'morpheus-skills',
    contractVersion: '1.0.0',
    effectClass: 'read',
    transports: ['http', 'sdk', 'cli', 'mcp'],
    allowedRoles: ['concierge', 'orchestrator', 'worker', 'engine'],
    inputSchemaRef: 'runtime.command/1',
    outputSchemaRef: 'skills.release/1',
    idempotencyScope: 'read_only',
  },
]);

export const OPERATION_BY_NAME = Object.freeze(
  Object.fromEntries(OPERATION_CATALOG.map((op) => [op.operation, op])),
);

export function buildToolDescriptors() {
  return OPERATION_CATALOG.map((op) => {
    const tool = {
      contract: 'runtime.tool_descriptor/1',
      toolName: op.operation,
      version: op.contractVersion,
      effectClass: op.effectClass,
      inputSchemaRef: op.inputSchemaRef,
      outputSchemaRef: op.outputSchemaRef,
      jobScopedOnly: op.allowedRoles.includes('worker') || op.allowedRoles.includes('engine'),
    };
    const check = validateContract('runtime.tool_descriptor/1', tool);
    if (!check.valid) {
      throw new Error(`Invalid tool_descriptor for ${op.operation}: ${JSON.stringify(check.errors)}`);
    }
    return Object.freeze(tool);
  });
}

export function buildWorkflowDefinitions() {
  const wf = {
    contract: 'runtime.workflow_definition/1',
    workflowId: 'wf_morpheus_v2_standard',
    version: '1.0.0',
    nodes: [
      { nodeId: 'n1', operation: 'story.resolveScene', dependsOn: [] },
      { nodeId: 'n2', operation: 'spatial.checkScene', dependsOn: ['n1'] },
      { nodeId: 'n3', operation: 'media.prepareShot', dependsOn: ['n1', 'n2'] },
    ],
  };
  const check = validateContract('runtime.workflow_definition/1', wf);
  if (!check.valid) {
    throw new Error(`Invalid runtime.workflow_definition/1: ${JSON.stringify(check.errors)}`);
  }
  return [Object.freeze(wf)];
}

export function getRuntimeCapabilities() {
  const lock = checkReleaseLock();
  return {
    product: 'morpheus-runtime',
    version: '1.0.0',
    surfaces: MORPHEUS_SURFACES,
    surfaceCount: MORPHEUS_SURFACES.length,
    operationCount: OPERATION_CATALOG.length,
    releaseLockValid: lock.valid,
    contractVersion: lock.contractVersion,
    modelRegistryDigest: lock.modelRegistryDigest,
  };
}

export function getCatalog(kind, { hookRegistry = null, skillsCatalog = [] } = {}) {
  switch (kind) {
    case 'tools':
      return buildToolDescriptors();
    case 'contracts':
      return CONTRACT_DEFINITIONS.map((c) => ({
        contractId: c.contractId,
        slug: c.slug,
        owner: c.owner,
        mutability: c.mutability,
      }));
    case 'workflows':
      return buildWorkflowDefinitions();
    case 'hooks':
      return hookRegistry ? hookRegistry.listDefinitions() : [];
    case 'skills':
      return skillsCatalog;
    default:
      throw new Error(`Unknown catalog kind "${kind}"; expected tools|contracts|skills|workflows|hooks`);
  }
}
