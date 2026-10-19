import type { ManifestEntry, BudgetPriority, TokenTier } from '../types/index.js';

interface PackedEntity {
  entry: ManifestEntry;
  tier: TokenTier;
  tokens: number;
  priority: BudgetPriority;
}

interface PackResult {
  packed: PackedEntity[];
  excluded: ManifestEntry[];
  totalTokens: number;
  budgetUsed: number;
  budgetTotal: number;
  warnings: string[];
}

/**
 * Priority assignments for entity types.
 * P1: Never cut (world params, active scene characters)
 * P2: Compress to summary (other characters, key locations)
 * P3: Include if room (factions, props, narratives)
 * P4: Luxury (structure, secondary entities)
 */
function assignPriority(entry: ManifestEntry): BudgetPriority {
  switch (entry.entityType) {
    case 'world-params':
      return 'p1';
    case 'character':
      return 'p2';
    case 'location':
      return 'p2';
    case 'faction':
      return 'p3';
    case 'prop':
      return 'p3';
    case 'narrative':
      return 'p3';
    case 'structure':
      return 'p4';
    default:
      return 'p4';
  }
}

/**
 * Pack entities into a context budget using priority waterfall.
 *
 * P1: Never cut — always full tier
 * P2: Full if room, compress to summary if tight
 * P3: Include at summary if room, minimal if tight
 * P4: Include only if room, at minimal tier
 */
export function packBudget(
  entries: ManifestEntry[],
  budgetTokens: number
): PackResult {
  const warnings: string[] = [];
  const packed: PackedEntity[] = [];
  const excluded: ManifestEntry[] = [];
  let remaining = budgetTokens;

  // Assign priorities
  const prioritized = entries.map((entry) => ({
    entry,
    priority: assignPriority(entry),
  }));

  // Sort: P1 first, then P2, P3, P4
  const sorted = prioritized.sort((a, b) => {
    const order: Record<BudgetPriority, number> = { p1: 0, p2: 1, p3: 2, p4: 3 };
    return order[a.priority] - order[b.priority];
  });

  for (const { entry, priority } of sorted) {
    const { full, summary, minimal } = entry.tokenEstimates;

    if (priority === 'p1') {
      // Never cut — must include at full
      if (full <= remaining) {
        packed.push({ entry, tier: 'full', tokens: full, priority });
        remaining -= full;
      } else if (summary <= remaining) {
        warnings.push(`P1 entity "${entry.name}" compressed to summary (${full} > ${remaining} remaining)`);
        packed.push({ entry, tier: 'summary', tokens: summary, priority });
        remaining -= summary;
      } else if (minimal <= remaining) {
        warnings.push(`P1 entity "${entry.name}" compressed to minimal! Budget critically low.`);
        packed.push({ entry, tier: 'minimal', tokens: minimal, priority });
        remaining -= minimal;
      } else {
        warnings.push(`CRITICAL: P1 entity "${entry.name}" doesn't fit even at minimal (${minimal} tokens, ${remaining} remaining)`);
        excluded.push(entry);
      }
    } else if (priority === 'p2') {
      // Full if room, otherwise summary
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
      // Summary if room, minimal if tight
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

  return {
    packed,
    excluded,
    totalTokens: budgetTokens - remaining,
    budgetUsed: ((budgetTokens - remaining) / budgetTokens) * 100,
    budgetTotal: budgetTokens,
    warnings,
  };
}

/** Format pack result for display. */
export function packSummary(result: PackResult): string {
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

  if (result.excluded.length > 0) {
    lines.push('Excluded:');
    for (const e of result.excluded) {
      lines.push(`  - ${e.name} (${e.entityType})`);
    }
  }

  return lines.join('\n');
}
