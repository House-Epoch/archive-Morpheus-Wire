/**
 * Fix Suggester — CLR-008
 * Uses Haiku to suggest fixes for continuity conflicts.
 */
import { chatJSON } from '../api/claude-cli.js';
import { getModelForTask } from '../api/model-router.js';
import type { ContinuityConflict } from './continuity-checker.js';

export interface FixSuggestion {
  conflictId: string;
  suggestion: string;
  fixType: 'update_point' | 'update_entity' | 'dismiss';
  confidence: number;
}

export interface FixSuggestionResult {
  suggestions: FixSuggestion[];
  model: string;
}

/**
 * Generate fix suggestions for a batch of conflicts.
 */
export async function suggestFixes(
  conflicts: ContinuityConflict[],
): Promise<FixSuggestionResult> {
  if (conflicts.length === 0) {
    return { suggestions: [], model: 'none' };
  }

  const conflictDescriptions = conflicts.slice(0, 5).map((c, i) =>
    `[${i + 1}] ${c.reason}\n  Old: ${c.oldValue ?? '(none)'}\n  New: ${c.newValue ?? '(none)'}\n  Signaled point "${c.conflictingPointTitle}": ${c.conflictingContent ?? '(empty)'}`,
  ).join('\n\n');

  const systemPrompt = `You are a continuity editor for a story writing application.
Given conflicts between pending changes and established (signaled) story points,
suggest the best fix for each conflict.

For each conflict, choose one fix type:
- "update_point": modify the signaled point's content to match the new change
- "update_entity": revert or adjust the entity change to preserve the signaled point
- "dismiss": the conflict is minor and can be safely ignored

Return JSON array only.`;

  const userPrompt = `CONFLICTS:
${conflictDescriptions}

Return JSON:
[
  {
    "conflictIndex": 1,
    "suggestion": "brief description of the fix",
    "fixType": "update_point|update_entity|dismiss",
    "confidence": 0.0 to 1.0
  }
]`;

  const { data } = await chatJSON<Array<{
    conflictIndex: number;
    suggestion: string;
    fixType: 'update_point' | 'update_entity' | 'dismiss';
    confidence: number;
  }>>(systemPrompt, userPrompt, {
    model: getModelForTask('SUGGEST_CONTINUITY'),
    maxTokens: 512,
  });

  const suggestions: FixSuggestion[] = (Array.isArray(data) ? data : []).map((fix) => ({
    conflictId: conflicts[(fix.conflictIndex ?? 1) - 1]?.id ?? conflicts[0].id,
    suggestion: fix.suggestion,
    fixType: fix.fixType ?? 'dismiss',
    confidence: fix.confidence ?? 0.5,
  }));

  return {
    suggestions,
    model: 'haiku',
  };
}
