/**
 * NARRATIVE GRAPH — Type Definitions
 *
 * Graph node/edge types for the hybrid PG + graph layer.
 * Starts as computed view over PostgreSQL (adjacency lists + recursive CTEs).
 */

// ============================================================
// GRAPH EDGE TYPES
// ============================================================

/**
 * All graph edge types from the spec.
 * APPEARS_IN replaces CO_OCCUR (co-occurrence derived via traversal).
 */
export type GraphEdgeType =
  | 'APPEARS_IN'   // entity → scene
  | 'RELATION'     // relationship between entities
  | 'CONFLICT'     // entities in opposition
  | 'KINSHIP'      // family/group bonds
  | 'DIALOGUE'     // who speaks to whom (per scene)
  | 'POSSESSION'   // entity owns/holds entity (temporal)
  | 'THREAD';      // scene progresses thread arc

export type EdgeSentiment = 'positive' | 'negative' | 'neutral';

/**
 * Edge metadata attached to every graph edge.
 */
export interface GraphEdgeMetadata {
  /** Scene index where this edge occurs */
  sceneIndex?: number;
  /** Strength of connection (0–1) */
  intensity: number;
  /** Emotional valence */
  sentiment: EdgeSentiment;
  /** The beat that created this edge (single ref, not array) */
  source_beat_id: string;
}

// ============================================================
// GRAPH NODES
// ============================================================

export interface GraphNode {
  /** Entity ID (mirrors entity store) */
  entity_id: string;
  /** Entity type */
  type: string;
  /** Display name */
  name: string;
  /** Additional metadata from entity store */
  metadata: Record<string, unknown>;
}

// ============================================================
// TENSION SCORING
// ============================================================

/**
 * Tension scoring uses 5 weighted signals, normalized against
 * total beat count to prevent long-scene bias.
 */
export interface TensionSignals {
  /** RELATION edges with negative sentiment (BETRAY, FEAR, etc.) */
  explicit_conflict: number;
  /** High frequency of DIALOGUE beats between two entities */
  dialogue_density: number;
  /** Entities that keep appearing in the same scenes */
  co_occurrence_density: number;
  /** STATE beats (DOUBT, FEAR, DECIDE, RESOLVE) */
  state_accumulation: number;
  /** Both positive and negative edges in same scene */
  contrast: number;
}

export interface TensionScore {
  /** Computed tension score (0–1) */
  score: number;
  /** Individual signal values */
  signals: TensionSignals;
  /** Total beats in the scene (used for normalization) */
  total_beats: number;
  /** Scene/point ID this score applies to */
  point_id: string;
}

/** Default weights for tension signals */
export const TENSION_WEIGHTS: Record<keyof TensionSignals, number> = {
  explicit_conflict: 0.35,
  dialogue_density: 0.20,
  co_occurrence_density: 0.15,
  state_accumulation: 0.20,
  contrast: 0.10,
};

/**
 * Compute normalized tension score for a scene.
 */
export function computeTensionScore(
  signals: TensionSignals,
  totalBeats: number,
  weights: Record<keyof TensionSignals, number> = TENSION_WEIGHTS,
): number {
  if (totalBeats === 0) return 0;

  const weightedSum =
    signals.explicit_conflict * weights.explicit_conflict +
    signals.dialogue_density * weights.dialogue_density +
    signals.co_occurrence_density * weights.co_occurrence_density +
    signals.state_accumulation * weights.state_accumulation +
    signals.contrast * weights.contrast;

  // Normalize against total beat count
  return Math.min(1, weightedSum / totalBeats);
}

// ============================================================
// LOCATION CONFLICT DETECTION
// ============================================================

export interface LocationConflict {
  /** Entity that has the conflict */
  entity_id: string;
  entity_name: string;
  /** Scene where the conflict was detected */
  scene_id: string;
  /** Location in current scene */
  current_location_id: string;
  current_location_name: string;
  /** Location in previous scene */
  previous_location_id: string;
  previous_location_name: string;
  /** Previous scene ID */
  previous_scene_id: string;
  /** Whether a valid time jump was detected (suppresses warning) */
  time_jump_detected: boolean;
  /** Severity: 'soft' = yellow flag (always soft per spec) */
  severity: 'soft';
}
