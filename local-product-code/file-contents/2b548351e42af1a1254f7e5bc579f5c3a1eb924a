/**
 * Clean loader for `@morpheus/contracts` supporting both package export resolution
 * (when linked in node_modules) and worktree-relative resolution without touching package.json.
 */
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));

async function loadContracts() {
  try {
    return await import('@morpheus/contracts');
  } catch (err) {
    if (err?.code !== 'ERR_MODULE_NOT_FOUND' && !String(err?.message || '').includes('@morpheus/contracts')) {
      throw err;
    }
    const localRepoEntry = path.resolve(HERE, '..', '..', '..', '..', 'Repos', 'morpheus-contracts', 'src', 'index.mjs');
    return await import(pathToFileURL(localRepoEntry).href);
  }
}

const contracts = await loadContracts();

export const {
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
  validateContract,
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
} = contracts;
