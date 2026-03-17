/**
 * Importance Scorer — 5-Factor Composite
 * ========================================
 * Ported from coalescent project importance.py
 *
 * Combines multiple signals into a single importance score:
 *   35% PageRank (graph structure)
 *   20% Connection count (degree centrality)
 *   15% Temporal presence (story span)
 *   20% Type weight (inherent role importance)
 *   10% Semantic centrality (default 0.5 — placeholder for embeddings)
 *
 * Each factor normalized to [0, 1]. Final score in [0, 1].
 */

import type { TemporalPosition } from './types.js';

/** Type weights — how inherently important each entity type is */
const TYPE_WEIGHTS: Record<string, number> = {
  // Characters by role
  'Protagonist': 1.0,
  'Antagonist': 0.95,
  'Main Antagonist': 0.95,
  'Mentor': 0.8,
  'Supporting': 0.7,
  'Minor': 0.4,
  // Entity types
  'character': 0.7,
  'location': 0.5,
  'faction': 0.6,
  'prop': 0.3,
};

export interface ImportanceInput {
  entityId: string;
  entityName: string;
  entityType: string;
  entityRole?: string;       // character role (Protagonist, etc.)
  pagerank: number;
  degreeCentrality: number;
  temporalPresence: number;  // presenceRatio from temporal positioning
}

export interface ImportanceResult {
  entityId: string;
  entityName: string;
  composite: number;
  factors: {
    pagerank: number;
    connections: number;
    temporal: number;
    typeWeight: number;
    semantic: number;
  };
}

/**
 * Compute 5-factor importance scores for a set of entities.
 */
export function computeImportance(
  inputs: ImportanceInput[]
): ImportanceResult[] {
  if (inputs.length === 0) return [];

  // Normalize PageRank to [0, 1]
  const maxPR = Math.max(0.0001, ...inputs.map((i) => i.pagerank));

  // Normalize degree centrality (already [0, 1] but may need rescaling)
  const maxDC = Math.max(0.0001, ...inputs.map((i) => i.degreeCentrality));

  return inputs.map((input) => {
    const prNorm = input.pagerank / maxPR;
    const dcNorm = input.degreeCentrality / maxDC;
    const temporal = Math.min(1, input.temporalPresence);

    // Type weight: try role first (more specific), then entity type
    const typeWeight = TYPE_WEIGHTS[input.entityRole ?? '']
      ?? TYPE_WEIGHTS[input.entityType]
      ?? 0.5;

    // Semantic centrality: placeholder 0.5 until embeddings are added
    const semantic = 0.5;

    const composite = (
      prNorm * 0.35 +
      dcNorm * 0.20 +
      temporal * 0.15 +
      typeWeight * 0.20 +
      semantic * 0.10
    );

    return {
      entityId: input.entityId,
      entityName: input.entityName,
      composite: Math.round(composite * 1000) / 1000,
      factors: {
        pagerank: Math.round(prNorm * 1000) / 1000,
        connections: Math.round(dcNorm * 1000) / 1000,
        temporal: Math.round(temporal * 1000) / 1000,
        typeWeight,
        semantic,
      },
    };
  });
}
