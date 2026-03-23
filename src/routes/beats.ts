/**
 * BEAT CRUD ROUTES
 *
 * Endpoints for managing GP2 beats and GP3 attachments.
 */

import type { FastifyInstance } from 'fastify';
import { eq, and, inArray, asc } from 'drizzle-orm';
import { db } from '../db/index.js';
import { beats, beatAttachments, points } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

export async function beatRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  /**
   * GET /api/points/:id/beats
   *
   * Get all beats within a specific GP1 scene, ordered by ordinal.
   */
  app.get<{
    Params: { id: string };
  }>('/api/points/:id/beats', async (request, reply) => {
    const { id } = request.params;

    try {
      const sceneBeats = await db
        .select()
        .from(beats)
        .where(eq(beats.pointId, id))
        .orderBy(asc(beats.ordinal));

      // Load attachments for all beats
      const beatIds = sceneBeats.map(b => b.id);
      const attachments = beatIds.length > 0
        ? await db
            .select()
            .from(beatAttachments)
            .where(inArray(beatAttachments.beatId, beatIds))
            .orderBy(asc(beatAttachments.ordinal))
        : [];

      // Group attachments by beat
      const attachmentsByBeat = new Map<string, typeof attachments>();
      for (const att of attachments) {
        if (!attachmentsByBeat.has(att.beatId)) {
          attachmentsByBeat.set(att.beatId, []);
        }
        attachmentsByBeat.get(att.beatId)!.push(att);
      }

      const result = sceneBeats.map(beat => ({
        ...beat,
        attachments: attachmentsByBeat.get(beat.id) || [],
      }));

      return reply.send({ success: true, data: result });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to fetch beats';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * POST /api/beats
   *
   * Create a new beat (from compiler output or manual creation).
   */
  app.post<{
    Body: {
      pointId: string;
      ordinal?: number;
      beatType: string;
      itemEntityId?: string;
      itemText: string;
      verbCanonical?: string;
      verbOriginal?: string;
      objectEntityId?: string;
      objectText?: string;
      proseSpan?: string;
      proseOffsetStart?: number;
      proseOffsetEnd?: number;
      confidence?: number;
      confidenceTier?: string;
      shorthandLine?: string;
      isConfirmed?: boolean;
      beatOrigin?: string;
      isAttempted?: boolean;
    };
  }>('/api/beats', async (request, reply) => {
    const body = request.body;

    if (!body.pointId || !body.itemText || !body.beatType) {
      return reply.status(400).send({
        success: false,
        error: 'Missing required fields: pointId, itemText, beatType',
      });
    }

    try {
      // Get current max ordinal for auto-increment
      let ordinal = body.ordinal;
      if (ordinal === undefined) {
        const existingBeats = await db
          .select({ ordinal: beats.ordinal })
          .from(beats)
          .where(eq(beats.pointId, body.pointId))
          .orderBy(asc(beats.ordinal));

        ordinal = existingBeats.length > 0
          ? Math.max(...existingBeats.map(b => b.ordinal)) + 1
          : 0;
      }

      const [newBeat] = await db.insert(beats).values({
        pointId: body.pointId,
        ordinal,
        beatType: body.beatType as any,
        itemEntityId: body.itemEntityId || null,
        itemText: body.itemText,
        verbCanonical: body.verbCanonical || null,
        verbOriginal: body.verbOriginal || null,
        objectEntityId: body.objectEntityId || null,
        objectText: body.objectText || null,
        proseSpan: body.proseSpan || null,
        proseOffsetStart: body.proseOffsetStart ?? null,
        proseOffsetEnd: body.proseOffsetEnd ?? null,
        confidence: body.confidence ?? null,
        confidenceTier: (body.confidenceTier as any) ?? null,
        shorthandLine: body.shorthandLine || null,
        isConfirmed: body.isConfirmed ?? false,
        beatOrigin: body.beatOrigin || 'user',
        isAttempted: body.isAttempted ?? false,
      }).returning();

      return reply.status(201).send({ success: true, data: newBeat });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to create beat';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * PUT /api/beats/:id
   *
   * Update a beat (user correction).
   */
  app.put<{
    Params: { id: string };
    Body: Partial<{
      beatType: string;
      itemEntityId: string | null;
      itemText: string;
      verbCanonical: string;
      verbOriginal: string;
      objectEntityId: string | null;
      objectText: string | null;
      shorthandLine: string;
      isConfirmed: boolean;
      isAttempted: boolean;
    }>;
  }>('/api/beats/:id', async (request, reply) => {
    const { id } = request.params;
    const updates = request.body;

    try {
      const [updated] = await db
        .update(beats)
        .set({
          ...updates,
          beatType: updates.beatType as any,
          updatedAt: new Date(),
        })
        .where(eq(beats.id, id))
        .returning();

      if (!updated) {
        return reply.status(404).send({ success: false, error: 'Beat not found' });
      }

      return reply.send({ success: true, data: updated });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to update beat';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * DELETE /api/beats/:id
   *
   * Delete a beat. GP3 attachments cascade-delete automatically.
   */
  app.delete<{
    Params: { id: string };
  }>('/api/beats/:id', async (request, reply) => {
    const { id } = request.params;

    try {
      const [deleted] = await db
        .delete(beats)
        .where(eq(beats.id, id))
        .returning();

      if (!deleted) {
        return reply.status(404).send({ success: false, error: 'Beat not found' });
      }

      return reply.send({ success: true, data: { deleted: true } });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to delete beat';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * POST /api/beats/:id/attachments
   *
   * Add a GP3 attachment (dialogue, frame, or signal) to a beat.
   */
  app.post<{
    Params: { id: string };
    Body: {
      attachmentType: string;
      ordinal?: number;
      speakerEntityId?: string;
      content?: string;
      frameDescription?: string;
      cameraDirection?: string;
      signalType?: string;
      signalContent?: string;
    };
  }>('/api/beats/:id/attachments', async (request, reply) => {
    const { id } = request.params;
    const body = request.body;

    if (!body.attachmentType) {
      return reply.status(400).send({
        success: false,
        error: 'Missing required field: attachmentType',
      });
    }

    try {
      // Verify beat exists
      const [beat] = await db
        .select({ id: beats.id })
        .from(beats)
        .where(eq(beats.id, id))
        .limit(1);

      if (!beat) {
        return reply.status(404).send({ success: false, error: 'Beat not found' });
      }

      const [attachment] = await db.insert(beatAttachments).values({
        beatId: id,
        attachmentType: body.attachmentType as any,
        ordinal: body.ordinal ?? 0,
        speakerEntityId: body.speakerEntityId || null,
        content: body.content || null,
        frameDescription: body.frameDescription || null,
        cameraDirection: body.cameraDirection || null,
        signalType: body.signalType || null,
        signalContent: body.signalContent || null,
      }).returning();

      return reply.status(201).send({ success: true, data: attachment });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to create attachment';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  /**
   * PUT /api/beats/reorder
   *
   * Reorder beats within a scene.
   */
  app.put<{
    Body: {
      pointId: string;
      beatOrder: string[]; // Array of beat IDs in desired order
    };
  }>('/api/beats/reorder', async (request, reply) => {
    const { pointId, beatOrder } = request.body;

    if (!pointId || !beatOrder?.length) {
      return reply.status(400).send({
        success: false,
        error: 'Missing required fields: pointId, beatOrder',
      });
    }

    try {
      // Update ordinals based on position in array
      for (let i = 0; i < beatOrder.length; i++) {
        await db
          .update(beats)
          .set({ ordinal: i, updatedAt: new Date() })
          .where(and(eq(beats.id, beatOrder[i]), eq(beats.pointId, pointId)));
      }

      return reply.send({ success: true, data: { reordered: beatOrder.length } });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to reorder beats';
      return reply.status(500).send({ success: false, error: message });
    }
  });
}
