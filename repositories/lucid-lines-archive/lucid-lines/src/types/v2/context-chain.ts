/**
 * CONTEXT CHAIN — Type Definitions
 *
 * The context chain feeds every LLM call with the full ancestor hierarchy:
 * Series > Season > Episode > Scene > Beat + Entity Profiles
 */

// ============================================================
// CONTEXT PAYLOAD
// ============================================================

/**
 * Full context chain payload assembled for an LLM call.
 */
export interface ContextChainPayload {
  /** CP3 Series summary */
  series_summary: string | null;
  /** CP2 Season summary */
  season_summary: string | null;
  /** CP1 Episode outline */
  episode_outline: string | null;
  /** GP1 Scene context (location, time, beat summaries) */
  scene_context: SceneContext | null;
  /** GP2 Target beat shorthand */
  target_beat: BeatContext | null;
  /** Related entity profiles (scoped by proximity) */
  entities: EntityProfileContext[];
  /** Style anchor: last 3-5 user-written beats for tone matching */
  style_anchor: string[];
}

export interface SceneContext {
  scene_id: string;
  location: string | null;
  time_of_day: string | null;
  explicit_time: string | null;
  beat_summaries: string[];
  thread_tags: string[];
}

export interface BeatContext {
  beat_id: string;
  beat_type: string;
  shorthand_line: string | null;
  prose_span: string | null;
}

// ============================================================
// ENTITY PROFILE SCOPING
// ============================================================

/**
 * Entity profile scoped for context chain inclusion.
 * Scope determines how much detail is included.
 */
export interface EntityProfileContext {
  entity_id: string;
  name: string;
  entity_type: string;
  /** Scoping level determines included fields */
  scope: EntityScope;
  /** Personality + vocal (immediate entities only) */
  personality?: string;
  vocal?: string;
  /** 1-line summary (scene entities) */
  summary?: string;
  /** Relationship to immediate entities (scene entities) */
  relationship_to_focus?: string;
  /** Active character states at this scene (immediate entities) */
  active_states?: string[];
}

/**
 * Entity scoping levels for context chain.
 *
 * IMMEDIATE: subject + object of this beat
 *   → personality, vocal, CP1-scoped events, active states
 *
 * SCENE: others appearing in this scene
 *   → name + 1-line summary + relationship to immediate
 *
 * MENTIONED: referenced but not present
 *   → name only
 */
export type EntityScope = 'immediate' | 'scene' | 'mentioned';

// ============================================================
// CACHE
// ============================================================

export type CacheScopeLevel = 'gp1' | 'cp1' | 'cp2' | 'cp3';

export interface CacheEntry {
  scope_level: CacheScopeLevel;
  scope_point_id: string;
  entity_id?: string;
  payload: ContextChainPayload | string;
  is_fresh: boolean;
  is_stale_since: Date | null;
  token_count: number;
  generated_at: Date;
}

/**
 * Tiered invalidation rules:
 * - GP1 + CP1: regen IMMEDIATELY on change
 * - CP2 + CP3: flag stale, only regen on next LLM call
 */
export type InvalidationTier = 'immediate' | 'deferred';

export const SCOPE_INVALIDATION_TIER: Record<CacheScopeLevel, InvalidationTier> = {
  gp1: 'immediate',
  cp1: 'immediate',
  cp2: 'deferred',
  cp3: 'deferred',
};
