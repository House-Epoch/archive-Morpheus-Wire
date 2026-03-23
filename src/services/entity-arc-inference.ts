/**
 * ENTITY ARC INFERENCE SERVICE (Master Spec §26)
 *
 * Detects character narrative arcs by analyzing CP1 presence.
 * Targets entities with 3+ episode appearances.
 *
 * Outputs per entity:
 *   - arcLabel: e.g. "Reluctant Hero to Tyrant"
 *   - phases[]: ordered arc phases with episode ranges
 *   - currentTrajectory: where the arc is heading
 *   - tensionPeak: which episode is the turning point
 *
 * Writes to entityArcTrajectories table.
 * Result feeds the Ask Actor system prompt for arc-aware responses.
 *
 * Uses Lite LLM (Grok) via model router.
 */

import { eq, sql, and, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  entities,
  points,
  sceneEntityPresence,
  sources,
} from '../db/schema.js';
import { entityArcTrajectories } from '../db/schema-v2.js';
import { routeModel, Operation } from './model-router.js';

// ============================================================
// TYPES
// ============================================================

export interface ArcPhase {
  episodeRange: string;
  description: string;
  dominantEmotion: string;
}

export interface EntityArcResult {
  entityId: string;
  entityName: string;
  arcLabel: string;
  phases: ArcPhase[];
  currentTrajectory: string;
  tensionPeak: string | null;
  episodeCount: number;
}

export interface ArcInferenceRunResult {
  sourceId: string;
  processed: number;
  skipped: number;
  results: EntityArcResult[];
}

// ============================================================
// MAIN ENTRY POINT
// ============================================================

/**
 * Run arc inference for all qualifying entities in a source.
 *
 * Qualifying = entities with 3+ CP1 (episode) appearances based
 * on scene_entity_presence joined through GP1 -> CP1 hierarchy.
 */
export async function runEntityArcInference(sourceId: string): Promise<ArcInferenceRunResult> {
  // 1. Find entities with 3+ episode appearances
  const qualifyingEntities = await findQualifyingEntities(sourceId);

  if (qualifyingEntities.length === 0) {
    return { sourceId, processed: 0, skipped: 0, results: [] };
  }

  const { provider, model } = routeModel(Operation.ENTITY_ARC_INFERENCE);
  const results: EntityArcResult[] = [];
  let skipped = 0;

  // 2. For each qualifying entity, gather presence data and infer arc
  for (const entity of qualifyingEntities) {
    try {
      const presenceData = await gatherEntityPresence(entity.entityId, sourceId);
      if (!presenceData) {
        skipped++;
        continue;
      }

      const prompt = buildArcPrompt(entity.entityName, presenceData);
      const rawResponse = await callLLM(provider, model, prompt);
      const arcData = parseArcResponse(rawResponse);

      if (!arcData) {
        skipped++;
        continue;
      }

      const result: EntityArcResult = {
        entityId: entity.entityId,
        entityName: entity.entityName,
        arcLabel: arcData.arcLabel,
        phases: arcData.phases,
        currentTrajectory: arcData.currentTrajectory,
        tensionPeak: arcData.tensionPeak,
        episodeCount: entity.episodeCount,
      };

      // 3. Upsert into entityArcTrajectories
      await upsertArcTrajectory(result, sourceId);
      results.push(result);
    } catch (err) {
      console.error(`[ArcInference] Failed for entity ${entity.entityName}:`, err);
      skipped++;
    }
  }

  return {
    sourceId,
    processed: results.length,
    skipped,
    results,
  };
}

// ============================================================
// ENTITY QUALIFICATION QUERY
// ============================================================

interface QualifyingEntity {
  entityId: string;
  entityName: string;
  episodeCount: number;
}

/**
 * Find entities appearing in 3+ distinct CP1 episodes.
 * Joins scene_entity_presence (GP1 scenes) up to their CP1 parents.
 */
async function findQualifyingEntities(sourceId: string): Promise<QualifyingEntity[]> {
  const rows = await db
    .select({
      entityId: sceneEntityPresence.entityId,
      entityName: entities.name,
      episodeCount: sql<number>`COUNT(DISTINCT ${points.parentId})`.as('episode_count'),
    })
    .from(sceneEntityPresence)
    .innerJoin(points, eq(sceneEntityPresence.pointId, points.id))
    .innerJoin(entities, eq(sceneEntityPresence.entityId, entities.id))
    .where(
      and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'grain'),
        eq(entities.entityType, 'character'),
      ),
    )
    .groupBy(sceneEntityPresence.entityId, entities.name)
    .having(sql`COUNT(DISTINCT ${points.parentId}) >= 3`);

  return rows.map((r) => ({
    entityId: r.entityId,
    entityName: r.entityName,
    episodeCount: Number(r.episodeCount),
  }));
}

// ============================================================
// PRESENCE DATA GATHERING
// ============================================================

async function gatherEntityPresence(
  entityId: string,
  sourceId: string,
): Promise<string | null> {
  // Get all GP1 scenes where this entity appears, grouped by CP1 episode
  const rows = await db
    .select({
      sceneTitle: points.title,
      sceneSummary: points.summary,
      role: sceneEntityPresence.role,
      episodeId: points.parentId,
    })
    .from(sceneEntityPresence)
    .innerJoin(points, eq(sceneEntityPresence.pointId, points.id))
    .where(
      and(
        eq(sceneEntityPresence.entityId, entityId),
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'grain'),
      ),
    )
    .orderBy(points.ordinal);

  if (rows.length === 0) return null;

  // Fetch episode titles for context
  const episodeIds = [...new Set(rows.map((r) => r.episodeId).filter(Boolean))] as string[];
  const episodes = episodeIds.length > 0
    ? await db
        .select({ id: points.id, title: points.title, ordinal: points.ordinal })
        .from(points)
        .where(inArray(points.id, episodeIds))
    : [];

  const episodeMap = new Map(episodes.map((e) => [e.id, e]));

  // Group scenes by episode
  const byEpisode = new Map<string, typeof rows>();
  for (const row of rows) {
    const epId = row.episodeId || 'unknown';
    if (!byEpisode.has(epId)) byEpisode.set(epId, []);
    byEpisode.get(epId)!.push(row);
  }

  const sections: string[] = [];
  for (const [epId, scenes] of byEpisode) {
    const ep = episodeMap.get(epId);
    const epLabel = ep ? `Episode ${ep.ordinal ?? '?'}: ${ep.title || 'Untitled'}` : 'Unknown Episode';
    const sceneLines = scenes
      .map((s) => `  - [${s.role || 'present'}] ${s.sceneTitle || 'Untitled'}: ${(s.sceneSummary || '').slice(0, 200)}`)
      .join('\n');
    sections.push(`${epLabel}\n${sceneLines}`);
  }

  return sections.join('\n\n');
}

// ============================================================
// PROMPT BUILDER
// ============================================================

function buildArcPrompt(entityName: string, presenceData: string): string {
  return `You are a narrative analyst. Analyze the character arc for "${entityName}" based on their episode appearances below.

Respond in JSON format ONLY:
{
  "arcLabel": "Short arc summary, e.g. 'Reluctant Hero to Tyrant'",
  "phases": [
    {
      "episodeRange": "EP1-EP3",
      "description": "What happens in this phase of the arc",
      "dominantEmotion": "Primary emotional state"
    }
  ],
  "currentTrajectory": "Where the character arc is currently heading — 1-2 sentences",
  "tensionPeak": "Which episode is the arc's turning point (or null if none yet)"
}

CHARACTER APPEARANCES:
${presenceData.slice(0, 6000)}

JSON RESPONSE:`;
}

// ============================================================
// RESPONSE PARSER
// ============================================================

function parseArcResponse(response: string): {
  arcLabel: string;
  phases: ArcPhase[];
  currentTrajectory: string;
  tensionPeak: string | null;
} | null {
  try {
    const jsonMatch = response.match(/\{[\s\S]*\}/);
    if (jsonMatch) {
      const parsed = JSON.parse(jsonMatch[0]);
      if (!parsed.arcLabel || !parsed.phases || !parsed.currentTrajectory) return null;
      return {
        arcLabel: String(parsed.arcLabel),
        phases: Array.isArray(parsed.phases) ? parsed.phases : [],
        currentTrajectory: String(parsed.currentTrajectory),
        tensionPeak: parsed.tensionPeak ? String(parsed.tensionPeak) : null,
      };
    }
  } catch {
    console.error('[ArcInference] Failed to parse LLM response');
  }
  return null;
}

// ============================================================
// DB UPSERT
// ============================================================

async function upsertArcTrajectory(result: EntityArcResult, sourceId: string): Promise<void> {
  const [existing] = await db
    .select({ id: entityArcTrajectories.id })
    .from(entityArcTrajectories)
    .where(
      and(
        eq(entityArcTrajectories.entityId, result.entityId),
        eq(entityArcTrajectories.sourceId, sourceId),
      ),
    )
    .limit(1);

  const values = {
    arcLabel: result.arcLabel,
    phases: result.phases,
    currentTrajectory: result.currentTrajectory,
    tensionPeak: result.tensionPeak,
    episodeCount: result.episodeCount,
    updatedAt: new Date(),
  };

  if (existing) {
    await db
      .update(entityArcTrajectories)
      .set(values)
      .where(eq(entityArcTrajectories.id, existing.id));
  } else {
    await db
      .insert(entityArcTrajectories)
      .values({
        entityId: result.entityId,
        sourceId,
        ...values,
      });
  }
}

// ============================================================
// LLM CALLERS
// ============================================================

async function callLLM(
  provider: 'anthropic' | 'xai',
  model: string,
  prompt: string,
): Promise<string> {
  if (provider === 'xai') {
    return callGrok(model, prompt);
  }
  return callAnthropic(model, prompt);
}

async function callGrok(model: string, prompt: string): Promise<string> {
  const apiKey = process.env.XAI_API_KEY || process.env.GROK_API_KEY;
  if (!apiKey) throw new Error('XAI_API_KEY not configured');

  const response = await fetch('https://api.x.ai/v1/chat/completions', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      model,
      messages: [{ role: 'user', content: prompt }],
      temperature: 0.3,
      max_tokens: 1500,
    }),
  });

  if (!response.ok) {
    throw new Error(`Grok API error: ${response.status} ${response.statusText}`);
  }

  const data = await response.json() as any;
  return data.choices?.[0]?.message?.content || '';
}

async function callAnthropic(model: string, prompt: string): Promise<string> {
  const apiKey = process.env.ANTHROPIC_API_KEY;
  if (!apiKey) throw new Error('ANTHROPIC_API_KEY not configured');

  const Anthropic = (await import('@anthropic-ai/sdk')).default;
  const client = new Anthropic({ apiKey });

  const response = await client.messages.create({
    model,
    max_tokens: 1500,
    messages: [{ role: 'user', content: prompt }],
  });

  const block = response.content[0];
  return block.type === 'text' ? block.text : '';
}
