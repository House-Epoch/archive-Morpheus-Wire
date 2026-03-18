/**
 * Lucid Lines — Context-Aware Chat Routes
 * 
 * Provides LLM chat endpoints with graph-relative context priming.
 * Uses Grok API for completions with prior/next point descriptions.
 */

import type { FastifyInstance } from 'fastify';
import { eq, and, asc, desc } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { points, sources, projects, entities, pointEntityPresence, narrativeThreads, threadPoints } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { chat } from '../api/grok.js';

// Request schemas
const chatRequestSchema = z.object({
  messages: z.array(z.object({
    role: z.enum(['system', 'user', 'assistant']),
    content: z.string(),
  })),
  context: z.object({
    sourceId: z.string().uuid(),
    currentPointId: z.string().uuid().optional(),
    projectType: z.string().optional(),
  }),
  options: z.object({
    temperature: z.number().min(0).max(2).optional(),
    maxTokens: z.number().min(1).max(8192).optional(),
  }).optional(),
});

const quickPromptSchema = z.object({
  prompt: z.string().min(1).max(10000),
  context: z.object({
    sourceId: z.string().uuid(),
    currentPointId: z.string().uuid().optional(),
    projectType: z.string().optional(),
  }),
});

// Types
interface GraphContext {
  currentPoint?: {
    id: string;
    title: string | null;
    summary: string | null;
    prose: string | null;
    pointType: string | null;
    ordinal: number | null;
  };
  priorPoint?: {
    id: string;
    title: string | null;
    summary: string | null;
  };
  nextPoint?: {
    id: string;
    title: string | null;
    summary: string | null;
  };
  entities: Array<{
    id: string;
    name: string;
    entityType: string;
  }>;
  narratives: Array<{
    id: string;
    name: string;
    description: string | null;
  }>;
}

/**
 * Verify user has access to the source
 */
async function verifySourceAccess(sourceId: string, userId: string): Promise<boolean> {
  const result = await db
    .select({ id: sources.id })
    .from(sources)
    .innerJoin(projects, eq(sources.projectId, projects.id))
    .where(and(eq(sources.id, sourceId), eq(projects.userId, userId)))
    .limit(1);
  return result.length > 0;
}

/**
 * Fetch graph context for a given point
 */
async function fetchGraphContext(
  sourceId: string,
  pointId?: string
): Promise<GraphContext> {
  const context: GraphContext = {
    entities: [],
    narratives: [],
  };

  if (!pointId) {
    // No specific point, just fetch source-level entities
    const sourceEntities = await db
      .select({
        id: entities.id,
        name: entities.name,
        entityType: entities.entityType,
      })
      .from(entities)
      .where(eq(entities.sourceId, sourceId))
      .limit(10);
    
    context.entities = sourceEntities;
    return context;
  }

  // Fetch current point
  const [currentPoint] = await db
    .select({
      id: points.id,
      title: points.title,
      summary: points.summary,
      prose: points.prose,
      pointType: points.pointType,
      ordinal: points.ordinal,
      parentId: points.parentId,
      grainLevel: points.grainLevel,
    })
    .from(points)
    .where(eq(points.id, pointId))
    .limit(1);

  if (!currentPoint) {
    return context;
  }

  context.currentPoint = {
    id: currentPoint.id,
    title: currentPoint.title,
    summary: currentPoint.summary,
    prose: currentPoint.prose,
    pointType: currentPoint.pointType,
    ordinal: currentPoint.ordinal,
  };

  // Fetch prior point (same parent, previous ordinal)
  if (currentPoint.parentId && currentPoint.ordinal !== null) {
    const [priorPoint] = await db
      .select({
        id: points.id,
        title: points.title,
        summary: points.summary,
      })
      .from(points)
      .where(and(
        eq(points.parentId, currentPoint.parentId),
        eq(points.grainLevel, currentPoint.grainLevel!),
        eq(points.pointClass, 'grain')
      ))
      .orderBy(desc(points.ordinal))
      .limit(1);

    if (priorPoint && priorPoint.id !== pointId) {
      context.priorPoint = priorPoint;
    }

    // Fetch next point
    const [nextPoint] = await db
      .select({
        id: points.id,
        title: points.title,
        summary: points.summary,
      })
      .from(points)
      .where(and(
        eq(points.parentId, currentPoint.parentId),
        eq(points.grainLevel, currentPoint.grainLevel!),
        eq(points.pointClass, 'grain')
      ))
      .orderBy(asc(points.ordinal))
      .limit(1);

    if (nextPoint && nextPoint.id !== pointId && nextPoint.id !== priorPoint?.id) {
      context.nextPoint = nextPoint;
    }
  }

  // Fetch entities present at this point
  const pointEntities = await db
    .select({
      id: entities.id,
      name: entities.name,
      entityType: entities.entityType,
    })
    .from(pointEntityPresence)
    .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
    .where(eq(pointEntityPresence.pointId, pointId));

  context.entities = pointEntities;

  // Fetch narratives this point belongs to
  const pointNarratives = await db
    .select({
      id: narrativeThreads.id,
      name: narrativeThreads.name,
      description: narrativeThreads.description,
    })
    .from(threadPoints)
    .innerJoin(narrativeThreads, eq(threadPoints.threadId, narrativeThreads.id))
    .where(eq(threadPoints.pointId, pointId));

  context.narratives = pointNarratives;

  return context;
}

/**
 * Build system prompt with graph context
 */
function buildSystemPrompt(context: GraphContext, projectType?: string): string {
  const typeLabel = projectType || 'story';
  
  let prompt = `You are a narrative development assistant helping with a ${typeLabel} project. `;
  prompt += `You have access to the story's context graph. `;
  prompt += `Provide concise, actionable suggestions that respect the narrative structure. `;
  prompt += `Do not break the fourth wall or reference that you are an AI. `;
  prompt += `Respond as a creative collaborator who knows the story intimately.\n\n`;

  // Add context sections
  if (context.currentPoint) {
    prompt += `CURRENT CONTEXT:\n`;
    prompt += `Point: ${context.currentPoint.title || 'Untitled'}\n`;
    if (context.currentPoint.summary) {
      prompt += `Summary: ${context.currentPoint.summary}\n`;
    }
    if (context.currentPoint.prose) {
      const prosePreview = context.currentPoint.prose.slice(0, 500);
      prompt += `Content Preview: ${prosePreview}${context.currentPoint.prose.length > 500 ? '...' : ''}\n`;
    }
    prompt += `\n`;
  }

  if (context.priorPoint) {
    prompt += `PRIOR POINT:\n`;
    prompt += `${context.priorPoint.title || 'Untitled'}: ${context.priorPoint.summary || 'No summary'}\n\n`;
  }

  if (context.nextPoint) {
    prompt += `NEXT POINT:\n`;
    prompt += `${context.nextPoint.title || 'Untitled'}: ${context.nextPoint.summary || 'No summary'}\n\n`;
  }

  if (context.entities.length > 0) {
    prompt += `PRESENT ENTITIES:\n`;
    const byType = context.entities.reduce((acc, e) => {
      acc[e.entityType] = acc[e.entityType] || [];
      acc[e.entityType].push(e.name);
      return acc;
    }, {} as Record<string, string[]>);
    
    for (const [type, names] of Object.entries(byType)) {
      prompt += `- ${type}: ${names.join(', ')}\n`;
    }
    prompt += `\n`;
  }

  if (context.narratives.length > 0) {
    prompt += `ACTIVE NARRATIVES:\n`;
    for (const narrative of context.narratives.slice(0, 3)) {
      prompt += `- ${narrative.name}${narrative.description ? `: ${narrative.description.slice(0, 100)}` : ''}\n`;
    }
    prompt += `\n`;
  }

  prompt += `INSTRUCTIONS:\n`;
  prompt += `- Keep responses focused on the current narrative context\n`;
  prompt += `- Suggest specific, actionable ideas when asked\n`;
  prompt += `- Maintain consistency with the established story elements\n`;
  prompt += `- If suggesting dialogue, match the character's established voice\n`;
  prompt += `- When asked for alternatives, provide 2-3 distinct options\n`;

  return prompt;
}

/**
 * Register chat routes
 */
export async function chatRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  /**
   * POST /chat
   * Full chat completion with message history and graph context
   */
  app.post<{
    Body: z.infer<typeof chatRequestSchema>;
  }>('/chat', async (request, reply) => {
    const startTime = Date.now();
    
    try {
      const parsed = chatRequestSchema.safeParse(request.body);
      if (!parsed.success) {
        return reply.status(400).send({
          success: false,
          error: 'Invalid request: ' + parsed.error.message,
        });
      }

      const { messages, context, options } = parsed.data;

      // Verify access
      if (!(await verifySourceAccess(context.sourceId, request.jwtUser.id))) {
        return reply.status(404).send({
          success: false,
          error: 'Source not found',
        });
      }

      // Fetch graph context
      const graphContext = await fetchGraphContext(
        context.sourceId,
        context.currentPointId
      );

      // Build system prompt
      const systemPrompt = buildSystemPrompt(graphContext, context.projectType);

      // Prepare messages with system prompt
      const fullMessages = [
        { role: 'system' as const, content: systemPrompt },
        ...messages.map(m => ({
          role: m.role as 'system' | 'user' | 'assistant',
          content: m.content,
        })),
      ];

      // Call Grok
      const response = await chat(fullMessages, {
        temperature: options?.temperature ?? 0.7,
        maxTokens: options?.maxTokens ?? 2048,
      });

      const duration = Date.now() - startTime;

      request.log.info({
        msg: 'Chat completion',
        sourceId: context.sourceId,
        pointId: context.currentPointId,
        duration,
        tokens: response.usage,
      });

      return {
        success: true,
        data: {
          message: {
            role: 'assistant',
            content: response.content,
          },
          context: {
            graphNodes: [
              ...(graphContext.currentPoint ? [{ type: 'current', ...graphContext.currentPoint }] : []),
              ...(graphContext.priorPoint ? [{ type: 'prior', ...graphContext.priorPoint }] : []),
              ...(graphContext.nextPoint ? [{ type: 'next', ...graphContext.nextPoint }] : []),
            ],
            entityCount: graphContext.entities.length,
            narrativeCount: graphContext.narratives.length,
          },
          meta: {
            model: response.model,
            usage: response.usage,
            duration,
          },
        },
      };
    } catch (error) {
      request.log.error(error);
      
      return reply.status(500).send({
        success: false,
        error: error instanceof Error ? error.message : 'Chat completion failed',
      });
    }
  });

  /**
   * POST /chat/quick
   * Simplified single-prompt endpoint
   */
  app.post<{
    Body: z.infer<typeof quickPromptSchema>;
  }>('/chat/quick', async (request, reply) => {
    const startTime = Date.now();
    
    try {
      const parsed = quickPromptSchema.safeParse(request.body);
      if (!parsed.success) {
        return reply.status(400).send({
          success: false,
          error: 'Invalid request: ' + parsed.error.message,
        });
      }

      const { prompt, context } = parsed.data;

      // Verify access
      if (!(await verifySourceAccess(context.sourceId, request.jwtUser.id))) {
        return reply.status(404).send({
          success: false,
          error: 'Source not found',
        });
      }

      // Fetch graph context
      const graphContext = await fetchGraphContext(
        context.sourceId,
        context.currentPointId
      );

      // Build system prompt
      const systemPrompt = buildSystemPrompt(graphContext, context.projectType);

      // Call Grok
      const response = await chat([
        { role: 'system', content: systemPrompt },
        { role: 'user', content: prompt },
      ], {
        temperature: 0.7,
        maxTokens: 2048,
      });

      const duration = Date.now() - startTime;

      return {
        success: true,
        data: {
          response: response.content,
          meta: {
            model: response.model,
            usage: response.usage,
            duration,
          },
        },
      };
    } catch (error) {
      request.log.error(error);
      
      return reply.status(500).send({
        success: false,
        error: error instanceof Error ? error.message : 'Quick prompt failed',
      });
    }
  });

  /**
   * GET /chat/context/:pointId
   * Get graph context for a point (for debugging)
   */
  app.get<{
    Params: { pointId: string };
    Querystring: { sourceId: string };
  }>('/chat/context/:pointId', async (request, reply) => {
    try {
      const { pointId } = request.params;
      const { sourceId } = request.query;

      if (!sourceId) {
        return reply.status(400).send({
          success: false,
          error: 'sourceId query param required',
        });
      }

      // Verify access
      if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
        return reply.status(404).send({
          success: false,
          error: 'Source not found',
        });
      }

      const context = await fetchGraphContext(sourceId, pointId);

      return {
        success: true,
        data: context,
      };
    } catch (error) {
      request.log.error(error);
      
      return reply.status(500).send({
        success: false,
        error: error instanceof Error ? error.message : 'Failed to fetch context',
      });
    }
  });
}
