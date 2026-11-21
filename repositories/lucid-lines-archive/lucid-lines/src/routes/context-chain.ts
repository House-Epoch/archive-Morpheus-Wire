/**
 * CONTEXT CHAIN ROUTES
 *
 * Endpoints for retrieving and invalidating context chain summaries.
 */

import type { FastifyInstance } from 'fastify';
import { authenticate } from '../middleware/auth.js';
import {
  getContextChain,
  getContextChainStatus,
  invalidateContextChain,
  type ScopeLevel,
} from '../services/context-chain.js';

const VALID_LEVELS: ScopeLevel[] = ['gp1', 'cp1', 'cp2', 'cp3'];

export async function contextChainRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  /**
   * GET /api/context-chain/:pointId
   *
   * Returns the full context chain (gp1, cp1, cp2, cp3 summaries)
   * for a given point, walking up the hierarchy.
   *
   * Query params:
   *   ?regenIfStale=true (default) — regenerate stale entries on read
   */
  app.get<{
    Params: { pointId: string };
    Querystring: { regenIfStale?: string };
  }>('/context-chain/:pointId', async (request, reply) => {
    const { pointId } = request.params;
    const regenIfStale = request.query.regenIfStale !== 'false';

    try {
      const chain = await getContextChain(pointId, regenIfStale);
      return { success: true, data: chain };
    } catch (err: any) {
      request.log.error(err, 'Failed to get context chain');
      return reply.status(500).send({
        success: false,
        error: err.message || 'Failed to get context chain',
      });
    }
  });

  /**
   * POST /api/context-chain/:pointId/invalidate
   *
   * Manually trigger context chain invalidation for a point.
   *
   * Body: { level: 'gp1' | 'cp1' | 'cp2' | 'cp3' }
   * Defaults to 'gp1' if not specified (full cascade).
   */
  app.post<{
    Params: { pointId: string };
    Body: { level?: ScopeLevel };
  }>('/context-chain/:pointId/invalidate', async (request, reply) => {
    const { pointId } = request.params;
    const level = request.body?.level || 'gp1';

    if (!VALID_LEVELS.includes(level)) {
      return reply.status(400).send({
        success: false,
        error: `Invalid level "${level}". Must be one of: ${VALID_LEVELS.join(', ')}`,
      });
    }

    try {
      await invalidateContextChain(pointId, level);
      return { success: true, data: { pointId, level, invalidatedAt: new Date().toISOString() } };
    } catch (err: any) {
      request.log.error(err, 'Failed to invalidate context chain');
      return reply.status(500).send({
        success: false,
        error: err.message || 'Failed to invalidate context chain',
      });
    }
  });

  /**
   * GET /api/context-chain/:pointId/status
   *
   * Returns the stale/fresh status for each level of the context chain.
   */
  app.get<{
    Params: { pointId: string };
  }>('/context-chain/:pointId/status', async (request, reply) => {
    const { pointId } = request.params;

    try {
      const status = await getContextChainStatus(pointId);
      return { success: true, data: status };
    } catch (err: any) {
      request.log.error(err, 'Failed to get context chain status');
      return reply.status(500).send({
        success: false,
        error: err.message || 'Failed to get context chain status',
      });
    }
  });
}
