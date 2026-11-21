/**
 * image-qa.ts — Post-generation image QA hook (◈SBD-QA)
 *
 * Analyzes a generated image using Claude vision to check for prompt adherence,
 * visual artifacts, composition quality, and generation errors.
 *
 * Called from beat-shot.ts after runPrediction() returns a successful imageUrl.
 * Non-blocking — errors are caught by the caller and logged, never thrown to the user.
 */

import Anthropic from '@anthropic-ai/sdk';

// ─── Types ───────────────────────────────────────────────────────────────────

export interface ImageQAParams {
  imageUrl: string;
  prompt: string;
  beatShotId?: string;
  model: string;
}

export interface ImageQAResult {
  passed: boolean;
  score: number;       // 0-10
  flags: string[];     // e.g. ['low_resolution', 'artifacts', 'prompt_mismatch', 'black_image', 'generation_error']
  notes: string;
  checkedAt: string;
}

// ─── Constants ───────────────────────────────────────────────────────────────

const QA_MODEL = 'claude-haiku-4-5-20251001';
const FETCH_TIMEOUT_MS = 15_000;

// ─── Helpers ─────────────────────────────────────────────────────────────────

/**
 * Detect image media type from URL or default to image/jpeg.
 */
function detectMediaType(url: string): 'image/jpeg' | 'image/png' | 'image/gif' | 'image/webp' {
  const lower = url.toLowerCase().split('?')[0]; // strip query params
  if (lower.endsWith('.png')) return 'image/png';
  if (lower.endsWith('.gif')) return 'image/gif';
  if (lower.endsWith('.webp')) return 'image/webp';
  return 'image/jpeg';
}

/**
 * Fetch the image at the given URL and return it as a base64-encoded string.
 * Throws on HTTP errors or timeout.
 */
async function fetchImageAsBase64(imageUrl: string): Promise<{ data: string; mediaType: ReturnType<typeof detectMediaType> }> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);

  try {
    const response = await fetch(imageUrl, { signal: controller.signal });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status} ${response.statusText}`);
    }
    const buffer = await response.arrayBuffer();
    const data = Buffer.from(buffer).toString('base64');
    const mediaType = detectMediaType(imageUrl);
    return { data, mediaType };
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Parse Claude's JSON response from the QA analysis.
 * Falls back to a safe default if parsing fails.
 */
function parseClaudeQAResponse(text: string): { score: number; flags: string[]; notes: string } {
  // Try to extract a JSON object from the response text
  const jsonMatch = text.match(/\{[\s\S]*\}/);
  if (!jsonMatch) {
    return { score: 5, flags: ['parse_error'], notes: text.slice(0, 300) };
  }

  try {
    const parsed = JSON.parse(jsonMatch[0]) as unknown;
    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      'score' in parsed &&
      'flags' in parsed &&
      'notes' in parsed
    ) {
      const obj = parsed as { score: unknown; flags: unknown; notes: unknown };
      return {
        score: typeof obj.score === 'number' ? Math.max(0, Math.min(10, obj.score)) : 5,
        flags: Array.isArray(obj.flags) ? (obj.flags as string[]) : [],
        notes: typeof obj.notes === 'string' ? obj.notes : '',
      };
    }
  } catch {
    // fall through to default
  }

  return { score: 5, flags: ['parse_error'], notes: text.slice(0, 300) };
}

// ─── Core ─────────────────────────────────────────────────────────────────────

/**
 * Analyze a generated image for QA quality.
 *
 * Steps:
 *   1. Fetch the image (HEAD+GET). Returns fetch_error result on failure.
 *   2. Send image + original prompt to Claude vision for scoring.
 *   3. Derive passed = score >= 6 AND no blocking flags.
 *
 * This function is ALWAYS non-throwing — errors are captured into the result.
 */
export async function analyzeGeneratedImage(params: ImageQAParams): Promise<ImageQAResult> {
  const checkedAt = new Date().toISOString();

  // ── Step 1: Fetch image ────────────────────────────────────────────────────
  let imageData: { data: string; mediaType: ReturnType<typeof detectMediaType> };
  try {
    imageData = await fetchImageAsBase64(params.imageUrl);
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return {
      passed: false,
      score: 0,
      flags: ['fetch_error'],
      notes: `Could not retrieve image: ${msg}`,
      checkedAt,
    };
  }

  // ── Step 2: Claude vision analysis ────────────────────────────────────────
  const client = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });

  const userPromptText = `You are reviewing an AI-generated storyboard image.

The image was generated from this prompt:
"${params.prompt}"

Evaluate the image on the following criteria and respond with ONLY a JSON object (no markdown, no explanation):

{
  "score": <integer 0-10>,
  "flags": [<array of applicable flag strings from the allowed list>],
  "notes": "<brief human-readable summary of findings>"
}

Scoring guide:
- 9-10: Excellent — prompt fully realized, no artifacts, strong composition
- 7-8:  Good — prompt mostly realized, minor issues
- 5-6:  Acceptable — some prompt deviation or minor artifacts
- 3-4:  Poor — significant artifacts, major prompt mismatch, or weak composition
- 0-2:  Unusable — generation error, black image, severe corruption

Allowed flags (use only these, can be empty array):
- "black_image"         — image is entirely or mostly black
- "major_artifacts"     — severe visual glitches, distortion, or corruption
- "minor_artifacts"     — small glitches or slight distortion
- "prompt_mismatch"     — scene/subject clearly doesn't match the prompt
- "low_resolution"      — image appears blurry or low quality
- "composition_issues"  — poor framing, unclear focal point
- "generation_error"    — obvious failure mode (scrambled output, error text in image)
- "overexposed"         — image is too bright/washed out
- "underexposed"        — image is too dark (but not entirely black)

Respond with ONLY the JSON object.`;

  let rawResponse: string;
  try {
    const message = await client.messages.create({
      model: QA_MODEL,
      max_tokens: 512,
      system: 'You are a QA reviewer for AI-generated storyboard images. Analyze the provided image objectively.',
      messages: [
        {
          role: 'user',
          content: [
            {
              type: 'image',
              source: {
                type: 'base64',
                media_type: imageData.mediaType,
                data: imageData.data,
              },
            },
            {
              type: 'text',
              text: userPromptText,
            },
          ],
        },
      ],
    });

    const firstBlock = message.content[0];
    rawResponse = firstBlock.type === 'text' ? firstBlock.text : '';
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return {
      passed: false,
      score: 0,
      flags: ['generation_error'],
      notes: `Claude QA analysis failed: ${msg}`,
      checkedAt,
    };
  }

  // ── Step 3: Parse and score ───────────────────────────────────────────────
  const { score, flags, notes } = parseClaudeQAResponse(rawResponse);

  const BLOCKING_FLAGS = new Set(['black_image', 'major_artifacts']);
  const hasBlockingFlag = flags.some(f => BLOCKING_FLAGS.has(f));
  const passed = score >= 6 && !hasBlockingFlag;

  return { passed, score, flags, notes, checkedAt };
}
