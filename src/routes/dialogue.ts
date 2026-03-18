/**
 * Dialogue Routes — ElevenLabs audio synthesis (◈SBD-2, ◈SBD-EV, ◈ENT-2)
 *
 * POST /dialogue/generate          — single line synthesis
 * POST /dialogue/generate-beat     — batch beat synthesis
 * GET  /dialogue/:pointId          — list audio records for a point
 * POST /entities/:id/generate-voice — trigger voice generation for an entity
 * GET  /entities/:id/voice         — get entity voice status
 * DELETE /dialogue/:id             — delete a dialogue audio record
 *
 * DO NOT touch /src/context_engine/ (◈OTC-2).
 */

import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import {
  entities,
  frameComponents,
  dialogueAudio,
  points,
  sources,
  projects,
} from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import {
  ensureVoice,
  synthesizeDialogue,
  synthesizeBeatDialogue,
  generateSceneBatch,
} from '../services/elevenlabs-client.js';

// ═══════════════════════════════════════════════════════════════════════
// Zod schemas
// ═══════════════════════════════════════════════════════════════════════

const generateSingleSchema = z.object({
  frameComponentId: z.string().uuid(),
  entityId: z.string().uuid(),
  text: z.string().min(1),
});

const generateBeatSchema = z.object({
  pointId: z.string().uuid(),
});

// ═══════════════════════════════════════════════════════════════════════
// Access helpers
// ═══════════════════════════════════════════════════════════════════════

async function verifyEntityAccess(entityId: string, userId: string): Promise<boolean> {
  const result = await db
    .select({ id: entities.id })
    .from(entities)
    .innerJoin(sources, eq(entities.sourceId, sources.id))
    .innerJoin(projects, eq(sources.projectId, projects.id))
    .where(and(eq(entities.id, entityId), eq(projects.userId, userId)))
    .limit(1);
  return result.length > 0;
}

async function verifyPointAccess(pointId: string, userId: string): Promise<boolean> {
  const result = await db
    .select({ id: points.id })
    .from(points)
    .innerJoin(sources, eq(points.sourceId, sources.id))
    .innerJoin(projects, eq(sources.projectId, projects.id))
    .where(and(eq(points.id, pointId), eq(projects.userId, userId)))
    .limit(1);
  return result.length > 0;
}

// ═══════════════════════════════════════════════════════════════════════
// Route registration
// ═══════════════════════════════════════════════════════════════════════

export async function dialogueRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // POST /dialogue/generate — synthesize a single dialogue line
  app.post<{ Body: unknown }>('/dialogue/generate', async (request, reply) => {
    const parsed = generateSingleSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { frameComponentId, entityId, text } = parsed.data;

    if (!(await verifyEntityAccess(entityId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    try {
      const audioUrl = await synthesizeDialogue(frameComponentId, entityId, text);
      return reply.status(201).send({ success: true, data: { audioUrl } });
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      return reply.status(500).send({ success: false, error: message });
    }
  });

  // POST /dialogue/generate-beat — batch synthesize all dialogue in a beat
  app.post<{ Body: unknown }>('/dialogue/generate-beat', async (request, reply) => {
    const parsed = generateBeatSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { pointId } = parsed.data;

    if (!(await verifyPointAccess(pointId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    try {
      const results = await synthesizeBeatDialogue(pointId);
      return reply.status(201).send({ success: true, data: { results } });
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      return reply.status(500).send({ success: false, error: message });
    }
  });

  // GET /dialogue/:pointId — list all dialogue audio records for a point
  app.get<{ Params: { pointId: string } }>('/dialogue/:pointId', async (request, reply) => {
    const { pointId } = request.params;

    if (!(await verifyPointAccess(pointId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    const rows = await db
      .select({
        id: dialogueAudio.id,
        frameComponentId: dialogueAudio.frameComponentId,
        entityId: dialogueAudio.entityId,
        audioUrl: dialogueAudio.audioUrl,
        status: dialogueAudio.status,
        elevenLabsRequestId: dialogueAudio.elevenLabsRequestId,
        createdAt: dialogueAudio.createdAt,
        componentContent: frameComponents.content,
        speaker: frameComponents.speaker,
        ordinal: frameComponents.ordinal,
      })
      .from(dialogueAudio)
      .innerJoin(frameComponents, eq(dialogueAudio.frameComponentId, frameComponents.id))
      .where(eq(frameComponents.framePointId, pointId));

    return reply.send({ success: true, data: rows });
  });

  // POST /entities/:id/generate-voice — trigger ElevenLabs voice generation for an entity
  app.post<{ Params: { id: string } }>('/entities/:id/generate-voice', async (request, reply) => {
    const { id } = request.params;

    if (!(await verifyEntityAccess(id, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    try {
      const voiceId = await ensureVoice(id);
      return reply.status(201).send({ success: true, data: { voiceId } });
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      return reply.status(500).send({ success: false, error: message });
    }
  });

  // GET /entities/:id/voice — get entity voice status
  app.get<{ Params: { id: string } }>('/entities/:id/voice', async (request, reply) => {
    const { id } = request.params;

    if (!(await verifyEntityAccess(id, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    const [entity] = await db
      .select({
        id: entities.id,
        name: entities.name,
        voiceDescription: entities.voiceDescription,
        elevenLabsVoiceId: entities.elevenLabsVoiceId,
      })
      .from(entities)
      .where(eq(entities.id, id))
      .limit(1);

    return reply.send({
      success: true,
      data: {
        entityId: entity.id,
        name: entity.name,
        voiceDescription: entity.voiceDescription,
        voiceId: entity.elevenLabsVoiceId,
        hasVoice: entity.elevenLabsVoiceId !== null,
      },
    });
  });

  // PATCH /entities/:id/voice-description — update entity voice description
  app.patch<{ Params: { id: string }; Body: unknown }>(
    '/entities/:id/voice-description',
    async (request, reply) => {
      const { id } = request.params;
      const body = z.object({ voiceDescription: z.string().min(1) }).safeParse(request.body);
      if (!body.success) {
        return reply.status(400).send({ success: false, error: 'voiceDescription required' });
      }

      if (!(await verifyEntityAccess(id, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Entity not found' });
      }

      // Clear existing voice ID when description changes — will regenerate on next use
      await db
        .update(entities)
        .set({ voiceDescription: body.data.voiceDescription, elevenLabsVoiceId: null })
        .where(eq(entities.id, id));

      return reply.send({ success: true, data: { updated: id } });
    },
  );

  // GET /entities/:id/sample-dialogue — random dialogue line spoken by this entity
  app.get<{ Params: { id: string } }>(
    '/entities/:id/sample-dialogue',
    async (request, reply) => {
      const { id } = request.params;

      if (!(await verifyEntityAccess(id, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Entity not found' });
      }

      const dialogueLines = await db
        .select({ id: frameComponents.id, content: frameComponents.content })
        .from(frameComponents)
        .where(
          and(
            eq(frameComponents.speakerEntityId, id),
            eq(frameComponents.componentType, 'dialogue'),
          ),
        );

      if (dialogueLines.length === 0) {
        return reply.send({ success: true, data: null });
      }

      const random = dialogueLines[Math.floor(Math.random() * dialogueLines.length)];
      return reply.send({ success: true, data: random });
    },
  );

  // POST /dialogue/generate-scene-batch — batch TTS for entire scene, single combined audio
  // Generates each dialogue line with its character's voice, concatenates into one file,
  // stores segment offsets for per-line playback. The combined file is the "group parent".
  app.post<{ Body: unknown }>(
    '/dialogue/generate-scene-batch',
    async (request, reply) => {
      const parsed = z
        .object({ scenePointId: z.string().uuid() })
        .safeParse(request.body);
      if (!parsed.success) {
        return reply.status(400).send({ success: false, error: 'scenePointId required' });
      }

      const { scenePointId } = parsed.data;

      if (!(await verifyPointAccess(scenePointId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Point not found' });
      }

      try {
        const result = await generateSceneBatch(scenePointId);
        return reply.status(201).send({ success: true, data: result });
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        return reply.status(500).send({ success: false, error: message });
      }
    },
  );

  // DELETE /dialogue/:id — delete a dialogue audio record
  app.delete<{ Params: { id: string } }>('/dialogue/:id', async (request, reply) => {
    const { id } = request.params;

    const [record] = await db
      .select({ id: dialogueAudio.id, entityId: dialogueAudio.entityId })
      .from(dialogueAudio)
      .where(eq(dialogueAudio.id, id))
      .limit(1);

    if (!record) {
      return reply.status(404).send({ success: false, error: 'Dialogue audio not found' });
    }

    if (!(await verifyEntityAccess(record.entityId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Dialogue audio not found' });
    }

    await db.delete(dialogueAudio).where(eq(dialogueAudio.id, id));

    return reply.send({ success: true, data: { deleted: id } });
  });
}
