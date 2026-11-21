/**
 * Dual Link Index validators (lucid-house-v2 §4.4 / F-R2-04).
 * - Entity links (`@entity` / `ent_<ulid>`) resolve strictly against `classLexicon`.
 * - Non-entity card links (`@event`, `@wardrobe`, `@state`, `@progression`, `@shot`, `@presentation_plan`, `@card`)
 *   resolve strictly against the separate `cards` index.
 */

export const ENTITY_ID_PATTERN = /^ent_[0-9A-HJKMNP-TV-Z]{26}$/;
export const CARD_PREFIX_PATTERN = /^@(event|wardrobe|state|progression|shot|presentation_plan|card):([a-zA-Z0-9._-]+)$/;
export const ENTITY_LINK_PATTERN = /^@(?:entity:)?(ent_[0-9A-HJKMNP-TV-Z]{26})$/;

const NON_ENTITY_CARD_TYPES = new Set([
  'event',
  'wardrobe',
  'state',
  'progression',
  'shot',
  'presentation_plan',
  'card',
]);

/**
 * Validates whether `id` is a valid rename-proof `ent_<ulid>` identifier.
 * @param {unknown} id
 * @returns {boolean}
 */
export function isEntityUlid(id) {
  return typeof id === 'string' && ENTITY_ID_PATTERN.test(id);
}

/**
 * Resolves and validates a list of typed references against separate
 * `classLexicon` (Set/Map of `ent_<ulid>`) and `cards` (Set/Map of card keys/IDs).
 * @param {Array<{ kind: 'entity' | 'card', ref: string, cardType?: string }>} references
 * @param {{ classLexicon: Set<string> | Map<string, unknown>, cards: Set<string> | Map<string, unknown> }} indices
 * @returns {{ valid: boolean, errors: Array<{ code: string, ref: string, detail: string }> }}
 */
export function validateDualLinkIndex(references, { classLexicon, cards }) {
  const hasEntity = (id) => (classLexicon instanceof Map ? classLexicon.has(id) : classLexicon.has(id));
  const hasCard = (id) => (cards instanceof Map ? cards.has(id) : cards.has(id));
  const errors = [];

  for (const item of references) {
    if (!item || typeof item !== 'object') {
      errors.push({ code: 'invalid_reference_entry', ref: String(item), detail: 'Reference entry must be an object' });
      continue;
    }

    if (item.kind === 'entity') {
      const entityMatch = typeof item.ref === 'string' ? item.ref.match(ENTITY_LINK_PATTERN) : null;
      const normalized = entityMatch ? entityMatch[1] : item.ref;
      if (typeof item.ref === 'string' && CARD_PREFIX_PATTERN.test(item.ref)) {
        errors.push({
          code: 'dual_index_mismatch',
          ref: item.ref,
          detail: 'Non-entity @card reference cannot resolve as a Class Lexicon entity',
        });
        continue;
      }
      if (!isEntityUlid(normalized)) {
        errors.push({
          code: 'invalid_entity_id',
          ref: String(item.ref),
          detail: 'Entity reference must match rename-proof ent_<26-char-ULID>',
        });
        continue;
      }
      if (!hasEntity(normalized)) {
        errors.push({
          code: 'unknown_reference',
          ref: normalized,
          detail: `Entity "${normalized}" does not exist in project Class Lexicon`,
        });
      }
    } else if (item.kind === 'card') {
      if (isEntityUlid(item.ref) || (typeof item.ref === 'string' && ENTITY_LINK_PATTERN.test(item.ref))) {
        errors.push({
          code: 'dual_index_mismatch',
          ref: String(item.ref),
          detail: 'Class Lexicon entity ID cannot resolve through the non-entity cards index',
        });
        continue;
      }
      if (item.cardType && !NON_ENTITY_CARD_TYPES.has(item.cardType)) {
        errors.push({
          code: 'invalid_card_type',
          ref: String(item.ref),
          detail: `Unsupported cardType "${item.cardType}"`,
        });
        continue;
      }
      if (typeof item.ref !== 'string' || item.ref.length === 0) {
        errors.push({ code: 'invalid_card_ref', ref: String(item.ref), detail: 'Card ref must be a non-empty string' });
        continue;
      }
      const cardKey = item.ref.startsWith('@') ? item.ref : `@card:${item.ref}`;
      if (!hasCard(item.ref) && !hasCard(cardKey)) {
        errors.push({
          code: 'unknown_reference',
          ref: item.ref,
          detail: `Card "${item.ref}" does not exist in project cards index`,
        });
      }
    } else {
      errors.push({
        code: 'invalid_reference_kind',
        ref: String(item.ref),
        detail: `Reference kind must be "entity" or "card", got "${item.kind}"`,
      });
    }
  }

  return { valid: errors.length === 0, errors };
}
