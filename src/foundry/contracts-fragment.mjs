import {
  CONTRACT_BY_ID,
  ModelRegistry,
  STRIPPED_WORKER_OPERATIONAL_FIELDS,
  buildDualSchemas,
  computeRequestDigest,
  validateContract,
} from '@morpheus/contracts';

/**
 * Generates a Layer 3 contract fragment directly from `@morpheus/contracts`
 * without duplicating static schemas inside `morpheus-skills`.
 * When `supportsDualSchema` is true, workers receive only the closed `worker_input`
 * schema (operational/engine fields stripped).
 *
 * @param {string} contractId
 * @param {{ audience?: 'worker_input' | 'stored' | 'base' }} [options]
 */
export function buildContractFragment(contractId, options = {}) {
  const def = CONTRACT_BY_ID[contractId];
  if (!def) {
    throw new Error(`Unknown @morpheus/contracts namespace: "${contractId}"`);
  }

  const audience = options.audience ?? (def.supportsDualSchema ? 'worker_input' : 'base');
  const dual = def.supportsDualSchema ? buildDualSchemas(def.schema) : null;
  const schema =
    audience === 'worker_input' && dual
      ? dual.worker_input
      : audience === 'stored' && dual
        ? dual.stored
        : def.schema;

  const properties = schema?.properties && typeof schema.properties === 'object'
    ? schema.properties
    : {};
  const writableFacets = Object.keys(properties).filter((key) => key !== 'contract');
  const requiredFields = Array.isArray(schema?.required) ? [...schema.required] : [];

  const fragment = {
    contractId: def.contractId,
    owner: def.owner,
    mutability: def.mutability,
    supportsDualSchema: Boolean(def.supportsDualSchema),
    schemaVariant: audience,
    strippedOperationalFields: def.supportsDualSchema
      ? [...STRIPPED_WORKER_OPERATIONAL_FIELDS]
      : [],
    writableFacets,
    requiredFields,
    schema,
    fragmentDigest: computeRequestDigest({
      contractId: def.contractId,
      schemaVariant: audience,
      writableFacets,
      requiredFields,
    }),
  };

  if (def.owner === 'morpheus-media' || contractId === 'media.shot_packet/1') {
    fragment.higgsfieldModelRegistry = ModelRegistry;
  }

  return fragment;
}

/**
 * Validates any payload against `@morpheus/contracts` using the generated
 * `worker_input`, `stored`, or `base` schema.
 *
 * @param {string} contractId
 * @param {unknown} payload
 * @param {'worker_input' | 'stored' | 'base'} [variant]
 */
export function validateAgainstContractFragment(contractId, payload, variant) {
  const def = CONTRACT_BY_ID[contractId];
  if (!def) {
    return {
      valid: false,
      errors: [{ code: 'unknown_contract', jsonPath: '$', message: `Unknown contract "${contractId}"` }],
    };
  }
  const effectiveVariant = variant ?? (def.supportsDualSchema ? 'worker_input' : 'base');
  return validateContract(contractId, payload, effectiveVariant);
}

/**
 * Builds and validates a `skills.release/1` record from a foundry skill entry.
 * @param {Record<string, unknown>} skill
 */
export function buildSkillReleaseContract(skill) {
  const record = {
    contract: 'skills.release/1',
    skillId: skill.skillId,
    version: skill.version,
    releaseDigest: skill.releaseDigest,
    role: skill.role,
    status: skill.releaseStatus ?? 'active',
  };
  const check = validateContract('skills.release/1', record);
  if (!check.valid) {
    throw new Error(`Invalid skills.release/1 for ${skill.skillId}: ${check.errors.map((e) => e.message).join('; ')}`);
  }
  return record;
}

/**
 * Builds and validates a `skills.binding/1` record linking a skill release to
 * an operation and its compatible `@morpheus/contracts` namespaces.
 * @param {Record<string, unknown>} skill
 * @param {{ applicableOperation?: string, bindingId?: string }} [options]
 */
export function buildSkillBindingContract(skill, options = {}) {
  const applicableOperation =
    options.applicableOperation ?? skill.defaultOperation ?? skill.d12Tools?.[0]?.name ?? 'story.card.patch';
  const slug = String(skill.skillId ?? 'skill').replace(/[^a-zA-Z0-9_-]+/g, '_');
  const record = {
    contract: 'skills.binding/1',
    bindingId: options.bindingId ?? `bind_${slug}_${skill.version}`,
    releaseDigest: skill.releaseDigest,
    compatibleContracts: [...(skill.compatibleContracts ?? [])],
    applicableOperation,
    maxInstructionTokens: Number(skill.maxInstructionTokens ?? 1800),
  };
  const check = validateContract('skills.binding/1', record);
  if (!check.valid) {
    throw new Error(`Invalid skills.binding/1 for ${skill.skillId}: ${check.errors.map((e) => e.message).join('; ')}`);
  }
  return record;
}

/**
 * Builds and validates a `skills.prompt_template/1` record enforcing the
 * 5-block Prompt Economy structure (`ROLE`, `CONTRACT`, `BOUNDARY`, `INPUTS`, `OUTPUT`).
 * @param {Record<string, unknown>} skill
 */
export function buildPromptTemplateContract(skill) {
  const slug = String(skill.skillId ?? 'skill').replace(/[^a-zA-Z0-9_-]+/g, '_');
  const record = {
    contract: 'skills.prompt_template/1',
    templateId: `tpl_${slug}`,
    version: skill.version,
    role: skill.role,
    blocks: ['ROLE', 'CONTRACT', 'BOUNDARY', 'INPUTS', 'OUTPUT'],
    variables: [...(skill.templateVariables ?? ['projectLabel', 'sceneLabel', 'participationMode'])],
  };
  const check = validateContract('skills.prompt_template/1', record);
  if (!check.valid) {
    throw new Error(`Invalid skills.prompt_template/1 for ${skill.skillId}: ${check.errors.map((e) => e.message).join('; ')}`);
  }
  return record;
}

/**
 * Builds and validates a `skills.catalog/1` projection from the catalog entries.
 * @param {{ catalogVersion: string, entries: Array<Record<string, unknown>> }} catalog
 */
export function buildSkillsCatalogContract(catalog) {
  const record = {
    contract: 'skills.catalog/1',
    catalogVersion: catalog.catalogVersion,
    entries: catalog.entries.map((entry) => ({
      skillId: entry.skillId,
      releaseDigest: entry.releaseDigest,
      role: entry.role,
    })),
  };
  const check = validateContract('skills.catalog/1', record);
  if (!check.valid) {
    throw new Error(`Invalid skills.catalog/1: ${check.errors.map((e) => e.message).join('; ')}`);
  }
  return record;
}
