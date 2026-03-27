/**
 * WORLD RESYNTHESIS SERVICE (Master Spec §26)
 *
 * Diff-aware world parameter update. Triggers:
 *   - CP2/CP3 stale clear (summary regenerated)
 *   - Manual "Rebuild World" button
 *   - cp1RegensSinceLastSync >= 5
 *
 * Compares the current 25-field worldContext row against new LLM output
 * and only writes changed fields (diff-aware upsert).
 *
 * Uses Lite LLM (Grok) via model router.
 */

import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { worldContext, points, sources, entities, entitySubEntries } from '../db/schema.js';
import {
  buildWorldSubEntries,
  normalizeNarrativeFieldInput,
  WORLD_ENTITY_NAME,
} from '../lib/narrative-model.js';
import { routeModel, Operation } from './model-router.js';

// ============================================================
// TYPES
// ============================================================

/** All mutable world-context fields (excludes id, sourceId). */
export interface WorldParameters {
  era: string | null;
  culture: string | null;
  clothingNorms: string | null;
  architectureStyle: string | null;
  colorPalette: string | null;
  lightingStyle: string | null;
  mood: string | null;
  technologyLevel: string | null;
  technologyItems: string | null;
  infrastructure: string | null;
  biome: string | null;
  climate: string | null;
  floraDesc: string | null;
  naturalMood: string | null;
  timeDistribution: unknown | null;
  rawJson: unknown | null;
}

export interface ResynthesisResult {
  sourceId: string;
  changedFields: string[];
  totalFields: number;
  skipped: boolean;
}

// World parameter field keys for diffing
const WORLD_FIELDS: (keyof WorldParameters)[] = [
  'era', 'culture', 'clothingNorms', 'architectureStyle', 'colorPalette',
  'lightingStyle', 'mood', 'technologyLevel', 'technologyItems',
  'infrastructure', 'biome', 'climate', 'floraDesc', 'naturalMood',
  'timeDistribution', 'rawJson',
];

// ============================================================
// MAIN ENTRY POINT
// ============================================================

/**
 * Run a diff-aware world resynthesis for a source.
 *
 * 1. Gather CP2/CP1 summaries as context.
 * 2. Send to Lite LLM to derive world parameters.
 * 3. Compare against existing worldContext row.
 * 4. Only update fields that actually changed.
 */
export async function runWorldResynthesis(sourceId: string): Promise<ResynthesisResult> {
  // 1. Gather context from point summaries (CP2 + CP1)
  const summaryContext = await gatherWorldContext(sourceId);

  if (!summaryContext) {
    return { sourceId, changedFields: [], totalFields: WORLD_FIELDS.length, skipped: true };
  }

  // 2. Call Lite LLM for new world parameters
  const { provider, model } = routeModel(Operation.WORLD_RESYNTHESIS);
  const prompt = buildResynthesisPrompt(summaryContext);
  const rawResponse = await callLLM(provider, model, prompt);
  const newParams = parseWorldResponse(rawResponse);

  // 3. Fetch current world context
  const [existing] = await db
    .select()
    .from(worldContext)
    .where(eq(worldContext.sourceId, sourceId))
    .limit(1);

  // 4. Diff and update only changed fields
  const changedFields: string[] = [];
  const updates: Record<string, unknown> = {};

  for (const field of WORLD_FIELDS) {
    const oldVal = existing ? (existing as any)[field] : null;
    const newVal = (newParams as any)[field];

    if (newVal != null && JSON.stringify(oldVal) !== JSON.stringify(newVal)) {
      changedFields.push(field);
      updates[field] = newVal;
    }
  }

  if (changedFields.length === 0) {
    return { sourceId, changedFields: [], totalFields: WORLD_FIELDS.length, skipped: false };
  }

  if (existing) {
    await db
      .update(worldContext)
      .set(updates)
      .where(eq(worldContext.sourceId, sourceId));
  } else {
    await db
      .insert(worldContext)
      .values({ sourceId, ...updates } as any);
  }

  await syncWorldEntitySubEntries(sourceId, {
    ...(existing as Record<string, unknown> | undefined),
    ...newParams,
  });

  return {
    sourceId,
    changedFields,
    totalFields: WORLD_FIELDS.length,
    skipped: false,
  };
}

// ============================================================
// CONTEXT GATHERING
// ============================================================

async function gatherWorldContext(sourceId: string): Promise<string | null> {
  // Gather CP2 and CP1 summaries that describe the world
  const cpSummaries = await db
    .select({
      title: points.title,
      summary: points.summary,
      coarseLevel: points.coarseLevel,
      pointType: points.pointType,
    })
    .from(points)
    .where(eq(points.sourceId, sourceId))
    .orderBy(points.coarseLevel, points.ordinal);

  const relevantSummaries = cpSummaries.filter(
    (p) => p.summary && (p.coarseLevel === 1 || p.coarseLevel === 2),
  );

  if (relevantSummaries.length === 0) return null;

  return relevantSummaries
    .map((p) => `[${p.pointType || `CP${p.coarseLevel}`}] ${p.title || 'Untitled'}\n${p.summary}`)
    .join('\n\n---\n\n');
}

async function syncWorldEntitySubEntries(
  sourceId: string,
  worldData: Record<string, unknown>,
): Promise<void> {
  const [sourceRow] = await db
    .select({ projectId: sources.projectId })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);

  if (!sourceRow?.projectId) return;

  let [worldEntity] = await db
    .select({ id: entities.id })
    .from(entities)
    .where(
      and(
        eq(entities.projectId, sourceRow.projectId),
        eq(entities.entityType, 'world'),
        eq(entities.name, WORLD_ENTITY_NAME),
      ),
    )
    .limit(1);

  if (!worldEntity) {
    [worldEntity] = await db
      .insert(entities)
      .values({
        projectId: sourceRow.projectId,
        sourceId,
        name: WORLD_ENTITY_NAME,
        entityType: 'world',
        tag: 'wld_world',
        isNoise: false,
      })
      .returning({ id: entities.id });
  }

  if (!worldEntity) return;

  for (const entry of buildWorldSubEntries(worldData)) {
    const normalized = normalizeNarrativeFieldInput(entry.fieldName, entry.value, {
      scopeHint: 'world',
      categoryHint: entry.category,
    });
    if (!normalized || normalized.temporal) continue;

    const [existingEntry] = await db
      .select({ id: entitySubEntries.id })
      .from(entitySubEntries)
      .where(
        and(
          eq(entitySubEntries.entityId, worldEntity.id),
          eq(entitySubEntries.fieldName, normalized.fieldName),
        ),
      )
      .limit(1);

    if (existingEntry) {
      await db
        .update(entitySubEntries)
        .set({
          fieldCategory: normalized.category,
          value: normalized.value,
          origin: 'enrichment',
          updatedAt: new Date(),
        })
        .where(eq(entitySubEntries.id, existingEntry.id));
    } else {
      await db.insert(entitySubEntries).values({
        entityId: worldEntity.id,
        fieldCategory: normalized.category,
        fieldName: normalized.fieldName,
        value: normalized.value,
        origin: 'enrichment',
      });
    }
  }
}

// ============================================================
// PROMPT BUILDER
// ============================================================

function buildResynthesisPrompt(context: string): string {
  return `You are a world-building analyst for a narrative project. Based on the following story summaries, derive the world parameters.

Respond in JSON format ONLY with these fields (use null for fields you cannot determine):
{
  "era": "time period / historical era",
  "culture": "dominant cultural influences",
  "clothingNorms": "typical clothing descriptions",
  "architectureStyle": "architectural style / building descriptions",
  "colorPalette": "dominant color themes in the world",
  "lightingStyle": "typical lighting / atmosphere",
  "mood": "overall tonal mood of the world",
  "technologyLevel": "tech sophistication level",
  "technologyItems": "specific technology mentioned",
  "infrastructure": "transportation / infrastructure details",
  "biome": "ecosystem type",
  "climate": "weather / climate patterns",
  "floraDesc": "vegetation / plant life descriptions",
  "naturalMood": "mood of natural environments",
  "timeDistribution": null,
  "rawJson": null
}

STORY SUMMARIES:
${context.slice(0, 8000)}

JSON RESPONSE:`;
}

// ============================================================
// RESPONSE PARSER
// ============================================================

function parseWorldResponse(response: string): Partial<WorldParameters> {
  try {
    const jsonMatch = response.match(/\{[\s\S]*\}/);
    if (jsonMatch) {
      const parsed = JSON.parse(jsonMatch[0]);
      const result: Partial<WorldParameters> = {};
      for (const field of WORLD_FIELDS) {
        if (parsed[field] !== undefined && parsed[field] !== null) {
          (result as any)[field] = parsed[field];
        }
      }
      return result;
    }
  } catch {
    console.error('[WorldResynthesis] Failed to parse LLM response');
  }
  return {};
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
      max_tokens: 2000,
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
    max_tokens: 2000,
    messages: [{ role: 'user', content: prompt }],
  });

  const block = response.content[0];
  return block.type === 'text' ? block.text : '';
}
