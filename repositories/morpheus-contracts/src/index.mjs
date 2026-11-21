import { CONTRACT_DEFINITIONS, CONTRACT_BY_ID } from './registry/namespaces.mjs';
import {
  ModelRegistry,
  ALLOWED_MODEL_IDS,
  RETIRED_PROVIDERS,
  resolveModelForKind,
  validateModelSelection,
} from './registry/model-registry.mjs';
import {
  STRIPPED_WORKER_OPERATIONAL_FIELDS,
  DEPENDENCY_TABLE,
  buildDualSchemas,
  computeOutOfDate,
  evaluateDependencies,
} from './registry/dual-schema.mjs';
import {
  canonicalizeJcs,
  extractDigestEnvelope,
  computeRequestDigest,
  buildDedupeKey,
  evaluateIdempotency,
} from './crypto/jcs.mjs';
import { validateJsonSchema } from './validators/json-schema.mjs';
import {
  ENTITY_ID_PATTERN,
  CARD_PREFIX_PATTERN,
  ENTITY_LINK_PATTERN,
  isEntityUlid,
  validateDualLinkIndex,
} from './validators/dual-index.mjs';
import {
  BYO_PROVIDERS,
  FORBIDDEN_WALLET_OR_SECRET_FIELDS,
  scanForForbiddenByoOrWalletFields,
  projectMaskedUserConnection,
} from './validators/byo-connection.mjs';
import {
  BANNED_RENDER_TOKEN_RE,
  RAW_ENTITY_ID_RE,
  RAW_INTERNAL_ID_RE,
  RAW_UUID_RE,
  FIVE_GROUP_SLOT_ORDER,
  validatePromptTextClean,
  validateContiguousHalfOpenIntervals,
  validateFiveGroupSlotOrder,
  validateImageOverTextBaseline,
  validateStructural,
} from './validators/structural.mjs';
import {
  PERCEIVABLE_EVIDENCE_SCOPES,
  PERCEIVABLE_DIMENSIONS,
  buildPerceivableReceipt,
} from './validators/perceivable.mjs';
import {
  buildConflictAlert,
  detectWardrobeStateConflict,
} from './validators/conflict-alert.mjs';

/**
 * Validates any payload against a named contract namespace and optional dual variant.
 * @param {string} contractId
 * @param {unknown} data
 * @param {'base' | 'worker_input' | 'stored'} [variant='base']
 */
export function validateContract(contractId, data, variant = 'base') {
  const def = CONTRACT_BY_ID[contractId];
  if (!def) {
    return {
      valid: false,
      errors: [{ code: 'unknown_contract', jsonPath: '$', message: `Unknown contract "${contractId}"` }],
    };
  }
  let schema = def.schema;
  if (variant !== 'base') {
    if (!def.supportsDualSchema) {
      return {
        valid: false,
        errors: [{ code: 'unsupported_variant', jsonPath: '$', message: `Contract "${contractId}" has no dual ${variant} schema` }],
      };
    }
    schema = buildDualSchemas(def.schema)[variant];
  }
  return validateJsonSchema(schema, data);
}

export {
  CONTRACT_DEFINITIONS,
  CONTRACT_BY_ID,
  ModelRegistry,
  ALLOWED_MODEL_IDS,
  RETIRED_PROVIDERS,
  resolveModelForKind,
  validateModelSelection,
  STRIPPED_WORKER_OPERATIONAL_FIELDS,
  DEPENDENCY_TABLE,
  buildDualSchemas,
  computeOutOfDate,
  evaluateDependencies,
  canonicalizeJcs,
  extractDigestEnvelope,
  computeRequestDigest,
  buildDedupeKey,
  evaluateIdempotency,
  validateJsonSchema,
  ENTITY_ID_PATTERN,
  CARD_PREFIX_PATTERN,
  ENTITY_LINK_PATTERN,
  isEntityUlid,
  validateDualLinkIndex,
  BYO_PROVIDERS,
  FORBIDDEN_WALLET_OR_SECRET_FIELDS,
  scanForForbiddenByoOrWalletFields,
  projectMaskedUserConnection,
  BANNED_RENDER_TOKEN_RE,
  RAW_ENTITY_ID_RE,
  RAW_INTERNAL_ID_RE,
  RAW_UUID_RE,
  FIVE_GROUP_SLOT_ORDER,
  validatePromptTextClean,
  validateContiguousHalfOpenIntervals,
  validateFiveGroupSlotOrder,
  validateImageOverTextBaseline,
  validateStructural,
  PERCEIVABLE_EVIDENCE_SCOPES,
  PERCEIVABLE_DIMENSIONS,
  buildPerceivableReceipt,
  buildConflictAlert,
  detectWardrobeStateConflict,
};
