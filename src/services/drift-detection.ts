/**
 * STALE/DRIFT DETECTION SERVICE
 *
 * After prose is committed from an outline block, the outline becomes
 * a structural anchor. If the writer edits the committed prose significantly,
 * the prose "drifts" from its outline block.
 *
 * DETECTION (on each save of a scene with a linked outline block):
 * 1. Lite LLM (Grok) compares outline block text against a fresh summary
 *    of the current scene prose (generated from beats).
 * 2. If semantic similarity drops below threshold (default 0.6),
 *    block status flips to STALE.
 * 3. The Chronograph card turns YELLOW.
 *
 * RESOLUTION OPTIONS:
 * - "Review Drift": Side-by-side of outline vs current prose summary
 * - "Re-sync Outline": Grok generates new outline from current prose
 * - "Accept Drift": Outline updates to match current prose, card → GREEN
 * - "Revert Prose": Roll back to last committed version
 */

import { routeModel, Operation } from './model-router.js';

// ============================================================
// TYPES
// ============================================================

export interface DriftCheckResult {
  blockId: string;
  outlineText: string;
  currentProseSummary: string;
  similarityScore: number;
  isDrifted: boolean;
  driftDetails?: string;
}

export interface DriftResyncResult {
  blockId: string;
  newOutlineText: string;
}

// ============================================================
// DRIFT DETECTION
// ============================================================

/**
 * Check if a scene's prose has drifted from its outline block.
 *
 * Uses Lite LLM (Grok) for the semantic comparison.
 *
 * @param outlineText - The original outline block text
 * @param currentProse - The current prose content of the scene
 * @param threshold - Similarity threshold (default 0.6, configurable)
 * @returns DriftCheckResult with similarity score and drift status
 */
export async function checkDrift(
  outlineText: string,
  currentProse: string,
  threshold: number = 0.6,
): Promise<DriftCheckResult> {
  const { provider, model } = routeModel(Operation.STALE_DRIFT_DETECTION);

  // Build the comparison prompt
  const prompt = buildComparisonPrompt(outlineText, currentProse);

  try {
    let similarityScore: number;
    let driftDetails: string;

    if (provider === 'xai') {
      // Use Grok for comparison (Lite path)
      const response = await callGrok(model, prompt);
      const parsed = parseComparisonResponse(response);
      similarityScore = parsed.similarityScore;
      driftDetails = parsed.explanation;
    } else {
      // Fallback to Anthropic (shouldn't happen for drift detection)
      const response = await callAnthropic(model, prompt);
      const parsed = parseComparisonResponse(response);
      similarityScore = parsed.similarityScore;
      driftDetails = parsed.explanation;
    }

    return {
      blockId: '', // Caller sets this
      outlineText,
      currentProseSummary: currentProse.slice(0, 500),
      similarityScore,
      isDrifted: similarityScore < threshold,
      driftDetails: similarityScore < threshold ? driftDetails : undefined,
    };
  } catch (err) {
    console.error('[DriftDetection] Comparison failed:', err);
    // On error, don't flag as drifted (fail safe)
    return {
      blockId: '',
      outlineText,
      currentProseSummary: currentProse.slice(0, 500),
      similarityScore: 1.0,
      isDrifted: false,
    };
  }
}

/**
 * Generate a new outline block summary from current prose.
 * Used for the "Re-sync Outline" resolution option.
 */
export async function resyncOutline(
  currentProse: string,
): Promise<string> {
  const { provider, model } = routeModel(Operation.STALE_DRIFT_DETECTION);

  const prompt = `Summarize the following scene prose into a concise outline block (1-3 sentences).
The outline should capture the key narrative beats, character actions, and story progression.
Be specific but brief — this is a planning anchor, not a full summary.

PROSE:
${currentProse}

OUTLINE:`;

  try {
    if (provider === 'xai') {
      return await callGrok(model, prompt);
    } else {
      return await callAnthropic(model, prompt);
    }
  } catch (err) {
    console.error('[DriftDetection] Resync failed:', err);
    throw err;
  }
}

// ============================================================
// PROMPT BUILDERS
// ============================================================

function buildComparisonPrompt(outlineText: string, currentProse: string): string {
  return `Compare the following OUTLINE BLOCK (the original plan) against the CURRENT PROSE (what was actually written).

Rate their semantic similarity on a scale from 0.0 to 1.0 where:
- 1.0 = prose perfectly matches the outline's intent
- 0.7+ = prose captures the outline's core narrative beats with minor additions
- 0.5-0.7 = prose has diverged but still shares some themes
- <0.5 = prose has drifted significantly from the outline

Respond in JSON format only:
{
  "similarityScore": <number 0-1>,
  "explanation": "<brief explanation of what changed>"
}

OUTLINE BLOCK:
${outlineText}

CURRENT PROSE:
${currentProse.slice(0, 3000)}

JSON RESPONSE:`;
}

function parseComparisonResponse(response: string): {
  similarityScore: number;
  explanation: string;
} {
  try {
    // Try to extract JSON from response
    const jsonMatch = response.match(/\{[\s\S]*\}/);
    if (jsonMatch) {
      const parsed = JSON.parse(jsonMatch[0]);
      return {
        similarityScore: Math.max(0, Math.min(1, Number(parsed.similarityScore) || 0.5)),
        explanation: String(parsed.explanation || 'Unable to determine drift details'),
      };
    }
  } catch {
    // Fall through to default
  }

  return {
    similarityScore: 0.5,
    explanation: 'Unable to parse comparison result',
  };
}

// ============================================================
// LLM CALLERS (stubs — wire to actual providers)
// ============================================================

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
      temperature: 0.2,
      max_tokens: 500,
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
    max_tokens: 500,
    messages: [{ role: 'user', content: prompt }],
  });

  const textBlock = response.content.find(b => b.type === 'text');
  return textBlock?.text || '';
}
