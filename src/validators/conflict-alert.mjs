import { CONTRACT_BY_ID } from '../registry/namespaces.mjs';
import { validateJsonSchema } from './json-schema.mjs';

const SLEEVELESS_GARMENT_RE = /\b(?:sleeveless|strapless|halter|tank|camisole)\b/i;
const SLEEVE_WEAR_RE = /\b(?:sleeve_tear|torn_sleeve|ripped_sleeve|cuff_fray|rolled_sleeves?)\b/i;

/**
 * Builds and validates a gentle (`blocking: false`) `contract.conflict_alert/1` carrying
 * exact `whereToFix`, `howToFix`, and `suggestedPatches` instructions.
 * @param {{
 *   alertId: string,
 *   projectId: string,
 *   origin?: 'checker' | 'engine' | 'model',
 *   code: string,
 *   message: string,
 *   whereToFix: {
 *     primaryCardId: string,
 *     primaryCardType: string,
 *     primaryFacet: string,
 *     conflictingCardId?: string,
 *     conflictingCardType?: string,
 *     conflictingFacet?: string,
 *   },
 *   howToFix: string,
 *   suggestedPatches: Array<{
 *     operation: 'patch' | 'replace' | 'remove' | 'add',
 *     cardId: string,
 *     facet: string,
 *     suggestedValueHint?: unknown,
 *   }>
 * }} input
 */
export function buildConflictAlert(input) {
  const alert = {
    contract: 'contract.conflict_alert/1',
    alertId: input.alertId,
    projectId: input.projectId,
    origin: input.origin ?? 'engine',
    blocking: false,
    code: input.code,
    message: input.message,
    whereToFix: input.whereToFix,
    howToFix: input.howToFix,
    suggestedPatches: input.suggestedPatches,
  };
  const schema = CONTRACT_BY_ID['contract.conflict_alert/1'].schema;
  const check = validateJsonSchema(schema, alert);
  if (!check.valid) {
    throw new TypeError(`Invalid contract.conflict_alert/1: ${check.errors.map((e) => `${e.jsonPath} ${e.message}`).join('; ')}`);
  }
  return alert;
}

/**
 * Detects garment-specific State wear contradictions (e.g., sleeveless dress Wardrobe vs sleeve_tear State wear)
 * and emits a gentle nonblocking `contract.conflict_alert/1` with exact WHERE and HOW instructions.
 * @param {{
 *   projectId: string,
 *   wardrobeCard: { cardId: string, garmentSummary: string },
 *   stateCard: { cardId: string, wearTags: string[] },
 *   alertId?: string
 * }} params
 */
export function detectWardrobeStateConflict({ projectId, wardrobeCard, stateCard, alertId = 'alert_wardrobe_state_01' }) {
  const isSleeveless = SLEEVELESS_GARMENT_RE.test(wardrobeCard.garmentSummary || '');
  const badWearTag = (stateCard.wearTags || []).find((tag) => SLEEVE_WEAR_RE.test(tag));
  if (!isSleeveless || !badWearTag) {
    return null;
  }
  return buildConflictAlert({
    alertId,
    projectId,
    origin: 'checker',
    code: 'wardrobe_state_wear_mismatch',
    message: `State card "${stateCard.cardId}" specifies "${badWearTag}", which conflicts with sleeveless garment on Wardrobe card "${wardrobeCard.cardId}".`,
    whereToFix: {
      primaryCardId: stateCard.cardId,
      primaryCardType: 'state',
      primaryFacet: 'wearTags',
      conflictingCardId: wardrobeCard.cardId,
      conflictingCardType: 'wardrobe',
      conflictingFacet: 'garmentSummary',
    },
    howToFix: `Remove or replace "${badWearTag}" on State card "${stateCard.cardId}" (wearTags) with shoulder/hem wear compatible with "${wardrobeCard.cardId}", or restore sleeves on Wardrobe card "${wardrobeCard.cardId}" (garmentSummary).`,
    suggestedPatches: [
      {
        operation: 'replace',
        cardId: stateCard.cardId,
        facet: 'wearTags',
        suggestedValueHint: (stateCard.wearTags || []).filter((t) => t !== badWearTag).concat(['hem_fray']),
      },
    ],
  });
}
