import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { jobs, sources, projects, entities, entityAliases } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { enqueueBootstrapJob } from '../jobs/queue.js';
import { failStaleJobIfNeeded } from '../jobs/stale-jobs.js';
import { getJobLogs, getAllRecentLogs } from '../lib/pipeline-logger.js';
import type { WebSocket } from 'ws';

export async function pipelineRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // POST /sources/:id/bootstrap — trigger the bootstrap pipeline
  app.post<{ Params: { id: string } }>('/sources/:id/bootstrap', async (request, reply) => {
    const sourceId = request.params.id;

    // Verify source exists and user has access
    const [source] = await db
      .select()
      .from(sources)
      .where(eq(sources.id, sourceId))
      .limit(1);

    if (!source) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const [project] = await db
      .select({ id: projects.id, name: projects.name })
      .from(projects)
      .where(and(eq(projects.id, source.projectId), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!project) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    // Create job record
    const [job] = await db
      .insert(jobs)
      .values({
        projectId: source.projectId,
        jobType: 'bootstrap',
        status: 'pending',
      })
      .returning();

    await enqueueBootstrapJob('bootstrap-phase1', {
      sourceId,
      jobId: job.id,
      projectId: source.projectId,
      projectTitle: project.name,
    });

    return reply.status(202).send({ success: true, data: job });
  });

  // POST /sources/:id/rerun — selective stage re-run
  const rerunSchema = z.object({
    stages: z.array(z.enum(['extract', 'enrich', 'points', 'world', 'threads', 'glyphs', 'images', 'summarize', 'all'])).min(1),
    force: z.boolean().optional(),
  });

  app.post<{ Params: { id: string } }>('/sources/:id/rerun', async (request, reply) => {
    const sourceId = request.params.id;

    const parsed = rerunSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    // Verify source exists and user has access
    const [source] = await db
      .select()
      .from(sources)
      .where(eq(sources.id, sourceId))
      .limit(1);

    if (!source) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const [project] = await db
      .select({ id: projects.id, name: projects.name })
      .from(projects)
      .where(and(eq(projects.id, source.projectId), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!project) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    // Create job record
    const [job] = await db
      .insert(jobs)
      .values({
        projectId: source.projectId,
        jobType: 'bootstrap',
        status: 'pending',
      })
      .returning();

    await enqueueBootstrapJob('rerun', {
      sourceId,
      jobId: job.id,
      projectId: source.projectId,
      stages: parsed.data.stages,
      force: parsed.data.force ?? false,
    });

    return reply.status(202).send({ success: true, data: job });
  });

  // GET /jobs/:id — poll job status
  app.get<{ Params: { id: string } }>('/jobs/:id', async (request, reply) => {
    const { id } = request.params;

    const [job] = await db
      .select()
      .from(jobs)
      .where(eq(jobs.id, id))
      .limit(1);

    if (!job) {
      return reply.status(404).send({ success: false, error: 'Job not found' });
    }

    // Verify ownership through project
    const [project] = await db
      .select({ id: projects.id })
      .from(projects)
      .where(and(eq(projects.id, job.projectId), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!project) {
      return reply.status(404).send({ success: false, error: 'Job not found' });
    }

    const hydratedJob = await failStaleJobIfNeeded(job);
    return reply.send({ success: true, data: hydratedJob });
  });

  // GET /jobs/:id/entities — return extracted entities from phase1
  app.get<{ Params: { id: string } }>('/jobs/:id/entities', async (request, reply) => {
    const { id } = request.params;

    const [job] = await db
      .select()
      .from(jobs)
      .where(eq(jobs.id, id))
      .limit(1);

    if (!job) {
      return reply.status(404).send({ success: false, error: 'Job not found' });
    }

    // Verify ownership
    const [project] = await db
      .select({ id: projects.id })
      .from(projects)
      .where(and(eq(projects.id, job.projectId), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!project) {
      return reply.status(404).send({ success: false, error: 'Job not found' });
    }

    // Get sourceId from job result or find from project sources
    const result = job.result as Record<string, unknown> | null;
    const sourceId = result?.sourceId as string | undefined;

    if (!sourceId) {
      return reply.status(400).send({ success: false, error: 'No source associated with this job' });
    }

    // Fetch entities for this source (non-noise only)
    const entityList = await db
      .select({
        id: entities.id,
        name: entities.name,
        entityType: entities.entityType,
        mentionCount: entities.mentionCount,
        confidence: entities.confidence,
      })
      .from(entities)
      .where(and(eq(entities.sourceId, sourceId), eq(entities.isNoise, false)));

    return reply.send({ success: true, data: entityList });
  });

  // POST /jobs/:id/confirm-entities — apply user edits and trigger phase2
  // Accept both legacy 'faction' and runtime 'world_detail' (DB enum after entity_type v2).
  const confirmSchema = z.object({
    confirmed: z.array(
      z.object({
        id: z.string().min(1).optional(),
        name: z.string().min(1),
        entityType: z.enum([
          'character',
          'location',
          'faction',
          'prop',
          'world',
          'world_detail',
        ]),
        action: z.enum(['keep', 'remove', 'add', 'merge']),
        mergeIntoId: z.string().optional(),
      }),
    ),
  });

  type ConfirmEntityType = z.infer<typeof confirmSchema>['confirmed'][number]['entityType'];
  /** Map API/UI types onto the DB entity_type enum (no 'faction' in DB). */
  function toDbEntityType(
    t: ConfirmEntityType,
  ): 'character' | 'location' | 'prop' | 'world' | 'world_detail' {
    if (t === 'faction') return 'world_detail';
    return t;
  }

  app.post<{ Params: { id: string } }>('/jobs/:id/confirm-entities', async (request, reply) => {
    const { id } = request.params;

    const [job] = await db
      .select()
      .from(jobs)
      .where(eq(jobs.id, id))
      .limit(1);

    if (!job) {
      return reply.status(404).send({ success: false, error: 'Job not found' });
    }

    if (job.status !== 'awaiting_confirmation') {
      return reply.status(400).send({
        success: false,
        error: `Job is not awaiting confirmation (status: ${job.status})`,
      });
    }

    // Verify ownership
    const [project] = await db
      .select({ id: projects.id })
      .from(projects)
      .where(and(eq(projects.id, job.projectId), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!project) {
      return reply.status(404).send({ success: false, error: 'Job not found' });
    }

    const parsed = confirmSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues
          .map((i) => `${i.path.join('.')}: ${i.message}`)
          .join('; '),
      });
    }

    const result = (job.result as Record<string, unknown> | null) ?? {};
    let sourceId = (result.sourceId as string | undefined) ?? undefined;

    // Fallback: resolve source from project if job.result lost sourceId
    if (!sourceId) {
      const [src] = await db
        .select({ id: sources.id })
        .from(sources)
        .where(eq(sources.projectId, job.projectId))
        .limit(1);
      sourceId = src?.id;
    }

    if (!sourceId) {
      return reply.status(400).send({ success: false, error: 'No source associated with this job' });
    }

    const confirmedEntityIds: string[] = [];

    for (const edit of parsed.data.confirmed) {
      const dbType = toDbEntityType(edit.entityType);
      if (edit.action === 'remove' && edit.id) {
        // Mark as noise (soft delete — preserves evidence)
        await db
          .update(entities)
          .set({ isNoise: true })
          .where(eq(entities.id, edit.id));
      } else if (edit.action === 'keep' && edit.id) {
        // Update name/type if changed
        await db
          .update(entities)
          .set({ name: edit.name, entityType: dbType })
          .where(eq(entities.id, edit.id));
        confirmedEntityIds.push(edit.id);
      } else if (edit.action === 'merge' && edit.id && edit.mergeIntoId) {
        // Merge: dragged entity becomes alias of the target
        // Mark source entity as noise
        await db
          .update(entities)
          .set({ isNoise: true })
          .where(eq(entities.id, edit.id));
        // Create alias record on the target entity
        await db.insert(entityAliases).values({
          entityId: edit.mergeIntoId,
          aliasName: edit.name,
        });
        // Add target's mention count (accumulate)
        const [src] = await db.select({ mentionCount: entities.mentionCount }).from(entities).where(eq(entities.id, edit.id)).limit(1);
        if (src?.mentionCount) {
          const [tgt] = await db.select({ mentionCount: entities.mentionCount }).from(entities).where(eq(entities.id, edit.mergeIntoId)).limit(1);
          await db.update(entities).set({ mentionCount: (tgt?.mentionCount ?? 0) + src.mentionCount }).where(eq(entities.id, edit.mergeIntoId));
        }
        // Target stays confirmed (it will be in the list as 'keep')
      } else if (edit.action === 'add') {
        // Insert new user-added entity
        const [inserted] = await db
          .insert(entities)
          .values({
            projectId: job.projectId,
            sourceId,
            name: edit.name,
            entityType: dbType,
            mentionCount: 0,
            confidence: 1.0,
            isNoise: false,
          })
          .returning({ id: entities.id });
        confirmedEntityIds.push(inserted.id);
      }
    }

    // Trigger phase2
    await enqueueBootstrapJob('bootstrap-phase2', {
      sourceId,
      jobId: job.id,
      projectId: job.projectId,
      entityIds: confirmedEntityIds,
    });

    // Set job back to running — preserve sourceId and prior result fields
    await db
      .update(jobs)
      .set({
        status: 'running',
        stage: 'extract_points',
        progress: 0,
        result: {
          ...result,
          sourceId,
          stage: 'extract_points',
          message: 'Phase 2 starting...',
        },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, id));

    return reply.send({ success: true, data: { confirmed: confirmedEntityIds.length, jobId: id } });
  });

  // GET /jobs/:id/logs — return in-memory pipeline log entries for this job
  app.get<{ Params: { id: string } }>('/jobs/:id/logs', async (request, reply) => {
    const { id } = request.params;

    const [job] = await db
      .select({ id: jobs.id, projectId: jobs.projectId })
      .from(jobs)
      .where(eq(jobs.id, id))
      .limit(1);

    if (!job) {
      return reply.status(404).send({ success: false, error: 'Job not found' });
    }

    // Verify ownership through project
    const [project] = await db
      .select({ id: projects.id })
      .from(projects)
      .where(and(eq(projects.id, job.projectId), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!project) {
      return reply.status(404).send({ success: false, error: 'Job not found' });
    }

    return reply.send({ success: true, data: getJobLogs(id) });
  });

  // WebSocket /jobs/:id/stream — real-time progress
  app.get<{ Params: { id: string } }>(
    '/jobs/:id/stream',
    { websocket: true },
    async (socket: WebSocket, request) => {
      const { id } = request.params;

      // Send current state immediately
      const [job] = await db
        .select()
        .from(jobs)
        .where(eq(jobs.id, id))
        .limit(1);

      if (!job) {
        socket.send(JSON.stringify({ error: 'Job not found' }));
        socket.close();
        return;
      }

      socket.send(JSON.stringify({ type: 'status', data: job }));

      // Poll for updates every 2 seconds
      const interval = setInterval(async () => {
        try {
          const [current] = await db
            .select()
            .from(jobs)
            .where(eq(jobs.id, id))
            .limit(1);

          if (!current) {
            socket.send(JSON.stringify({ type: 'error', error: 'Job disappeared' }));
            clearInterval(interval);
            socket.close();
            return;
          }

          socket.send(JSON.stringify({ type: 'progress', data: current }));

          if (current.status === 'completed' || current.status === 'failed') {
            socket.send(JSON.stringify({ type: 'done', data: current }));
            clearInterval(interval);
            socket.close();
          }
        } catch {
          clearInterval(interval);
        }
      }, 2000);

      socket.on('close', () => {
        clearInterval(interval);
      });
    },
  );
}

// ─── Debug Routes (no auth — dev only) ───────────────────────────────────────

export async function pipelineDebugRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // GET /debug/pipeline — all recent pipeline logs across all jobs
  app.get('/debug/pipeline', async (_request, reply) => {
    return reply.send({ success: true, data: getAllRecentLogs() });
  });
}
