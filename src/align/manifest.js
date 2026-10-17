import { DisjointSetCoalescence } from './coalescence.js';
import { InvariantGate } from './invariants.js';
import { SourceDetachmentManager } from './detachment.js';

/**
 * Step 2.4: Aligned Graph Manifest Assembler & Facade
 * Consumes the sealed Pre-Graph Manifest from Stage 1,
 * applies coalescence pairs, evaluates L2 invariants, and detaches the source.
 */
export async function alignStoryGraph(preGraphManifest, options = {}) {
  const startTime = Date.now();
  const coalescencePairs = options.coalescencePairs || [];
  const principles = options.principles || [
    'All anomalies have a physical human paper trail',
    'Every planted clue must be observable before it is spoken'
  ];

  // 1. Initialize Coalescence Resolver with Stage 1 Provisional Entities
  const coalescence = new DisjointSetCoalescence(preGraphManifest.provisional_entities);

  // Apply explicit or discovered coalescence pairs (e.g. Limping Man -> Bill Hampshire)
  for (const pair of coalescencePairs) {
    coalescence.coalesce(pair.source_id, pair.target_id);
  }

  // 2. Initialize Invariant Gate
  const invariantGate = new InvariantGate(principles);
  const invariantResult = invariantGate.evaluate(options.proposedMutations || []);

  if (!invariantResult.passed) {
    throw new Error(`INVARIANT_VIOLATION: ${JSON.stringify(invariantResult.violations)}`);
  }

  // 3. Progressive Source Detachment & Railroad Entity Rewriting
  const detachmentManager = new SourceDetachmentManager();
  const alignedRailroad = [];
  let totalDetachedTokens = 0;

  for (const tp of preGraphManifest.temporal_railroad) {
    // Rewrite entity IDs using the coalescence redirect map
    tp.active_entities = coalescence.resolveEntityIds(tp.active_entities);
    
    // Detach verbatim source text to cold storage
    totalDetachedTokens += tp.source_slice.estimated_tokens;
    const detachedTp = detachmentManager.detachSlice(tp);
    alignedRailroad.push(detachedTp);
  }

  const durationMs = Date.now() - startTime;
  const canonicalEntities = coalescence.getActiveEntities();

  // 4. Assemble the Sealed Aligned Graph Contract (Stage 2 Manifest)
  const alignedManifest = {
    story_id: preGraphManifest.story_id,
    alignment_status: 'aligned',
    alignment_summary: {
      total_tps_aligned: alignedRailroad.length,
      coalescence_merges: coalescencePairs.length,
      invariants_checked: principles.length,
      violations_blocked: 0,
      source_detached: true,
      raw_source_tokens_detached: totalDetachedTokens
    },
    canonical_graph: {
      l1_trunk: {
        time: { anchor: alignedRailroad[0]?.tp_id || 'TP_0001', cursor: alignedRailroad[0]?.tp_id || 'TP_0001' },
        genre: options.genre || 'Neo-Noir Psychological Thriller',
        theme: options.theme || 'Control vs. Manufactured Reality'
      },
      l2_foundations: {
        setting: options.setting || 'Suburban Precinct & Sprawl',
        era: options.era || 'Contemporary 2026',
        principles
      },
      l3_environment: {
        ambience: 'Fluorescent hum, heavy desert rain',
        events: []
      },
      l4_entities: canonicalEntities,
      temporal_railroad: alignedRailroad
    },
    telemetry: {
      stage_2_duration_ms: durationMs,
      coalescence_merges: coalescencePairs.length,
      active_context_tokens: Math.round(JSON.stringify(canonicalEntities).length / 4) + 250,
      raw_source_tokens_detached: totalDetachedTokens
    }
  };

  return alignedManifest;
}
