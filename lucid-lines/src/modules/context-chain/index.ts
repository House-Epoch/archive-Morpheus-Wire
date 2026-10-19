/**
 * CONTEXT CHAIN — Assembler + Cache
 *
 * Assembles the full ancestor chain for LLM calls:
 * Series > Season > Episode > Scene > Beat + Entity Profiles
 *
 * Tiered invalidation:
 * - GP1 + CP1: regen IMMEDIATELY on change
 * - CP2 + CP3: flag stale, only regen on next LLM call
 *
 * Style anchoring: last 3-5 user-written beats as tone match.
 */

import { eq, and, asc, desc, inArray } from 'drizzle-orm';
import { db } from '../../db/index.js';
import {
  points, beats, entities, entitySubEntries,
  sceneEntityPresence, contextChainCache, sceneTags,
  narrativeThreads, characterStates,
} from '../../db/schema.js';
import type {
  ContextChainPayload, EntityProfileContext, EntityScope,
  CacheScopeLevel, SceneContext, BeatContext,
} from '../../types/v2/context-chain.js';

// ============================================================
// CHAIN ASSEMBLY
// ============================================================

/**
 * Assemble the full context chain for a target beat or scene.
 */
export async function assembleContextChain(
  targetPointId: string,
  targetBeatId?: string,
): Promise<ContextChainPayload> {
  // Walk up the hierarchy to collect ancestor summaries
  const ancestors = await getAncestorChain(targetPointId);

  let seriesSummary: string | null = null;
  let seasonSummary: string | null = null;
  let episodeOutline: string | null = null;
  let sceneContext: SceneContext | null = null;
  let targetBeat: BeatContext | null = null;

  for (const ancestor of ancestors) {
    if (ancestor.pointClass === 'coarse') {
      switch (ancestor.coarseLevel) {
        case 3: seriesSummary = ancestor.cachedSummary || ancestor.summary; break;
        case 2: seasonSummary = ancestor.cachedSummary || ancestor.summary; break;
        case 1: episodeOutline = ancestor.cachedSummary || ancestor.summary; break;
      }
    } else if (ancestor.pointClass === 'grain' && ancestor.grainLevel === 1) {
      // This is the scene (GP1)
      const tags = await db.select({ name: narrativeThreads.name })
        .from(sceneTags)
        .innerJoin(narrativeThreads, eq(sceneTags.threadId, narrativeThreads.id))
        .where(eq(sceneTags.pointId, ancestor.id));

      const sceneBeats = await db.select()
        .from(beats)
        .where(eq(beats.pointId, ancestor.id))
        .orderBy(asc(beats.ordinal));

      sceneContext = {
        scene_id: ancestor.id,
        location: ancestor.locationText || null,
        time_of_day: ancestor.timeOfDay || null,
        explicit_time: ancestor.explicitTime || null,
        beat_summaries: sceneBeats.map(b => b.shorthandLine || `${b.itemText} ${b.verbCanonical}`).filter(Boolean),
        thread_tags: tags.map(t => t.name),
      };
    }
  }

  // Get target beat if specified
  if (targetBeatId) {
    const [beat] = await db.select().from(beats).where(eq(beats.id, targetBeatId)).limit(1);
    if (beat) {
      targetBeat = {
        beat_id: beat.id,
        beat_type: beat.beatType,
        shorthand_line: beat.shorthandLine,
        prose_span: beat.proseSpan,
      };
    }
  }

  // Gather entity profiles (scoped)
  const entityProfiles = await gatherEntityProfiles(targetPointId, targetBeatId);

  // Style anchor: last 3-5 user-written beats
  const styleAnchor = await getStyleAnchor(targetPointId);

  return {
    series_summary: seriesSummary,
    season_summary: seasonSummary,
    episode_outline: episodeOutline,
    scene_context: sceneContext,
    target_beat: targetBeat,
    entities: entityProfiles,
    style_anchor: styleAnchor,
  };
}

// ============================================================
// ANCESTOR CHAIN
// ============================================================

async function getAncestorChain(pointId: string): Promise<any[]> {
  const ancestors: any[] = [];
  let currentId: string | null = pointId;

  while (currentId) {
    const [point] = await db.select().from(points).where(eq(points.id, currentId)).limit(1);
    if (!point) break;
    ancestors.unshift(point); // Prepend (root first)
    currentId = point.parentId;
  }

  return ancestors;
}

// ============================================================
// ENTITY PROFILE SCOPING
// ============================================================

async function gatherEntityProfiles(
  scenePointId: string,
  targetBeatId?: string,
): Promise<EntityProfileContext[]> {
  const profiles: EntityProfileContext[] = [];

  // Get all entities in this scene
  const presence = await db.select()
    .from(sceneEntityPresence)
    .where(eq(sceneEntityPresence.pointId, scenePointId));

  // Determine immediate entities (subject + object of target beat)
  const immediateIds = new Set<string>();
  if (targetBeatId) {
    const [beat] = await db.select().from(beats).where(eq(beats.id, targetBeatId)).limit(1);
    if (beat) {
      if (beat.itemEntityId) immediateIds.add(beat.itemEntityId);
      if (beat.objectEntityId) immediateIds.add(beat.objectEntityId);
    }
  }

  for (const p of presence) {
    const scope: EntityScope = immediateIds.has(p.entityId) ? 'immediate' : 'scene';
    const profile = await buildEntityProfile(p.entityId, scope, scenePointId);
    if (profile) profiles.push(profile);
  }

  return profiles;
}

async function buildEntityProfile(
  entityId: string,
  scope: EntityScope,
  scenePointId: string,
): Promise<EntityProfileContext | null> {
  const [entity] = await db.select().from(entities).where(eq(entities.id, entityId)).limit(1);
  if (!entity) return null;

  const profile: EntityProfileContext = {
    entity_id: entity.id,
    name: entity.name,
    entity_type: entity.entityType,
    scope,
  };

  if (scope === 'immediate') {
    // Full personality + vocal + active states
    const subEntries = await db.select()
      .from(entitySubEntries)
      .where(and(
        eq(entitySubEntries.entityId, entityId),
        inArray(entitySubEntries.fieldCategory, ['personality', 'voice', 'vocal']),
      ));

    profile.personality = subEntries.find(s => s.fieldCategory === 'personality')?.value || undefined;
    profile.vocal = subEntries.find(
      s => s.fieldCategory === 'voice' || s.fieldCategory === 'vocal',
    )?.value || undefined;

    // Active states at this scene
    const states = await db.select()
      .from(characterStates)
      .where(eq(characterStates.entityId, entityId));
    profile.active_states = states
      .filter(s => !s.resolutionBeatId) // Active = no resolution
      .map(s => `${s.stateType}: ${s.stateValue}`);

  } else if (scope === 'scene') {
    // Name + 1-line summary
    profile.summary = entity.description || undefined;
  }
  // 'mentioned' scope: name only (already set)

  return profile;
}

// ============================================================
// STYLE ANCHOR
// ============================================================

async function getStyleAnchor(scenePointId: string): Promise<string[]> {
  const recentBeats = await db.select()
    .from(beats)
    .where(and(
      eq(beats.pointId, scenePointId),
      eq(beats.beatOrigin, 'user'),
      eq(beats.isConfirmed, true),
    ))
    .orderBy(desc(beats.ordinal))
    .limit(5);

  return recentBeats
    .reverse()
    .map(b => b.proseSpan || b.shorthandLine || '')
    .filter(Boolean);
}

// ============================================================
// CACHE INVALIDATION
// ============================================================

/**
 * Invalidate context chain cache on beat change.
 * Tiered: GP1+CP1 immediate, CP2+CP3 deferred.
 */
export async function invalidateOnBeatChange(beatId: string): Promise<void> {
  const [beat] = await db.select().from(beats).where(eq(beats.id, beatId)).limit(1);
  if (!beat) return;

  // Get the scene (GP1) and walk up
  const ancestors = await getAncestorChain(beat.pointId);

  for (const ancestor of ancestors) {
    if (ancestor.pointClass === 'grain' || (ancestor.pointClass === 'coarse' && ancestor.coarseLevel === 1)) {
      // IMMEDIATE: invalidate GP1 + CP1
      await db.update(points).set({ isSummaryCacheFresh: false }).where(eq(points.id, ancestor.id));
    } else {
      // DEFERRED: flag CP2 + CP3 as stale
      await db.update(contextChainCache)
        .set({ isFresh: false, isStaleSince: new Date() })
        .where(eq(contextChainCache.scopePointId, ancestor.id));
    }
  }
}
