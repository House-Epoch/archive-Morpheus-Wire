/**
 * OUTLINE BLOCK CRUD ROUTES
 *
 * Endpoints for managing outline blocks — the cells in the thread × point
 * grid that hold the writer's free-form outline text.
 *
 * Status lifecycle: outline → committed → stale
 */

import type { FastifyInstance } from 'fastify';
import { eq, and, asc } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  outlineBlocks,
  narrativeThreads,
  points,
  sources,
  projects,
} from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

// ── Helpers ──────────────────────────────────────────────────

/** Look up the project and first source, and verify the user owns it. */
async function getProjectState(
  projectId: string,
  userId: string,
): Promise<{ exists: boolean; sourceId: string | null }> {
  const [row] = await db
    .select({
      projectId: projects.id,
      sourceId: sources.id,
    })
    .from(projects)
    .leftJoin(sources, eq(sources.projectId, projects.id))
    .where(and(eq(projects.id, projectId), eq(projects.userId, userId)))
    .orderBy(asc(sources.createdAt))
    .limit(1);

  if (!row) {
    return { exists: false, sourceId: null };
  }

  return {
    exists: true,
    sourceId: row.sourceId ?? null,
  };
}

// ── Route plugin ─────────────────────────────────────────────

export async function outlineBlockRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // ────────────────────────────────────────────────────────────
  // 1. GET /api/projects/:projectId/outline-blocks
  //    List all blocks for a project. Optional query filters:
  //      ?threadId=<uuid>  — filter by thread
  //      ?targetPointId=<uuid> — filter by target point
  // ────────────────────────────────────────────────────────────
  app.get<{
    Params: { projectId: string };
    Querystring: { threadId?: string; targetPointId?: string };
  }>('/projects/:projectId/outline-blocks', async (request, reply) => {
    const { projectId } = request.params;
    const { threadId, targetPointId } = request.query;
    const userId = request.jwtUser.id;

    try {
      const projectState = await getProjectState(projectId, userId);
      if (!projectState.exists) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }
      if (!projectState.sourceId) {
        return reply.send({ success: true, data: [] });
      }

      const conditions = [eq(outlineBlocks.sourceId, projectState.sourceId)];
      if (threadId) conditions.push(eq(outlineBlocks.threadId, threadId));
      if (targetPointId) conditions.push(eq(outlineBlocks.targetPointId, targetPointId));

      const blocks = await db
        .select()
        .from(outlineBlocks)
        .where(and(...conditions))
        .orderBy(asc(outlineBlocks.sortOrder));

      return reply.send({ success: true, data: blocks });
    } catch (err) {
      // If the table doesn't exist yet, return empty array instead of 500
      const message = err instanceof Error ? err.message : '';
      if (message.includes('does not exist') || message.includes('relation')) {
        return reply.send({ success: true, data: [] });
      }
      return reply.status(500).send({ success: false, error: message || 'Failed to fetch outline blocks' });
    }
  });

  // ────────────────────────────────────────────────────────────
  // 2. GET /api/outline-blocks/:id
  //    Get a single outline block by ID.
  // ────────────────────────────────────────────────────────────
  app.get<{
    Params: { id: string };
  }>('/outline-blocks/:id', async (request, reply) => {
    const { id } = request.params;

    try {
      const [block] = await db
        .select()
        .from(outlineBlocks)
        .where(eq(outlineBlocks.id, id))
        .limit(1);

      if (!block) {
        return reply.status(404).send({ success: false, error: 'Outline block not found' });
      }

      return reply.send({ success: true, data: block });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to fetch outline block';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  // ────────────────────────────────────────────────────────────
  // 3. POST /api/projects/:projectId/outline-blocks
  //    Create a new outline block.
  // ────────────────────────────────────────────────────────────
  app.post<{
    Params: { projectId: string };
    Body: {
      blockText: string;
      threadId: string;
      targetPointId: string;
      sortOrder?: number;
      tensionTarget?: number;
    };
  }>('/projects/:projectId/outline-blocks', async (request, reply) => {
    const { projectId } = request.params;
    const { blockText, threadId, targetPointId, sortOrder, tensionTarget } = request.body;
    const userId = request.jwtUser.id;

    if (blockText === undefined || !threadId || !targetPointId) {
      return reply.status(400).send({
        success: false,
        error: 'Missing required fields: blockText, threadId, targetPointId',
      });
    }

    try {
      const projectState = await getProjectState(projectId, userId);
      if (!projectState.exists) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }
      if (!projectState.sourceId) {
        return reply.status(409).send({ success: false, error: 'Project has no source yet' });
      }

      // Auto-assign sortOrder if not provided
      let finalSortOrder = sortOrder;
      if (finalSortOrder === undefined) {
        const existing = await db
          .select({ sortOrder: outlineBlocks.sortOrder })
          .from(outlineBlocks)
          .where(
            and(
              eq(outlineBlocks.threadId, threadId),
              eq(outlineBlocks.targetPointId, targetPointId),
            ),
          )
          .orderBy(asc(outlineBlocks.sortOrder));

        finalSortOrder = existing.length > 0
          ? Math.max(...existing.map(b => b.sortOrder)) + 1
          : 0;
      }

      const [newBlock] = await db.insert(outlineBlocks).values({
        threadId,
        targetPointId,
        blockText,
        sortOrder: finalSortOrder,
        tensionTarget,
        sourceId: projectState.sourceId,
      }).returning();

      return reply.status(201).send({ success: true, data: newBlock });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to create outline block';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  // ────────────────────────────────────────────────────────────
  // 4. PUT /api/outline-blocks/:id
  //    Update an outline block (blockText, targetPointId,
  //    sortOrder, status).
  // ────────────────────────────────────────────────────────────
  app.put<{
    Params: { id: string };
    Body: Partial<{
      blockText: string;
      targetPointId: string;
      sortOrder: number;
      status: 'outline' | 'committed' | 'stale' | 'suggested';
      tensionTarget: number;
    }>;
  }>('/outline-blocks/:id', async (request, reply) => {
    const { id } = request.params;
    const updates = request.body;

    try {
      const [updated] = await db
        .update(outlineBlocks)
        .set({
          ...updates,
          status: updates.status as any,
          updatedAt: new Date(),
        })
        .where(eq(outlineBlocks.id, id))
        .returning();

      if (!updated) {
        return reply.status(404).send({ success: false, error: 'Outline block not found' });
      }

      return reply.send({ success: true, data: updated });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to update outline block';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  // ────────────────────────────────────────────────────────────
  // 5. DELETE /api/outline-blocks/:id
  //    Delete an outline block.
  // ────────────────────────────────────────────────────────────
  app.delete<{
    Params: { id: string };
  }>('/outline-blocks/:id', async (request, reply) => {
    const { id } = request.params;

    try {
      const [deleted] = await db
        .delete(outlineBlocks)
        .where(eq(outlineBlocks.id, id))
        .returning();

      if (!deleted) {
        return reply.status(404).send({ success: false, error: 'Outline block not found' });
      }

      return reply.send({ success: true, data: { deleted: true } });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to delete outline block';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  // ────────────────────────────────────────────────────────────
  // 6. PUT /api/outline-blocks/:id/move
  //    Move a block to a different cell (update targetPointId +
  //    sortOrder). Reindexes siblings in both the old and new cell.
  // ────────────────────────────────────────────────────────────
  app.put<{
    Params: { id: string };
    Body: {
      targetPointId: string;
      sortOrder?: number;
      tensionTarget?: number;
    };
  }>('/outline-blocks/:id/move', async (request, reply) => {
    const { id } = request.params;
    const { targetPointId, sortOrder, tensionTarget } = request.body;

    if (!targetPointId) {
      return reply.status(400).send({
        success: false,
        error: 'Missing required field: targetPointId',
      });
    }

    try {
      // Fetch existing block to know the old cell
      const [existing] = await db
        .select()
        .from(outlineBlocks)
        .where(eq(outlineBlocks.id, id))
        .limit(1);

      if (!existing) {
        return reply.status(404).send({ success: false, error: 'Outline block not found' });
      }

      const oldTargetPointId = existing.targetPointId;
      const oldThreadId = existing.threadId;
      let finalSortOrder = sortOrder;

      if (finalSortOrder === undefined) {
        if (targetPointId === oldTargetPointId) {
          finalSortOrder = existing.sortOrder;
        } else {
          const destinationSiblings = await db
            .select({ sortOrder: outlineBlocks.sortOrder })
            .from(outlineBlocks)
            .where(
              and(
                eq(outlineBlocks.threadId, oldThreadId),
                eq(outlineBlocks.targetPointId, targetPointId),
              ),
            )
            .orderBy(asc(outlineBlocks.sortOrder));

          const lastSibling = destinationSiblings.at(-1);
          finalSortOrder = lastSibling ? lastSibling.sortOrder + 1 : 0;
        }
      }

      // Move block to new cell
      const [moved] = await db
        .update(outlineBlocks)
        .set({
          targetPointId,
          sortOrder: finalSortOrder,
          tensionTarget,
          updatedAt: new Date(),
        })
        .where(eq(outlineBlocks.id, id))
        .returning();

      // Reindex siblings in the OLD cell (close gap)
      const oldSiblings = await db
        .select({ id: outlineBlocks.id })
        .from(outlineBlocks)
        .where(
          and(
            eq(outlineBlocks.threadId, oldThreadId),
            eq(outlineBlocks.targetPointId, oldTargetPointId),
          ),
        )
        .orderBy(asc(outlineBlocks.sortOrder));

      for (let i = 0; i < oldSiblings.length; i++) {
        const sibling = oldSiblings[i];
        if (!sibling) continue;
        await db
          .update(outlineBlocks)
          .set({ sortOrder: i, updatedAt: new Date() })
          .where(eq(outlineBlocks.id, sibling.id));
      }

      // Reindex siblings in the NEW cell (incorporate moved block)
      const newSiblings = await db
        .select({ id: outlineBlocks.id })
        .from(outlineBlocks)
        .where(
          and(
            eq(outlineBlocks.threadId, oldThreadId),
            eq(outlineBlocks.targetPointId, targetPointId),
          ),
        )
        .orderBy(asc(outlineBlocks.sortOrder));

      for (let i = 0; i < newSiblings.length; i++) {
        const sibling = newSiblings[i];
        if (!sibling) continue;
        await db
          .update(outlineBlocks)
          .set({ sortOrder: i, updatedAt: new Date() })
          .where(eq(outlineBlocks.id, sibling.id));
      }

      return reply.send({ success: true, data: moved });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to move outline block';
      return reply.status(500).send({ success: false, error: message });
    }
  });

  // ────────────────────────────────────────────────────────────
  // 7. POST /api/outline-blocks/:id/execute
  //    Trigger prose generation from an outline block.
  //    Assembles full context (anchor + adjacent + parallel + chain + style)
  //    and routes to Lite (Grok) or Heavy (Opus) based on forceHeavy flag.
  // ────────────────────────────────────────────────────────────
  app.post<{
    Params: { id: string };
    Body: { forceHeavy?: boolean };
  }>('/outline-blocks/:id/execute', async (request, reply) => {
    const { id } = request.params;
    const { forceHeavy = false } = request.body || {};

    try {
      // Verify block exists
      const [block] = await db
        .select()
        .from(outlineBlocks)
        .where(eq(outlineBlocks.id, id))
        .limit(1);

      if (!block) {
        return reply.status(404).send({ success: false, error: 'Outline block not found' });
      }

      // Execute prose generation via the prose execution pipeline
      const { executeProse } = await import('../services/prose-execution.js');
      const result = await executeProse(id, forceHeavy);

      // Update block status to committed
      await db
        .update(outlineBlocks)
        .set({ status: 'committed', updatedAt: new Date() })
        .where(eq(outlineBlocks.id, id));

      return reply.send({
        success: true,
        data: {
          blockId: block.id,
          prose: result.prose,
          model: result.model,
          provider: result.provider,
          status: 'committed',
        },
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to execute outline block';
      request.log.error(err, 'Outline block execution failed');
      return reply.status(500).send({ success: false, error: message });
    }
  });
}
