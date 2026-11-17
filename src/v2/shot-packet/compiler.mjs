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

export const PROMPT_COMPILER_VERSION = 'shot-packet-compiler/2.0.0';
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

function compilePromptText({
  medium,
  method,
  aspectRatio,
  actionProse,
  intervals,
  timePoints,
  orderedSlots,
  slotMetaByOrdinal,
  comicPageSpec,
  inclusions,
  exclusions,
  styleInstruction,
  vocals = [],
  entityLabelsById,
}) {
  const lines = [];

  const slotDescriptions = orderedSlots.map((slot) => {
    const meta = slotMetaByOrdinal.get(slot.slotOrdinal);
    const label = meta?.displayLabel ? ` (${meta.displayLabel})` : '';
    switch (slot.role) {
      case 'location_reference':
        return `${slot.slotOrdinal} shows the location${label}: preserve its architectural layout, materials, and lighting.`;
      case 'character_sheet':
      case 'identity':
        return `${slot.slotOrdinal} shows the baseline identity${label}: keep the exact face, proportions, hair, and outfit.`;
      case 'prop_identity':
        return `${slot.slotOrdinal} shows the baseline prop${label}: keep its exact silhouette, materials, and markings.`;
      case 'state_reference':
        return `${slot.slotOrdinal} shows the altered state${label}: follow this exact state, wear, and wardrobe.`;
      case 'previous_output':
        return `${slot.slotOrdinal} is the preceding accepted shot output: preserve visual continuity.`;
      case 'blocking_still':
        return `${slot.slotOrdinal} is the spatial blocking guide: follow camera position, framing, and relative actor placement while replacing proxy shapes with authentic life.`;
      case 'previs_video':
        return `${slot.slotOrdinal} is the spatial previs motion guide: preserve camera path and blocking timing while replacing proxy stand-ins with natural physical performance.`;
      case 'style_sheet':
        return `${slot.slotOrdinal} is the STYLE REFERENCE ONLY: take color palette, brushwork, and surface finish exclusively from ${slot.slotOrdinal}, never faces, layouts, or text.`;
      default:
        return `${slot.slotOrdinal} is a reference input.`;
    }
  });

  if (slotDescriptions.length > 0) {
    lines.push(slotDescriptions.join(' '));
  }

  if (medium === 'comic_book' && comicPageSpec) {
    lines.push(
      `Compose a native 2:3 comic book page with ${comicPageSpec.panels.length} distinct panel(s), clean gutters, and quiet outer breathing margins (6% border clearance) free of critical faces or lettering.`,
    );
    lines.push(
      'Include crisp hand-lettered speech balloons with clear tails pointing to each speaker, clean rectangular narration captions, and expressive stylized SFX lettering integrated into the artwork.',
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
  } else {
    const modeNote =
      medium === 'storyboard'
        ? `Single cinematic ${aspectRatio} storyboard frame (zero comic panels, zero speech balloons, zero captions).`
        : medium === 'trailer'
          ? `Cinematic ${aspectRatio} trailer shot (${method}); keep mouths closed during voiceover narration spans.`
          : medium === 'music_video'
            ? `Muted ${aspectRatio} music video shot (${method}) aligned to master audio beat.`
            : `Cinematic ${aspectRatio} shot (${method}).`;
    lines.push(modeNote);

    if (actionProse) {
      lines.push(`Moment: ${String(actionProse).trim()}`);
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
        lines.push(`Performance (${v.mode || 'lip_sync'}, ${v.facing || 'to_camera'}): ${v.performer || 'Performer'} — "${v.lines || ''}"`);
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
    method: rawMethod = 'storyboard_guided',
    provider = 'higgsfield',
    imageModelId = ModelRegistry.models.image.modelId,
    videoModelId = ModelRegistry.models.video.modelId,
    timeAnchorMode = 'opus_context',
    timePoints = [],
    suppliedAudioAnchors = {},
    workspaceTpOverrides = [],
    ttsSynthesize = null,
    aspectRatio: requestedAspectRatio = null,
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
  } = input;

  if (!projectId || !outputWorkspaceId || !shotId) {
    throw makeCompilerError('missing_shot_identity', 'projectId, outputWorkspaceId, and shotId are required', 400);
  }
  if (!ALLOWED_MEDIUMS.includes(medium)) {
    throw makeCompilerError('unsupported_medium', `Unsupported medium "${medium}"`, 400);
  }

  const method = normalizeShotMethod(rawMethod);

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

  const compiledPromptText = compilePromptText({
    medium,
    method,
    aspectRatio,
    actionProse,
    intervals: timing.intervals,
    timePoints: timing.timePoints,
    orderedSlots,
    slotMetaByOrdinal,
    comicPageSpec,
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

  const dependencyDigest = sha256Hex({
    compilerVersion: PROMPT_COMPILER_VERSION,
    projectId,
    outputWorkspaceId,
    shotId,
    medium,
    presentationPlanRevision,
    method,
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
    compiledPromptSha256: sha256Hex(compiledPromptText),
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

  const isImagePrimary = medium === 'comic_book' || medium === 'storyboard' || method === 'storyboard_guided';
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

  // Build Higgsfield MediaProviderPort request payloads
  const imageRefs = orderedSlots
    .filter((s) => s.role !== 'previs_video')
    .map((s) => slotMetaByOrdinal.get(s.slotOrdinal)?.url || `asset://${s.assetId}`);
  const videoRefs = orderedSlots
    .filter((s) => s.role === 'previs_video')
    .map((s) => slotMetaByOrdinal.get(s.slotOrdinal)?.url || `asset://${s.assetId}`);
  const audioRefs = timing.audioLockedBeforeVisuals
    ? timing.audioReferences.map((a) => a.url || `asset://${a.audio_anchor_asset_id}`)
    : [];

  const imageRequest = {
    provider: 'higgsfield',
    modelId: imageSelection.spec.modelId, // 'nano_banana_2_1'
    kind: 'image',
    payload: {
      prompt: compiledPromptText,
      aspect_ratio: aspectRatio,
      resolution: imageSelection.spec.defaultResolution, // '4K'
      thinking_level: 'high',
      image_references: imageRefs,
    },
  };

  const videoRequest = {
    provider: 'higgsfield',
    modelId: videoSelection.spec.modelId, // 'seedance_2_5'
    kind: 'video',
    payload: {
      prompt: compiledPromptText.slice(0, 2000),
      duration: timing.totalDurationSeconds,
      aspect_ratio: aspectRatio === '2:3' ? '9:16' : aspectRatio,
      resolution: '720p',
      mutedClip: medium === 'music_video',
      generate_audio: medium !== 'music_video',
      image_references: imageRefs,
      ...(videoRefs.length > 0 ? { video_references: videoRefs } : {}),
      ...(audioRefs.length > 0 ? { audio_references: audioRefs } : {}),
    },
  };

  const providerRequest = isImagePrimary ? imageRequest : videoRequest;

  return {
    shotPacket,
    providerRequest,
    imageRequest,
    videoRequest,
    comicPageSpec,
    styleDigest,
    intervals: timing.intervals,
    audioLockedBeforeVisuals: timing.audioLockedBeforeVisuals,
    audioReferences: timing.audioReferences,
    conflictAlerts,
    structuralValidation,
  };
}
