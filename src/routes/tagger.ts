/**
 * TAGGER API ROUTES
 *
 * Endpoints for the auto-tagger and pending review queue.
 * The tagger runs on the server (can be moved client-side later).
 */

import type { FastifyInstance } from 'fastify';
import { eq, and, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  entities,
  entityAliases,
  pendingIRRecords,
  beats,
} from '../db/schema.js';
import { taggerIgnoreList } from '../db/schema-v2.js';
import { authenticate } from '../middleware/auth.js';
import { AutoTagger, type EntityEntry } from '../modules/tagger/index.js';
import { compile, createInMemoryEntityStore } from '../modules/compiler/index.js';

export async function taggerRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  /**
   * POST /api/tagger/analyze
   *
   * Analyze a prose chunk and return IR records.
   * This is the main tagger endpoint called by the Script View editor.
   */
  app.post<{
    Body: {
      projectId: string;
      sceneId: string;
      text: string;
      offset?: number;
      currentLocationId?: string;
      dirtyRegion?: { start: number; end: number };
    };
  }>('/api/tagger/analyze', async (request, reply) => {
    const { projectId, sceneId, text, offset = 0, currentLocationId, dirtyRegion } = request.body;

    if (!text || !projectId) {
      return reply.status(400).send({
        success: false,
        error: 'Missing required fields: projectId, text',
      });
    }

    try {
      // Load entities for this project
      const entityEntries = await loadProjectEntities(projectId);

      // Create tagger instance
      const tagger = new AutoTagger(entityEntries, sceneId, currentLocationId ?? null);

      // When a dirty region is provided, only analyze the text within that range.
      // This avoids re-tagging confirmed beats outside the edited region.
      const analyzeText = dirtyRegion
        ? text.slice(dirtyRegion.start, dirtyRegion.end)
        : text;
      const analyzeOffset = dirtyRegion ? offset + dirtyRegion.start : offset;

      // Run analysis
      const result = tagger.analyze(analyzeText, analyzeOffset);

      // Optionally compile the results
      const entityStore = createInMemoryEntityStore(
        entityEntries.map(e => ({ id: e.id, type: e.type, name: e.name }))
      );
      const compilerResult = compile(result.records, entityStore);

      return reply.send({
        success: true,
        data: {
          ir_records: result.records,
          scene_boundaries: result.scene_boundaries,
          processing_time_ms: result.processing_time_ms,
          compiler: {
            committed_count: compilerResult.routing.committed.length,
            pending_count: compilerResult.routing.pending.length,
            queued_count: compilerResult.routing.queued.length,
            lexer_errors: compilerResult.lexer_errors,
            parser_rejections: compilerResult.parser_rejections,
          },
        },
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Tagger analysis failed';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * POST /api/tagger/confirm
   *
   * User confirms or rejects a pending beat.
   */
  app.post<{
    Body: {
      pendingId: string;
      action: 'confirm' | 'reject' | 'reassign';
      entityId?: string; // For reassign action
    };
  }>('/api/tagger/confirm', async (request, reply) => {
    const { pendingId, action, entityId } = request.body;

    try {
      const [pending] = await db
        .select()
        .from(pendingIRRecords)
        .where(eq(pendingIRRecords.id, pendingId))
        .limit(1);

      if (!pending) {
        return reply.status(404).send({ success: false, error: 'Pending record not found' });
      }

      if (action === 'confirm') {
        // Mark as reviewed and create a beat from the IR
        await db
          .update(pendingIRRecords)
          .set({ isReviewed: true })
          .where(eq(pendingIRRecords.id, pendingId));

        // Create beat from IR payload
        const ir = pending.irPayload as any;
        await db.insert(beats).values({
          pointId: pending.pointId,
          ordinal: ir.sequence || 0,
          beatType: ir.type || 'action',
          itemEntityId: ir.item?.entity_id || null,
          itemText: ir.item?.name || 'Unknown',
          verbCanonical: ir.verb_hint,
          verbOriginal: ir.verb_original,
          objectEntityId: ir.object?.entity_id || null,
          objectText: ir.object?.text || null,
          proseSpan: ir.raw_text,
          proseOffsetStart: ir.prose_span?.start,
          proseOffsetEnd: ir.prose_span?.end,
          confidence: pending.confidence,
          confidenceTier: pending.confidenceTier,
          isConfirmed: true,
          beatOrigin: 'user',
        });

        return reply.send({ success: true, data: { action: 'confirmed' } });
      }

      if (action === 'reject') {
        await db
          .update(pendingIRRecords)
          .set({ isReviewed: true, isStale: true })
          .where(eq(pendingIRRecords.id, pendingId));

        return reply.send({ success: true, data: { action: 'rejected' } });
      }

      if (action === 'reassign' && entityId) {
        // Reassign the entity and confirm
        await db
          .update(pendingIRRecords)
          .set({ isReviewed: true })
          .where(eq(pendingIRRecords.id, pendingId));

        const ir = pending.irPayload as any;
        await db.insert(beats).values({
          pointId: pending.pointId,
          ordinal: ir.sequence || 0,
          beatType: ir.type || 'action',
          itemEntityId: entityId,
          itemText: ir.item?.name || 'Unknown',
          verbCanonical: ir.verb_hint,
          verbOriginal: ir.verb_original,
          objectEntityId: ir.object?.entity_id || null,
          objectText: ir.object?.text || null,
          proseSpan: ir.raw_text,
          proseOffsetStart: ir.prose_span?.start,
          proseOffsetEnd: ir.prose_span?.end,
          confidence: 1.0,
          confidenceTier: 'high',
          isConfirmed: true,
          beatOrigin: 'user',
        });

        return reply.send({ success: true, data: { action: 'reassigned', entityId } });
      }

      return reply.status(400).send({ success: false, error: 'Invalid action' });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Confirmation failed';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * GET /api/tagger/pending/:sourceId
   *
   * List pending review queue for a source.
   */
  app.get<{
    Params: { sourceId: string };
  }>('/api/tagger/pending/:sourceId', async (request, reply) => {
    const { sourceId } = request.params;

    try {
      const pending = await db
        .select()
        .from(pendingIRRecords)
        .where(
          and(
            eq(pendingIRRecords.isStale, false),
            eq(pendingIRRecords.isReviewed, false),
          )
        )
        .orderBy(pendingIRRecords.createdAt);

      return reply.send({ success: true, data: pending });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to fetch pending records';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * DELETE /api/tagger/pending/:id
   *
   * Dismiss a stale pending record.
   */
  app.delete<{
    Params: { id: string };
  }>('/api/tagger/pending/:id', async (request, reply) => {
    const { id } = request.params;

    try {
      await db
        .update(pendingIRRecords)
        .set({ isStale: true })
        .where(eq(pendingIRRecords.id, id));

      return reply.send({ success: true });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to dismiss pending record';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  // ============================================================
  // TAGGER IGNORE LIST
  // ============================================================

  /**
   * GET /api/tagger/ignore/:pointId
   *
   * Get all ignored words for a scene (GP1 point).
   */
  app.get<{
    Params: { pointId: string };
  }>('/api/tagger/ignore/:pointId', async (request, reply) => {
    const { pointId } = request.params;
    try {
      const items = await db
        .select()
        .from(taggerIgnoreList)
        .where(eq(taggerIgnoreList.pointId, pointId));
      return reply.send({ success: true, data: items });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to fetch ignore list';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * POST /api/tagger/ignore
   *
   * Add a word to the scene-level ignore list.
   * The tagger will stop flagging this word in this scene.
   */
  app.post<{
    Body: { pointId: string; ignoredText: string };
  }>('/api/tagger/ignore', async (request, reply) => {
    const { pointId, ignoredText } = request.body;
    if (!pointId || !ignoredText?.trim()) {
      return reply.status(400).send({ success: false, error: 'pointId and ignoredText required' });
    }
    try {
      const [item] = await db
        .insert(taggerIgnoreList)
        .values({ pointId, ignoredText: ignoredText.trim().toLowerCase() })
        .onConflictDoNothing()
        .returning();
      return reply.status(201).send({ success: true, data: item || { pointId, ignoredText } });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to add to ignore list';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * DELETE /api/tagger/ignore/:id
   *
   * Remove a word from the ignore list.
   */
  app.delete<{
    Params: { id: string };
  }>('/api/tagger/ignore/:id', async (request, reply) => {
    const { id } = request.params;
    try {
      await db.delete(taggerIgnoreList).where(eq(taggerIgnoreList.id, id));
      return reply.send({ success: true });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to remove from ignore list';
      return reply.status(500).send({ success: false, error: message });
    }
  });
}

// ============================================================
// HELPERS
// ============================================================

/**
 * Load all entities for a project, including aliases.
 */
async function loadProjectEntities(projectId: string): Promise<EntityEntry[]> {
  const projectEntities = await db
    .select({
      id: entities.id,
      name: entities.name,
      type: entities.entityType,
    })
    .from(entities)
    .where(eq(entities.projectId, projectId));

  // Load aliases for all entities
  const entityIds = projectEntities.map(e => e.id);
  const aliases = entityIds.length > 0
    ? await db
        .select()
        .from(entityAliases)
        .where(inArray(entityAliases.entityId, entityIds))
    : [];

  // Group aliases by entity
  const aliasesByEntity = new Map<string, string[]>();
  for (const alias of aliases) {
    if (!aliasesByEntity.has(alias.entityId)) {
      aliasesByEntity.set(alias.entityId, []);
    }
    aliasesByEntity.get(alias.entityId)!.push(alias.aliasName);
  }

  return projectEntities.map(e => ({
    id: e.id,
    name: e.name,
    type: e.type,
    aliases: aliasesByEntity.get(e.id) || [],
  }));
}
