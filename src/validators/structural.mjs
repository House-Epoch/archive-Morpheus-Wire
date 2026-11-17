import { validateJsonSchema } from './json-schema.mjs';
import { validateDualLinkIndex } from './dual-index.mjs';
import { scanForForbiddenByoOrWalletFields } from './byo-connection.mjs';
import { validateModelSelection } from '../registry/model-registry.mjs';

export const BANNED_RENDER_TOKEN_RE = /\b(?:render|rendering|renderer)\b/i;
export const RAW_ENTITY_ID_RE = /\bent_[0-9A-HJKMNP-TV-Z]{26}\b/;
export const RAW_INTERNAL_ID_RE = /\b(?:scn|tp|shot|card|asset|job|run|proj|usr|patch|flip)_[0-9a-zA-Z_-]{4,}\b/;
export const RAW_UUID_RE = /\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/i;

export const FIVE_GROUP_SLOT_ORDER = Object.freeze({
  location_references: 1,
  entity_state_prop_references: 2,
  previous_output: 3,
  blocking_still_or_previs: 4,
  style_sheet: 5,
});

/**
 * Checks compiled prompt text for banned tokens (`render`, `rendering`, `renderer`) and raw internal IDs.
 * @param {string} promptText
 * @returns {{ valid: boolean, violations: Array<{ code: string, match: string, detail: string }> }}
 */
export function validatePromptTextClean(promptText) {
  const violations = [];
  if (typeof promptText !== 'string') {
    return { valid: false, violations: [{ code: 'invalid_prompt_type', match: '', detail: 'Prompt text must be a string' }] };
  }
  const renderMatch = promptText.match(BANNED_RENDER_TOKEN_RE);
  if (renderMatch) {
    violations.push({
      code: 'banned_prompt_token',
      match: renderMatch[0],
      detail: `Compiled prompt contains banned token "${renderMatch[0]}"`,
    });
  }
  for (const [label, rx] of [
    ['entity_id', RAW_ENTITY_ID_RE],
    ['internal_id', RAW_INTERNAL_ID_RE],
    ['uuid', RAW_UUID_RE],
  ]) {
    const idMatch = promptText.match(rx);
    if (idMatch) {
      violations.push({
        code: 'raw_id_leak',
        match: idMatch[0],
        detail: `Compiled prompt leaked raw ${label} "${idMatch[0]}"`,
      });
    }
  }
  return { valid: violations.length === 0, violations };
}

/**
 * Validates that half-open intervals `[start, end)` are positive, sorted, contiguous,
 * overlap-free, and cover `[0, expectedTotal]` cleanly.
 * @param {Array<{ start: number, end: number }>} intervals
 * @param {number} [expectedTotal]
 * @returns {{ valid: boolean, errors: Array<{ code: string, index: number, detail: string }> }}
 */
export function validateContiguousHalfOpenIntervals(intervals, expectedTotal) {
  const errors = [];
  if (!Array.isArray(intervals) || intervals.length === 0) {
    return { valid: false, errors: [{ code: 'empty_intervals', index: -1, detail: 'Intervals array must be non-empty' }] };
  }
  let cursor = 0;
  for (let i = 0; i < intervals.length; i += 1) {
    const iv = intervals[i];
    if (!iv || !Number.isFinite(iv.start) || !Number.isFinite(iv.end)) {
      errors.push({ code: 'non_finite_interval', index: i, detail: 'Interval start/end must be finite numbers' });
      continue;
    }
    if (iv.end <= iv.start) {
      errors.push({ code: 'non_positive_interval', index: i, detail: `Interval [${iv.start}, ${iv.end}) must satisfy end > start` });
    }
    if (iv.start < cursor) {
      errors.push({ code: 'overlapping_interval', index: i, detail: `Interval starts at ${iv.start} before previous end ${cursor}` });
    } else if (iv.start > cursor) {
      errors.push({ code: 'interval_gap', index: i, detail: `Gap between ${cursor} and ${iv.start}` });
    }
    cursor = iv.end;
  }
  if (expectedTotal !== undefined && Math.abs(cursor - expectedTotal) > 1e-6) {
    errors.push({
      code: 'interval_total_mismatch',
      index: intervals.length - 1,
      detail: `Intervals end at ${cursor}, expected total ${expectedTotal}`,
    });
  }
  return { valid: errors.length === 0, errors };
}

/**
 * Validates deterministic 5-group reference slot ordering (`1..5`, `style_sheet` ALWAYS LAST).
 * @param {Array<{ slotOrdinal: string, groupOrder: number, role?: string }>} orderedSlots
 * @returns {{ valid: boolean, errors: Array<{ code: string, index: number, detail: string }> }}
 */
export function validateFiveGroupSlotOrder(orderedSlots) {
  const errors = [];
  if (!Array.isArray(orderedSlots)) {
    return { valid: false, errors: [{ code: 'invalid_slots', index: -1, detail: 'orderedSlots must be an array' }] };
  }
  let maxGroupSeen = 0;
  let styleSheetSeen = false;

  for (let i = 0; i < orderedSlots.length; i += 1) {
    const slot = orderedSlots[i];
    const expectedOrdinal = `Image${i + 1}`;
    if (slot.slotOrdinal !== expectedOrdinal) {
      errors.push({
        code: 'slot_ordinal_mismatch',
        index: i,
        detail: `Expected slotOrdinal "${expectedOrdinal}", got "${slot.slotOrdinal}"`,
      });
    }
    if (![1, 2, 3, 4, 5].includes(slot.groupOrder)) {
      errors.push({
        code: 'invalid_group_order',
        index: i,
        detail: `groupOrder must be 1..5, got ${slot.groupOrder}`,
      });
      continue;
    }
    if (slot.role === 'style_sheet' && slot.groupOrder !== 5) {
      errors.push({
        code: 'style_sheet_not_group_5',
        index: i,
        detail: `style_sheet slot must use groupOrder 5, got ${slot.groupOrder}`,
      });
    }
    if (styleSheetSeen && slot.groupOrder < 5) {
      errors.push({
        code: 'style_sheet_not_last',
        index: i,
        detail: `Slot groupOrder ${slot.groupOrder} appeared after style_sheet (group 5 must be LAST)`,
      });
    }
    if (slot.groupOrder < maxGroupSeen) {
      errors.push({
        code: 'out_of_order_slot_group',
        index: i,
        detail: `groupOrder ${slot.groupOrder} precedes earlier groupOrder ${maxGroupSeen}`,
      });
    }
    maxGroupSeen = Math.max(maxGroupSeen, slot.groupOrder);
    if (slot.groupOrder === 5 || slot.role === 'style_sheet') {
      styleSheetSeen = true;
    }
  }
  return { valid: errors.length === 0, errors };
}

/**
 * Validates Image-Over-Text smart baseline reuse vs required State reference:
 * - Unaltered baseline entities may reuse approved `character_sheet` (characters/creatures)
 *   or `prop_identity` (`identity` for props) directly without extra State generation.
 * - Altered states (`hasAlteredState: true` / `progressionActive: true` / `stateCardId` / `wardrobeOverride`)
 *   MUST reference `state_reference` and MUST NOT fall back to clean `character_sheet` or `prop_identity`.
 * @param {Array<{ entityId: string, entityKind?: 'character' | 'creature' | 'prop' | 'other', hasAlteredState?: boolean, progressionActive?: boolean, stateCardId?: string | null, wardrobeOverride?: string | null, referenceRoleUsed: 'character_sheet' | 'identity' | 'prop_identity' | 'state_reference' }>} entityBindings
 * @returns {{ valid: boolean, errors: Array<{ code: string, entityId: string, detail: string }> }}
 */
export function validateImageOverTextBaseline(entityBindings) {
  const errors = [];
  if (!Array.isArray(entityBindings)) {
    return { valid: true, errors };
  }
  for (const binding of entityBindings) {
    const isAltered = Boolean(
      binding.hasAlteredState ||
        binding.progressionActive ||
        binding.stateCardId ||
        binding.wardrobeOverride,
    );
    const role = binding.referenceRoleUsed;
    if (isAltered) {
      if (role !== 'state_reference') {
        errors.push({
          code: 'missing_state_reference',
          entityId: binding.entityId,
          detail: `Altered entity "${binding.entityId}" requires "state_reference"; fallback to "${role}" is forbidden`,
        });
      }
    } else {
      const allowedBaseline = binding.entityKind === 'prop'
        ? ['identity', 'prop_identity', 'state_reference']
        : ['character_sheet', 'identity', 'prop_identity', 'state_reference'];
      if (!allowedBaseline.includes(role)) {
        errors.push({
          code: 'invalid_baseline_reference_role',
          entityId: binding.entityId,
          detail: `Unaltered entity "${binding.entityId}" used unsupported reference role "${role}"`,
        });
      }
    }
  }
  return { valid: errors.length === 0, errors };
}

/**
 * Runs Tier 1 deterministic Structural Validation (`contract.validation.structural/1`).
 * @param {{
 *   validationId?: string,
 *   targetContract: string,
 *   targetRevision?: number,
 *   schema?: Record<string, unknown>,
 *   payload: Record<string, unknown>,
 *   links?: Array<{ kind: 'entity' | 'card', ref: string, cardType?: string }>,
 *   indices?: { classLexicon: Set<string> | Map<string, unknown>, cards: Set<string> | Map<string, unknown> },
 *   intervals?: Array<{ start: number, end: number }>,
 *   expectedTotalDuration?: number,
 *   entityBindings?: Array<Record<string, unknown>>,
 *   modelSelection?: { provider?: string, modelId?: string, kind?: 'image' | 'video' | 'tts' },
 *   exifOrientations?: number[],
 * }} input
 */
export function validateStructural(input) {
  const checks = [];
  const payload = input.payload || {};

  if (input.schema) {
    const res = validateJsonSchema(input.schema, payload);
    checks.push({
      rule: 'closed_json_schema',
      passed: res.valid,
      jsonPath: res.errors[0]?.jsonPath,
      detail: res.errors[0]?.message,
    });
  }

  if (input.links && input.indices) {
    const res = validateDualLinkIndex(input.links, input.indices);
    checks.push({
      rule: 'dual_index_entity_or_card_link',
      passed: res.valid,
      detail: res.errors[0]?.detail,
    });
  }

  // Fluid mutable TimePoint duration_seconds + audio anchor check
  const timePoints = Array.isArray(payload.timePoints)
    ? payload.timePoints
    : payload.contract === 'story.time_point/1'
      ? [payload]
      : [];
  if (timePoints.length > 0 || typeof payload.duration_seconds === 'number') {
    let durOk = true;
    let durDetail;
    const items = timePoints.length > 0 ? timePoints : [payload];
    for (let i = 0; i < items.length; i += 1) {
      const tp = items[i];
      const d = tp.duration_seconds;
      if (typeof d !== 'number' || !Number.isFinite(d) || d <= 0) {
        durOk = false;
        durDetail = `TimePoint[${i}] duration_seconds must be a finite float > 0`;
        break;
      }
      if ((tp.timeAnchorMode === 'audio_first_tts' || tp.timeAnchorMode === 'supplied_audio') && !tp.audio_anchor_asset_id) {
        durOk = false;
        durDetail = `TimePoint[${i}] with timeAnchorMode "${tp.timeAnchorMode}" requires audio_anchor_asset_id`;
        break;
      }
    }
    checks.push({
      rule: 'fluid_duration_positive',
      passed: durOk,
      detail: durDetail,
    });
  }

  if (input.intervals) {
    const res = validateContiguousHalfOpenIntervals(input.intervals, input.expectedTotalDuration);
    checks.push({
      rule: 'contiguous_half_open_intervals',
      passed: res.valid,
      detail: res.errors[0]?.detail,
    });
  }

  if (input.entityBindings) {
    const res = validateImageOverTextBaseline(input.entityBindings);
    checks.push({
      rule: 'image_over_text_smart_baseline',
      passed: res.valid,
      detail: res.errors[0]?.detail,
    });
  }

  if (typeof payload.compiledPromptText === 'string' || typeof payload.promptText === 'string') {
    const text = payload.compiledPromptText ?? payload.promptText;
    const res = validatePromptTextClean(text);
    checks.push({
      rule: 'banned_render_or_id_leak',
      passed: res.valid,
      detail: res.violations[0]?.detail,
    });
  }

  if (Array.isArray(payload.orderedSlots)) {
    const res = validateFiveGroupSlotOrder(payload.orderedSlots);
    checks.push({
      rule: 'deterministic_5group_slot_order_style_last',
      passed: res.valid,
      detail: res.errors[0]?.detail,
    });
  }

  if (Array.isArray(input.exifOrientations)) {
    const bad = input.exifOrientations.find((o) => o !== 1);
    checks.push({
      rule: 'exif1_normalized_canvas',
      passed: bad === undefined,
      detail: bad !== undefined ? `EXIF orientation must be 1 before compositing, got ${bad}` : undefined,
    });
  }

  if (input.modelSelection) {
    const res = validateModelSelection(input.modelSelection);
    checks.push({
      rule: 'model_registry_pin',
      passed: res.valid,
      detail: res.detail,
    });
  }

  if (input.targetContract === 'studio.user_connection/1') {
    const res = scanForForbiddenByoOrWalletFields(payload);
    checks.push({
      rule: 'zero_wallet_or_secret_fields',
      passed: res.valid,
      jsonPath: res.violations[0]?.jsonPath,
      detail: res.violations[0]?.detail,
    });
  }

  const passed = checks.every((c) => c.passed);
  return {
    contract: 'contract.validation.structural/1',
    validationId: input.validationId ?? 'val_structural_01',
    targetContract: input.targetContract,
    targetRevision: input.targetRevision ?? 1,
    passed,
    blocking: true,
    checks,
  };
}
