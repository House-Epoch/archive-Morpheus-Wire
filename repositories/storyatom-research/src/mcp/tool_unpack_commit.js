import { DisjointSetCoalescence } from '../align/coalescence.js';
import { InvariantGate } from '../align/invariants.js';

/**
 * Story Atom Stage 3: Canonical 4-Tool MCP Server Implementation
 * 
 * Tool 3: storyatom_unpack_commit
 * Ingests the agent's Channel 2 structured mutations:
 * - Deterministically evaluates mutations against immutable L2 World Principles
 * - Applies Disjoint-Set Coalescence (Rank 1 winner, AKA absorption, pointer rewriting)
 * - Updates graph state atomically and marks temporal beat source_aligned: true
 * - If mutations violate L2 principles, blocks commit and returns actionable violation report
 */
export function toolStoryAtomUnpackCommit(graphContext, args = {}) {
  const {
    time_ref,
    mutations = [],
    mark_aligned = false,
    coalesce_pairs = []
  } = args;

  const trunk = graphContext.canonical_graph || graphContext;
  const principles = trunk.l2_foundations?.principles || [
    'All anomalies have a physical human paper trail',
    'No supernatural elements allowed'
  ];

  // 1. Invariant Gating
  const gate = new InvariantGate(principles);
  const gateResult = gate.evaluate(mutations);

  if (!gateResult.passed) {
    return {
      status: 'BLOCKED',
      reason: 'INVARIANT_VIOLATION',
      violations: gateResult.violations,
      committed: false
    };
  }

  // 2. Disjoint-Set Coalescence
  const entities = trunk.l4_entities || graphContext.provisional_entities || [];
  const coalescence = new DisjointSetCoalescence(entities);

  // Apply explicit coalescence pairs submitted by agent or discovered
  for (const pair of coalesce_pairs) {
    coalescence.coalesce(pair.source_id, pair.target_id);
  }

  // Ingest new entity mints or updates from mutations
  for (const mut of mutations) {
    if (mut.op === 'mint_or_update' && mut.canonical_id) {
      const existing = coalescence.entities.get(mut.canonical_id);
      if (existing) {
        Object.assign(existing, mut.attributes || {});
        if (mut.sub_notes) existing.sub_notes = mut.sub_notes;
      } else {
        coalescence.entities.set(mut.canonical_id, {
          canonical_id: mut.canonical_id,
          display_name: mut.display_name || mut.canonical_id.split(':').pop(),
          category: mut.category || 'PROP',
          level: mut.level || 4,
          specificity_rank: mut.specificity_rank || 2,
          active_tps: [time_ref],
          akas: [mut.display_name || mut.canonical_id],
          sub_notes: mut.sub_notes || {},
          merged_into_id: null
        });
      }
    }
  }

  // 3. Atomically update Temporal Railroad pointers for time_ref
  const railroad = trunk.temporal_railroad || graphContext.temporal_railroad || [];
  const targetTp = railroad.find(t => t.tp_id === time_ref);

  if (targetTp) {
    if (mutations.length > 0) {
      const newEntityIds = mutations
        .filter(m => m.op === 'mint_or_update')
        .map(m => m.canonical_id);
      targetTp.active_entities = coalescence.resolveEntityIds([
        ...(targetTp.active_entities || []),
        ...newEntityIds
      ]);
    } else {
      targetTp.active_entities = coalescence.resolveEntityIds(targetTp.active_entities || []);
    }

    if (mark_aligned) {
      targetTp.status = 'aligned';
      targetTp.source_aligned = true;
    }
  }

  // 4. Update graph entity registry
  const updatedActiveEntities = coalescence.getActiveEntities();
  if (trunk.l4_entities) {
    trunk.l4_entities = updatedActiveEntities;
  } else if (graphContext.provisional_entities) {
    graphContext.provisional_entities = updatedActiveEntities;
  }

  return {
    status: 'COMMITTED',
    time_ref,
    mutations_applied: mutations.length,
    coalescence_applied: coalesce_pairs.length,
    invariants_verified: principles.length,
    temporal_point_aligned: mark_aligned,
    canonical_entities_count: updatedActiveEntities.length,
    committed: true
  };
}
