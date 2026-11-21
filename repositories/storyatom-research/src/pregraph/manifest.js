import { createHash } from 'node:crypto';
import { chunkIntoTemporalPoints } from './beat_chunker.js';
import { classifyTemporalPointsWithLaya } from './socratic_classifier.js';

/**
 * Pre-graph (seed spec v2, Tier A). Live LAYA calls only; no regex or deterministic entity extraction.
 * provisional_entities is empty until LAYA-driven entity naming is designed (open question Q008).
 */
export async function createPreGraph(rawText, options = {}) {
  const startTime = Date.now();
  const storyId = options.storyId || `story_${Date.now()}`;
  const apiKey = options.apiKey || process.env.BOUNDLESS_API_KEY;
  const endpoint = options.endpoint || process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone';
  if (!apiKey) throw new Error('createPreGraph: BOUNDLESS_API_KEY missing. The pre-graph only runs on live LAYA calls.');

  const temporalPoints = chunkIntoTemporalPoints(rawText, options);
  const provisionalEntities = []; // Q008: LAYA must identify and name entities; nothing is extracted by pattern matching
  const laya = await classifyTemporalPointsWithLaya(temporalPoints, apiKey, endpoint,
    options.onProgress ? (done, total) => options.onProgress({ done, total, temporalPoints, provisionalEntities }) : null);

  return {
    story_id: storyId,
    source_meta: { total_characters: rawText.length, estimated_raw_tokens: Math.round(rawText.length / 4), sha256: createHash('sha256').update(rawText).digest('hex') },
    alignment_status: 'unaligned',
    temporal_railroad: temporalPoints,
    provisional_entities: provisionalEntities,
    telemetry: {
      pregraph_duration_ms: Date.now() - startTime,
      tps_minted: temporalPoints.length,
      entities_minted: 0,
      boundless_calls: laya.total_calls,
      boundless_avg_latency_ms: laya.total_calls ? Math.round(laya.total_ms / laya.total_calls) : 0,
      boundless_latencies: laya.latencies,
      boundless_errors: laya.errors,
    },
  };
}
