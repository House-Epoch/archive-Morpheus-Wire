/**
 * Enrich Profile Pipeline — Grok 4-1-Fast Concurrent Field Generation
 * ====================================================================
 * For each resolved entity, generates concise potential labels
 * for every schema field using Grok 4-1-Fast API. No hard char cap.
 *
 * Full context stack per field:
 *   - world_params (from World Synthesis)
 *   - graph signals (pagerank, community, betweenness)
 *   - temporal position (entry point, span)
 *   - story text evidence (mentions, dialogue, scenes)
 *   - roster context (relationships, aliases)
 *
 * Wave-based execution for optimal enrichment:
 *   Wave 1 — foundational fields (role, race, age, physiology, personality...)
 *   Wave 2 — derived fields (appearance, arcs) enriched by wave 1 context
 *
 * All fields within a wave fire concurrently for maximum speed.
 * NEVER outputs "unknown" — always infers from available context.
 * Cost: ~$0.01-0.05 per full script (32 entities × 13 fields)
 */

import type Database from 'better-sqlite3';
import { chat } from '../api/claude-cli.js';
import { insertEntityProfile } from '../context/db.js';
import {
  getProfileFields,
  buildFieldPrompt,
  buildWorldSummary,
  cleanFieldOutput,
} from './field-prompts.js';
import type { FieldPromptContext, FieldDef } from './field-prompts.js';
import { grabEntityContext } from '../extraction/context-grabber.js';
import { isStopwordEntity } from '../narrative/narrative-engine.js';

// ─── Types ─────────────────────────────────────────────────

export interface PolishedEntityInput {
  name: string;
  confirmedType: 'character' | 'location' | 'faction' | 'prop';
  confidence: number;
  mentionCount: number;
  fields: Record<string, string>;
  aliases: string[];
  relationships: Array<{ target: string; type: string; description?: string }>;
}

export interface ProfileOptions {
  /** Only profile entities of these types */
  types?: ('character' | 'location' | 'faction' | 'prop')[];
  /** Only profile specific entities by name */
  entities?: string[];
  /** Max tokens per field generation (overrides field defaults) */
  maxTokensPerField?: number;
  /** Skip fields that already have profile values in DB */
  skipExisting?: boolean;
  /** Temperature for generation (default 0.2) */
  temperature?: number;
  /** Max concurrent API requests (default 50) */
  concurrency?: number;
}

export interface ProfileResult {
  entitiesProcessed: number;
  fieldsGenerated: number;
  fieldsSkipped: number;
  totalTokens: number;
  promptTokens: number;
  completionTokens: number;
  totalDurationMs: number;
  errors: Array<{ entity: string; field: string; error: string }>;
}

// ─── Work Item ───────────────────────────────────────────

interface FieldWorkItem {
  entityName: string;
  entityType: 'character' | 'location' | 'faction' | 'prop';
  field: FieldDef;
  promptContext: FieldPromptContext;
}

// ─── Concurrency Pool ────────────────────────────────────

async function pool<T>(
  items: T[],
  fn: (item: T) => Promise<void>,
  concurrency: number
): Promise<void> {
  let idx = 0;
  const workers = Array.from(
    { length: Math.min(concurrency, items.length) },
    async () => {
      while (idx < items.length) {
        const i = idx++;
        if (i < items.length) {
          await fn(items[i]);
        }
      }
    }
  );
  await Promise.all(workers);
}

// ─── Profile Pipeline ──────────────────────────────────────

/**
 * Run the Enrich Profile pipeline.
 * Generates ≤100 char potential labels for each entity field via Grok API.
 * Full context: world_params + graph signals + story text + roster.
 * Never outputs "unknown" — always infers from context.
 */
export async function runProfile(
  db: Database.Database,
  scriptText: string,
  polishedEntities: PolishedEntityInput[],
  options: ProfileOptions = {}
): Promise<ProfileResult> {
  const {
    types,
    entities: entityFilter,
    maxTokensPerField,
    skipExisting = true,
    temperature = 0.2,
    concurrency: maxConcurrency = 50,
  } = options;

  const startTime = Date.now();

  console.log(`\n${'═'.repeat(60)}`);
  console.log('PROFILE PIPELINE — Grok 4-1-Fast (Concurrent)');
  console.log(`${'═'.repeat(60)}\n`);

  // ─── Filter and sort entities ────────────────────────
  let entities = [...polishedEntities];

  // ─── Strip stopword false-positives ─────────────────
  const beforeStopword = entities.length;
  entities = entities.filter(e => !isStopwordEntity(e.name));
  const stopwordRemoved = beforeStopword - entities.length;
  if (stopwordRemoved > 0) {
    console.log(`  Skipped ${stopwordRemoved} stopword entity(ies) (e.g. "wait", "look")`);
  }

  if (types && types.length > 0) {
    entities = entities.filter(e => types.includes(e.confirmedType));
  }

  if (entityFilter && entityFilter.length > 0) {
    const filterLower = entityFilter.map(n => n.toLowerCase());
    entities = entities.filter(e => filterLower.includes(e.name.toLowerCase()));
  }

  entities.sort((a, b) => b.mentionCount - a.mentionCount);

  console.log(`[1/4] ${entities.length} entities to process`);
  if (types) console.log(`  Type filter: ${types.join(', ')}`);
  if (entityFilter) console.log(`  Name filter: ${entityFilter.join(', ')}`);
  console.log();

  // ─── Load context data ───────────────────────────────
  console.log('[2/4] Loading context...');

  let worldSummary = '';
  try {
    const worldRow = db.prepare('SELECT * FROM world_params WHERE id = 1').get() as Record<string, unknown> | undefined;
    worldSummary = buildWorldSummary(worldRow ?? null);
  } catch { /* no world params */ }

  // world_params is now populated by world synthesis before entity profiles run.
  // buildWorldSummary reads all populated fields from world_params directly — no separate table needed.

  const graphSignalsMap = new Map<string, {
    pagerank: number; community: string;
    importance: number; betweenness: number;
  }>();
  try {
    const signals = db.prepare('SELECT * FROM graph_signals').all() as Array<{
      entity_name: string; pagerank: number; community_id: string;
      importance_composite: number; betweenness: number;
    }>;
    for (const s of signals) {
      graphSignalsMap.set(s.entity_name.toLowerCase(), {
        pagerank: s.pagerank,
        community: s.community_id,
        importance: s.importance_composite,
        betweenness: s.betweenness,
      });
    }
  } catch { /* no graph signals */ }

  const temporalMap = new Map<string, { firstSegment: string; presenceRatio: number }>();
  try {
    const positions = db.prepare('SELECT * FROM temporal_positions').all() as Array<{
      entity_name: string; first_segment: string; presence_ratio: number;
    }>;
    for (const p of positions) {
      temporalMap.set(p.entity_name.toLowerCase(), {
        firstSegment: p.first_segment,
        presenceRatio: p.presence_ratio,
      });
    }
  } catch { /* no temporal data */ }

  // ─── Check existing profiles (template-aware) ──────────
  // Skip fields that already have values AND are NOT empty templates.
  // Empty template rows (knowledge_state='empty', field_value=NULL) should NOT be skipped.
  const existingProfiles = new Set<string>();
  if (skipExisting) {
    try {
      const rows = db.prepare(
        `SELECT entity_name, field_name FROM entity_profiles
         WHERE field_value IS NOT NULL AND knowledge_state != 'empty'`
      ).all() as Array<{
        entity_name: string; field_name: string;
      }>;
      for (const r of rows) {
        existingProfiles.add(`${r.entity_name}::${r.field_name}`);
      }
    } catch { /* table might not exist */ }
  }

  // ─── Build work items split by wave ─────────────────
  console.log('[3/4] Building prompts...');

  const wave1Items: FieldWorkItem[] = [];
  const wave2Items: FieldWorkItem[] = [];
  let skippedCount = 0;

  for (const entity of entities) {
    const fields = getProfileFields(entity.confirmedType);
    if (fields.length === 0) continue;

    // Grab evidence block once per entity
    let evidenceBlock = '';
    try {
      const ctx = grabEntityContext(scriptText, entity.name, entity.aliases ?? []);
      evidenceBlock = ctx.evidenceBlock;
    } catch {
      evidenceBlock = '(no evidence available)';
    }

    const graphSignals = graphSignalsMap.get(entity.name.toLowerCase()) ?? {};
    const temporal = temporalMap.get(entity.name.toLowerCase()) ?? {};

    for (const field of fields) {
      const profileKey = `${entity.name}::${field.name}`;
      if (skipExisting && existingProfiles.has(profileKey)) {
        skippedCount++;
        continue;
      }

      const promptContext: FieldPromptContext = {
        entityName: entity.name,
        entityType: entity.confirmedType,
        fieldName: field.name,
        evidenceBlock,
        worldSummary,
        graphSignals,
        temporal,
        existingFields: { ...(entity.fields ?? {}) }, // clone so wave 2 can enrich
        relationships: entity.relationships ?? [],
        aliases: entity.aliases ?? [],
      };

      const target = field.wave === 2 ? wave2Items : wave1Items;
      target.push({ entityName: entity.name, entityType: entity.confirmedType, field, promptContext });
    }
  }

  const totalItems = wave1Items.length + wave2Items.length;
  console.log(`  Wave 1: ${wave1Items.length} foundational fields`);
  console.log(`  Wave 2: ${wave2Items.length} derived fields`);
  console.log(`  Skipped: ${skippedCount} (existing)`);
  console.log(`  Concurrency: ${maxConcurrency}`);
  console.log();

  // ─── Result tracking ──────────────────────────────────
  const result: ProfileResult = {
    entitiesProcessed: 0,
    fieldsGenerated: 0,
    fieldsSkipped: skippedCount,
    totalTokens: 0,
    promptTokens: 0,
    completionTokens: 0,
    totalDurationMs: 0,
    errors: [],
  };

  const entityTracker = new Set<string>();

  // ─── Execute single field via Grok API ─────────────────
  async function executeField(item: FieldWorkItem): Promise<void> {
    try {
      const messages = buildFieldPrompt(item.promptContext);
      const effectiveMaxTokens = maxTokensPerField ?? item.field.maxTokens;

      const response = await chat(
        messages as any, // ChatMessage[] → ChatCompletionMessageParam[]
        { temperature, maxTokens: effectiveMaxTokens }
      );

      let value = cleanFieldOutput(response.content, item.field);
      if (!value || value.length === 0) value = 'inferred: not determined';

      insertEntityProfile(
        db, item.entityName, item.entityType,
        item.field.name, value, 'api', 'grok-4-1-fast',
        'potential', 'fuzzy'
      );

      result.fieldsGenerated++;
      result.promptTokens += response.usage.promptTokens;
      result.completionTokens += response.usage.completionTokens;
      result.totalTokens += response.usage.totalTokens;
      entityTracker.add(item.entityName);
    } catch (error) {
      const errMsg = error instanceof Error ? error.message : String(error);
      result.errors.push({ entity: item.entityName, field: item.field.name, error: errMsg });
    }
  }

  // ─── Wave 1: Foundational fields ───────────────────────
  if (wave1Items.length > 0) {
    console.log(`[4/4] Wave 1: ${wave1Items.length} fields (${maxConcurrency} concurrent)...`);
    const wave1Results = new Map<string, Map<string, string>>();
    let w1done = 0;

    await pool(wave1Items, async (item) => {
      try {
        const messages = buildFieldPrompt(item.promptContext);
        const effectiveMaxTokens = maxTokensPerField ?? item.field.maxTokens;

        const response = await chat(
          messages as any,
          { temperature, maxTokens: effectiveMaxTokens }
        );

        let value = cleanFieldOutput(response.content, item.field);
        if (!value || value.length === 0) value = 'inferred: not determined';

        insertEntityProfile(
          db, item.entityName, item.entityType,
          item.field.name, value, 'api', 'grok-4-1-fast',
          'potential', 'fuzzy'
        );

        // Track for wave 2 enrichment
        if (!wave1Results.has(item.entityName)) {
          wave1Results.set(item.entityName, new Map());
        }
        wave1Results.get(item.entityName)!.set(item.field.name, value);

        result.fieldsGenerated++;
        result.promptTokens += response.usage.promptTokens;
        result.completionTokens += response.usage.completionTokens;
        result.totalTokens += response.usage.totalTokens;
        entityTracker.add(item.entityName);
      } catch (error) {
        const errMsg = error instanceof Error ? error.message : String(error);
        result.errors.push({ entity: item.entityName, field: item.field.name, error: errMsg });
      }

      w1done++;
      if (w1done % 20 === 0 || w1done === wave1Items.length) {
        console.log(`    ${w1done}/${wave1Items.length} done`);
      }
    }, maxConcurrency);

    // ─── Enrich wave 2 contexts with wave 1 results ─────
    for (const item of wave2Items) {
      const w1 = wave1Results.get(item.entityName);
      if (w1) {
        for (const [k, v] of w1) {
          item.promptContext.existingFields[k] = v;
        }
      }
    }
  }

  // ─── Wave 2: Derived fields ────────────────────────────
  if (wave2Items.length > 0) {
    console.log(`\n  Wave 2: ${wave2Items.length} derived fields (enriched by wave 1)...`);
    let w2done = 0;

    await pool(wave2Items, async (item) => {
      await executeField(item);

      w2done++;
      if (w2done % 10 === 0 || w2done === wave2Items.length) {
        console.log(`    ${w2done}/${wave2Items.length} done`);
      }
    }, maxConcurrency);
  }

  // ─── Summary ──────────────────────────────────────────
  result.entitiesProcessed = entityTracker.size;
  result.totalDurationMs = Date.now() - startTime;

  console.log(`\n${'═'.repeat(60)}`);
  console.log('PROFILE COMPLETE');
  console.log(`  Entities: ${result.entitiesProcessed}`);
  console.log(`  Fields generated: ${result.fieldsGenerated}`);
  console.log(`  Fields skipped: ${result.fieldsSkipped}`);
  console.log(`  Tokens: ${result.promptTokens} prompt + ${result.completionTokens} completion = ${result.totalTokens} total`);
  console.log(`  Duration: ${(result.totalDurationMs / 1000).toFixed(1)}s`);
  if (result.fieldsGenerated > 0) {
    console.log(`  Avg: ${(result.totalDurationMs / result.fieldsGenerated).toFixed(0)}ms/field`);
  }
  if (result.errors.length > 0) {
    console.log(`  Errors: ${result.errors.length}`);
    for (const e of result.errors.slice(0, 5)) {
      console.log(`    ${e.entity}.${e.field}: ${e.error}`);
    }
  }
  console.log(`  Model: grok-4-1-fast`);
  console.log(`${'═'.repeat(60)}\n`);

  return result;
}
