/**
 * Deterministic boundary-aware 25-token slicer wrapper for Story Atom v2.
 * Wraps `service/sa/token-slicer.mjs` without altering cut determinism,
 * projecting `time_point_0001..time_point_NNNN` into canonical `tp_0001..tp_NNNN`
 * coordinates and building Step 2 pools with read-only neighbor margins.
 */
import {
  TIME_POINT_TOKENS,
  SLICER_MODES,
  slicerMode,
  tokenizeSource,
  countTokensDeterministic,
  splitSourceInto25TokenSlices,
} from '../../service/sa/token-slicer.mjs';

export {
  TIME_POINT_TOKENS,
  SLICER_MODES,
  slicerMode,
  tokenizeSource,
  countTokensDeterministic,
  splitSourceInto25TokenSlices,
};

/**
 * Formats a 1-based slice ordinal as canonical `tp_0001..tp_NNNN`.
 * @param {number} ordinal
 * @returns {string}
 */
export function formatTpId(ordinal) {
  if (!Number.isInteger(ordinal) || ordinal < 1) {
    throw new RangeError(`TP ordinal must be a positive integer, got ${ordinal}`);
  }
  return `tp_${String(ordinal).padStart(4, '0')}`;
}

/**
 * Parses `tp_0001` or `time_point_0001` to its 1-based integer ordinal.
 * @param {string} tpId
 * @returns {number}
 */
export function parseTpOrdinal(tpId) {
  const m = String(tpId ?? '').match(/^(?:tp|time_point)_(\d+)$/);
  if (!m) {
    throw new TypeError(`Invalid TimePoint ID "${tpId}"`);
  }
  return Number.parseInt(m[1], 10);
}

/**
 * Slices source text deterministically into canonical `tp_0001..tp_NNNN` records
 * using `splitSourceInto25TokenSlices` in `boundary` mode by default.
 * @param {string} sourceText
 * @param {object} [options]
 */
export function sliceSourceToTimePoints(sourceText, options = {}) {
  const mode = options.slicer ?? 'boundary';
  const sourceId = options.source_id ?? options.sourceId ?? 'source_0001';
  const legacy = splitSourceInto25TokenSlices(sourceText, {
    ...options,
    source_id: sourceId,
    slicer: mode,
  });

  const slices = legacy.slices.map((s) => {
    const tp_id = formatTpId(s.sequence);
    return {
      tp_id,
      ordinal: s.sequence,
      legacy_time_point_id: s.id,
      text: s.text,
      token_count: s.token_count,
      token_start: s.token_start,
      token_end: s.token_end,
      char_start: s.span_start,
      char_end: s.span_end,
      slicer: s.slicer ?? mode,
      source_span: {
        ...s.source_span,
        tp_id,
      },
    };
  });

  const marked_text = slices.map((s) => `[${s.tp_id}]\n${s.text}`).join('\n');

  return {
    source_id: sourceId,
    source_sha256: legacy.source_hash,
    normalized_source: legacy.normalized_source,
    total_tokens: legacy.total_tokens,
    tp_count: slices.length,
    slicer: legacy.slicer ?? mode,
    slices,
    marked_text,
  };
}

/**
 * Partitions ordered slices (or target slice IDs) into Step 2 worker pools with
 * read-only `margin` neighbor TPs on each side.
 * Default poolSize = 50 and margin = 2 per tp-spike empirical < $6/2000-TP winner.
 * @param {Array<{ tp_id: string }>} allSlices
 * @param {{ poolSize?: number, margin?: number, targetTpIds?: string[] }} [options]
 */
export function buildStep2Pools(allSlices, { poolSize = 50, margin = 2, targetTpIds = null } = {}) {
  if (!Array.isArray(allSlices) || allSlices.length === 0) {
    throw new Error('EMPTY_SLICES');
  }
  if (!Number.isInteger(poolSize) || poolSize < 1) {
    throw new RangeError(`poolSize must be a positive integer, got ${poolSize}`);
  }
  if (!Number.isInteger(margin) || margin < 0) {
    throw new RangeError(`margin must be a non-negative integer, got ${margin}`);
  }

  const allTpIds = allSlices.map((s) => s.tp_id);
  const indexById = new Map(allTpIds.map((id, idx) => [id, idx]));
  const targets = Array.isArray(targetTpIds) && targetTpIds.length > 0 ? targetTpIds : allTpIds;

  const pools = [];
  for (let start = 0; start < targets.length; start += poolSize) {
    const coreTpIds = targets.slice(start, start + poolSize);
    const firstIdx = indexById.get(coreTpIds[0]);
    const lastIdx = indexById.get(coreTpIds[coreTpIds.length - 1]);
    if (firstIdx === undefined || lastIdx === undefined) {
      throw new Error(`Unknown target TP in pool slice [${coreTpIds[0]}..${coreTpIds[coreTpIds.length - 1]}]`);
    }
    const marginBefore = allTpIds.slice(Math.max(0, firstIdx - margin), firstIdx);
    const marginAfter = allTpIds.slice(lastIdx + 1, Math.min(allTpIds.length, lastIdx + 1 + margin));
    const marginStart = marginBefore[0] ?? coreTpIds[0];
    const marginEnd = marginAfter[marginAfter.length - 1] ?? coreTpIds[coreTpIds.length - 1];

    pools.push({
      batchIndex: pools.length + 1,
      coreTpIds,
      coreTpRange: [coreTpIds[0], coreTpIds[coreTpIds.length - 1]],
      marginBefore,
      marginAfter,
      marginTpRange: [marginStart, marginEnd],
    });
  }
  return pools;
}
