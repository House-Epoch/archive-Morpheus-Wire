/**
 * Polisher — Parallel Cluster LLM Processing
 * ============================================
 * Takes audit batches (graph-closeness grouped entities) and processes
 * them through the LLM for:
 *   1. Type verification & correction
 *   2. Alias confirmation/rejection
 *   3. Key field extraction (rubric-driven)
 *   4. Relationship identification within batch
 *
 * Each batch is an independent LLM call — batches can run in parallel
 * since entities within a batch share graph edges (context-complete).
 *
 * Input: AuditResult + script text
 * Output: Polished roster ready for Define Entities step
 */

import { chatJSON } from '../api/grok.js';
import { grabEntityContext } from '../extraction/context-grabber.js';
import type { EntityBatch } from '../audit/batch-grouper.js';
import type { AliasGroup } from '../audit/alias-detector.js';
import type { ScoredEntity } from '../audit/type-scorer.js';
import type { AuditResult } from '../audit/auditor.js';
import {
  getRubric,
  getFieldsForEntity,
  getImportanceTier,
  buildFieldInstructions,
  type PitchConfig,
  PITCH_DEFAULTS,
  STANDARD_DEFAULTS,
} from './rubrics.js';

// ─── Types ─────────────────────────────────────────────────

export interface PolishedEntity {
  /** Canonical entity name */
  name: string;
  /** Verified entity type */
  confirmedType: 'character' | 'location' | 'faction' | 'prop';
  /** Was the type corrected from the audit's deduction? */
  typeCorrection: { from: string; to: string; reason: string } | null;
  /** Confidence after LLM verification */
  confidence: number;
  /** Mention count from audit */
  mentionCount: number;
  /** Extracted fields per rubric */
  fields: Record<string, string>;
  /** Known aliases (confirmed by LLM) */
  aliases: string[];
  /** Relationships identified within batch context */
  relationships: Array<{
    target: string;
    type: string;
    description: string;
  }>;
}

export interface AliasVerdict {
  canonical: string;
  alias: string;
  confirmed: boolean;
  reason: string;
}

export interface BatchPolishResult {
  batchId: number;
  entities: PolishedEntity[];
  aliasVerdicts: AliasVerdict[];
  usage: { promptTokens: number; completionTokens: number; totalTokens: number };
}

export interface PolishResult {
  /** All polished entities across all batches */
  entities: PolishedEntity[];
  /** Alias verdicts across all batches */
  aliasVerdicts: AliasVerdict[];
  /** Type corrections made by LLM */
  typeCorrections: Array<{ name: string; from: string; to: string; reason: string }>;
  /** Stats summary */
  stats: {
    batchesProcessed: number;
    entitiesPolished: number;
    aliasesMerged: number;
    aliasesRejected: number;
    typeCorrections: number;
    totalTokens: number;
    estimatedCost: number;
  };
}

export interface PolishOptions {
  /** Max parallel LLM calls (default 3) */
  concurrency?: number;
  /** Pitch mode config (relaxed thresholds for short docs) */
  pitchMode?: boolean;
  /** Override pitch config */
  pitchConfig?: Partial<PitchConfig>;
  /** Temperature for LLM calls (default 0.2) */
  temperature?: number;
  /** Max tokens per batch response (default 4096) */
  maxTokens?: number;
  /** Skip alias verification (default false) */
  skipAliases?: boolean;
  /** Only verify types, skip field extraction (default false) */
  typeVerifyOnly?: boolean;
}

// ─── Prompt Builder ────────────────────────────────────────

/**
 * Build the system prompt for polish batch processing.
 */
function buildSystemPrompt(pitchMode: boolean): string {
  return `You are an expert story analyst verifying and refining an entity roster extracted from a creative work.

YOUR TASK:
1. VERIFY each entity's type. Valid types: character, location, faction, prop, OR discard.
   - "discard" = this is NOT an entity at all (verbs, adverbs, pronouns, common words, formatting artifacts). Remove it.
2. CONFIRM or REJECT alias candidates (are these two names the same entity?).
3. EXTRACT key fields for each entity using the provided rubric (skip for discards).
4. IDENTIFY relationships between entities in this batch.
5. CHECK FOR SECRET IDENTITIES: If two entities in this batch share many of the same connections/scenes but never appear together, they may be the SAME person under different names (alter ego, disguise, title). Flag these as alias verdicts.

RULES:
- Base ALL decisions on the provided text evidence. Do NOT invent information.
- If evidence is insufficient, say "unknown" rather than guessing.
- Keep field values CONCISE — short phrases, not paragraphs.
- For type corrections, provide clear reasoning.
- For alias verdicts, consider: do they ever appear together? Are they used interchangeably?
- Use "discard" for anything that is NOT a story entity: verbs (Looks, Turns, Gets), adverbs (Slowly, Together), pronouns (Someone, Nothing), common words (Better, Though), body parts (Ears, Hands), abstract concepts (Fear, Courage, Attention). These are parsing artifacts, NOT props.
- A "prop" is a specific, named, significant OBJECT in the story (sword, letter, vehicle). Generic words are discards, not props.
${pitchMode ? '\nPITCH MODE: This is a short document (pitch/summary). Be more lenient with type assignment. Accept entities with less evidence than you normally would.' : ''}

OUTPUT FORMAT:
Return valid JSON matching this schema exactly:
{
  "entities": [
    {
      "name": "Entity Name",
      "confirmedType": "character|location|faction|prop|discard",
      "typeCorrection": null or { "from": "...", "to": "...", "reason": "..." },
      "confidence": 0.0-1.0,
      "fields": { "field_name": "value", ... },
      "aliases": ["alias1", ...],
      "relationships": [
        { "target": "Other Entity", "type": "relationship_type", "description": "brief" }
      ]
    }
  ],
  "aliasVerdicts": [
    { "canonical": "Main Name", "alias": "Other Name", "confirmed": true/false, "reason": "..." }
  ]
}`;
}

/**
 * Build the user prompt for a specific batch.
 */
function buildBatchPrompt(
  batch: EntityBatch,
  scriptText: string,
  aliasCandidates: AliasGroup[],
  typeVerifyOnly: boolean
): string {
  const sections: string[] = [];

  // ── Section 1: Entity roster with evidence ──
  sections.push('═══ ENTITIES IN THIS BATCH ═══');

  for (const entityName of batch.entities) {
    const detail = batch.entityDetails.get(entityName);
    if (!detail) continue;

    const aliases = detail.name !== entityName ? [entityName] : [];
    const context = grabEntityContext(scriptText, entityName, aliases);

    // Build per-entity section
    const lines: string[] = [];
    lines.push(`\n── ${entityName} ──`);
    lines.push(`  Audit type: ${detail.deducedType} (${(detail.confidence * 100).toFixed(0)}% confident)`);
    lines.push(`  Mentions: ${detail.mentionCount}`);
    lines.push(`  Reasoning: ${detail.reasoning}`);

    if (!typeVerifyOnly) {
      // Determine rubric type — use the original wash type as a hint if audit type is uncertain
      let rubricType = detail.deducedType;
      if (rubricType === 'noise' || rubricType === 'partial' || rubricType === 'uncertain') {
        // Fall back to original wash type if it was specific
        if (detail.originalType === 'character' || detail.originalType === 'location' ||
            detail.originalType === 'faction' || detail.originalType === 'prop') {
          rubricType = detail.originalType;
        } else {
          rubricType = 'uncertain';
        }
      }
      const fieldInstructions = buildFieldInstructions(rubricType, detail.mentionCount);
      lines.push(`\n  RUBRIC:\n${fieldInstructions.split('\n').map(l => '    ' + l).join('\n')}`);
    }

    // Add evidence
    lines.push(`\n  EVIDENCE:`);
    lines.push(`  ${context.evidenceBlock.split('\n').join('\n  ')}`);

    sections.push(lines.join('\n'));
  }

  // ── Section 2: Alias candidates ──
  const batchAliases = aliasCandidates.filter(
    g => batch.entities.includes(g.canonical) ||
         g.aliases.some(a => batch.entities.includes(a))
  );

  if (batchAliases.length > 0) {
    sections.push('\n═══ ALIAS CANDIDATES TO VERIFY ═══');
    for (const group of batchAliases) {
      const signals = group.signals.map(s => `${s.type}: ${s.detail}`).join('; ');
      sections.push(
        `  "${group.canonical}" ← "${group.aliases.join('", "')}" ` +
        `(${(group.confidence * 100).toFixed(0)}% audit confidence)` +
        `\n    Signals: ${signals}`
      );
    }
  }

  // ── Section 3: Neighbor context ──
  if (batch.neighborContext.length > 0) {
    sections.push('\n═══ NEIGHBORING ENTITIES (for relationship context) ═══');
    sections.push(`  ${batch.neighborContext.join(', ')}`);
  }

  // ── Section 4: Instructions ──
  if (typeVerifyOnly) {
    sections.push('\n═══ INSTRUCTIONS ═══');
    sections.push('For each entity, verify the type and provide corrections if needed.');
    sections.push('Do NOT extract fields — only verify types and aliases.');
  }

  return sections.join('\n');
}

// ─── Batch Processor ──────────────────────────────────────

/**
 * Process a single batch through the LLM.
 */
async function processBatch(
  batch: EntityBatch,
  scriptText: string,
  aliasCandidates: AliasGroup[],
  options: PolishOptions
): Promise<BatchPolishResult> {
  const pitchMode = options.pitchMode ?? false;
  const typeVerifyOnly = options.typeVerifyOnly ?? false;

  const systemPrompt = buildSystemPrompt(pitchMode);
  const userPrompt = buildBatchPrompt(batch, scriptText, aliasCandidates, typeVerifyOnly);

  // Estimate needed tokens based on batch size
  const baseTokens = options.maxTokens ?? 4096;
  const entityCount = batch.entities.length;
  const maxTokens = Math.min(baseTokens * Math.ceil(entityCount / 5), 16384);

  const { data, usage } = await chatJSON<{
    entities: Array<{
      name: string;
      confirmedType: string;
      typeCorrection: { from: string; to: string; reason: string } | null;
      confidence: number;
      fields: Record<string, string>;
      aliases: string[];
      relationships: Array<{ target: string; type: string; description: string }>;
    }>;
    aliasVerdicts: Array<{
      canonical: string;
      alias: string;
      confirmed: boolean;
      reason: string;
    }>;
  }>(systemPrompt, userPrompt, {
    temperature: options.temperature ?? 0.2,
    maxTokens,
  });

  // Normalize response — filter out discards
  const allParsed = (data.entities ?? []).map(e => ({
    name: e.name,
    normalizedType: normalizeType(e.confirmedType),
    typeCorrection: e.typeCorrection ?? null,
    confidence: e.confidence ?? 0.5,
    mentionCount: batch.entityDetails.get(e.name)?.mentionCount ?? 0,
    fields: e.fields ?? {},
    aliases: e.aliases ?? [],
    relationships: e.relationships ?? [],
  }));

  // Separate discards from real entities
  const discarded = allParsed.filter(e => e.normalizedType === null);
  const entities: PolishedEntity[] = allParsed
    .filter(e => e.normalizedType !== null)
    .map(e => ({
      name: e.name,
      confirmedType: e.normalizedType as 'character' | 'location' | 'faction' | 'prop',
      typeCorrection: e.typeCorrection,
      confidence: e.confidence,
      mentionCount: e.mentionCount,
      fields: e.fields,
      aliases: e.aliases,
      relationships: e.relationships,
    }));

  if (discarded.length > 0) {
    console.log(`      Discarded ${discarded.length}: ${discarded.map(d => d.name).join(', ')}`);
  }

  const aliasVerdicts: AliasVerdict[] = (data.aliasVerdicts ?? []).map(v => ({
    canonical: v.canonical,
    alias: v.alias,
    confirmed: v.confirmed ?? false,
    reason: v.reason ?? '',
  }));

  return {
    batchId: batch.id,
    entities,
    aliasVerdicts,
    usage,
  };
}

/**
 * Normalize type string to valid type. Returns null for discards.
 */
function normalizeType(type: string): 'character' | 'location' | 'faction' | 'prop' | null {
  const t = type.toLowerCase().trim();
  if (t === 'discard' || t === 'noise' || t === 'remove' || t === 'none' || t === 'unknown') return null;
  if (t === 'character' || t === 'char') return 'character';
  if (t === 'location' || t === 'loc' || t === 'place') return 'location';
  if (t === 'faction' || t === 'fac' || t === 'group' || t === 'organization') return 'faction';
  if (t === 'prop' || t === 'object' || t === 'item' || t === 'artifact') return 'prop';
  return 'character'; // default fallback
}

// ─── Parallel Runner ──────────────────────────────────────

/**
 * Run polisher on all batches with parallel execution.
 */
async function runBatchesParallel(
  batches: EntityBatch[],
  scriptText: string,
  aliasCandidates: AliasGroup[],
  options: PolishOptions
): Promise<BatchPolishResult[]> {
  const concurrency = options.concurrency ?? 3;
  const results: BatchPolishResult[] = [];
  const total = batches.length;

  // Process in concurrent chunks
  for (let i = 0; i < total; i += concurrency) {
    const chunk = batches.slice(i, i + concurrency);
    const chunkIdx = Math.floor(i / concurrency) + 1;
    const totalChunks = Math.ceil(total / concurrency);

    console.log(`  Chunk ${chunkIdx}/${totalChunks}: batches ${chunk.map(b => b.id).join(', ')}...`);

    const chunkResults = await Promise.all(
      chunk.map(batch => processBatch(batch, scriptText, aliasCandidates, options))
    );

    for (const result of chunkResults) {
      results.push(result);
      const entities = result.entities.map(e => e.name).join(', ');
      const tokens = result.usage.totalTokens;
      console.log(`    Batch ${result.batchId}: ${result.entities.length} entities polished (${tokens} tokens)`);
    }
  }

  return results;
}

// ─── Main Polish Pipeline ─────────────────────────────────

/**
 * Run the full polish pipeline.
 *
 * @param auditResult - Result from the audit step
 * @param scriptText - The corrected script text
 * @param options - Polish configuration
 */
export async function runPolish(
  auditResult: AuditResult,
  scriptText: string,
  options: PolishOptions = {}
): Promise<PolishResult> {
  const pitchMode = options.pitchMode ?? false;
  const skipAliases = options.skipAliases ?? false;

  console.log(`\n${'═'.repeat(60)}`);
  console.log(`POLISH PIPELINE${pitchMode ? ' (PITCH MODE)' : ''}`);
  console.log(`${'═'.repeat(60)}\n`);

  // ── Pre-merge confirmed aliases: remove alias entities from batches ──
  // This ensures only canonical entities go through LLM (no duplicates)
  const confirmedAliasNames = new Set<string>();
  const canonicalAliasMap = new Map<string, string[]>(); // canonical → aliases

  for (const group of auditResult.confirmedAliases) {
    for (const alias of group.aliases) {
      confirmedAliasNames.add(alias);
    }
    const existing = canonicalAliasMap.get(group.canonical) ?? [];
    existing.push(...group.aliases);
    canonicalAliasMap.set(group.canonical, existing);
  }

  // Clean batches: remove alias entities, keep only canonicals
  const cleanedBatches = auditResult.batches.map(batch => ({
    ...batch,
    entities: batch.entities.filter(e => !confirmedAliasNames.has(e)),
  })).filter(b => b.entities.length > 0);

  const removedFromBatches = auditResult.batches.reduce((sum, b) => sum + b.entities.length, 0) -
    cleanedBatches.reduce((sum, b) => sum + b.entities.length, 0);

  console.log(`[1/4] Pre-merging ${auditResult.confirmedAliases.length} confirmed alias groups (removed ${removedFromBatches} duplicates from batches)`);
  for (const group of auditResult.confirmedAliases) {
    console.log(`  ${group.canonical} ← [${group.aliases.join(', ')}]`);
  }

  console.log(`\n[2/4] Batches to process: ${cleanedBatches.length}`);
  for (const b of cleanedBatches) {
    console.log(`  Batch ${b.id}: ${b.entities.length} entities (${b.reason})`);
  }

  // Collect alias candidates for verification
  const aliasCandidates = skipAliases ? [] : auditResult.aliaseCandidates;
  console.log(`\n[3/4] Alias candidates to verify: ${aliasCandidates.length}`);

  // Process all batches
  console.log(`\n[4/4] Processing batches (concurrency: ${options.concurrency ?? 3})...`);
  const batchResults = await runBatchesParallel(
    cleanedBatches,
    scriptText,
    aliasCandidates,
    options
  );

  // ── Merge results ──
  const allEntities: PolishedEntity[] = [];
  const allAliasVerdicts: AliasVerdict[] = [];
  let totalTokens = 0;

  for (const result of batchResults) {
    allEntities.push(...result.entities);
    allAliasVerdicts.push(...result.aliasVerdicts);
    totalTokens += result.usage.totalTokens;
  }

  // ── Apply alias merges ──
  const mergedAliases = allAliasVerdicts.filter(v => v.confirmed);
  const rejectedAliases = allAliasVerdicts.filter(v => !v.confirmed);

  // Merge confirmed aliases into canonical entities
  for (const verdict of mergedAliases) {
    const canonical = allEntities.find(e => e.name === verdict.canonical);
    if (canonical && !canonical.aliases.includes(verdict.alias)) {
      canonical.aliases.push(verdict.alias);
    }
    // Remove the alias entity if it was polished separately
    const aliasIdx = allEntities.findIndex(e => e.name === verdict.alias);
    if (aliasIdx !== -1) {
      allEntities.splice(aliasIdx, 1);
    }
  }

  // Also include confirmed aliases from audit (already merged)
  for (const group of auditResult.confirmedAliases) {
    const canonical = allEntities.find(e => e.name === group.canonical);
    if (canonical) {
      for (const alias of group.aliases) {
        if (!canonical.aliases.includes(alias)) {
          canonical.aliases.push(alias);
        }
      }
    }
  }

  // ── Track type corrections ──
  const typeCorrections = allEntities
    .filter(e => e.typeCorrection !== null)
    .map(e => ({
      name: e.name,
      from: e.typeCorrection!.from,
      to: e.typeCorrection!.to,
      reason: e.typeCorrection!.reason,
    }));

  // ── Cost estimation ──
  // Grok pricing: ~$0.01 per 1K tokens (approximate for grok-4-1-fast)
  const estimatedCost = totalTokens * 0.000010;

  // ── Summary ──
  const stats = {
    batchesProcessed: batchResults.length,
    entitiesPolished: allEntities.length,
    aliasesMerged: mergedAliases.length,
    aliasesRejected: rejectedAliases.length,
    typeCorrections: typeCorrections.length,
    totalTokens,
    estimatedCost,
  };

  console.log(`\n${'═'.repeat(60)}`);
  console.log(`POLISH COMPLETE`);
  console.log(`  Entities polished: ${stats.entitiesPolished}`);
  console.log(`  Type corrections: ${stats.typeCorrections}`);
  if (typeCorrections.length > 0) {
    for (const tc of typeCorrections) {
      console.log(`    ${tc.name}: ${tc.from} → ${tc.to} (${tc.reason})`);
    }
  }
  console.log(`  Aliases merged: ${stats.aliasesMerged}`);
  if (mergedAliases.length > 0) {
    for (const a of mergedAliases) {
      console.log(`    ${a.canonical} ← ${a.alias}`);
    }
  }
  console.log(`  Aliases rejected: ${stats.aliasesRejected}`);
  console.log(`  Total tokens: ${stats.totalTokens.toLocaleString()}`);
  console.log(`  Estimated cost: $${stats.estimatedCost.toFixed(4)}`);
  console.log(`${'═'.repeat(60)}\n`);

  return {
    entities: allEntities,
    aliasVerdicts: allAliasVerdicts,
    typeCorrections,
    stats,
  };
}
