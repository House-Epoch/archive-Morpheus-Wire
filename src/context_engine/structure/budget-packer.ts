/**
 * Budget Packer — 3-Tier Token Representation + Priority Waterfall
 * ================================================================
 * Ported from Glyph Breadcrumb RAG:
 *   archived/poc/src/context/budget-packer.ts
 *   archived/poc/src/context/manifest.ts
 *
 * 3-tier token representation system:
 *   FULL:    Complete entity profile (all fields) — variable tokens
 *   SUMMARY: Key fields only (name, role, type, core traits) — ~50-100 tokens
 *   MINIMAL: Name + type + one-liner — ~10-20 tokens
 *
 * Priority waterfall:
 *   P1 (world-params):     Never cut, always full
 *   P2 (characters/locations): Full if room, compress to summary
 *   P3 (factions/props):   Summary if room, minimal if tight
 *   P4 (secondary):        Minimal only if room
 *
 * Uses Lucid Lines' entity types and enrichment output.
 */

import type { EnrichedEntity, WorldContext } from '../types.js';

// ═══════════════════════════════════════════════════════════════════════════════
// TYPES
// ═══════════════════════════════════════════════════════════════════════════════

export type TokenTier = 'full' | 'summary' | 'minimal';
export type BudgetPriority = 'p1' | 'p2' | 'p3' | 'p4';

export interface TokenEstimates {
  full: number;
  summary: number;
  minimal: number;
}

export interface ManifestEntry {
  entityId: string;
  entityType: string;
  name: string;
  tokenEstimates: TokenEstimates;
  /** Original enriched entity data for rendering at selected tier */
  data: EnrichedEntity;
}

export interface PackedEntity {
  entry: ManifestEntry;
  tier: TokenTier;
  tokens: number;
  priority: BudgetPriority;
}

export interface PackedContext {
  packed: PackedEntity[];
  excluded: ManifestEntry[];
  totalTokens: number;
  budgetUsed: number;
  budgetTotal: number;
  warnings: string[];
  worldContext: WorldContext | null;
}

// ═══════════════════════════════════════════════════════════════════════════════
// TOKEN ESTIMATION
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Rough token estimate: ~4 chars per token for English text.
 * Good enough for budget planning without a real tokenizer.
 */
function estimateTokens(text: string): number {
  return Math.ceil(text.length / 4);
}

// ═══════════════════════════════════════════════════════════════════════════════
// MANIFEST BUILDER
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Build a manifest of all entities with pre-computed token estimates at 3 tiers.
 *
 * Full:    Complete structuredFields JSON
 * Summary: Key fields only (name, role/type, core trait)
 * Minimal: Name + type + one-liner
 */
function buildManifestEntry(entity: EnrichedEntity): ManifestEntry {
  const fields = entity.structuredFields;

  // Full: all structured fields as JSON
  const fullText = JSON.stringify({ name: entity.name, type: entity.entityType, ...fields });

  // Summary: key fields only (~50-100 tokens)
  let summaryObj: Record<string, string> = { name: entity.name, type: entity.entityType };
  switch (entity.entityType) {
    case 'character':
      if (fields.role) summaryObj.role = fields.role;
      if (fields.personality) summaryObj.personality = fields.personality;
      if (fields.appearance) summaryObj.appearance = fields.appearance;
      if (fields.summary) summaryObj.summary = fields.summary;
      if (fields.body) summaryObj.body = fields.body;
      break;
    case 'location':
      if (fields.type) summaryObj.locationType = fields.type;
      if (fields.atmosphere) summaryObj.atmosphere = fields.atmosphere;
      if (fields.significance) summaryObj.significance = fields.significance;
      if (fields.visual) summaryObj.visual = fields.visual;
      break;
    case 'faction':
      if (fields.type) summaryObj.factionType = fields.type;
      if (fields.goals_public) summaryObj.goal = fields.goals_public;
      if (fields.structure) summaryObj.structure = fields.structure;
      if (fields.uniform) summaryObj.uniform = fields.uniform;
      break;
    case 'prop':
      if (fields.type) summaryObj.propType = fields.type;
      if (fields.description) summaryObj.description = fields.description;
      if (fields.significance) summaryObj.significance = fields.significance;
      if (fields.appearance) summaryObj.appearance = fields.appearance;
      break;
  }
  const summaryText = JSON.stringify(summaryObj);

  // Minimal: name + type + one-liner (~10-20 tokens)
  const oneLiner = fields.role || fields.summary || fields.type || fields.description || entity.entityType;
  const minimalText = `${entity.name} (${entity.entityType}: ${oneLiner})`;

  return {
    entityId: entity.name.toLowerCase().replace(/\s+/g, '_'),
    entityType: entity.entityType,
    name: entity.name,
    tokenEstimates: {
      full: estimateTokens(fullText),
      summary: estimateTokens(summaryText),
      minimal: estimateTokens(minimalText),
    },
    data: entity,
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// PRIORITY ASSIGNMENT
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Assign budget priority based on entity type.
 *
 * P1: Never cut (world params — handled separately)
 * P2: Characters and locations (primary narrative entities)
 * P3: Factions and props (supporting entities)
 * P4: Everything else (secondary, structure, narrative metadata)
 */
function assignPriority(entry: ManifestEntry): BudgetPriority {
  switch (entry.entityType) {
    case 'character':
      return 'p2';
    case 'location':
      return 'p2';
    case 'faction':
      return 'p3';
    case 'prop':
      return 'p3';
    default:
      return 'p4';
  }
}

// ═══════════════════════════════════════════════════════════════════════════════
// BUDGET PACKER
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Pack enriched entities into a context budget using priority waterfall.
 *
 * World context is P1 — always included at full, never cut.
 * Entities are then packed by priority:
 *   P2 (characters/locations): Full if room, compress to summary, then minimal
 *   P3 (factions/props):       Summary if room, minimal if tight
 *   P4 (secondary):            Minimal only if room
 *
 * @param entities - Enriched entity array from the enrichment pipeline
 * @param worldContext - World context (P1, never cut). Pass null to skip.
 * @param tokenBudget - Maximum token budget for the packed context
 * @returns PackedContext with packed entities, exclusions, and diagnostics
 */
export function packBudget(
  entities: EnrichedEntity[],
  worldContext: WorldContext | null,
  tokenBudget: number,
): PackedContext {
  const warnings: string[] = [];
  const packed: PackedEntity[] = [];
  const excluded: ManifestEntry[] = [];
  let remaining = tokenBudget;

  // ─── P1: World context (never cut) ────────────────────────

  if (worldContext) {
    const worldText = JSON.stringify(worldContext);
    const worldTokens = estimateTokens(worldText);

    if (worldTokens <= remaining) {
      remaining -= worldTokens;
    } else {
      warnings.push(`CRITICAL: World context (${worldTokens} tokens) exceeds remaining budget (${remaining}). Included anyway.`);
      remaining = 0;
    }
  }

  // ─── Build manifest entries ───────────────────────────────

  const entries = entities.map(e => buildManifestEntry(e));

  // Assign priorities and sort: P2 first, then P3, then P4
  const prioritized = entries.map(entry => ({
    entry,
    priority: assignPriority(entry),
  }));

  const priorityOrder: Record<BudgetPriority, number> = { p1: 0, p2: 1, p3: 2, p4: 3 };
  const sorted = prioritized.sort((a, b) => priorityOrder[a.priority] - priorityOrder[b.priority]);

  // ─── Pack by priority waterfall ───────────────────────────

  for (const { entry, priority } of sorted) {
    const { full, summary, minimal } = entry.tokenEstimates;

    if (priority === 'p2') {
      // Characters/locations: full if room, otherwise summary, then minimal
      if (full <= remaining) {
        packed.push({ entry, tier: 'full', tokens: full, priority });
        remaining -= full;
      } else if (summary <= remaining) {
        packed.push({ entry, tier: 'summary', tokens: summary, priority });
        remaining -= summary;
      } else if (minimal <= remaining) {
        packed.push({ entry, tier: 'minimal', tokens: minimal, priority });
        remaining -= minimal;
      } else {
        excluded.push(entry);
      }
    } else if (priority === 'p3') {
      // Factions/props: summary if room, minimal if tight
      if (summary <= remaining) {
        packed.push({ entry, tier: 'summary', tokens: summary, priority });
        remaining -= summary;
      } else if (minimal <= remaining) {
        packed.push({ entry, tier: 'minimal', tokens: minimal, priority });
        remaining -= minimal;
      } else {
        excluded.push(entry);
      }
    } else {
      // P4: minimal only if room
      if (minimal <= remaining) {
        packed.push({ entry, tier: 'minimal', tokens: minimal, priority });
        remaining -= minimal;
      } else {
        excluded.push(entry);
      }
    }
  }

  const totalTokens = tokenBudget - remaining;

  return {
    packed,
    excluded,
    totalTokens,
    budgetUsed: tokenBudget > 0 ? (totalTokens / tokenBudget) * 100 : 0,
    budgetTotal: tokenBudget,
    warnings,
    worldContext,
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// RENDERING
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Render a packed entity at its assigned tier.
 * Returns a string representation suitable for prompt injection.
 */
export function renderPackedEntity(packed: PackedEntity): string {
  const fields = packed.entry.data.structuredFields;
  const name = packed.entry.name;
  const type = packed.entry.entityType;

  switch (packed.tier) {
    case 'full':
      return JSON.stringify({ name, type, ...fields });

    case 'summary': {
      const summaryFields: Record<string, string> = { name, type };
      // Pick key fields based on entity type
      const keyFields = type === 'character'
        ? ['role', 'personality', 'appearance', 'summary', 'body']
        : type === 'location'
          ? ['type', 'atmosphere', 'significance', 'visual']
          : type === 'faction'
            ? ['type', 'goals_public', 'structure', 'uniform']
            : ['type', 'description', 'significance', 'appearance'];

      for (const k of keyFields) {
        if (fields[k]) summaryFields[k] = fields[k];
      }
      return JSON.stringify(summaryFields);
    }

    case 'minimal': {
      const oneLiner = fields.role || fields.summary || fields.type || fields.description || type;
      return `${name} (${type}: ${oneLiner})`;
    }
  }
}

/**
 * Render the full packed context as a single prompt-ready string.
 */
export function renderPackedContext(packed: PackedContext): string {
  const sections: string[] = [];

  // World context
  if (packed.worldContext) {
    sections.push('=== WORLD CONTEXT ===');
    sections.push(JSON.stringify(packed.worldContext));
    sections.push('');
  }

  // Entities by tier
  const byTier: Record<TokenTier, PackedEntity[]> = { full: [], summary: [], minimal: [] };
  for (const p of packed.packed) byTier[p.tier].push(p);

  if (byTier.full.length > 0) {
    sections.push('=== ENTITIES (FULL) ===');
    for (const p of byTier.full) sections.push(renderPackedEntity(p));
    sections.push('');
  }

  if (byTier.summary.length > 0) {
    sections.push('=== ENTITIES (SUMMARY) ===');
    for (const p of byTier.summary) sections.push(renderPackedEntity(p));
    sections.push('');
  }

  if (byTier.minimal.length > 0) {
    sections.push('=== ENTITIES (MINIMAL) ===');
    for (const p of byTier.minimal) sections.push(renderPackedEntity(p));
    sections.push('');
  }

  return sections.join('\n');
}

// ═══════════════════════════════════════════════════════════════════════════════
// DIAGNOSTICS
// ═══════════════════════════════════════════════════════════════════════════════

/** Format pack result for display/logging. */
export function packSummary(result: PackedContext): string {
  const lines: string[] = [
    `Budget: ${result.budgetTotal.toLocaleString()} tokens | Used: ${result.totalTokens.toLocaleString()} (${result.budgetUsed.toFixed(1)}%)`,
    `Packed: ${result.packed.length} entities | Excluded: ${result.excluded.length}`,
  ];

  if (result.warnings.length > 0) {
    lines.push('Warnings:');
    for (const w of result.warnings) {
      lines.push(`  ! ${w}`);
    }
  }

  // Breakdown by tier
  const byTier: Record<TokenTier, number> = { full: 0, summary: 0, minimal: 0 };
  for (const p of result.packed) byTier[p.tier]++;
  lines.push(`Tiers: ${byTier.full} full | ${byTier.summary} summary | ${byTier.minimal} minimal`);

  // Breakdown by priority
  const byPriority: Record<BudgetPriority, number> = { p1: 0, p2: 0, p3: 0, p4: 0 };
  for (const p of result.packed) byPriority[p.priority]++;
  lines.push(`Priority: P1=${byPriority.p1} P2=${byPriority.p2} P3=${byPriority.p3} P4=${byPriority.p4}`);

  if (result.excluded.length > 0) {
    lines.push('Excluded:');
    for (const e of result.excluded) {
      lines.push(`  - ${e.name} (${e.entityType})`);
    }
  }

  return lines.join('\n');
}
