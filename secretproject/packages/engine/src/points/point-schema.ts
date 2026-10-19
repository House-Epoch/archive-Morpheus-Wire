/**
 * Point Hierarchy Schema — CLR-003, CLR-013, CLR-014
 *
 * Scope-dependent point hierarchy with parental top-down context inheritance.
 * Scope set at project creation: Series | Film | Book | Comic
 *
 * Series:  Series > Season > Episode > Scene > Beat
 * Film:    Film > Act > Scene > Beat
 * Book:    Book > Chapter > Section > Beat
 * Comic:   Volume > Issue > Page > Panel
 */
import { z } from 'zod';

export const ProjectScope = z.enum(['series', 'film', 'book', 'comic']);
export type ProjectScope = z.infer<typeof ProjectScope>;

export const PointTier = z.enum([
  // Series scope
  'series', 'season', 'episode', 'scene', 'beat',
  // Film scope
  'film', 'act',
  // Book scope
  'book', 'chapter', 'section',
  // Comic scope (CLR-014)
  'volume', 'issue', 'page', 'panel',
]);
export type PointTier = z.infer<typeof PointTier>;

export const PointSchema = z.object({
  id: z.string(),
  project_id: z.string(),
  parent_id: z.string().nullable(),
  tier: PointTier,
  point_type: z.string().nullable(),
  idx: z.number(),
  title: z.string(),
  content_dialogue: z.string().nullable(),
  content_visual: z.string().nullable(),
  content_action: z.string().nullable(),
  content_state: z.string().nullable(),
  narrative_thread_id: z.string().nullable(),
  tension_score: z.number().nullable(),
  signaled: z.boolean(),
  created_at: z.string().nullable(),
  updated_at: z.string().nullable(),
});
export type Point = z.infer<typeof PointSchema>;

/** Maps scope → ordered tiers from top to grain */
export const SCOPE_TIERS: Record<ProjectScope, PointTier[]> = {
  series: ['series', 'season', 'episode', 'scene', 'beat'],
  film:   ['film', 'act', 'scene', 'beat'],
  book:   ['book', 'chapter', 'section', 'beat'],
  comic:  ['volume', 'issue', 'page', 'panel'],
};

/** Get the grain-level tier for a scope (always the last tier) */
export function getGrainTier(scope: ProjectScope): PointTier {
  const tiers = SCOPE_TIERS[scope];
  return tiers[tiers.length - 1];
}

/** Get children tier for a given parent tier within a scope */
export function getChildTier(scope: ProjectScope, parentTier: PointTier): PointTier | null {
  const tiers = SCOPE_TIERS[scope];
  const idx = tiers.indexOf(parentTier);
  if (idx < 0 || idx >= tiers.length - 1) return null;
  return tiers[idx + 1];
}

/** Get parent tier for a given tier within a scope */
export function getParentTier(scope: ProjectScope, tier: PointTier): PointTier | null {
  const tiers = SCOPE_TIERS[scope];
  const idx = tiers.indexOf(tier);
  if (idx <= 0) return null;
  return tiers[idx - 1];
}

/** Check if a tier is grain-level (always editable) */
export function isGrainTier(scope: ProjectScope, tier: PointTier): boolean {
  return tier === getGrainTier(scope);
}
