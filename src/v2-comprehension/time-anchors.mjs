/**
 * Dual Time-Anchor Resolver & Mutability Propagator (PLAN-022 Goal 9).
 *
 * Supports:
 * - `timeAnchorMode: "opus_context" | "supplied_audio" | "audio_first_tts"`
 * - Locking `tp.duration_seconds` + `audio_anchor_asset_id` cleanly before visuals roll
 * - Dynamic timeline drags (`patchTimePoint`, `applyWorkspaceTpOverrides`) with zero fixed 4s/8s locks
 * - Strict separation of 3 non-conflated coordinates: `source`, `world`, and `presentation`
 */
import {
  validateContract,
  validateContiguousHalfOpenIntervals,
  resolveModelForKind,
} from './contracts.mjs';

export const TIME_ANCHOR_MODES = Object.freeze(['opus_context', 'supplied_audio', 'audio_first_tts']);
export const DURATION_SOURCES = Object.freeze([
  'model_estimate',
  'user_edit',
  'workspace_override',
  'measured_audio',
  'media_observed',
]);

function assertPositiveFinite(value, label) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) {
    throw new RangeError(`${label} must be a positive finite number, got ${value}`);
  }
  return Math.round(value * 1000) / 1000;
}

function normalizeAnchorEntry(entry, tpId) {
  if (!entry || typeof entry !== 'object') {
    throw new Error(`Missing audio anchor for "${tpId}"`);
  }
  const assetId = entry.assetId ?? entry.audio_anchor_asset_id;
  if (typeof assetId !== 'string' || assetId.trim().length === 0) {
    throw new Error(`Audio anchor for "${tpId}" requires non-empty audio_anchor_asset_id`);
  }
  const durationSeconds = assertPositiveFinite(
    entry.durationSeconds ?? entry.duration_seconds,
    `Audio anchor duration for "${tpId}"`,
  );
  return {
    assetId: assetId.trim(),
    durationSeconds,
    modelId: entry.modelId ?? null,
    provider: entry.provider ?? null,
  };
}

/**
 * Resolves and locks dual time anchors on canonical TimePoint records before visual generation.
 * Never imposes a fixed 4s/8s clock lock.
 *
 * @param {{
 *   timePoints: Array<Record<string, unknown>>,
 *   timeAnchorMode?: 'opus_context' | 'supplied_audio' | 'audio_first_tts',
 *   suppliedAudioAnchors?: Record<string, { assetId?: string, audio_anchor_asset_id?: string, durationSeconds?: number, duration_seconds?: number }> | Map<string, unknown>,
 *   ttsSynthesize?: (tp: Record<string, unknown>) => Promise<{ assetId?: string, audio_anchor_asset_id?: string, durationSeconds?: number, duration_seconds?: number, modelId?: string, provider?: string }> | { assetId?: string, audio_anchor_asset_id?: string, durationSeconds?: number, duration_seconds?: number, modelId?: string, provider?: string },
 *   validateContracts?: boolean
 * }} params
 */
export async function resolveTimeAnchors({
  timePoints,
  timeAnchorMode = 'opus_context',
  suppliedAudioAnchors = {},
  ttsSynthesize = null,
  validateContracts = true,
} = {}) {
  if (!TIME_ANCHOR_MODES.includes(timeAnchorMode)) {
    throw new RangeError(`Unsupported timeAnchorMode "${timeAnchorMode}"; expected ${TIME_ANCHOR_MODES.join(' | ')}`);
  }
  if (!Array.isArray(timePoints) || timePoints.length === 0) {
    throw new Error('timePoints must be a non-empty array');
  }

  const getSupplied = (tpId) =>
    suppliedAudioAnchors instanceof Map ? suppliedAudioAnchors.get(tpId) : suppliedAudioAnchors?.[tpId];

  const ttsSpec = resolveModelForKind('tts');
  const resolvedTimePoints = [];
  const audioReferences = [];

  for (const tp of timePoints) {
    const tpId = tp.tp_id;
    let next;

    if (timeAnchorMode === 'opus_context') {
      const dur = assertPositiveFinite(tp.duration_seconds, `TimePoint "${tpId}" duration_seconds`);
      next = {
        ...tp,
        duration_seconds: dur,
        duration_source: tp.duration_source && DURATION_SOURCES.includes(tp.duration_source)
          ? tp.duration_source
          : 'model_estimate',
        timeAnchorMode: 'opus_context',
        audio_anchor_asset_id: tp.audio_anchor_asset_id ?? null,
      };
    } else if (timeAnchorMode === 'supplied_audio') {
      const anchor = normalizeAnchorEntry(getSupplied(tpId), tpId);
      next = {
        ...tp,
        duration_seconds: anchor.durationSeconds,
        duration_source: 'measured_audio',
        timeAnchorMode: 'supplied_audio',
        audio_anchor_asset_id: anchor.assetId,
      };
      audioReferences.push({
        tp_id: tpId,
        audio_anchor_asset_id: anchor.assetId,
        duration_seconds: anchor.durationSeconds,
        source_mode: 'supplied_audio',
      });
    } else {
      const preSupplied = getSupplied(tpId);
      const rawTts = preSupplied ?? (typeof ttsSynthesize === 'function' ? await ttsSynthesize(tp) : null);
      if (!rawTts) {
        throw new Error(`audio_first_tts requires ttsSynthesize adapter or pre-synthesized anchor for "${tpId}"`);
      }
      const anchor = normalizeAnchorEntry(rawTts, tpId);
      if (anchor.modelId && anchor.modelId !== ttsSpec.modelId) {
        throw new Error(`audio_first_tts must use Higgsfield "${ttsSpec.modelId}", got "${anchor.modelId}"`);
      }
      next = {
        ...tp,
        duration_seconds: anchor.durationSeconds,
        duration_source: 'measured_audio',
        timeAnchorMode: 'audio_first_tts',
        audio_anchor_asset_id: anchor.assetId,
      };
      audioReferences.push({
        tp_id: tpId,
        audio_anchor_asset_id: anchor.assetId,
        duration_seconds: anchor.durationSeconds,
        source_mode: 'audio_first_tts',
        tts_model_id: ttsSpec.modelId,
      });
    }

    if (validateContracts) {
      const res = validateContract('story.time_point/1', { contract: 'story.time_point/1', ...next });
      if (!res.valid) {
        throw new Error(`Invalid story.time_point/1 for "${tpId}": ${res.errors.map((e) => `${e.jsonPath} ${e.message}`).join('; ')}`);
      }
    }
    resolvedTimePoints.push(next);
  }

  const timeline = computeTimelineCoordinates(resolvedTimePoints);

  return {
    timeAnchorMode,
    audioLockedBeforeVisuals: timeAnchorMode === 'supplied_audio' || timeAnchorMode === 'audio_first_tts',
    timePoints: resolvedTimePoints,
    audioReferences,
    timeline,
  };
}

/**
 * Mutates a single TimePoint dynamically (`story.patchTimePoint` / timeline drag)
 * with zero fixed 4s/8s clock locks.
 * @param {{
 *   timePoints: Array<Record<string, unknown>>,
 *   tpId: string,
 *   patch: Record<string, unknown>,
 *   durationSource?: 'user_edit' | 'workspace_override' | 'measured_audio'
 * }} params
 */
export function patchTimePoint({ timePoints, tpId, patch, durationSource = 'user_edit' }) {
  if (!Array.isArray(timePoints)) throw new TypeError('timePoints must be an array');
  if (!patch || typeof patch !== 'object') throw new TypeError('patch must be an object');
  if (!DURATION_SOURCES.includes(durationSource)) {
    throw new RangeError(`Invalid durationSource "${durationSource}"`);
  }

  let found = false;
  const updated = timePoints.map((tp) => {
    if (tp.tp_id !== tpId) return tp;
    found = true;
    const nextDuration = patch.duration_seconds !== undefined
      ? assertPositiveFinite(patch.duration_seconds, `patchTimePoint "${tpId}" duration_seconds`)
      : tp.duration_seconds;

    const nextMode = patch.timeAnchorMode ?? tp.timeAnchorMode ?? 'opus_context';
    if (!TIME_ANCHOR_MODES.includes(nextMode)) {
      throw new RangeError(`Invalid timeAnchorMode "${nextMode}"`);
    }

    const nextAssetId = patch.audio_anchor_asset_id !== undefined
      ? patch.audio_anchor_asset_id
      : tp.audio_anchor_asset_id ?? null;

    if ((nextMode === 'supplied_audio' || nextMode === 'audio_first_tts') && (!nextAssetId || typeof nextAssetId !== 'string')) {
      throw new Error(`TimePoint "${tpId}" in mode "${nextMode}" requires audio_anchor_asset_id`);
    }

    const next = {
      ...tp,
      ...patch,
      tp_id: tp.tp_id,
      ordinal: tp.ordinal,
      duration_seconds: nextDuration,
      duration_source: patch.duration_source ?? (patch.duration_seconds !== undefined ? durationSource : tp.duration_source),
      timeAnchorMode: nextMode,
      audio_anchor_asset_id: nextAssetId,
    };

    const check = validateContract('story.time_point/1', { contract: 'story.time_point/1', ...next });
    if (!check.valid) {
      throw new Error(`Patched TimePoint "${tpId}" failed contract check: ${check.errors.map((e) => `${e.jsonPath} ${e.message}`).join('; ')}`);
    }
    return next;
  });

  if (!found) {
    throw new Error(`TimePoint "${tpId}" not found`);
  }
  return updated;
}

/**
 * Applies per-workspace timeline overrides (`story_private.workspace_tp_overrides`)
 * cleanly without mutating the base TimePoint array.
 * @param {{
 *   timePoints: Array<Record<string, unknown>>,
 *   overrides: Array<{ tp_id: string, duration_seconds?: number, timing_group_ref?: string | null, audio_anchor_asset_id?: string | null, timeAnchorMode?: string }>
 * }} params
 */
export function applyWorkspaceTpOverrides({ timePoints, overrides = [] }) {
  if (!Array.isArray(timePoints)) throw new TypeError('timePoints must be an array');
  if (!Array.isArray(overrides) || overrides.length === 0) return timePoints.map((t) => ({ ...t }));

  const byTp = new Map();
  for (const ov of overrides) {
    if (!ov || typeof ov.tp_id !== 'string') continue;
    byTp.set(ov.tp_id, ov);
  }

  return timePoints.map((tp) => {
    const ov = byTp.get(tp.tp_id);
    if (!ov) return { ...tp };
    const nextDuration = ov.duration_seconds !== undefined
      ? assertPositiveFinite(ov.duration_seconds, `workspace override "${tp.tp_id}" duration_seconds`)
      : tp.duration_seconds;
    return {
      ...tp,
      duration_seconds: nextDuration,
      duration_source: ov.duration_seconds !== undefined ? 'workspace_override' : tp.duration_source,
      timing_group_ref: ov.timing_group_ref !== undefined ? ov.timing_group_ref : tp.timing_group_ref ?? null,
      audio_anchor_asset_id: ov.audio_anchor_asset_id !== undefined ? ov.audio_anchor_asset_id : tp.audio_anchor_asset_id ?? null,
      timeAnchorMode: ov.timeAnchorMode ?? tp.timeAnchorMode,
    };
  });
}

/**
 * Computes strictly non-conflated coordinates across:
 * 1) `source` (deterministic slice ordinal / spans)
 * 2) `world` (chronological story ordering — e.g. reordered flashback vs main line)
 * 3) `presentation` (audience timeline half-open intervals [start, end) respecting timing_group_ref concurrency)
 *
 * @param {Array<Record<string, unknown>>} timePoints
 * @param {{
 *   sourceSpansByTp?: Record<string, { token_start?: number, token_end?: number, char_start?: number, char_end?: number }>,
 *   worldOrder?: string[],
 *   presentationOrder?: string[]
 * }} [options]
 */
export function computeTimelineCoordinates(timePoints, options = {}) {
  if (!Array.isArray(timePoints) || timePoints.length === 0) {
    return {
      coordinates: [],
      presentationIntervals: [],
      effectivePresentationDurationSeconds: 0,
      worldDurationSeconds: 0,
      intervalValidation: { valid: false, errors: [{ code: 'empty_intervals', index: -1, detail: 'No timePoints' }] },
    };
  }

  const sourceSpansByTp = options.sourceSpansByTp || {};
  const byId = new Map(timePoints.map((tp) => [tp.tp_id, tp]));

  const worldIds = Array.isArray(options.worldOrder) && options.worldOrder.length > 0
    ? options.worldOrder
    : timePoints.map((tp) => tp.tp_id);
  const presentationIds = Array.isArray(options.presentationOrder) && options.presentationOrder.length > 0
    ? options.presentationOrder
    : timePoints.map((tp) => tp.tp_id);

  // World chronology accumulation (non-conflated with presentation timeline)
  const worldCoordByTp = new Map();
  let worldCursor = 0;
  worldIds.forEach((tpId, idx) => {
    const tp = byId.get(tpId);
    if (!tp) throw new Error(`worldOrder references unknown TimePoint "${tpId}"`);
    const dur = assertPositiveFinite(tp.duration_seconds, `TimePoint "${tpId}" duration_seconds`);
    const start = Math.round(worldCursor * 1000) / 1000;
    const end = Math.round((worldCursor + dur) * 1000) / 1000;
    worldCoordByTp.set(tpId, {
      world_index: idx + 1,
      sequence_ref: tp.sequence_ref,
      sequence_boundary: tp.sequence_boundary,
      world_start_s: start,
      world_end_s: end,
    });
    worldCursor = end;
  });

  // Presentation timeline accumulation with contiguous timing_group_ref concurrency
  const presentationCoordByTp = new Map();
  const presentationIntervals = [];
  let presCursor = 0;

  let i = 0;
  while (i < presentationIds.length) {
    const tpId = presentationIds[i];
    const tp = byId.get(tpId);
    if (!tp) throw new Error(`presentationOrder references unknown TimePoint "${tpId}"`);
    const groupRef = tp.timing_group_ref || null;

    if (groupRef) {
      // Collect contiguous members sharing the same timing_group_ref
      const members = [tp];
      let j = i + 1;
      while (j < presentationIds.length) {
        const nextTp = byId.get(presentationIds[j]);
        if (nextTp && nextTp.timing_group_ref === groupRef) {
          members.push(nextTp);
          j += 1;
        } else {
          break;
        }
      }
      const groupStart = Math.round(presCursor * 1000) / 1000;
      const groupDur = Math.max(...members.map((m) => assertPositiveFinite(m.duration_seconds, m.tp_id)));
      const groupEnd = Math.round((groupStart + groupDur) * 1000) / 1000;

      members.forEach((m, offset) => {
        const mDur = assertPositiveFinite(m.duration_seconds, m.tp_id);
        presentationCoordByTp.set(m.tp_id, {
          presentation_index: i + offset + 1,
          start: groupStart,
          end: Math.round((groupStart + mDur) * 1000) / 1000,
          group_end: groupEnd,
          duration_seconds: mDur,
          duration_source: m.duration_source,
          timing_group_ref: groupRef,
          timeAnchorMode: m.timeAnchorMode,
          audio_anchor_asset_id: m.audio_anchor_asset_id ?? null,
        });
      });

      presentationIntervals.push({
        start: groupStart,
        end: groupEnd,
        tpIds: members.map((m) => m.tp_id),
        timing_group_ref: groupRef,
      });
      presCursor = groupEnd;
      i = j;
    } else {
      const dur = assertPositiveFinite(tp.duration_seconds, tpId);
      const start = Math.round(presCursor * 1000) / 1000;
      const end = Math.round((start + dur) * 1000) / 1000;
      presentationCoordByTp.set(tpId, {
        presentation_index: i + 1,
        start,
        end,
        group_end: end,
        duration_seconds: dur,
        duration_source: tp.duration_source,
        timing_group_ref: null,
        timeAnchorMode: tp.timeAnchorMode,
        audio_anchor_asset_id: tp.audio_anchor_asset_id ?? null,
      });
      presentationIntervals.push({
        start,
        end,
        tpIds: [tpId],
        timing_group_ref: null,
      });
      presCursor = end;
      i += 1;
    }
  }

  const effectivePresentationDurationSeconds = Math.round(presCursor * 1000) / 1000;
  const intervalValidation = validateContiguousHalfOpenIntervals(
    presentationIntervals,
    effectivePresentationDurationSeconds,
  );

  const coordinates = timePoints.map((tp) => {
    const span = sourceSpansByTp[tp.tp_id] || {};
    return {
      tp_id: tp.tp_id,
      source: {
        tp_id: tp.tp_id,
        ordinal: tp.ordinal,
        token_start: span.token_start ?? null,
        token_end: span.token_end ?? null,
        char_start: span.char_start ?? null,
        char_end: span.char_end ?? null,
      },
      world: worldCoordByTp.get(tp.tp_id) ?? null,
      presentation: presentationCoordByTp.get(tp.tp_id) ?? null,
    };
  });

  return {
    coordinates,
    presentationIntervals,
    effectivePresentationDurationSeconds,
    worldDurationSeconds: Math.round(worldCursor * 1000) / 1000,
    intervalValidation,
  };
}

/**
 * Projects current TimePoints (after optional timeline drags / overrides) into a
 * validated `story.presentation_plan/1` contract payload.
 * @param {{
 *   projectId: string,
 *   outputWorkspaceId: string,
 *   medium: 'film_cut' | 'trailer' | 'comic_book' | 'storyboard' | 'music_video',
 *   planRevision?: number,
 *   timeAnchorMode?: 'opus_context' | 'supplied_audio' | 'audio_first_tts',
 *   timePoints: Array<Record<string, unknown>>,
 *   groups?: Array<{ shotOrPageId: string, tpSpan: [string, string], audio_anchor_asset_id?: string | null }>
 * }} params
 */
export function projectToPresentationPlan({
  projectId,
  outputWorkspaceId,
  medium,
  planRevision = 1,
  timeAnchorMode = 'opus_context',
  timePoints,
  groups = null,
}) {
  if (!Array.isArray(timePoints) || timePoints.length === 0) {
    throw new Error('timePoints must be non-empty');
  }
  const byId = new Map(timePoints.map((tp) => [tp.tp_id, tp]));
  const items = Array.isArray(groups) && groups.length > 0
    ? groups.map((g, idx) => {
        const [startTp, endTp] = g.tpSpan;
        const startIdx = timePoints.findIndex((t) => t.tp_id === startTp);
        const endIdx = timePoints.findIndex((t) => t.tp_id === endTp);
        if (startIdx < 0 || endIdx < startIdx) {
          throw new Error(`Invalid tpSpan [${startTp}, ${endTp}] for "${g.shotOrPageId}"`);
        }
        const spanTps = timePoints.slice(startIdx, endIdx + 1);
        const { effectivePresentationDurationSeconds } = computeTimelineCoordinates(spanTps);
        const firstAudio = spanTps.find((t) => t.audio_anchor_asset_id)?.audio_anchor_asset_id ?? null;
        return {
          shotOrPageId: g.shotOrPageId,
          orderIndex: idx,
          tpSpan: [startTp, endTp],
          duration_seconds: effectivePresentationDurationSeconds,
          audio_anchor_asset_id: g.audio_anchor_asset_id !== undefined ? g.audio_anchor_asset_id : firstAudio,
        };
      })
    : timePoints.map((tp, idx) => ({
        shotOrPageId: `shot_${tp.tp_id}`,
        orderIndex: idx,
        tpSpan: [tp.tp_id, tp.tp_id],
        duration_seconds: assertPositiveFinite(tp.duration_seconds, tp.tp_id),
        audio_anchor_asset_id: tp.audio_anchor_asset_id ?? byId.get(tp.tp_id)?.audio_anchor_asset_id ?? null,
      }));

  const plan = {
    contract: 'story.presentation_plan/1',
    projectId,
    outputWorkspaceId,
    medium,
    planRevision,
    timeAnchorMode,
    items,
  };
  const check = validateContract('story.presentation_plan/1', plan);
  if (!check.valid) {
    throw new Error(`Invalid story.presentation_plan/1: ${check.errors.map((e) => `${e.jsonPath} ${e.message}`).join('; ')}`);
  }
  return plan;
}
