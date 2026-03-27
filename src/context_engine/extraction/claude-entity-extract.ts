/**
 * Claude Opus Entity Extraction
 *
 * Replaces the Grok consensus + fast-extract + resolve pipeline with a single
 * Claude Opus 4.6 call. Handles large scripts via chunking with merge pass.
 *
 * Extracts characters (with age, gender, description, aliases), locations, and
 * story-relevant props. Output maps directly into the entities/entityFields/
 * entityAliases DB tables.
 */

import Anthropic from '@anthropic-ai/sdk';
import type { PipelineLogger } from '../../lib/pipeline-logger.js';

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ClaudeCharacter {
  name: string;
  age: string | null;
  gender: string | null;
  description: string | null;
  aliases: string[];
  // Rich seed fields — pre-populate what Grok enrichment would later fill
  body: string | null;
  head_face: string | null;
  clothing: string | null;
  posture: string | null;
  psychology: string | null;
  tendencies: string | null;
  language: string | null;
  faction_affiliation: string | null;
}

export interface ClaudeLocation {
  name: string;
  type: string | null; // INT/EXT
  description: string | null;
  // Rich seed fields
  atmosphere: string | null;
  architecture: string | null;
  lighting: string | null;
}

export interface ClaudeProp {
  name: string;
  category: string | null;
  description: string | null;
  // Rich seed fields
  visual: string | null;
  narrative_role: string | null;
}

export interface ClaudeExtractionResult {
  title: string;
  characters: ClaudeCharacter[];
  locations: ClaudeLocation[];
  props: ClaudeProp[];
}

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------

const MODEL = 'claude-opus-4-6';
const MAX_SINGLE_CALL_TOKENS = 30_000;
const CHUNK_TARGET_TOKENS = 25_000;
const CHARS_PER_TOKEN = 4;
const MAX_RETRY_ATTEMPTS = 3;
const CLAUDE_CALL_TIMEOUT_MS = 180_000;

const SYSTEM_PROMPT = `You are a cinematic pre-production analyst. Given a screenplay or script, extract every named element with rich visual/behavioral detail. Your output is the MASTER SEED for a production bible graph — be thorough.

For every field: if the script provides direct evidence, use it. If not, INFER from era, setting, genre, and cultural context. Never leave fields null when reasonable inference is possible.

1. **Characters** — Every named person/entity. Include:
   - name (as written in the script)
   - age (if mentioned or implied, otherwise infer from context — e.g. "mid-40s", "early 20s")
   - gender (male/female/non-binary/unknown — infer from pronouns and context)
   - description (2-3 sentences: appearance, personality, demeanor — NOT plot role)
   - aliases (alternative names/titles used)
   - body (ethnicity, build, height, skin tone, distinguishing physical traits — 20-40 words)
   - head_face (face shape, eye details, hair color/length/style, facial hair, scars/marks — 20-40 words)
   - clothing (typical garments, fabrics, colors, accessories — must match era/setting — 20-40 words)
   - posture (stance, movement style, body language, energy — 15-25 words)
   - psychology (personality traits, motivations, inner conflicts — 20-40 words)
   - tendencies (behavioral patterns, habits, recurring actions — 20-30 words)
   - language (speech patterns, formality, rhythm, register, accent — 15-30 words)
   - faction_affiliation (group/org they belong to, or "none")

2. **Locations** — Every distinct place mentioned. Include:
   - name
   - type (INT/EXT if specified)
   - description (brief visual/atmospheric description)
   - atmosphere (mood, sensory qualities — 15-25 words)
   - architecture (style, materials, condition, era markers — 15-25 words, or null if open/natural)
   - lighting (natural/artificial, quality, color temperature — 10-20 words)

3. **Props** — Only story-relevant or anchoring items. Include props that:
   - Drive the plot or are central to a scene
   - Define a character's identity
   - Serve as recurring symbols or motifs
   - Are vehicles or technology central to the story

   Do NOT include generic set dressing or throwaway objects.

   For each prop include:
   - name
   - category (weapon, vehicle, technology, artifact, costume, document, etc.)
   - description (brief physical description)
   - visual (materials, colors, condition, distinctive features — 15-25 words)
   - narrative_role (why this prop matters to the story — 10-20 words)

Return ONLY valid JSON with this structure:
{
  "title": "...",
  "characters": [...],
  "locations": [...],
  "props": [...]
}

Be exhaustive — capture every named element, no matter how minor.`;

const MERGE_PROMPT = `You are a cinematic pre-production analyst. You have multiple partial extraction results from different sections of the same screenplay. Merge them into a single deduplicated result.

Rules:
- Combine all characters, locations, and props from every chunk
- Deduplicate by name (merge descriptions if they add info, keep the richer entry)
- If a character appears in multiple chunks with different details, merge all fields — combine descriptions, keep the most detailed body/head_face/clothing/psychology etc.
- Preserve all unique aliases across chunks
- For every field: prefer the most detailed non-null value across chunks

Return ONLY valid JSON with this structure:
{
  "title": "...",
  "characters": [...],
  "locations": [...],
  "props": [...]
}`;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function estimateTokens(text: string): number {
  return Math.ceil(text.length / CHARS_PER_TOKEN);
}

function parseJsonResponse(raw: string): ClaudeExtractionResult {
  let s = raw.trim();
  if (s.startsWith('```')) {
    s = s.split('\n').slice(1).join('\n');
    s = s.replace(/```\s*$/, '');
  }
  return JSON.parse(s);
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function isRetryableClaudeError(err: unknown): boolean {
  const message = err instanceof Error ? err.message : String(err);
  return (
    message.includes('529') ||
    message.includes('429') ||
    /\b50\d\b/.test(message) ||
    /api_error/i.test(message) ||
    /internal server error/i.test(message) ||
    /overloaded/i.test(message) ||
    /rate[_ -]?limit/i.test(message) ||
    /timeout/i.test(message) ||
    /ECONNRESET/i.test(message) ||
    /network/i.test(message)
  );
}

/**
 * Find scene heading positions (INT./EXT.) for smart splitting.
 */
function findSceneBreaks(text: string): number[] {
  const pattern = /^(INT\.|EXT\.|INT\/EXT\.|I\/E\.|INTERCUT)/gim;
  const positions: number[] = [];
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(text)) !== null) {
    positions.push(match.index);
  }
  return positions;
}

/**
 * Split text into chunks at scene boundaries, respecting token limits.
 */
export function splitIntoChunks(text: string, targetTokens = CHUNK_TARGET_TOKENS): string[] {
  const targetChars = targetTokens * CHARS_PER_TOKEN;

  if (text.length <= targetChars) return [text];

  const sceneBreaks = findSceneBreaks(text);

  // Fallback: split by paragraph if no scene headings
  if (sceneBreaks.length < 2) {
    const chunks: string[] = [];
    let start = 0;
    while (start < text.length) {
      let end = Math.min(start + targetChars, text.length);
      if (end < text.length) {
        const nl = text.lastIndexOf('\n\n', end);
        if (nl > start) end = nl + 2;
      }
      chunks.push(text.slice(start, end));
      start = end;
    }
    return chunks;
  }

  // Split at scene boundaries
  const chunks: string[] = [];
  let chunkStart = 0;

  for (const breakPos of sceneBreaks) {
    if (breakPos - chunkStart >= targetChars) {
      chunks.push(text.slice(chunkStart, breakPos));
      chunkStart = breakPos;
    }
  }

  if (chunkStart < text.length) {
    chunks.push(text.slice(chunkStart));
  }

  return chunks;
}

// ---------------------------------------------------------------------------
// Claude API calls
// ---------------------------------------------------------------------------

async function callClaude(
  systemPrompt: string,
  userMessage: string,
  logger: PipelineLogger,
): Promise<string> {
  const client = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });

  for (let attempt = 1; attempt <= MAX_RETRY_ATTEMPTS; attempt++) {
    try {
      // Use streaming to avoid SDK timeout on large max_tokens
      const stream = client.messages.stream({
        model: MODEL,
        max_tokens: 32768,
        thinking: { type: 'adaptive' },
        system: systemPrompt,
        messages: [{ role: 'user', content: userMessage }],
      });

      let timeoutId: ReturnType<typeof setTimeout> | null = null;
      try {
        const timeoutPromise = new Promise<never>((_, reject) => {
          timeoutId = setTimeout(() => {
            stream.abort();
            reject(new Error(`Claude entity extraction timed out after ${CLAUDE_CALL_TIMEOUT_MS}ms`));
          }, CLAUDE_CALL_TIMEOUT_MS);
        });

        const message = await Promise.race([
          stream.finalMessage(),
          timeoutPromise,
        ]) as Awaited<ReturnType<typeof stream.finalMessage>>;

        // Extract text from response content blocks
        let text = '';
        for (const block of message.content) {
          if (block.type === 'text') {
            text += block.text;
          }
        }

        logger.info('claude_extract', 'Claude API call complete', {
          inputTokens: message.usage?.input_tokens,
          outputTokens: message.usage?.output_tokens,
          model: MODEL,
          attempt,
        });

        return text;
      } finally {
        if (timeoutId) clearTimeout(timeoutId);
      }
    } catch (err) {
      if (attempt >= MAX_RETRY_ATTEMPTS || !isRetryableClaudeError(err)) {
        throw err;
      }

      const delayMs = 3000 * attempt * attempt;
      logger.warn('claude_extract', `Claude call failed on attempt ${attempt}; retrying in ${delayMs}ms`, {
        error: err instanceof Error ? err.message : String(err),
        model: MODEL,
      });
      await sleep(delayMs);
    }
  }

  throw new Error('Claude entity extraction failed after retries');
}

// ---------------------------------------------------------------------------
// Extraction
// ---------------------------------------------------------------------------

async function extractSingle(
  text: string,
  logger: PipelineLogger,
): Promise<ClaudeExtractionResult> {
  const raw = await callClaude(
    SYSTEM_PROMPT,
    `Extract all characters, locations, and props from this script:\n\n${text}`,
    logger,
  );
  return parseJsonResponse(raw);
}

async function extractChunked(
  text: string,
  logger: PipelineLogger,
): Promise<ClaudeExtractionResult> {
  const chunks = splitIntoChunks(text);
  logger.info('claude_extract', `Splitting into ${chunks.length} chunks`, {
    chunkSizes: chunks.map((c) => estimateTokens(c)),
  });

  const partials: ClaudeExtractionResult[] = [];

  for (let i = 0; i < chunks.length; i++) {
    logger.info('claude_extract', `Extracting chunk ${i + 1}/${chunks.length}`);
    try {
      const result = await extractSingle(chunks[i], logger);
      partials.push(result);
    } catch (err) {
      logger.warn('claude_extract', `Chunk ${i + 1} failed: ${err}`);
    }
  }

  if (partials.length === 0) {
    throw new Error('All chunks failed during Claude extraction');
  }

  if (partials.length === 1) return partials[0];

  // Merge pass
  logger.info('claude_extract', 'Running merge pass on partial results');
  const mergeInput = JSON.stringify(partials, null, 2);
  const raw = await callClaude(
    MERGE_PROMPT,
    `Merge these partial extraction results into one deduplicated result:\n\n${mergeInput}`,
    logger,
  );

  return parseJsonResponse(raw);
}

// ---------------------------------------------------------------------------
// Main export
// ---------------------------------------------------------------------------

/**
 * Extract entities from raw script text using Claude Opus 4.6.
 * Automatically chunks large documents (>45K tokens).
 */
export async function extractEntitiesClaude(
  rawText: string,
  logger: PipelineLogger,
): Promise<ClaudeExtractionResult> {
  const tokenEstimate = estimateTokens(rawText) + 500; // +500 for system prompt
  const needsChunking = tokenEstimate > MAX_SINGLE_CALL_TOKENS;

  logger.info('claude_extract', 'Starting Claude entity extraction', {
    estimatedTokens: tokenEstimate,
    needsChunking,
    model: MODEL,
  });

  if (needsChunking) {
    return extractChunked(rawText, logger);
  }

  return extractSingle(rawText, logger);
}
