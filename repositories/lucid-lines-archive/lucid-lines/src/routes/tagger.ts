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
  points,
  sources,
} from '../db/schema.js';
import { taggerIgnoreList } from '../db/schema-v2.js';
import { authenticate } from '../middleware/auth.js';
import { AutoTagger, type EntityEntry } from '../modules/tagger/index.js';
import { compile, createInMemoryEntityStore, type CompilerResult } from '../modules/compiler/index.js';
import { hashProse } from '../modules/compiler/confidence-router.js';
import { formatBeatLine, formatEntityRef, type BeatType } from '../types/v2/beats.js';

type BeatInsert = typeof beats.$inferInsert;
type PendingIRInsert = typeof pendingIRRecords.$inferInsert;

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
      projectId?: string;
      sceneId: string;
      text: string;
      offset?: number;
      currentLocationId?: string;
      dirtyRegion?: { start: number; end: number };
    };
  }>('/api/tagger/analyze', async (request, reply) => {
    const { projectId, sceneId, text, offset = 0, currentLocationId, dirtyRegion } = request.body;

    if (!text || !sceneId) {
      return reply.status(400).send({
        success: false,
        error: 'Missing required fields: sceneId, text',
      });
    }

    try {
      const resolvedProjectId = await resolveProjectId(projectId, sceneId);
      if (!resolvedProjectId) {
        return reply.status(400).send({
          success: false,
          error: 'Unable to resolve project for tagger analysis',
        });
      }

      // Load entities for this project
      const entityEntries = await loadProjectEntities(resolvedProjectId);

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
      const persistence = dirtyRegion
        ? {
            skipped: true,
            reason: 'partial_analysis',
            committed_count: 0,
            pending_count: 0,
            queued_count: 0,
          }
        : await persistCompilerResult(sceneId, compilerResult, result.records);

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
            persistence,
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

        const beatValues = await buildBeatValuesFromPending(pending);
        await db.insert(beats).values(beatValues);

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

        const beatValues = await buildBeatValuesFromPending(pending, {
          itemEntityId: entityId,
          confidence: 1.0,
          confidenceTier: 'high',
        });
        await db.insert(beats).values(beatValues);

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

async function resolveProjectId(projectId: string | undefined, sceneId: string): Promise<string | null> {
  const trimmed = projectId?.trim();
  if (trimmed) return trimmed;

  const [row] = await db
    .select({ projectId: sources.projectId })
    .from(points)
    .innerJoin(sources, eq(points.sourceId, sources.id))
    .where(eq(points.id, sceneId))
    .limit(1);

  return row?.projectId ?? null;
}

async function persistCompilerResult(
  sceneId: string,
  compilerResult: CompilerResult,
  irRecords: Array<Record<string, any>>,
): Promise<{
  skipped: boolean;
  reason?: string;
  committed_count: number;
  pending_count: number;
  queued_count: number;
}> {
  if (!(await isScenePoint(sceneId))) {
    return {
      skipped: true,
      reason: 'non_scene_scope',
      committed_count: 0,
      pending_count: 0,
      queued_count: 0,
    };
  }

  const irByBeatId = new Map<string, Record<string, any>>();
  for (const ir of irRecords) {
    if (ir?.beat_id) {
      irByBeatId.set(ir.beat_id, ir);
    }
  }

  await db.transaction(async (tx) => {
    await tx
      .delete(beats)
      .where(and(eq(beats.pointId, sceneId), eq(beats.beatOrigin, 'tagger')));

    await tx
      .delete(pendingIRRecords)
      .where(and(eq(pendingIRRecords.pointId, sceneId), eq(pendingIRRecords.isReviewed, false)));

    const committedRows: BeatInsert[] = compilerResult.routing.committed.map(({ beat }) => ({
      pointId: sceneId,
      ordinal: beat.ordinal,
      beatType: beat.beat_type,
      itemEntityId: beat.item_entity_id,
      itemText: beat.item_text,
      verbCanonical: beat.verb_canonical,
      verbOriginal: beat.verb_original,
      objectEntityId: beat.object_entity_id,
      objectText: beat.object_text,
      proseSpan: beat.prose_span,
      proseOffsetStart: beat.prose_offset_start,
      proseOffsetEnd: beat.prose_offset_end,
      confidence: beat.confidence,
      confidenceTier: 'high',
      shorthandLine: beat.shorthand_line,
      isConfirmed: true,
      beatOrigin: 'tagger',
      isAttempted: beat.is_attempted,
    }));

    if (committedRows.length > 0) {
      await tx.insert(beats).values(committedRows);
    }

    const pendingRows: PendingIRInsert[] = compilerResult.routing.pending
      .map(({ beat }): PendingIRInsert | null => {
        const ir = irByBeatId.get(beat.beat_id);
        if (!ir) return null;
        return {
          pointId: sceneId,
          irPayload: {
            ...ir,
            compiled_beat: beat,
          },
          confidence: beat.confidence,
          confidenceTier: 'low' as const,
          proseHash: hashProse(beat.prose_span),
        };
      })
      .filter((row): row is PendingIRInsert => row !== null);

    if (pendingRows.length > 0) {
      await tx.insert(pendingIRRecords).values(pendingRows);
    }

    const queuedRows: PendingIRInsert[] = compilerResult.routing.queued.map(({ ir, prose_hash }) => ({
      pointId: sceneId,
      irPayload: ir,
      confidence: ir.item?.confidence ?? 0,
      confidenceTier: 'unknown' as const,
      proseHash: prose_hash,
    }));

    if (queuedRows.length > 0) {
      await tx.insert(pendingIRRecords).values(queuedRows);
    }
  });

  return {
    skipped: false,
    committed_count: compilerResult.routing.committed.length,
    pending_count: compilerResult.routing.pending.length,
    queued_count: compilerResult.routing.queued.length,
  };
}

async function isScenePoint(pointId: string): Promise<boolean> {
  const [point] = await db
    .select({
      pointClass: points.pointClass,
      grainLevel: points.grainLevel,
    })
    .from(points)
    .where(eq(points.id, pointId))
    .limit(1);

  return point?.pointClass === 'grain' && point?.grainLevel === 1;
}

async function buildBeatValuesFromPending(
  pending: typeof pendingIRRecords.$inferSelect,
  overrides: Partial<{
    itemEntityId: string | null;
    confidence: number;
    confidenceTier: 'high' | 'low' | 'unknown';
  }> = {},
) {
  const ir = pending.irPayload as Record<string, any>;
  const compiled = ir.compiled_beat as Record<string, any> | undefined;

  const beatType = (compiled?.beat_type ?? ir.type ?? 'action') as BeatType;
  const itemEntityId = overrides.itemEntityId ?? compiled?.item_entity_id ?? ir.item?.entity_id ?? null;
  const itemText = compiled?.item_text ?? ir.item?.name ?? 'Unknown';
  const verbCanonical = compiled?.verb_canonical ?? ir.verb_hint ?? null;
  const verbOriginal = compiled?.verb_original ?? ir.verb_original ?? null;
  const objectEntityId = compiled?.object_entity_id ?? ir.object?.entity_id ?? null;
  const objectText = compiled?.object_text ?? ir.object?.text ?? null;
  const isAttempted = Boolean(compiled?.is_attempted ?? ir.attempted ?? false);

  return {
    pointId: pending.pointId,
    ordinal: compiled?.ordinal ?? ir.sequence ?? 0,
    beatType,
    itemEntityId,
    itemText,
    verbCanonical,
    verbOriginal,
    objectEntityId,
    objectText,
    proseSpan: compiled?.prose_span ?? ir.raw_text ?? null,
    proseOffsetStart: compiled?.prose_offset_start ?? ir.prose_span?.start ?? null,
    proseOffsetEnd: compiled?.prose_offset_end ?? ir.prose_span?.end ?? null,
    confidence: overrides.confidence ?? pending.confidence,
    confidenceTier: overrides.confidenceTier ?? pending.confidenceTier,
    shorthandLine: await buildCanonicalShorthandLine({
      beatType,
      itemEntityId,
      itemText,
      verbCanonical,
      objectEntityId,
      objectText,
      isAttempted,
    }),
    isConfirmed: true,
    beatOrigin: 'user' as const,
    isAttempted,
  };
}

async function buildCanonicalShorthandLine(input: {
  beatType: BeatType;
  itemEntityId: string | null;
  itemText: string;
  verbCanonical: string | null;
  objectEntityId: string | null;
  objectText: string | null;
  isAttempted: boolean;
}): Promise<string | null> {
  if (!input.verbCanonical) return null;

  const entityIds = [input.itemEntityId, input.objectEntityId].filter(
    (value): value is string => Boolean(value),
  );

  const entityRows = entityIds.length > 0
    ? await db
        .select({
          id: entities.id,
          name: entities.name,
          entityType: entities.entityType,
        })
        .from(entities)
        .where(inArray(entities.id, entityIds))
    : [];

  const entityMap = new Map(entityRows.map((row) => [row.id, row]));

  const itemEntity = input.itemEntityId ? entityMap.get(input.itemEntityId) : null;
  const itemRef = itemEntity
    ? formatEntityRef(itemEntity.entityType, itemEntity.id, itemEntity.name)
    : input.itemText;

  let objectRef: string | undefined;
  if (input.objectText) {
    const objectEntity = input.objectEntityId ? entityMap.get(input.objectEntityId) : null;
    objectRef = objectEntity
      ? formatEntityRef(objectEntity.entityType, objectEntity.id, objectEntity.name)
      : input.objectText;
  }

  return formatBeatLine(
    input.beatType,
    itemRef,
    input.verbCanonical,
    objectRef,
    input.isAttempted,
  );
}
