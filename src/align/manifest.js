import { DisjointSetCoalescence } from './coalescence.js';
import { InvariantGate } from './invariants.js';
import { SourceDetachmentManager } from './detachment.js';

const CHARS_PER_TOKEN = 4;

/**
 * Tokens of original source covered by the detached cores.
 * Each character inside a byte_start/byte_end span counts once.
 * Overlap context and window labels are not part of these spans.
 */
export function unionSourceTokens(temporalPoints) {
  const ranges = [];
  for (const tp of temporalPoints) {
    const start = tp.source_slice?.byte_start;
    const end = tp.source_slice?.byte_end;
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) continue;
    ranges.push([start, end]);
  }
  ranges.sort((a, b) => a[0] - b[0] || a[1] - b[1]);

  let chars = 0;
  let start = null;
  let end = null;
  for (const [s, e] of ranges) {
    if (start === null) {
      start = s;
      end = e;
      continue;
    }
    if (s <= end) end = Math.max(end, e);
    else {
      chars += end - start;
      start = s;
      end = e;
    }
  }
  if (start !== null) chars += end - start;
  return Math.round(chars / CHARS_PER_TOKEN);
}

/**
 * Step 2.4: Stage 2 Full Graph Alignment Engine & Facade
 * Consumes the sealed Pre-Graph Manifest from Stage 1:
 * 1. Discovers and verifies entity coalescence pairs (via LAYA / heuristics)
 * 2. Unifies personas using the 4-Rank Specificity Hierarchy
 * 3. Rewrites historical Temporal Railroad pointers atomically
 * 4. Evaluates immutable L2 World Principles
 * 5. Detaches verbatim source text into cold storage with byte-offset pointers
 * 6. Emits the sealed Aligned Graph Contract
 */
export async function alignStoryGraph(preGraphManifest, options = {}) {
  const startTime = Date.now();
  const apiKey = options.apiKey !== undefined ? options.apiKey : process.env.BOUNDLESS_API_KEY;
  const endpoint = options.endpoint || process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone';
  const principles = options.principles || [
    'All anomalies have a physical human paper trail',
    'No supernatural elements allowed'
  ];

  // 1. Initialize Coalescence Resolver with Stage 1 Entities
  const coalescence = new DisjointSetCoalescence(preGraphManifest.provisional_entities);

  // Auto-discover candidate pairs
  const discoveredCandidates = coalescence.discoverCandidatePairs();
  
  // Verify candidates with Boundless LAYA (or fallback)
  let verifiedMerges = [];
  if (apiKey && discoveredCandidates.length > 0) {
    verifiedMerges = await coalescence.verifyCandidatesWithLaya(discoveredCandidates, apiKey, endpoint);
  }

  // Combine with explicit merges if passed by caller
  const explicitMerges = (options.coalescencePairs || []).map(p => ({
    source_id: p.source_id,
    target_id: p.target_id,
    confidence: 1.0,
    method: 'EXPLICIT_CALL'
  }));

  const allMerges = [...verifiedMerges, ...explicitMerges];
  for (const merge of allMerges) {
    coalescence.coalesce(merge.source_id, merge.target_id);
  }

  // 2. Evaluate Invariants
  const invariantGate = new InvariantGate(principles);
  const invariantResult = invariantGate.evaluate(options.proposedMutations || []);

  if (!invariantResult.passed) {
    throw new Error(`INVARIANT_VIOLATION: ${JSON.stringify(invariantResult.violations)}`);
  }

  // 3. Progressive Source Detachment & Railroad Rewriting
  const detachmentManager = new SourceDetachmentManager();
  const alignedRailroad = [];
  const totalDetachedTokens = unionSourceTokens(preGraphManifest.temporal_railroad);

  for (const tp of preGraphManifest.temporal_railroad) {
    // Atomically rewrite entity pointers via Union-Find map
    tp.active_entities = coalescence.resolveEntityIds(tp.active_entities);

    // Detach verbatim source text into cold storage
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
      coalescence_candidates_discovered: discoveredCandidates.length,
      coalescence_merges_applied: allMerges.length,
      coalescence_merges: allMerges.length,
      applied_merges: allMerges,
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
      active_context_tokens: Math.round(JSON.stringify(canonicalEntities).length / 4) + 250,
      raw_source_tokens_detached: totalDetachedTokens,
      cold_store_records: detachmentManager.coldStore.size
    }
  };

  return alignedManifest;
}
