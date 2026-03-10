/**
 * Lint Verifier — LLM-Powered Verification Layer
 * =================================================
 * Takes the Script Linter's candidate list and verifies each suggestion
 * using context chunk grabs sent to the API LLM in parallel.
 *
 * Layer 1 (free): Script Linter produces candidates via pattern + edit distance
 * Layer 2 (this): LLM verifies candidates using surrounding text evidence
 *
 * Output: A verified list that becomes a MERGE BLOCKER.
 * - Confirmed same-entity pairs → safe to merge
 * - Confirmed different-entity pairs → BLOCKED from merging
 * - Uncertain pairs → flagged for human review
 *
 * Cost: ~$0.01-0.03 per verification batch (small context windows, parallel)
 */

import { chatJSON } from '../api/claude-cli.js';
import { findOccurrences } from '../extraction/context-grabber.js';
import type { VariantGroup, LintSuggestion } from './script-linter.js';

// ─── Types ─────────────────────────────────────────────────

export interface VerificationResult {
  termA: string;
  termB: string;
  verdict: 'same-entity' | 'different-entity' | 'uncertain';
  confidence: number;       // 0-1
  reasoning: string;        // LLM's explanation
  canonicalForm?: string;   // If same-entity, which form is correct
  evidenceA: string;        // Context chunk for term A
  evidenceB: string;        // Context chunk for term B
}

export interface VerifiedLintReport {
  verified: VerificationResult[];
  mergeList: Array<{ from: string; to: string; confidence: number }>;
  blockList: Array<{ termA: string; termB: string; reason: string }>;
  reviewList: Array<{ termA: string; termB: string; reason: string }>;
  totalTokens: number;
  estimatedCost: number;
}

// ─── Context Chunk Grabber ─────────────────────────────────

const CHUNK_CHARS = 300;  // ~75 tokens per chunk
const MAX_CHUNKS = 3;     // up to 3 examples per term

/**
 * Grab context chunks around a term's occurrences in the text.
 * Returns formatted evidence string with surrounding context.
 */
function grabChunks(text: string, term: string): string {
  const offsets = findOccurrences(text, term);
  if (offsets.length === 0) return `(no occurrences of "${term}" found)`;

  // Pick evenly spaced occurrences for coverage
  const selected: number[] = [];
  if (offsets.length <= MAX_CHUNKS) {
    selected.push(...offsets);
  } else {
    const step = offsets.length / MAX_CHUNKS;
    for (let i = 0; i < MAX_CHUNKS; i++) {
      selected.push(offsets[Math.floor(i * step)]);
    }
  }

  const chunks = selected.map((offset, i) => {
    const start = Math.max(0, offset - CHUNK_CHARS);
    const end = Math.min(text.length, offset + term.length + CHUNK_CHARS);
    const before = text.slice(start, offset).trim();
    const mention = text.slice(offset, offset + term.length);
    const after = text.slice(offset + term.length, end).trim();
    return `[${i + 1}] ...${before} **${mention}** ${after}...`;
  });

  return chunks.join('\n');
}

// ─── LLM Verification ─────────────────────────────────────

const SYSTEM_PROMPT = `You are a text analysis expert. You verify whether two terms from a screenplay/novel refer to the SAME entity or DIFFERENT entities.

You will receive:
- Two terms being compared
- Context excerpts showing how each term is used in the text

Respond in JSON with this exact structure:
{
  "verdict": "same-entity" | "different-entity" | "uncertain",
  "confidence": 0.0 to 1.0,
  "reasoning": "Brief explanation of your determination",
  "canonicalForm": "The correct/preferred spelling if same-entity, null if different"
}

Rules:
- "same-entity" = these refer to the same person/place/thing, one is likely misspelled
- "different-entity" = these are genuinely different things (e.g., a character name vs. its adjective form)
- "uncertain" = not enough context to determine
- For canonicalForm, pick the form that appears more standard/correct
- Be precise. A character "Lyra" and the adjective "Lyran" (describing the species) are DIFFERENT.
- A misspelling like "Wanatabe" vs "Watanabe" is SAME with high confidence.`;

/**
 * Verify a single variant pair using LLM with context chunks.
 */
async function verifyPair(
  text: string,
  termA: string,
  termB: string
): Promise<{ result: VerificationResult; tokens: number }> {
  const evidenceA = grabChunks(text, termA);
  const evidenceB = grabChunks(text, termB);

  const userPrompt = `Compare these two terms from the same text:

TERM A: "${termA}"
Context for "${termA}":
${evidenceA}

TERM B: "${termB}"
Context for "${termB}":
${evidenceB}

Are these the SAME entity (one is misspelled/variant) or DIFFERENT entities?`;

  const { data, usage } = await chatJSON<{
    verdict: 'same-entity' | 'different-entity' | 'uncertain';
    confidence: number;
    reasoning: string;
    canonicalForm: string | null;
  }>(SYSTEM_PROMPT, userPrompt, { temperature: 0.1, maxTokens: 256 });

  return {
    result: {
      termA,
      termB,
      verdict: data.verdict,
      confidence: data.confidence,
      reasoning: data.reasoning,
      canonicalForm: data.canonicalForm ?? undefined,
      evidenceA,
      evidenceB,
    },
    tokens: usage.totalTokens,
  };
}

// ─── Batch Verification ────────────────────────────────────

/**
 * Verify all variant groups from the linter in parallel.
 * Sends each pair to the LLM with context chunks.
 *
 * @param text - The raw script text
 * @param variantGroups - Variant groups from the linter
 * @param concurrency - Max parallel API calls (default 5)
 */
export async function verifyLintSuggestions(
  text: string,
  variantGroups: VariantGroup[],
  concurrency = 5
): Promise<VerifiedLintReport> {
  // Build list of pairs to verify
  const pairs: Array<{ termA: string; termB: string }> = [];
  for (const group of variantGroups) {
    for (const variant of group.variants) {
      pairs.push({ termA: group.canonical, termB: variant });
    }
  }

  if (pairs.length === 0) {
    return {
      verified: [],
      mergeList: [],
      blockList: [],
      reviewList: [],
      totalTokens: 0,
      estimatedCost: 0,
    };
  }

  console.log(`  Verifying ${pairs.length} variant pairs (concurrency: ${concurrency})...`);

  // Process in batches for concurrency control
  const results: VerificationResult[] = [];
  let totalTokens = 0;

  for (let i = 0; i < pairs.length; i += concurrency) {
    const batch = pairs.slice(i, i + concurrency);
    const batchNum = Math.floor(i / concurrency) + 1;
    const totalBatches = Math.ceil(pairs.length / concurrency);
    console.log(`  Batch ${batchNum}/${totalBatches}: ${batch.map(p => `"${p.termA}" vs "${p.termB}"`).join(', ')}`);

    const promises = batch.map((pair) =>
      verifyPair(text, pair.termA, pair.termB)
        .catch((err) => {
          console.warn(`  ⚠ Failed to verify "${pair.termA}" vs "${pair.termB}": ${err.message}`);
          return {
            result: {
              termA: pair.termA,
              termB: pair.termB,
              verdict: 'uncertain' as const,
              confidence: 0,
              reasoning: `Verification failed: ${err.message}`,
              evidenceA: '',
              evidenceB: '',
            },
            tokens: 0,
          };
        })
    );

    const batchResults = await Promise.all(promises);
    for (const { result, tokens } of batchResults) {
      results.push(result);
      totalTokens += tokens;
    }
  }

  // Categorize results
  const mergeList: VerifiedLintReport['mergeList'] = [];
  const blockList: VerifiedLintReport['blockList'] = [];
  const reviewList: VerifiedLintReport['reviewList'] = [];

  for (const r of results) {
    if (r.verdict === 'same-entity' && r.confidence >= 0.7) {
      mergeList.push({
        from: r.canonicalForm
          ? (r.termA === r.canonicalForm ? r.termB : r.termA)
          : r.termB,
        to: r.canonicalForm ?? r.termA,
        confidence: r.confidence,
      });
    } else if (r.verdict === 'different-entity' && r.confidence >= 0.7) {
      blockList.push({
        termA: r.termA,
        termB: r.termB,
        reason: r.reasoning,
      });
    } else {
      reviewList.push({
        termA: r.termA,
        termB: r.termB,
        reason: r.reasoning,
      });
    }
  }

  // Cost estimate: Grok 4-1-Fast $0.20/1M input, $0.50/1M output
  // Rough estimate: 80% input, 20% output
  const estimatedCost = (totalTokens * 0.8 * 0.20 + totalTokens * 0.2 * 0.50) / 1_000_000;

  return {
    verified: results,
    mergeList,
    blockList,
    reviewList,
    totalTokens,
    estimatedCost,
  };
}

// ─── Report Formatting ────────────────────────────────────

/**
 * Format the verification report for display.
 */
export function formatVerificationReport(report: VerifiedLintReport): string {
  const lines: string[] = [];

  lines.push('LINT VERIFICATION REPORT (LLM-Verified)');
  lines.push('=' .repeat(60));
  lines.push('');

  // Merge list — safe to merge
  if (report.mergeList.length > 0) {
    lines.push(`✅ CONFIRMED MERGES (${report.mergeList.length}):`);
    lines.push('-'.repeat(40));
    for (const m of report.mergeList) {
      lines.push(`  "${m.from}" → "${m.to}" (confidence: ${(m.confidence * 100).toFixed(0)}%)`);
    }
    lines.push('');
  }

  // Block list — NEVER merge these
  if (report.blockList.length > 0) {
    lines.push(`🚫 BLOCKED MERGES (${report.blockList.length}):`);
    lines.push('-'.repeat(40));
    for (const b of report.blockList) {
      lines.push(`  "${b.termA}" ≠ "${b.termB}"`);
      lines.push(`     Reason: ${b.reason}`);
    }
    lines.push('');
  }

  // Review list — needs human decision
  if (report.reviewList.length > 0) {
    lines.push(`❓ NEEDS REVIEW (${report.reviewList.length}):`);
    lines.push('-'.repeat(40));
    for (const r of report.reviewList) {
      lines.push(`  "${r.termA}" ↔ "${r.termB}"`);
      lines.push(`     ${r.reason}`);
    }
    lines.push('');
  }

  // Cost summary
  lines.push(`API Usage: ${report.totalTokens.toLocaleString()} tokens (~$${report.estimatedCost.toFixed(4)})`);
  lines.push('=' .repeat(60));

  return lines.join('\n');
}
