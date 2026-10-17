import { createHash } from 'node:crypto';
import { chunkIntoTemporalPoints } from './beat_chunker.js';
import { extractProvisionalEntities } from './entity_extractor.js';
import { classifyTemporalPointsWithLaya } from './socratic_classifier.js';

/**
 * Step 1.4: Pre-Graph Facade & Manifest Assembler
 * Produces the standardized, sealed Pre-Graph Data Contract
 */
export async function createPreGraph(rawText, options = {}) {
  const startTime = Date.now();
  const storyId = options.storyId || `story_${Date.now()}`;
  const apiKey = options.apiKey || process.env.BOUNDLESS_API_KEY;
  const endpoint = options.endpoint || process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone';

  // 1. Chunk into Temporal Points with 1,000-token diameter + overlap
  const temporalPoints = chunkIntoTemporalPoints(rawText, {
    targetWindowTokens: options.targetWindowTokens || 1000,
    overlapTokens: options.overlapTokens || 200
  });

  // 2. Extract Provisional Entities
  const provisionalEntities = extractProvisionalEntities(temporalPoints);

  // 3. Classify with Boundless LAYA (if apiKey provided, otherwise note mock/offline)
  let layaTelemetry = { total_calls: 0, total_ms: 0, latencies: [], errors: [] };
  if (apiKey) {
    layaTelemetry = await classifyTemporalPointsWithLaya(temporalPoints, apiKey, endpoint);
  }

  const totalDurationMs = Date.now() - startTime;
  const rawHash = createHash('sha256').update(rawText).digest('hex');

  // 4. Assemble the Sealed Pre-Graph Contract
  const manifest = {
    story_id: storyId,
    source_meta: {
      total_characters: rawText.length,
      estimated_raw_tokens: Math.round(rawText.length / 4),
      sha256: rawHash
    },
    alignment_status: 'unaligned',
    temporal_railroad: temporalPoints,
    provisional_entities: provisionalEntities,
    telemetry: {
      pregraph_duration_ms: totalDurationMs,
      tps_minted: temporalPoints.length,
      entities_minted: provisionalEntities.length,
      boundless_calls: layaTelemetry.total_calls,
      boundless_avg_latency_ms: layaTelemetry.total_calls > 0 ? Math.round(layaTelemetry.total_ms / layaTelemetry.total_calls) : 0,
      boundless_latencies: layaTelemetry.latencies,
      boundless_errors: layaTelemetry.errors
    }
  };

  return manifest;
}
