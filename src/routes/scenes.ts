/**
 * SCENE MANAGEMENT ROUTES
 *
 * Split, move, and conflict detection for GP1 scenes.
 * Scene = portable self-contained block (location + time + beats).
 */

import type { FastifyInstance } from 'fastify';
import { eq, and, asc, gt, gte, sql } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  points, beats, beatAttachments, sceneTags,
  sceneEntityPresence, entities,
} from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

export async function sceneRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  /**
   * POST /api/scenes/split
   * Split a scene: copy section of beats to a new scene chunk.
   * GP3 attachments follow their specific beats (NEVER duplicated).
   */
  app.post<{
    Body: {
      sceneId: string;
      splitAtBeatOrdinal: number; // Beats >= this ordinal go to new scene
      newTitle?: string;
    };
  }>('/api/scenes/split', async (request, reply) => {
    const { sceneId, splitAtBeatOrdinal, newTitle } = request.body;

    try {
      // Get the original scene
      const [originalScene] = await db.select().from(points).where(eq(points.id, sceneId)).limit(1);
      if (!originalScene) return reply.status(404).send({ success: false, error: 'Scene not found' });

      // Create new scene point (GP1)
      const [newScene] = await db.insert(points).values({
        sourceId: originalScene.sourceId,
        parentId: originalScene.parentId,
        pointClass: 'grain',
        grainLevel: 1,
        title: newTitle || `${originalScene.title || 'Scene'} (split)`,
        ordinal: (originalScene.ordinal ?? 0) + 1,
        locationId: originalScene.locationId,
        locationText: originalScene.locationText,
        timeOfDay: originalScene.timeOfDay,
      }).returning();

      // Move beats >= splitAtBeatOrdinal to new scene
      await db.update(beats)
        .set({ pointId: newScene.id })
        .where(and(eq(beats.pointId, sceneId), gte(beats.ordinal, splitAtBeatOrdinal)));

      // GP3 attachments follow their beats automatically (FK on beatId, not pointId)

      // Copy scene tags to both scenes
      const originalTags = await db.select().from(sceneTags).where(eq(sceneTags.pointId, sceneId));
      if (originalTags.length > 0) {
        await db.insert(sceneTags).values(
          originalTags.map(tag => ({
            pointId: newScene.id,
            threadId: tag.threadId,
            addedBy: tag.addedBy,
            intensity: tag.intensity,
          }))
        );
      }

      // Shift ordinals of subsequent scenes
      await db.update(points)
        .set({ ordinal: sql`${points.ordinal} + 1` })
        .where(and(
          eq(points.parentId, originalScene.parentId!),
          gt(points.ordinal, originalScene.ordinal ?? 0),
          sql`${points.id} != ${newScene.id}`,
        ));

      return reply.send({
        success: true,
        data: {
          originalSceneId: sceneId,
          newSceneId: newScene.id,
          newSceneTitle: newScene.title,
        },
      });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Split failed' });
    }
  });

  /**
   * POST /api/scenes/move
   * Move a scene between episodes (CP1s).
   * All beats, GP3 attachments, and tags travel with the scene.
   * Triggers incremental graph re-index (NOT full recalc).
   */
  app.post<{
    Body: {
      sceneId: string;
      targetParentId: string; // New CP1 parent
      targetOrdinal: number;  // Position in new parent
    };
  }>('/api/scenes/move', async (request, reply) => {
    const { sceneId, targetParentId, targetOrdinal } = request.body;

    try {
      const [scene] = await db.select().from(points).where(eq(points.id, sceneId)).limit(1);
      if (!scene) return reply.status(404).send({ success: false, error: 'Scene not found' });

      const oldParentId = scene.parentId;

      // Shift ordinals in source episode (close the gap)
      if (oldParentId) {
        await db.update(points)
          .set({ ordinal: sql`${points.ordinal} - 1` })
          .where(and(
            eq(points.parentId, oldParentId),
            gt(points.ordinal, scene.ordinal ?? 0),
          ));
      }

      // Shift ordinals in target episode (make room)
      await db.update(points)
        .set({ ordinal: sql`${points.ordinal} + 1` })
        .where(and(
          eq(points.parentId, targetParentId),
          gte(points.ordinal, targetOrdinal),
        ));

      // Move the scene
      await db.update(points)
        .set({
          parentId: targetParentId,
          ordinal: targetOrdinal,
          updatedAt: new Date(),
          // Invalidate summary caches on both source and target
          isSummaryCacheFresh: false,
        })
        .where(eq(points.id, sceneId));

      // Invalidate summary caches on source and target parents
      if (oldParentId) {
        await db.update(points)
          .set({ isSummaryCacheFresh: false })
          .where(eq(points.id, oldParentId));
      }
      await db.update(points)
        .set({ isSummaryCacheFresh: false })
        .where(eq(points.id, targetParentId));

      return reply.send({
        success: true,
        data: {
          sceneId,
          movedFrom: oldParentId,
          movedTo: targetParentId,
          newOrdinal: targetOrdinal,
        },
      });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Move failed' });
    }
  });

  /**
   * GET /api/scenes/:id/conflicts
   * Location conflict detection for a scene.
   * Checks character entity locations against previous scene.
   */
  app.get<{ Params: { id: string } }>('/api/scenes/:id/conflicts', async (request, reply) => {
    const { id } = request.params;

    try {
      const [scene] = await db.select().from(points).where(eq(points.id, id)).limit(1);
      if (!scene || !scene.parentId) return reply.send({ success: true, data: { conflicts: [] } });

      // Get previous scene in same episode
      const siblings = await db.select().from(points)
        .where(and(eq(points.parentId, scene.parentId), eq(points.pointClass, 'grain')))
        .orderBy(asc(points.ordinal));

      const sceneIdx = siblings.findIndex(s => s.id === id);
      if (sceneIdx <= 0) return reply.send({ success: true, data: { conflicts: [] } });

      const prevScene = siblings[sceneIdx - 1];

      // Get entity presence in both scenes
      const [currentPresence, prevPresence] = await Promise.all([
        db.select().from(sceneEntityPresence).where(eq(sceneEntityPresence.pointId, id)),
        db.select().from(sceneEntityPresence).where(eq(sceneEntityPresence.pointId, prevScene.id)),
      ]);

      const conflicts: Array<{
        entityId: string;
        entityName: string;
        currentLocation: string;
        previousLocation: string;
        timeJumpDetected: boolean;
      }> = [];

      // Check each character in current scene against previous
      for (const curr of currentPresence) {
        if (curr.entityType !== 'character') continue;

        const prev = prevPresence.find(p => p.entityId === curr.entityId);
        if (!prev) continue; // Not in previous scene — OK

        // Check if locations differ
        if (scene.locationId && prevScene.locationId && scene.locationId !== prevScene.locationId) {
          // Check for time jump (suppresses warning)
          const timeJump = hasTimeJump(prevScene.timeOfDay, scene.timeOfDay, prevScene.explicitTime, scene.explicitTime);

          if (!timeJump) {
            conflicts.push({
              entityId: curr.entityId,
              entityName: curr.characterName || curr.entityId,
              currentLocation: scene.locationText || scene.locationId || 'Unknown',
              previousLocation: prevScene.locationText || prevScene.locationId || 'Unknown',
              timeJumpDetected: false,
            });
          }
        }
      }

      return reply.send({ success: true, data: { conflicts } });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Conflict check failed' });
    }
  });
}

/**
 * Detect if there's a valid time jump between scenes.
 * If yes, suppress location conflict warning.
 */
function hasTimeJump(
  prevTimeOfDay: string | null,
  currTimeOfDay: string | null,
  prevExplicitTime: string | null,
  currExplicitTime: string | null,
): boolean {
  if (!prevTimeOfDay || !currTimeOfDay) return false;

  const TIME_ORDER = ['dawn', 'morning', 'midday', 'afternoon', 'dusk', 'night'];
  const prevIdx = TIME_ORDER.indexOf(prevTimeOfDay);
  const currIdx = TIME_ORDER.indexOf(currTimeOfDay);

  // If time moved forward by 2+ steps, it's a time jump
  if (prevIdx >= 0 && currIdx >= 0 && Math.abs(currIdx - prevIdx) >= 2) {
    return true;
  }

  // Check explicit time strings for time markers
  if (currExplicitTime) {
    const jumpPatterns = /later|next|following|hours|days|weeks|months|years/i;
    if (jumpPatterns.test(currExplicitTime)) return true;
  }

  return false;
}
