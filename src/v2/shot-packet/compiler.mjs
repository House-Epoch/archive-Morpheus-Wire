import crypto from 'node:crypto';
import {
  ModelRegistry,
  FIVE_GROUP_SLOT_ORDER,
  buildConflictAlert,
  canonicalizeJcs,
  detectWardrobeStateConflict,
  resolveModelForKind,
  scanForForbiddenByoOrWalletFields,
  validateContiguousHalfOpenIntervals,
  validateContract,
  validateFiveGroupSlotOrder,
  validateImageOverTextBaseline,
  validateModelSelection,
  validatePromptTextClean,
  validateStructural,
} from '@morpheus/contracts';

export const PROMPT_COMPILER_VERSION = 'shot-packet-compiler/2.2.0';
export const ALLOWED_MEDIUMS = Object.freeze([
  'film_cut',
  'trailer',
  'comic_book',
  'storyboard',
  'music_video',
]);
export const CANONICAL_SHOT_METHODS = Object.freeze([
  'storyboard_guided',
  'previs_video_guided',
  'reference_guided',
]);
export const LEGACY_METHOD_ALIASES = Object.freeze({
  animatic_direct: 'previs_video_guided',
  previs_direct: 'previs_video_guided',
  storyboard: 'storyboard_guided',
  reference: 'reference_guided',
});
export const TIME_ANCHOR_MODES = Object.freeze([
  'opus_context',
  'supplied_audio',
  'audio_first_tts',
]);
export const CONTINUITY_MODES = Object.freeze([
  'standalone',
  'opens',
  'continues',
  'closes',
]);

export const VIDEO_PERFORMANCE_DECOUPLING_PROMPT =
  'The video reference is a driving guide only. Use it strictly for movement, camera movement, blocking and placement: follow its motion closely. Do not copy its performance, faces, bodies, textures or look. Performance, expression and acting come from this prompt and the action described. The look comes from the reference images and the style sheet.';

export const STORYBOARD_FRAME_DECOUPLING_PROMPT =
  'Create one storyboard frame of the moment below. Match the blocking still exactly for camera, framing, positions and placement; do not copy its look or treat its figures as performance. Performance comes from this prompt; the look comes from the reference images and the style sheet. One image, no panels, no balloons.';

export const COMIC_PAGE_PRESET_PROMPT =
  'Create one finished comic book page that tells the moments below in order. Lay it out in panels that read left to right, top to bottom, with clear gutters between them. Size and shape panels by importance: a wide establishing panel to set the place, larger panels for key moments, smaller panels for quick beats. Vary camera distance and angle from panel to panel, and keep everyone where the blocking places them. Put every dialogue line in a speech balloon pointing to its speaker, in reading order; thoughts in thought balloons; narration in caption boxes; sound effects as drawn lettering inside the art. Lettering must be clean and legible. Keep every character, place and object matching its tagged reference image, and the whole page in the style of the style sheet. End the page on a moment that pulls the reader to the next page.';

export const AUDIO_MASTER_TIMING_PROMPT =
  'Use the supplied track as timing master. Preserve its words, speaker timing and measured duration. Stage the visible performance against those intervals. Do not add duplicate native dialogue.';

export const CONTINUITY_CONTINUE_PROMPT =
  'Continue from the previous output image: this shot picks up exactly where it ends.';

export const SEVEN_PART_SHOT_ORDER = Object.freeze([
  '1. Camera',
  '2. Composition',
  '3. Moment',
  '4. Action',
  '5. Performance',
  '6. Dialogue and vocals',
  '7. Grade',
]);

const ROLE_TO_GROUP_ORDER = Object.freeze({
  location_reference: FIVE_GROUP_SLOT_ORDER.location_references,
  character_sheet: FIVE_GROUP_SLOT_ORDER.entity_state_prop_references,
  identity: FIVE_GROUP_SLOT_ORDER.entity_state_prop_references,
  prop_identity: FIVE_GROUP_SLOT_ORDER.entity_state_prop_references,
  state_reference: FIVE_GROUP_SLOT_ORDER.entity_state_prop_references,
  previous_output: FIVE_GROUP_SLOT_ORDER.previous_output,
  blocking_still: FIVE_GROUP_SLOT_ORDER.blocking_still_or_previs,
  previs_video: FIVE_GROUP_SLOT_ORDER.blocking_still_or_previs,
  style_sheet: FIVE_GROUP_SLOT_ORDER.style_sheet,
});

const ROLE_INTRA_GROUP_RANK = Object.freeze({
  location_reference: 10,
  character_sheet: 20,
  identity: 21,
  state_reference: 22,
  prop_identity: 23,
  previous_output: 30,
  blocking_still: 40,
  previs_video: 41,
  style_sheet: 50,
});

const DEFAULT_STAPLING_FOR_ROLE = Object.freeze({
  location_reference: 'clean',
  character_sheet: 'top_right_label',
  identity: 'top_right_label',
  prop_identity: 'top_right_label',
  state_reference: 'top_right_label',
  previous_output: 'continuity_banner',
  blocking_still: 'previs_banner',
  previs_video: 'previs_banner',
  style_sheet: 'center_yellow_style_exclusion',
});

const DESCRIPTOR_DUMP_HEADER_RE =
  /\b(?:base\s+appearance|character\s+(?:sheet\s+)?description|appearance\s+profile|wardrobe\s+(?:spec|manifest|breakdown)|outfit\s+breakdown|color\s+palette|hex\s+codes?|eye\s+color|hair\s+color|skin\s+tone|facial\s+structure)\s*:/i;
const HEX_COLOR_RE = /#[0-9a-f]{6}\b/i;
const STATIC_CATALOG_RE =
  /\b(?:tall|petite|slender|muscular|pale|olive|freckled|hazel|emerald|chestnut|auburn)\b[^.]{0,80},\s*wearing\b[^.]{0,120},\s*(?:with|and)\s+(?:eyes|hair|jacket|coat|boots|skin)\b/i;
const ACTION_VERB_RE =
  /\b(?:steps?|walks?|runs?|sprints?|lunges?|turns?|lifts?|reaches?|grabs?|holds?|places?|opens?|closes?|pauses?|looks?|glances?|speaks?|whispers?|shouts?|leans?|sits?|stands?|draws?|drops?|raises?|enters?|exits?|crosses?|ducks?|dodges?|pushes?|pulls?|carries?|hands?|points?|kneels?|climbs?)\b/i;

function makeCompilerError(code, message, status = 400, detail = undefined, conflictAlerts = []) {
  const err = new Error(message || code);
  err.code = code;
  err.status = status;
  if (detail !== undefined) err.detail = detail;
  if (conflictAlerts.length > 0) err.conflictAlerts = conflictAlerts;
  return err;
}

function sha256Hex(input) {
  const text = typeof input === 'string' || Buffer.isBuffer(input) ? input : canonicalizeJcs(input);
  return crypto.createHash('sha256').update(text).digest('hex');
}

function roundMs(n) {
  return Math.round(n * 1000) / 1000;
}

function assertPositiveFloat(value, label) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) {
    throw makeCompilerError('invalid_duration', `${label} must be a finite number > 0, got ${value}`, 400);
  }
  return roundMs(value);
}

/**
 * Maps canonical and historical shot methods (`animatic_direct`, `previs_direct`)
 * onto `storyboard_guided | previs_video_guided | reference_guided`.
 * @param {string} method
 */
export function normalizeShotMethod(method) {
  const raw = String(method ?? '').trim();
  const mapped = LEGACY_METHOD_ALIASES[raw] ?? raw;
  if (!CANONICAL_SHOT_METHODS.includes(mapped)) {
    throw makeCompilerError(
      'unsupported_shot_method',
      `Unsupported shot method "${method}"; expected ${CANONICAL_SHOT_METHODS.join(' | ')}`,
      400,
    );
  }
  return mapped;
}

/**
 * Computes a deterministic `style_digest` for organizing style/entity reference sets
 * by shared aesthetic across matching mediums (`comic_book`, `storyboard`, `film_cut`, `trailer`, `music_video`).
 */
export function computeStyleDigest({
  styleAssetId,
  styleCleanSha256,
  lookSpec = null,
  aestheticKey = null,
  mediums = [],
} = {}) {
  if (!styleAssetId || !styleCleanSha256) {
    throw makeCompilerError('style_reference_required', 'styleAssetId and styleCleanSha256 are required for style_digest', 400);
  }
  return sha256Hex({
    styleAssetId: String(styleAssetId),
    styleCleanSha256: String(styleCleanSha256),
    aestheticKey: aestheticKey ? String(aestheticKey) : null,
    lookSpec: lookSpec ?? null,
    sharedMediums: Array.from(new Set(mediums)).sort(),
  });
}

/**
 * Organizes style/entity reference sets across matching-aesthetic mediums under one shared `style_digest`.
 */
export function organizeStyleEntitySets({
  styleSheet,
  entitySets = [],
  mediums = [],
} = {}) {
  const styleDigest = computeStyleDigest({
    styleAssetId: styleSheet?.assetId,
    styleCleanSha256: styleSheet?.cleanOriginalSha256,
    lookSpec: styleSheet?.lookSpec ?? null,
    aestheticKey: styleSheet?.aestheticKey ?? null,
    mediums,
  });

  const sortedEntities = [...entitySets].sort((a, b) =>
    String(a.entityId ?? '').localeCompare(String(b.entityId ?? '')),
  );

  return {
    styleDigest,
    styleAssetId: styleSheet.assetId,
    sharedAcrossMediums: Array.from(new Set(mediums)).sort(),
    entitySets: sortedEntities,
    lookSetDigest: sha256Hex({
      styleDigest,
      entities: sortedEntities.map((e) => ({
        entityId: e.entityId,
        role: e.role,
        assetId: e.assetId,
        cleanOriginalSha256: e.cleanOriginalSha256,
      })),
    }),
  };
}

/**
 * Prepares or validates Dual Time Anchors (`opus_context | supplied_audio | audio_first_tts`)
 * BEFORE visual generation. When `audio_first_tts` runs, pins Higgsfield `text2speech_v2`
 * and locks `tp.duration_seconds` (`duration_source: 'measured_audio'`) + `audio_anchor_asset_id`.
 */
export async function resolveShotTimeAnchors({
  timePoints = [],
  timeAnchorMode = 'opus_context',
  suppliedAudioAnchors = {},
  workspaceTpOverrides = [],
  ttsSynthesize = null,
  projectId = null,
} = {}) {
  if (!TIME_ANCHOR_MODES.includes(timeAnchorMode)) {
    throw makeCompilerError(
      'invalid_time_anchor_mode',
      `Unsupported timeAnchorMode "${timeAnchorMode}"; expected ${TIME_ANCHOR_MODES.join(' | ')}`,
      400,
    );
  }
  if (!Array.isArray(timePoints) || timePoints.length === 0) {
    throw makeCompilerError('time_points_required', 'At least one TimePoint is required to compile a ShotPacket', 400);
  }

  const overrideByTp = new Map();
  for (const ov of workspaceTpOverrides || []) {
    if (ov && typeof ov.tp_id === 'string') {
      overrideByTp.set(ov.tp_id, ov);
    }
  }

  const getSupplied = (tpId) =>
    suppliedAudioAnchors instanceof Map ? suppliedAudioAnchors.get(tpId) : suppliedAudioAnchors?.[tpId];

  const ttsSpec = resolveModelForKind('tts');
  const resolvedTps = [];
  const audioReferences = [];

  for (const rawTp of timePoints) {
    const tpId = rawTp?.tp_id;
    if (!tpId || !/^tp_[0-9]{4,}$/.test(tpId)) {
      throw makeCompilerError('invalid_time_point_id', `Invalid tp_id "${tpId}"`, 400);
    }

    const ov = overrideByTp.get(tpId);
    const tp = ov
      ? {
          ...rawTp,
          ...(ov.duration_seconds !== undefined ? { duration_seconds: ov.duration_seconds, duration_source: 'workspace_override' } : {}),
          ...(ov.audio_anchor_asset_id !== undefined ? { audio_anchor_asset_id: ov.audio_anchor_asset_id } : {}),
          ...(ov.timeAnchorMode !== undefined ? { timeAnchorMode: ov.timeAnchorMode } : {}),
        }
      : { ...rawTp };

    if (timeAnchorMode === 'opus_context') {
      const duration = assertPositiveFloat(tp.duration_seconds, `TimePoint "${tpId}" duration_seconds`);
      resolvedTps.push({
        ...tp,
        duration_seconds: duration,
        duration_source: tp.duration_source ?? 'model_estimate',
        timeAnchorMode: 'opus_context',
        audio_anchor_asset_id: tp.audio_anchor_asset_id ?? null,
      });
      continue;
    }

    if (timeAnchorMode === 'supplied_audio') {
      const supplied = getSupplied(tpId);
      const assetId = supplied?.audio_anchor_asset_id ?? supplied?.assetId ?? tp.audio_anchor_asset_id ?? null;
      if (!assetId || typeof assetId !== 'string') {
        throw makeCompilerError(
          'missing_audio_anchor_asset',
          `TimePoint "${tpId}" in "supplied_audio" mode requires audio_anchor_asset_id`,
          400,
        );
      }
      const duration = assertPositiveFloat(
        supplied?.duration_seconds ?? supplied?.durationSeconds ?? tp.duration_seconds,
        `Supplied audio duration for "${tpId}"`,
      );
      resolvedTps.push({
        ...tp,
        duration_seconds: duration,
        duration_source: 'measured_audio',
        timeAnchorMode: 'supplied_audio',
        audio_anchor_asset_id: assetId,
      });
      audioReferences.push({
        tp_id: tpId,
        audio_anchor_asset_id: assetId,
        asset_id: assetId,
        url: supplied?.url ?? null,
        sha256: supplied?.sha256 ?? tp.audio_anchor_sha256 ?? null,
        duration_seconds: duration,
        source_mode: 'supplied_audio',
      });
      continue;
    }

    // audio_first_tts: pin Higgsfield text2speech_v2 and lock duration before visuals
    const preSupplied = getSupplied(tpId);
    let anchor = preSupplied ?? null;
    if (!anchor && tp.audio_anchor_asset_id) {
      anchor = {
        audio_anchor_asset_id: tp.audio_anchor_asset_id,
        duration_seconds: tp.duration_seconds,
        modelId: ttsSpec.modelId,
        provider: 'higgsfield',
      };
    }
    if (!anchor) {
      if (typeof ttsSynthesize !== 'function') {
        throw makeCompilerError(
          'missing_tts_adapter',
          `audio_first_tts for "${tpId}" requires pre-synthesized audio_anchor_asset_id or ttsSynthesize adapter`,
          400,
        );
      }
      anchor = await ttsSynthesize({
        projectId,
        tp,
        modelId: ttsSpec.modelId,
        provider: 'higgsfield',
      });
    }

    const usedModel = anchor?.modelId ?? ttsSpec.modelId;
    const modelCheck = validateModelSelection({
      provider: anchor?.provider ?? 'higgsfield',
      modelId: usedModel,
      kind: 'tts',
    });
    if (!modelCheck.valid) {
      throw makeCompilerError(modelCheck.code, modelCheck.detail, 400);
    }

    const assetId = anchor?.audio_anchor_asset_id ?? anchor?.assetId ?? null;
    if (!assetId || typeof assetId !== 'string') {
      throw makeCompilerError(
        'missing_audio_anchor_asset',
        `audio_first_tts for "${tpId}" did not return audio_anchor_asset_id`,
        500,
      );
    }
    const duration = assertPositiveFloat(
      anchor?.duration_seconds ?? anchor?.durationSeconds,
      `TTS measured duration for "${tpId}"`,
    );

    resolvedTps.push({
      ...tp,
      duration_seconds: duration,
      duration_source: 'measured_audio',
      timeAnchorMode: 'audio_first_tts',
      audio_anchor_asset_id: assetId,
    });
    audioReferences.push({
      tp_id: tpId,
      audio_anchor_asset_id: assetId,
      asset_id: assetId,
      url: anchor?.url ?? null,
      sha256: anchor?.sha256 ?? tp.audio_anchor_sha256 ?? null,
      duration_seconds: duration,
      source_mode: 'audio_first_tts',
      tts_model_id: ttsSpec.modelId,
    });
  }

  let cursor = 0;
  const intervals = resolvedTps.map((tp) => {
    const start = roundMs(cursor);
    const end = roundMs(cursor + tp.duration_seconds);
    cursor = end;
    return { tp_id: tp.tp_id, start, end, duration_seconds: tp.duration_seconds };
  });
  const totalDurationSeconds = roundMs(cursor);

  const ivCheck = validateContiguousHalfOpenIntervals(intervals, totalDurationSeconds);
  if (!ivCheck.valid) {
    throw makeCompilerError(
      'invalid_tp_intervals',
      ivCheck.errors.map((e) => e.detail).join('; '),
      400,
      ivCheck.errors,
    );
  }

  return {
    timeAnchorMode,
    audioLockedBeforeVisuals: timeAnchorMode === 'supplied_audio' || timeAnchorMode === 'audio_first_tts',
    timePoints: resolvedTps,
    intervals,
    totalDurationSeconds,
    tpSpan: [resolvedTps[0].tp_id, resolvedTps[resolvedTps.length - 1].tp_id],
    primaryAudioAnchorAssetId: audioReferences[0]?.audio_anchor_asset_id ?? null,
    audioReferences,
  };
}

/**
 * Validates Smart Baseline Reuse across entity bindings and produces actionable
 * `contract.conflict_alert/1` notices when an altered state attempts to fall back
 * to clean `character_sheet` or `prop_identity`.
 */
function enforceSmartBaselineAndStateRefs({ projectId, shotId, entityBindings = [] }) {
  const normalizedBindings = [];
  for (const b of entityBindings) {
    if (!b || typeof b !== 'object') {
      throw makeCompilerError('invalid_entity_binding', 'Each entityBinding must be an object', 400);
    }
    const hasStateChange = Boolean(
      b.hasStateChange ||
        b.hasAlteredState ||
        b.progressionActive ||
        b.stateCardId ||
        b.wardrobeOverride,
    );
    const roleUsed = b.referenceRoleUsed;

    if (hasStateChange && roleUsed !== 'state_reference') {
      const alert = buildConflictAlert({
        alertId: `alert_state_${shotId}_${b.entityId || 'entity'}`,
        projectId,
        origin: 'checker',
        code: 'missing_state_reference',
        message: `Entity "${b.displayLabel || b.entityId}" has an altered state/wardrobe/progression and requires a "state_reference" slot; fallback to "${roleUsed || 'none'}" is forbidden.`,
        whereToFix: {
          primaryCardId: b.stateCardId || b.entityId,
          primaryCardType: 'state',
          primaryFacet: 'state_reference',
          ...(b.wardrobeCardId
            ? {
                conflictingCardId: b.wardrobeCardId,
                conflictingCardType: 'wardrobe',
                conflictingFacet: 'wardrobeSummary',
              }
            : {}),
        },
        howToFix: `Link or generate a State reference ("state_reference") for "${b.displayLabel || b.entityId}" before compiling this shot; never fall back to the clean Character sheet or Prop identity.`,
        suggestedPatches: [
          {
            operation: 'add',
            cardId: b.stateCardId || b.entityId,
            facet: 'state_reference',
            suggestedValueHint: 'state_reference',
          },
        ],
      });
      throw makeCompilerError(
        'missing_state_reference',
        alert.message,
        422,
        { entityId: b.entityId, roleUsed },
        [alert],
      );
    }

    normalizedBindings.push({
      ...b,
      hasAlteredState: hasStateChange,
    });
  }

  const baselineRes = validateImageOverTextBaseline(normalizedBindings);
  if (!baselineRes.valid) {
    const first = baselineRes.errors[0];
    throw makeCompilerError(first.code, first.detail, 422, baselineRes.errors);
  }
  return normalizedBindings;
}

/**
 * Detects static descriptor dumps in shot prose when reference images already carry the look,
 * returning an actionable `contract.conflict_alert/1` and throwing `image_over_text_violation`.
 */
function enforceImageOverTextDelineation({
  projectId,
  shotId,
  actionProse,
  entityBindings = [],
  hasVisualReferences = false,
  styleDescription = '',
}) {
  const text = String(actionProse ?? '').trim();
  if (!text) return;

  const findDumpReason = () => {
    if (DESCRIPTOR_DUMP_HEADER_RE.test(text)) {
      return 'Static descriptor dump header detected in shot moment prose (images hold appearance/look; prose must describe the physical moment only).';
    }
    if (HEX_COLOR_RE.test(text) && hasVisualReferences) {
      return 'Hex color code dump detected in shot moment prose while visual style/identity references already hold the palette.';
    }
    if (styleDescription && styleDescription.trim().length >= 20) {
      const normStyle = styleDescription.trim().toLowerCase();
      if (text.toLowerCase().includes(normStyle)) {
        return 'Static style description was duplicated verbatim inside shot moment prose; compile style once and let the Style sheet carry the look.';
      }
    }
    for (const b of entityBindings) {
      const base = String(b.baseAppearance ?? '').trim();
      if (base.length >= 20 && text.toLowerCase().includes(base.toLowerCase())) {
        return `Static baseAppearance descriptor for "${b.displayLabel || b.entityId}" leaked into shot moment prose while reference image holds their look.`;
      }
    }
    if (STATIC_CATALOG_RE.test(text) && !ACTION_VERB_RE.test(text)) {
      return 'Static appearance/garment trait catalog detected without active physical moment prose.';
    }
    return null;
  };

  const reason = findDumpReason();
  if (reason) {
    const alert = buildConflictAlert({
      alertId: `alert_iot_${shotId}`,
      projectId,
      origin: 'checker',
      code: 'image_over_text_descriptor_dump',
      message: reason,
      whereToFix: {
        primaryCardId: shotId,
        primaryCardType: 'shot',
        primaryFacet: 'actionProse',
      },
      howToFix:
        'Replace static appearance, wardrobe, or hex-color descriptor catalogs in actionProse with active physical moment prose (movement, gaze, contact, framing); keep base look on the Character/State/Style reference images.',
      suggestedPatches: [
        {
          operation: 'replace',
          cardId: shotId,
          facet: 'actionProse',
          suggestedValueHint: 'Active physical action only (no static hair/eye/outfit/palette lists).',
        },
      ],
    });
    throw makeCompilerError('image_over_text_violation', reason, 422, { shotId }, [alert]);
  }
}

/**
 * Builds deterministic 5-group orderedSlots (`1:location`, `2:entity/state/prop`,
 * `3:previous_output`, `4:blocking_still/previs_video`, `5:style_sheet ALWAYS LAST`).
 * If `strictSlotOrder: true` is passed with pre-populated `slotOrdinal`s, rejects
 * out-of-order inputs instead of resorting.
 */
export function buildOrderedReferenceSlots(rawSlots = [], { strictSlotOrder = false } = {}) {
  if (!Array.isArray(rawSlots)) {
    throw makeCompilerError('invalid_slots', 'references/slots must be an array', 400);
  }

  for (const s of rawSlots) {
    if (!s || typeof s !== 'object') {
      throw makeCompilerError('invalid_slot_entry', 'Each reference slot must be an object', 400);
    }
    if (!ROLE_TO_GROUP_ORDER[s.role]) {
      throw makeCompilerError('unsupported_slot_role', `Unsupported slot role "${s.role}"`, 400);
    }
    if (s.exifOrientation !== undefined && s.exifOrientation !== 1) {
      throw makeCompilerError(
        'non_exif1_reference_canvas',
        `Reference asset "${s.assetId}" must be normalized to EXIF orientation 1 before slot binding (got ${s.exifOrientation})`,
        422,
      );
    }
    if (!s.cleanOriginalSha256 || !s.derivativeSha256) {
      throw makeCompilerError(
        'missing_slot_sha256',
        `Reference slot "${s.assetId}" requires both cleanOriginalSha256 and derivativeSha256`,
        400,
      );
    }
  }

  if (strictSlotOrder) {
    const preCheck = validateFiveGroupSlotOrder(
      rawSlots.map((s, idx) => ({
        slotOrdinal: s.slotOrdinal ?? `Image${idx + 1}`,
        groupOrder: s.groupOrder ?? ROLE_TO_GROUP_ORDER[s.role],
        role: s.role,
      })),
    );
    if (!preCheck.valid) {
      throw makeCompilerError(
        preCheck.errors[0].code,
        preCheck.errors.map((e) => e.detail).join('; '),
        422,
        preCheck.errors,
      );
    }
  }

  const sorted = [...rawSlots].sort((a, b) => {
    const ga = ROLE_TO_GROUP_ORDER[a.role];
    const gb = ROLE_TO_GROUP_ORDER[b.role];
    if (ga !== gb) return ga - gb;
    const ra = ROLE_INTRA_GROUP_RANK[a.role] ?? 99;
    const rb = ROLE_INTRA_GROUP_RANK[b.role] ?? 99;
    if (ra !== rb) return ra - rb;
    return String(a.assetId).localeCompare(String(b.assetId));
  });

  const orderedSlots = sorted.map((s, index) => ({
    slotOrdinal: `Image${index + 1}`,
    groupOrder: ROLE_TO_GROUP_ORDER[s.role],
    role: s.role,
    assetId: String(s.assetId),
    cleanOriginalSha256: String(s.cleanOriginalSha256),
    derivativeSha256: String(s.derivativeSha256),
    staplingPolicy: s.staplingPolicy ?? DEFAULT_STAPLING_FOR_ROLE[s.role],
  }));

  const check = validateFiveGroupSlotOrder(orderedSlots);
  if (!check.valid) {
    throw makeCompilerError(
      check.errors[0].code,
      check.errors.map((e) => e.detail).join('; '),
      500,
      check.errors,
    );
  }

  const slotMetaByOrdinal = new Map();
  sorted.forEach((orig, idx) => {
    slotMetaByOrdinal.set(`Image${idx + 1}`, {
      ...orderedSlots[idx],
      displayLabel: orig.displayLabel ?? orig.label ?? null,
      url: orig.url ?? null,
    });
  });

  return { orderedSlots, slotMetaByOrdinal };
}

function buildComicPageSpec({
  timePoints,
  panelsInput = [],
  sfx = [],
  entityLabelsById = new Map(),
}) {
  const balloons = [];
  const captions = [];
  const panels = [];

  if (Array.isArray(panelsInput) && panelsInput.length > 0) {
    panelsInput.forEach((p, idx) => {
      panels.push({
        panelIndex: idx + 1,
        beatSummary: String(p.beatSummary ?? p.actionSummary ?? '').trim(),
        framing: p.framing ?? 'medium',
        quietBorderClearance: true,
      });
    });
  } else {
    timePoints.forEach((tp, idx) => {
      panels.push({
        panelIndex: idx + 1,
        beatSummary: String(tp.action_summary ?? '').trim(),
        framing: 'medium',
        quietBorderClearance: true,
      });
    });
  }

  let readingOrder = 1;
  timePoints.forEach((tp, tpIdx) => {
    const panelIndex = Math.min(panels.length, tpIdx + 1);
    for (const d of tp.dialogue ?? []) {
      const verbatimText = String(d.text ?? '');
      if (!verbatimText.trim()) continue;
      const speakerName = d.speaker_entity_id
        ? entityLabelsById.get(d.speaker_entity_id) ?? 'Speaker'
        : 'Narrator';
      if (d.delivery_mode === 'narration' || d.delivery_mode === 'voiceover') {
        captions.push({
          readingOrder: readingOrder++,
          panelIndex,
          captionType: d.delivery_mode,
          text: verbatimText,
        });
      } else {
        balloons.push({
          readingOrder: readingOrder++,
          panelIndex,
          balloonType: d.delivery_mode === 'thought' ? 'thought' : 'speech',
          speakerDisplayLabel: speakerName,
          text: verbatimText,
        });
      }
    }
  });

  const normalizedSfx = (sfx || [])
    .map((item) => (typeof item === 'string' ? { text: item, panelIndex: 1 } : item))
    .filter((item) => item && String(item.text || '').trim().length > 0)
    .map((item) => ({
      panelIndex: item.panelIndex ?? 1,
      text: String(item.text).trim(),
    }));

  return {
    preset: 'native_comic_page_2_3',
    aspectRatio: '2:3',
    quietMargins: {
      topPct: 6,
      rightPct: 6,
      bottomPct: 6,
      leftPct: 6,
      gutterPct: 3,
      reservedFor: 'graphical_normalization_layer',
    },
    panels,
    balloons,
    captions,
    sfx: normalizedSfx,
  };
}

function collectConflictAlerts({
  projectId,
  shotId,
  wardrobeCards = [],
  stateCards = [],
  inclusions = [],
  exclusions = [],
}) {
  const alerts = [];

  for (const stateCard of stateCards) {
    const wardrobeCard =
      wardrobeCards.find((w) => w.cardId === stateCard.wardrobeCardId) ?? wardrobeCards[0];
    if (wardrobeCard) {
      const hit = detectWardrobeStateConflict({
        projectId,
        wardrobeCard,
        stateCard,
        alertId: `alert_wardrobe_state_${shotId}_${stateCard.cardId}`,
      });
      if (hit) alerts.push(hit);
    }
  }

  const norm = (s) => String(s ?? '').trim().toLowerCase();
  const incMap = new Map(inclusions.map((i) => [norm(i), i]).filter(([k]) => k.length > 0));
  for (const ex of exclusions) {
    const key = norm(ex);
    if (key && incMap.has(key)) {
      alerts.push(
        buildConflictAlert({
          alertId: `alert_inc_exc_${shotId}_${sha256Hex(key).slice(0, 8)}`,
          projectId,
          origin: 'checker',
          code: 'inclusion_exclusion_conflict',
          message: `Item "${incMap.get(key)}" appears in both inclusions and exclusions on this shot.`,
          whereToFix: {
            primaryCardId: shotId,
            primaryCardType: 'shot',
            primaryFacet: 'exclusions',
            conflictingCardId: shotId,
            conflictingCardType: 'shot',
            conflictingFacet: 'inclusions',
          },
          howToFix: `Remove "${incMap.get(key)}" from either exclusions or inclusions so the shot instructions stay unambiguous.`,
          suggestedPatches: [
            {
              operation: 'remove',
              cardId: shotId,
              facet: 'exclusions',
              suggestedValueHint: exclusions.filter((x) => norm(x) !== key),
            },
          ],
        }),
      );
    }
  }

  return alerts;
}

function normalizeCheckReport(report) {
  if (!report || typeof report !== 'object') {
    return {
      present: false,
      staticPassed: false,
      sampledPassed: false,
      renderedPassed: false,
      subjectInFramePct: 0,
      deadFrames: null,
      passed: false,
    };
  }

  const stages = report.stages || report;
  const checks = Array.isArray(report.checks) ? report.checks : [];
  const checkByStage = (stageName) => checks.find((c) => c?.stage === stageName);

  const staticStage = stages.static ?? checkByStage('static');
  const sampledStage = stages.sampled_state ?? checkByStage('sampled_state');
  const renderedStage = stages.rendered ?? checkByStage('rendered');

  const staticPassed = Boolean(
    staticStage?.passed === true ||
      staticStage?.result === 'passed',
  );
  const sampledPassed = Boolean(
    sampledStage?.passed === true ||
      sampledStage?.result === 'passed',
  );
  const renderedStageOk = Boolean(
    renderedStage?.passed === true ||
      renderedStage?.result === 'passed',
  );

  const hasRenderedEvidence =
    renderedStage?.hasEvidence === true &&
    Number.isInteger(renderedStage.frameCount) &&
    renderedStage.frameCount > 0;
  const subjectInFramePct = renderedStage?.subjectInFramePct ?? null;
  const deadFrames = renderedStage?.deadFrames ?? null;

  const renderedPassed =
    renderedStageOk &&
    hasRenderedEvidence &&
    Number.isFinite(subjectInFramePct) &&
    subjectInFramePct >= 60 &&
    Number.isFinite(deadFrames) &&
    deadFrames === 0;

  const explicitPass = report.passed !== false && report.ok !== false;
  return {
    present: true,
    staticPassed,
    sampledPassed,
    renderedPassed,
    subjectInFramePct,
    deadFrames,
    hasRenderedEvidence,
    passed: explicitPass && staticPassed && sampledPassed && renderedPassed,
  };
}

/**
 * HARD Pre-Video & Storyboard 3D Gate:
 * Enforces SpatialLang 3-stage CheckReport (`static`, `sampled_state`, `rendered >= 60%` & `deadFrames === 0`),
 * actor-free `location_reference` grid, and `previs_video` (video) or `blocking_still` (storyboard / requested comic).
 * Throws `missing_spatial_previs_grounding` with actionable remediation when missing or failing.
 */
export function validateSpatialPrevisGrounding({
  medium,
  method,
  references = [],
  spatialCheckReport = null,
  requireSpatialGrounding = undefined,
  requireBlockingStill = false,
} = {}) {
  const isVideoMedium = medium === 'film_cut' || medium === 'trailer' || medium === 'music_video';
  const isStoryboard = medium === 'storyboard';
  const isComic = medium === 'comic_book';

  const shouldGate =
    requireSpatialGrounding === true ||
    method === 'previs_video_guided' ||
    (method === 'storyboard_guided' && isStoryboard) ||
    (spatialCheckReport !== null && spatialCheckReport !== undefined);

  if (!shouldGate) {
    return {
      gated: false,
      passed: true,
      missing: [],
      checkSummary: null,
    };
  }

  const missing = [];
  const check = normalizeCheckReport(spatialCheckReport);
  if (!check.present) {
    missing.push('spatial_check_report');
  } else {
    if (!check.staticPassed) missing.push('spatial_check_static_failed');
    if (!check.sampledPassed) missing.push('spatial_check_sampled_state_failed');
    if (!check.renderedPassed) {
      if (!check.hasRenderedEvidence || check.deadFrames === null || check.subjectInFramePct === null) {
        missing.push('spatial_check_rendered_evidence_missing');
      } else if (check.deadFrames !== 0) missing.push('spatial_check_dead_frames_nonzero');
      else if (check.subjectInFramePct < 60) missing.push('spatial_check_subject_visibility_below_60pct');
      else missing.push('spatial_check_rendered_failed');
    }
    if (!check.passed && check.staticPassed && check.sampledPassed && check.renderedPassed) {
      missing.push('spatial_check_report_failed');
    }
  }

  const locSlots = references.filter((r) => r?.role === 'location_reference');
  if (locSlots.length === 0) {
    missing.push('actor_free_location_grid');
  } else {
    const dirtyLoc = locSlots.find(
      (r) =>
        r.actorFree !== true ||
        r.actorsPresent === true ||
        r.standInsPresent === true ||
        Number(r.actorCount ?? 0) > 0 ||
        Number(r.actorCountRendered ?? 0) > 0,
    );
    if (dirtyLoc) {
      missing.push('location_grid_contains_actors');
    }
  }

  if (isVideoMedium && (method === 'previs_video_guided' || requireSpatialGrounding === true)) {
    const hasPrevisVideo = references.some((r) => r?.role === 'previs_video');
    if (!hasPrevisVideo) {
      missing.push('previs_video');
    }
  }

  if (isStoryboard || (isComic && requireBlockingStill === true)) {
    const hasBlockingStill = references.some((r) => r?.role === 'blocking_still');
    if (!hasBlockingStill) {
      missing.push('blocking_still');
    }
  }

  if (missing.length > 0) {
    const remediationParts = [];
    if (missing.includes('spatial_check_report') || missing.some((m) => m.startsWith('spatial_check_'))) {
      remediationParts.push(
        'Run SpatialLang 3-stage CheckReport (static + sampled_state + rendered with >=60% subject visibility and 0 dead frames).',
      );
    }
    if (missing.includes('actor_free_location_grid') || missing.includes('location_grid_contains_actors')) {
      remediationParts.push(
        'Capture and bind an actor-free 3D Location Reference grid (zero human figures/stand-ins) in slot role "location_reference".',
      );
    }
    if (missing.includes('previs_video')) {
      remediationParts.push(
        'Render and attach the stamped 3D previs MP4 in slot role "previs_video" before compiling video.',
      );
    }
    if (missing.includes('blocking_still')) {
      remediationParts.push(
        'Capture and attach the stamped 3D blocking still in slot role "blocking_still" before compiling storyboard/page.',
      );
    }

    const remediation = remediationParts.join(' ');
    throw makeCompilerError(
      'missing_spatial_previs_grounding',
      `Pre-${medium} 3D spatial grounding gate failed (${missing.join(', ')}). ${remediation}`,
      422,
      {
        medium,
        method,
        missing,
        checkSummary: check,
        remediation,
      },
    );
  }

  return {
    gated: true,
    passed: true,
    missing: [],
    checkSummary: check,
  };
}

function formatCameraText(camera, aspectRatio) {
  if (typeof camera === 'string' && camera.trim()) return camera.trim();
  if (camera && typeof camera === 'object') {
    const parts = [
      camera.framing,
      camera.angle,
      camera.movement,
      camera.lens,
      camera.aspect_ratio || aspectRatio,
    ].filter((x) => typeof x === 'string' && x.trim());
    if (parts.length > 0) return parts.join(', ');
  }
  return `${aspectRatio} framing, eye level, steady camera`;
}

function formatActionText({ movements = [], timePoints = [], actionProse = '' }) {
  const parts = [];
  if (Array.isArray(movements) && movements.length > 0) {
    for (const m of movements) {
      if (typeof m === 'string' && m.trim()) {
        parts.push(m.trim());
      } else if (m && typeof m === 'object') {
        const who = m.subject ? String(m.subject).replace(/^@/, '') : 'Subject';
        const route = [m.from_place, m.to_place].filter(Boolean).map((x) => String(x).replace(/^@/, '')).join(' to ');
        const desc = [who, m.manner, route ? `(${route})` : ''].filter(Boolean).join(' ');
        if (desc) parts.push(desc);
      }
    }
  }
  if (parts.length === 0 && Array.isArray(timePoints)) {
    for (const tp of timePoints) {
      const s = String(tp?.action_summary ?? '').trim();
      if (s) parts.push(s);
    }
  }
  if (parts.length === 0 && actionProse) {
    parts.push(String(actionProse).trim());
  }
  return parts.join('; ') || 'Hold position in frame.';
}

function formatPerformanceText({ performances = [], performance = '', actionProse = '' }) {
  if (typeof performance === 'string' && performance.trim()) return performance.trim();
  if (Array.isArray(performances) && performances.length > 0) {
    const entries = performances
      .map((p) => {
        if (typeof p === 'string') return p.trim();
        if (!p || typeof p !== 'object') return '';
        const who = p.subject ? String(p.subject).replace(/^@/, '') : '';
        const gestures = Array.isArray(p.gestures) ? p.gestures.join(', ') : p.gestures;
        return [who, p.emotion, p.expression, gestures, p.intensity].filter(Boolean).join(', ');
      })
      .filter(Boolean);
    if (entries.length > 0) return entries.join('; ');
  }
  if (actionProse) return String(actionProse).trim();
  return 'Natural physical reaction matched to the beat.';
}

function formatDialogueAndVocalsText({ medium, intervals = [], timePoints = [], vocals = [], entityLabelsById }) {
  const entries = [];
  intervals.forEach((iv, idx) => {
    const tp = timePoints[idx];
    const windowLabel = `${iv.start}s-${iv.end}s`;
    const spokenLines = (tp?.dialogue ?? [])
      .filter((d) => d.text && d.text.trim())
      .map((d) => {
        const speaker = d.speaker_entity_id
          ? entityLabelsById.get(d.speaker_entity_id) ?? 'Speaker'
          : 'Voice';
        if (medium === 'trailer' && (d.delivery_mode === 'voiceover' || d.delivery_mode === 'narration')) {
          return `[${windowLabel}] VO over closed-mouth shot (do not speak on camera): "${d.text}"`;
        }
        return `[${windowLabel}] ${speaker} (${d.delivery_mode || 'on_screen'}): "${d.text}"`;
      });
    entries.push(...spokenLines);
  });

  if (medium === 'music_video' && Array.isArray(vocals) && vocals.length > 0) {
    for (const v of vocals) {
      entries.push(
        `${v.performer || 'Performer'} (${v.mode || 'lip_sync'}, ${v.facing || 'to_camera'}): "${v.lines || ''}"`,
      );
    }
  }

  return entries.join('; ') || 'None (silent span, ambient scene audio only).';
}

function formatGradeText({ colorCard = null, grade = '' }) {
  if (typeof grade === 'string' && grade.trim()) return grade.trim();
  if (typeof colorCard === 'string' && colorCard.trim()) return colorCard.trim();
  if (colorCard && typeof colorCard === 'object') {
    const palette = Array.isArray(colorCard.palette) && colorCard.palette.length > 0
      ? `palette ${colorCard.palette.join(', ')}`
      : '';
    const bits = [colorCard.grade, palette].filter(Boolean);
    if (bits.length > 0) return bits.join('; ');
  }
  return 'Matched to the approved style sheet color handling.';
}

/**
 * Assembles the exact 7-part shot prompt sections:
 * 1. Camera, 2. Composition, 3. Moment, 4. Action, 5. Performance, 6. Dialogue and vocals, 7. Grade.
 */
export function buildSevenPartShotPrompt({
  medium = 'film_cut',
  aspectRatio = '16:9',
  camera = null,
  composition = '',
  ambience = '',
  moment = '',
  movements = [],
  action = '',
  performances = [],
  performance = '',
  actionProse = '',
  intervals = [],
  timePoints = [],
  vocals = [],
  colorCard = null,
  grade = '',
  entityLabelsById = new Map(),
} = {}) {
  const sections = {
    camera: formatCameraText(camera, aspectRatio),
    composition: String(composition || '').trim() || 'Balanced frame honoring layout openings and sightlines.',
    moment: String(ambience || moment || '').trim() || String(actionProse || '').trim() || 'Present-tense ambient atmosphere.',
    action: String(action || '').trim() || formatActionText({ movements, timePoints, actionProse }),
    performance: formatPerformanceText({ performances, performance, actionProse }),
    dialogue_and_vocals: formatDialogueAndVocalsText({ medium, intervals, timePoints, vocals, entityLabelsById }),
    grade: formatGradeText({ colorCard, grade }),
  };

  const lines = [
    `1. Camera: ${sections.camera}`,
    `2. Composition: ${sections.composition}`,
    `3. Moment: ${sections.moment}`,
    `4. Action: ${sections.action}`,
    `5. Performance: ${sections.performance}`,
    `6. Dialogue and vocals: ${sections.dialogue_and_vocals}`,
    `7. Grade: ${sections.grade}`,
  ];

  return {
    order: [...SEVEN_PART_SHOT_ORDER],
    sections,
    text: lines.join('\n'),
  };
}

/**
 * Validates that all 7 shot prompt sections exist in exact 1..7 order with non-empty values.
 */
export function validateSevenPartShotPrompt(promptText) {
  const errors = [];
  if (typeof promptText !== 'string' || !promptText.trim()) {
    return {
      valid: false,
      errors: [{ code: 'empty_seven_part_prompt', detail: '7-part shot prompt must be a non-empty string' }],
    };
  }
  let lastIndex = -1;
  for (const label of SEVEN_PART_SHOT_ORDER) {
    const escaped = label.replace('.', '\\.');
    const rx = new RegExp(`^${escaped}:\\s*(.+)$`, 'im');
    const match = promptText.match(rx);
    if (!match || !match[1].trim()) {
      errors.push({
        code: 'missing_seven_part_section',
        section: label,
        detail: `Missing or empty 7-part shot section "${label}:"`,
      });
      continue;
    }
    const idx = promptText.search(rx);
    if (idx < lastIndex) {
      errors.push({
        code: 'out_of_order_seven_part_section',
        section: label,
        detail: `7-part shot section "${label}:" appeared out of canonical order`,
      });
    }
    lastIndex = idx;
  }
  const clean = validatePromptTextClean(promptText);
  if (!clean.valid) {
    errors.push(...clean.violations);
  }
  return {
    valid: errors.length === 0,
    errors,
  };
}

function compilePromptText({
  medium,
  method,
  aspectRatio,
  continuityMode = 'standalone',
  audioLockedBeforeVisuals = false,
  actionProse,
  intervals,
  timePoints,
  orderedSlots,
  slotMetaByOrdinal,
  comicPageSpec,
  sevenPartPrompt,
  inclusions,
  exclusions,
  styleInstruction,
  vocals = [],
  entityLabelsById,
}) {
  const lines = [];

  if (continuityMode === 'continues' || continuityMode === 'closes') {
    lines.push(CONTINUITY_CONTINUE_PROMPT);
  }

  const slotDescriptions = orderedSlots.map((slot) => {
    const meta = slotMetaByOrdinal.get(slot.slotOrdinal);
    const ordinal = meta.providerOrdinal;
    const label = meta?.displayLabel ? ` (${meta.displayLabel})` : '';
    switch (slot.role) {
      case 'location_reference':
        return `${ordinal} shows the location${label}: preserve its architectural layout, materials, and lighting.`;
      case 'character_sheet':
      case 'identity':
        return `${ordinal} shows the baseline identity${label}: keep the exact face, proportions, hair, and outfit.`;
      case 'prop_identity':
        return `${ordinal} shows the baseline prop${label}: keep its exact silhouette, materials, and markings.`;
      case 'state_reference':
        return `${ordinal} shows the altered state${label}: follow this exact state, wear, and wardrobe.`;
      case 'previous_output':
        return `${ordinal} is the preceding accepted output (PREVIOUS OUTPUT - CONTINUE FROM): pick up from its last frame.`;
      case 'blocking_still':
        return `${ordinal} is the spatial blocking guide (REPRESENTATIVE BLOCKING ONLY): follow camera, framing, and placement.`;
      case 'previs_video':
        return `${ordinal} is the spatial previs motion guide (REPRESENTATIVE MOTION BLOCKING ONLY): follow motion and camera path.`;
      case 'style_sheet':
        return `${ordinal} is the STYLE REFERENCE ONLY: take color palette, brushwork, and surface finish exclusively from ${ordinal}, never faces, layouts, or text.`;
      default:
        return `${ordinal} is a reference input.`;
    }
  });

  if (slotDescriptions.length > 0) {
    lines.push(slotDescriptions.join(' '));
  }

  if (medium === 'comic_book' && comicPageSpec) {
    lines.push(COMIC_PAGE_PRESET_PROMPT);
    lines.push(
      `Layout: ${comicPageSpec.panels.length} panel(s), 2:3 ratio, quiet outer breathing margins (6% border clearance).`,
    );
    for (const p of comicPageSpec.panels) {
      if (p.beatSummary) {
        lines.push(`Panel ${p.panelIndex} (${p.framing}): ${p.beatSummary}`);
      }
    }
    for (const b of comicPageSpec.balloons) {
      lines.push(`Panel ${b.panelIndex} ${b.balloonType} balloon (${b.speakerDisplayLabel}): "${b.text}"`);
    }
    for (const c of comicPageSpec.captions) {
      lines.push(`Panel ${c.panelIndex} caption: "${c.text}"`);
    }
    for (const s of comicPageSpec.sfx) {
      lines.push(`Panel ${s.panelIndex} SFX: "${s.text}"`);
    }
    if (sevenPartPrompt?.text) {
      lines.push(sevenPartPrompt.text);
    }
  } else {
    if (medium === 'storyboard') {
      lines.push(STORYBOARD_FRAME_DECOUPLING_PROMPT);
    } else {
      lines.push(VIDEO_PERFORMANCE_DECOUPLING_PROMPT);
      if (medium === 'trailer') {
        lines.push(`Trailer shot (${aspectRatio}, ${method}): keep mouths closed during voiceover narration spans.`);
      } else if (medium === 'music_video') {
        lines.push(`Muted music video shot (${aspectRatio}, ${method}) aligned to master audio track.`);
      }
    }

    if (audioLockedBeforeVisuals) {
      lines.push(AUDIO_MASTER_TIMING_PROMPT);
    }

    if (sevenPartPrompt?.text) {
      lines.push(sevenPartPrompt.text);
    }

    if (actionProse && !sevenPartPrompt?.sections?.moment?.includes(String(actionProse).trim())) {
      lines.push(`Directing note: ${String(actionProse).trim()}`);
    }

    intervals.forEach((iv, idx) => {
      const tp = timePoints[idx];
      const windowLabel = `${iv.start}s-${iv.end}s`;
      const action = String(tp.action_summary ?? '').trim();
      const parts = [`Beat ${idx + 1} [${windowLabel}]`];
      if (action) parts.push(action);
      const spokenLines = (tp.dialogue ?? [])
        .filter((d) => d.text && d.text.trim())
        .map((d) => {
          const speaker = d.speaker_entity_id
            ? entityLabelsById.get(d.speaker_entity_id) ?? 'Speaker'
            : 'Voice';
          if (medium === 'trailer' && (d.delivery_mode === 'voiceover' || d.delivery_mode === 'narration')) {
            return `[VO closed-mouth: "${d.text}"]`;
          }
          return `${speaker} (${d.delivery_mode}): "${d.text}"`;
        });
      if (spokenLines.length > 0) {
        parts.push(spokenLines.join(' '));
      }
      lines.push(parts.join(': '));
    });

    if (medium === 'music_video' && Array.isArray(vocals) && vocals.length > 0) {
      for (const v of vocals) {
        lines.push(`Vocals (${v.mode || 'lip_sync'}, ${v.facing || 'to_camera'}): ${v.performer || 'Performer'} — "${v.lines || ''}"`);
      }
    }
  }

  if (styleInstruction) {
    lines.push(String(styleInstruction).trim());
  }
  if (inclusions.length > 0) {
    lines.push(`Include: ${inclusions.join(', ')}.`);
  }
  if (exclusions.length > 0) {
    lines.push(`Exclude: ${exclusions.join(', ')}.`);
  }
  lines.push('No guide labels, no reference tags, no watermarks.');

  return lines.filter(Boolean).join('\n');
}

/**
 * Compiles a deterministic `media.shot_packet/1` + Higgsfield provider request +
 * Structural validation receipt + gentle ConflictAlerts from Story Atom state.
 *
 * @param {Record<string, unknown>} input
 */
export async function compileShotPacket(input = {}) {
  const walletSafety = scanForForbiddenByoOrWalletFields(input);
  if (!walletSafety.valid) {
    throw makeCompilerError(
      'forbidden_byo_or_wallet_field',
      'ShotPacket compiler input contains forbidden wallet or plaintext secret fields',
      400,
      walletSafety.violations,
    );
  }

  const {
    projectId,
    outputWorkspaceId,
    shotId,
    medium = 'film_cut',
    presentationPlanRevision = 1,
    method: rawMethodInput,
    continuityMode: rawContinuityMode,
    continuity: rawContinuity,
    continuesFrom = null,
    continues_from: rawContinuesFrom = null,
    provider = 'higgsfield',
    imageModelId = ModelRegistry.models.image.modelId,
    videoModelId = ModelRegistry.models.video.modelId,
    timeAnchorMode = 'opus_context',
    timePoints = [],
    suppliedAudioAnchors = {},
    workspaceTpOverrides = [],
    ttsSynthesize = null,
    aspectRatio: requestedAspectRatio = null,
    resolution = '720p',
    references = [],
    strictSlotOrder = false,
    entityBindings = [],
    actionProse = '',
    styleDescription = '',
    styleInstruction = '',
    styleSheet = null,
    exclusions = [],
    inclusions = [],
    wardrobeCards = [],
    stateCards = [],
    panels = [],
    sfx = [],
    vocals = [],
    groundingPolicy = null,
    spatialCheckReport = null,
    requireSpatialGrounding = undefined,
    requireBlockingStill = false,
    camera = null,
    composition = '',
    ambience = '',
    moment = '',
    movements = [],
    action = '',
    performances = [],
    performance = '',
    colorCard = null,
    grade = '',
    shotSpec = null,
  } = input;

  if (!projectId || !outputWorkspaceId || !shotId) {
    throw makeCompilerError('missing_shot_identity', 'projectId, outputWorkspaceId, and shotId are required', 400);
  }
  if (!ALLOWED_MEDIUMS.includes(medium)) {
    throw makeCompilerError('unsupported_medium', `Unsupported medium "${medium}"`, 400);
  }

  const defaultMethodForMedium =
    medium === 'film_cut' || medium === 'trailer' || medium === 'music_video'
      ? 'previs_video_guided'
      : 'storyboard_guided';
  const method = normalizeShotMethod(rawMethodInput ?? defaultMethodForMedium);

  const continuityMode = String(rawContinuityMode ?? rawContinuity ?? 'standalone').trim().toLowerCase();
  if (!CONTINUITY_MODES.includes(continuityMode)) {
    throw makeCompilerError(
      'invalid_continuity_mode',
      `Unsupported continuityMode "${continuityMode}"; expected ${CONTINUITY_MODES.join(' | ')}`,
      400,
    );
  }
  const effectiveContinuesFrom = continuesFrom ?? rawContinuesFrom;
  if ((continuityMode === 'continues' || continuityMode === 'closes')) {
    const hasPreviousOutput = references.some((r) => r?.role === 'previous_output');
    if (!hasPreviousOutput) {
      throw makeCompilerError(
        'missing_continuity_previous_output',
        `Shot "${shotId}" with continuityMode "${continuityMode}" requires a "previous_output" reference slot stamped "PREVIOUS OUTPUT - CONTINUE FROM".`,
        422,
        { continuityMode, continuesFrom: effectiveContinuesFrom },
      );
    }
  } else if (effectiveContinuesFrom) {
    throw makeCompilerError(
      'invalid_shot_continuity_link',
      `Shot "${shotId}" with continuityMode "${continuityMode}" must not declare continuesFrom`,
      400,
    );
  }

  // Enforce Higgsfield-only ModelRegistry (reject Replicate or unpinned models)
  const imageSelection = validateModelSelection({ provider, modelId: imageModelId, kind: 'image' });
  if (!imageSelection.valid) {
    throw makeCompilerError(imageSelection.code, imageSelection.detail, 400);
  }
  const videoSelection = validateModelSelection({ provider, modelId: videoModelId, kind: 'video' });
  if (!videoSelection.valid) {
    throw makeCompilerError(videoSelection.code, videoSelection.detail, 400);
  }

  const aspectRatio = medium === 'comic_book' ? '2:3' : (requestedAspectRatio ?? '16:9');
  if (medium === 'comic_book' && requestedAspectRatio && requestedAspectRatio !== '2:3') {
    throw makeCompilerError('comic_requires_2_3_aspect', 'Comic page preset requires native 2:3 aspect ratio', 400);
  }

  if (actionProse) {
    const proseSafety = validatePromptTextClean(String(actionProse));
    if (!proseSafety.valid) {
      const first = proseSafety.violations[0];
      throw makeCompilerError(first.code, first.detail, 422, proseSafety.violations);
    }
  }

  // HARD pre-video & storyboard 3D gate
  const spatialGrounding = validateSpatialPrevisGrounding({
    medium,
    method,
    references,
    spatialCheckReport,
    requireSpatialGrounding,
    requireBlockingStill,
  });

  // 1. Resolve Dual Time Anchors & mutable tp.duration_seconds (zero 4s/8s lock)
  const timing = await resolveShotTimeAnchors({
    timePoints,
    timeAnchorMode,
    suppliedAudioAnchors,
    workspaceTpOverrides,
    ttsSynthesize,
    projectId,
  });

  // 2. Smart Baseline Reuse (zero fallback when altered state active)
  const normalizedBindings = enforceSmartBaselineAndStateRefs({
    projectId,
    shotId,
    entityBindings,
  });

  // 3. Deterministic 5-group slot order (1:location, 2:entity/state/prop, 3:previous_output, 4:blocking/previs, 5:style_sheet LAST)
  const { orderedSlots, slotMetaByOrdinal } = buildOrderedReferenceSlots(references, { strictSlotOrder });
  const modalityCounts = { image: 0, video: 0 };
  const visualReferences = orderedSlots.map((slot) => {
    const meta = slotMetaByOrdinal.get(slot.slotOrdinal);
    const modality = slot.role === 'previs_video' ? 'video' : 'image';
    const ordinal = `@${modality}${++modalityCounts[modality]}`;
    meta.providerOrdinal = ordinal;
    return { role: slot.role, modality, ordinal, assetId: slot.assetId, derivativeSha256: slot.derivativeSha256, url: meta.url };
  });
  const timedAudioReferences = timing.audioReferences.map((anchor, idx) => ({
    role: 'audio_anchor',
    modality: 'audio',
    ordinal: `@audio${idx + 1}`,
    assetId: anchor.audio_anchor_asset_id,
    derivativeSha256: anchor.sha256,
    url: anchor.url,
    startSeconds: timing.intervals[idx].start,
    endSeconds: timing.intervals[idx].end,
    sourceMode: anchor.source_mode,
  }));

  // 4. Image-Over-Text delineation (block descriptor dumps; allow physical moment prose)
  const hasVisualRefs = orderedSlots.some((s) =>
    ['character_sheet', 'identity', 'prop_identity', 'state_reference', 'style_sheet'].includes(s.role),
  );
  enforceImageOverTextDelineation({
    projectId,
    shotId,
    actionProse,
    entityBindings: normalizedBindings,
    hasVisualReferences: hasVisualRefs,
    styleDescription,
  });

  // 5. Gentle conflict alerts (whereToFix + howToFix + suggestedPatches)
  const conflictAlerts = collectConflictAlerts({
    projectId,
    shotId,
    wardrobeCards,
    stateCards,
    inclusions,
    exclusions,
  });

  // 6. Shared style_digest across same-aesthetic mediums
  const styleSlot = orderedSlots.find((s) => s.role === 'style_sheet');
  const styleSource = styleSheet ?? (styleSlot ? { assetId: styleSlot.assetId, cleanOriginalSha256: styleSlot.cleanOriginalSha256 } : null);
  const styleDigest = styleSource
    ? computeStyleDigest({
        styleAssetId: styleSource.assetId,
        styleCleanSha256: styleSource.cleanOriginalSha256,
        lookSpec: styleSource.lookSpec ?? null,
        aestheticKey: styleSource.aestheticKey ?? null,
        mediums: styleSource.sharedMediums ?? [medium],
      })
    : null;

  const entityLabelsById = new Map();
  for (const b of normalizedBindings) {
    if (b.entityId && b.displayLabel) {
      entityLabelsById.set(b.entityId, b.displayLabel);
    }
  }

  const comicPageSpec =
    medium === 'comic_book'
      ? buildComicPageSpec({
          timePoints: timing.timePoints,
          panelsInput: panels,
          sfx,
          entityLabelsById,
        })
      : null;

  const sevenPartPrompt = buildSevenPartShotPrompt({
    medium,
    aspectRatio,
    camera: shotSpec?.camera ?? camera,
    composition: shotSpec?.composition ?? composition,
    ambience: shotSpec?.ambience ?? ambience,
    moment: shotSpec?.moment ?? moment,
    movements: shotSpec?.movements ?? movements,
    action: shotSpec?.action ?? action,
    performances: shotSpec?.performances ?? performances,
    performance: shotSpec?.performance ?? performance,
    actionProse,
    intervals: timing.intervals,
    timePoints: timing.timePoints,
    vocals,
    colorCard: shotSpec?.colorCard ?? shotSpec?.color ?? colorCard,
    grade: shotSpec?.grade ?? grade,
    entityLabelsById,
  });

  const sevenPartValidation = validateSevenPartShotPrompt(sevenPartPrompt.text);
  if (!sevenPartValidation.valid) {
    const first = sevenPartValidation.errors[0];
    throw makeCompilerError(first.code, first.detail, 422, sevenPartValidation.errors);
  }

  const compiledPromptText = compilePromptText({
    medium,
    method,
    aspectRatio,
    continuityMode,
    audioLockedBeforeVisuals: timing.audioLockedBeforeVisuals,
    actionProse,
    intervals: timing.intervals,
    timePoints: timing.timePoints,
    orderedSlots,
    slotMetaByOrdinal,
    comicPageSpec,
    sevenPartPrompt,
    inclusions,
    exclusions,
    styleInstruction,
    vocals,
    entityLabelsById,
  });

  // 7. Regex gate blocking `render`/`rendering`/`renderer` + raw IDs
  const promptSafety = validatePromptTextClean(compiledPromptText);
  if (!promptSafety.valid) {
    const first = promptSafety.violations[0];
    throw makeCompilerError(first.code, first.detail, 422, promptSafety.violations);
  }

  const isImagePrimary = medium === 'comic_book' || medium === 'storyboard' || method === 'storyboard_guided';
  const providerDurationSeconds = Math.max(4, Math.ceil(timing.totalDurationSeconds));
  const tailHoldSeconds = roundMs(providerDurationSeconds - timing.totalDurationSeconds);
  const videoResolution = String(resolution).toLowerCase();
  let videoUnavailable = null;
  if (providerDurationSeconds > 30) videoUnavailable = 'video_duration_requires_split';
  else if (!['480p', '720p', '1080p', '4k'].includes(videoResolution)) videoUnavailable = 'invalid_video_resolution';
  else if (!['auto', '16:9', '9:16', '21:9', '4:3', '3:4', '1:1'].includes(aspectRatio)) {
    videoUnavailable = 'invalid_video_aspect_ratio';
  }
  if (!isImagePrimary && videoUnavailable) {
    throw makeCompilerError(videoUnavailable, 'Choose a supported video resolution and aspect and a shot no longer than 30 seconds', 422);
  }

  const audioInstructions = timedAudioReferences.map((ref) =>
    `${ref.ordinal} is the timing anchor for ${ref.startSeconds}s–${ref.endSeconds}s. Follow its timing without moving this cue.`
  ).join('\n');
  const videoPrompt = [
    compiledPromptText,
    audioInstructions,
    tailHoldSeconds > 0
      ? `After ${timing.totalDurationSeconds}s, hold the final beat for ${tailHoldSeconds}s to fill the required clip length. Do not add dialogue.`
      : '',
  ].filter(Boolean).join('\n');
  const imageRequestData = {
    provider: 'higgsfield',
    modelId: imageSelection.spec.modelId,
    kind: 'image',
    payload: { prompt: compiledPromptText, aspect_ratio: aspectRatio, resolution: '4k', thinking_level: 'high' },
    references: visualReferences,
  };
  const videoRequestData = videoUnavailable ? null : {
    provider: 'higgsfield',
    modelId: videoSelection.spec.modelId,
    kind: 'video',
    payload: {
      prompt: videoPrompt,
      duration: providerDurationSeconds,
      aspect_ratio: aspectRatio,
      resolution: videoResolution,
      mutedClip: medium === 'music_video',
      generate_audio: medium !== 'music_video',
    },
    references: [...visualReferences, ...timedAudioReferences],
  };
  const dependencyDigest = sha256Hex({
    compilerVersion: PROMPT_COMPILER_VERSION,
    projectId,
    outputWorkspaceId,
    shotId,
    medium,
    presentationPlanRevision,
    method,
    continuityMode,
    continuesFrom: effectiveContinuesFrom,
    aspectRatio,
    timeAnchorMode: timing.timeAnchorMode,
    duration_seconds: timing.totalDurationSeconds,
    tpDurations: timing.timePoints.map((tp) => ({
      tp_id: tp.tp_id,
      duration_seconds: tp.duration_seconds,
      audio_anchor_asset_id: tp.audio_anchor_asset_id ?? null,
    })),
    orderedSlots: orderedSlots.map((s) => ({
      slotOrdinal: s.slotOrdinal,
      role: s.role,
      assetId: s.assetId,
      cleanOriginalSha256: s.cleanOriginalSha256,
      derivativeSha256: s.derivativeSha256,
    })),
    styleDigest,
    groundingPolicy,
    imagePayload: imageRequestData.payload,
    videoPayload: videoRequestData?.payload ?? null,
    modelIds: [imageRequestData.modelId, videoRequestData?.modelId ?? null],
    audioReferences: timedAudioReferences.map(({ url: _url, ...ref }) => ref),
    exclusions,
    inclusions,
  });

  const shotPacket = {
    contract: 'media.shot_packet/1',
    projectId,
    outputWorkspaceId,
    shotId,
    medium,
    presentationPlanRevision,
    method,
    tpSpan: timing.tpSpan,
    duration_seconds: timing.totalDurationSeconds,
    timeAnchorMode: timing.timeAnchorMode,
    audio_anchor_asset_id: timing.primaryAudioAnchorAssetId,
    orderedSlots,
    compiledPromptText,
    exclusions: [...exclusions],
    inclusions: [...inclusions],
    dependencyDigest,
  };

  const schemaRes = validateContract('media.shot_packet/1', shotPacket);
  if (!schemaRes.valid) {
    throw makeCompilerError(
      'invalid_shot_packet_contract',
      schemaRes.errors.map((e) => `${e.jsonPath} ${e.message}`).join('; '),
      500,
      schemaRes.errors,
    );
  }

  const targetModelKind = isImagePrimary ? 'image' : 'video';
  const targetModelSpec = resolveModelForKind(targetModelKind);

  const structuralValidation = validateStructural({
    validationId: `val_shot_${shotId}`,
    targetContract: 'media.shot_packet/1',
    targetRevision: presentationPlanRevision,
    payload: shotPacket,
    intervals: timing.intervals,
    expectedTotalDuration: timing.totalDurationSeconds,
    entityBindings: normalizedBindings,
    modelSelection: {
      provider: 'higgsfield',
      modelId: targetModelSpec.modelId,
      kind: targetModelKind,
    },
    exifOrientations: references.map((r) => r.exifOrientation ?? 1),
  });

  if (!structuralValidation.passed) {
    const failed = structuralValidation.checks.filter((c) => !c.passed);
    throw makeCompilerError(
      'structural_validation_failed',
      failed.map((f) => `${f.rule}: ${f.detail || 'failed'}`).join('; '),
      422,
      failed,
    );
  }

  const dispatchManifest = {
    dependencyDigest,
    timing: {
      narrativeDurationSeconds: timing.totalDurationSeconds,
      providerDurationSeconds: videoRequestData ? providerDurationSeconds : null,
      tailHoldSeconds: videoRequestData ? tailHoldSeconds : null,
    },
    image: imageRequestData,
    video: videoRequestData,
  };

  // Draft payloads can contain unresolved asset handles. Submit only a
  // materialized manifest; the adapter also rejects unresolved handles.
  const imageRequest = draftRequest(imageRequestData);
  const videoRequest = draftRequest(videoRequestData);
  const providerRequest = isImagePrimary ? imageRequest : videoRequest;

  return {
    shotPacket,
    dispatchManifest,
    providerRequest,
    imageRequest,
    videoRequest,
    comicPageSpec,
    sevenPartPrompt,
    continuityMode,
    continuesFrom: effectiveContinuesFrom,
    spatialGrounding,
    styleDigest,
    intervals: timing.intervals,
    audioLockedBeforeVisuals: timing.audioLockedBeforeVisuals,
    audioReferences: timing.audioReferences,
    conflictAlerts,
    structuralValidation,
  };
}

const REFERENCE_FIELDS = Object.freeze({
  image: 'image_references',
  video: 'video_references',
  audio: 'audio_references',
});

function withReferenceValues(referenceList, valueOf) {
  const fields = {};
  referenceList.forEach((ref, index) => {
    const key = REFERENCE_FIELDS[ref.modality];
    (fields[key] ??= []).push(valueOf(ref, index));
  });
  return fields;
}

function draftRequest(request) {
  if (!request) return null;
  const { references, ...envelope } = request;
  return {
    ...envelope,
    payload: { ...request.payload, ...withReferenceValues(references, (ref) => ref.url || `asset://${ref.assetId}`) },
  };
}

/**
 * Resolve every reference in the exact order compiled for this request.
 * Hosts authorize and stage the bytes and return a provider value and the
 * verified byte digest. A missing, substituted or stale asset blocks submit.
 */
export async function materializeShotRequest(request, resolveReference) {
  if (!request || !Array.isArray(request.references) || typeof resolveReference !== 'function') {
    throw makeCompilerError('shot_dispatch_manifest_required', 'A compiled request and a reference resolver are required', 400);
  }
  const values = [];
  for (const ref of request.references) {
    const { value, sha256 } = (await resolveReference(ref)) ?? {};
    if (typeof value !== 'string' || !value.trim() || value.startsWith('asset://')) {
      throw makeCompilerError('shot_reference_unavailable', `Could not stage ${ref.ordinal}`, 422);
    }
    if (!/^[a-f0-9]{64}$/i.test(ref.derivativeSha256 ?? '') || sha256 !== ref.derivativeSha256) {
      throw makeCompilerError('shot_reference_digest_mismatch', `Verified bytes do not match ${ref.ordinal}`, 422);
    }
    values.push(value);
  }
  return {
    provider: request.provider,
    modelId: request.modelId,
    kind: request.kind,
    payload: { ...request.payload, ...withReferenceValues(request.references, (_ref, index) => values[index]) },
  };
}
