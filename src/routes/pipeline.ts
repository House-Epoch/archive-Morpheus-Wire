import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { jobs, sources, projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { getBootstrapQueue } from '../jobs/queue.js';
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
      .select({ id: projects.id })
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

    // Enqueue BullMQ job
    const queue = getBootstrapQueue();
    await queue.add('bootstrap', {
      sourceId,
      jobId: job.id,
      projectId: source.projectId,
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

    return reply.send({ success: true, data: job });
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
