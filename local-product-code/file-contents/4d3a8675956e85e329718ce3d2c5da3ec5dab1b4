// STATIC-FIRST PREFIX CACHE ASSEMBLER (PLAN-007 Layer B / D-20261026-011 & D-20261026-015)
// Pure pass-through prefix accumulation (C0 -> C1 -> C2 -> C3 -> C4 -> C5 -> C6_FINAL).
// Zero mechanical code validators: what each wave's prompts emit is serialized deterministically
// and appended directly to the static prefix so parallel calls in the next wave hit >85% cached input tokens.
import crypto from 'node:crypto';

export const PREFIX_STAGE_ORDER = Object.freeze(['C0', 'C1', 'C2', 'C3', 'C4', 'C5', 'C6_FINAL']);

/**
 * Deterministic JSON serialization with sorted object keys so parallel calls see byte-identical prefix blocks.
 */
export function stableStringify(value) {
  if (value === null || typeof value !== 'object') {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return '[' + value.map(v => stableStringify(v === undefined ? null : v)).join(',') + ']';
  }
  const keys = Object.keys(value).filter(k => value[k] !== undefined).sort();
  return '{' + keys.map(k => JSON.stringify(k) + ':' + stableStringify(value[k])).join(',') + '}';
}

/**
 * Create the initial Prefix C0 cache state from the frozen source, ordered 25-token slices,
 * and per-slice Stage A Time-Graph extraction outputs.
 */
export function createInitialCacheState({ project_id = 'project_0001', source_text, slices, stage_a_extractions }) {
  const normalizedSource = String(source_text ?? '').replace(/\r\n?/g, '\n').trim();
  const source_hash = crypto.createHash('sha256').update(normalizedSource).digest('hex');

  const c0Payload = {
    project_id,
    source_hash,
    source_text: normalizedSource,
    time_point_slices: slices,
    stage_a_slice_extractions: stage_a_extractions
  };

  const c0Serialized = stableStringify(c0Payload);
  const c0Key = crypto.createHash('sha256').update(`${source_hash}:C0:${c0Serialized}`).digest('hex');

  return {
    project_id,
    source_hash,
    blocks: {
      C0: c0Serialized
    },
    raw: {
      C0: c0Payload
    },
    keys: {
      C0: c0Key
    }
  };
}

/**
 * Pure pass-through: append a completed wave's natural semantic outputs directly into the next prefix block.
 * Code never mutates, filters, or rejects any field emitted by the prompts.
 */
export function appendWaveOutputToCache(cacheState, stageKey, waveResultsByLens) {
  if (!PREFIX_STAGE_ORDER.includes(stageKey)) {
    throw new Error(`Unknown prefix stage key: ${stageKey}`);
  }
  const serialized = stableStringify(waveResultsByLens);
  const priorStageIdx = Math.max(0, PREFIX_STAGE_ORDER.indexOf(stageKey) - 1);
  const priorKey = cacheState.keys[PREFIX_STAGE_ORDER[priorStageIdx]] || cacheState.source_hash;
  const stageCacheKey = crypto
    .createHash('sha256')
    .update(`${priorKey}:${stageKey}:${serialized}`)
    .digest('hex');

  cacheState.raw[stageKey] = waveResultsByLens;
  cacheState.blocks[stageKey] = serialized;
  cacheState.keys[stageKey] = stageCacheKey;
  return cacheState;
}

/**
 * Build the prefix-cached LLM request payload for a single standalone lens prompt.
 * Every parallel lens reading `upToStageKey` receives the exact same `prompt_cache_key`
 * and byte-identical `prefix_blocks` array.
 */
export function buildLensMessages(cacheState, upToStageKey, systemFramingText, lensPromptText) {
  const maxIdx = PREFIX_STAGE_ORDER.indexOf(upToStageKey);
  if (maxIdx === -1) {
    throw new Error(`Invalid upToStageKey: ${upToStageKey}`);
  }

  const contentBlocks = [];
  for (let i = 0; i <= maxIdx; i++) {
    const key = PREFIX_STAGE_ORDER[i];
    const serializedBlock = cacheState.blocks[key];
    if (!serializedBlock) {
      throw new Error(`Missing required prefix cache block ${key} before building messages for ${upToStageKey}`);
    }
    contentBlocks.push({
      type: 'text',
      stage: key,
      prompt_cache_key: cacheState.keys[key],
      text: `<PREFIX_CACHE_${key} key="${cacheState.keys[key]}">\n${serializedBlock}\n</PREFIX_CACHE_${key}>`,
      cache_control: { type: 'ephemeral' }
    });
  }

  const prefixTextLength = contentBlocks.reduce((acc, b) => acc + b.text.length, 0);
  const tailText = String(lensPromptText ?? '').trim();

  contentBlocks.push({
    type: 'text',
    stage: 'ACTIVE_LENS_TAIL',
    text: tailText
  });

  const prompt_cache_key = cacheState.keys[upToStageKey];

  return {
    prompt_cache_key,
    reads_prefix: upToStageKey,
    cache_stats: {
      cached_prefix_chars: prefixTextLength,
      uncached_tail_chars: tailText.length,
      cached_ratio: prefixTextLength / Math.max(1, prefixTextLength + tailText.length)
    },
    system: String(systemFramingText ?? '').trim(),
    messages: [
      {
        role: 'user',
        content: contentBlocks
      }
    ]
  };
}
