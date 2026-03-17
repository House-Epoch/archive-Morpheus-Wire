import type { ScriptSegment, ScriptChunk } from '../types/index.js';
import { estimateTokens } from './parser.js';

/**
 * Default chunk budget: leave room for system prompt (~2K tokens)
 * and extraction output (~4K tokens). Grok 4-1-Fast has 131K context.
 */
const DEFAULT_MAX_CHUNK_TOKENS = 120_000;
const OVERLAP_SEGMENTS = 1; // overlap last segment of prev chunk into next

export interface ChunkerOptions {
  maxChunkTokens?: number;
  overlapSegments?: number;
}

/**
 * Smart chunker that groups segments into API-ready chunks.
 *
 * Rules:
 * - Respects segment boundaries (never splits a segment)
 * - Keeps chunks under maxChunkTokens
 * - Overlaps by N segments at boundaries for context continuity
 * - Single-segment chunks allowed for very large segments
 */
export function chunkSegments(
  segments: ScriptSegment[],
  options: ChunkerOptions = {}
): ScriptChunk[] {
  const maxTokens = options.maxChunkTokens ?? DEFAULT_MAX_CHUNK_TOKENS;
  const overlap = options.overlapSegments ?? OVERLAP_SEGMENTS;

  if (segments.length === 0) return [];

  const chunks: ScriptChunk[] = [];
  let currentSegments: ScriptSegment[] = [];
  let currentTokens = 0;

  for (let i = 0; i < segments.length; i++) {
    const seg = segments[i];

    // If adding this segment would exceed budget
    if (currentTokens + seg.estimatedTokens > maxTokens && currentSegments.length > 0) {
      // Flush current chunk
      chunks.push(makeChunk(chunks.length, currentSegments));

      // Start new chunk with overlap from previous
      const overlapSegs = currentSegments.slice(-overlap);
      currentSegments = [...overlapSegs];
      currentTokens = overlapSegs.reduce((sum, s) => sum + s.estimatedTokens, 0);
    }

    currentSegments.push(seg);
    currentTokens += seg.estimatedTokens;
  }

  // Flush remaining
  if (currentSegments.length > 0) {
    chunks.push(makeChunk(chunks.length, currentSegments));
  }

  return chunks;
}

function makeChunk(index: number, segments: ScriptSegment[]): ScriptChunk {
  const totalChars = segments.reduce((sum, s) => sum + s.charCount, 0);
  return {
    index,
    segments: [...segments],
    totalChars,
    estimatedTokens: segments.reduce((sum, s) => sum + s.estimatedTokens, 0),
  };
}

/**
 * For small scripts that fit in a single API call, just return the full text.
 */
export function combineSegments(segments: ScriptSegment[]): string {
  return segments.map((s) => s.content).join('\n\n');
}

/**
 * Print a summary of chunking results.
 */
export function chunkSummary(chunks: ScriptChunk[]): string {
  const lines = [`Chunks: ${chunks.length}`];
  for (const chunk of chunks) {
    const segRange = chunk.segments.length === 1
      ? `segment ${chunk.segments[0].index}`
      : `segments ${chunk.segments[0].index}-${chunk.segments[chunk.segments.length - 1].index}`;
    lines.push(
      `  Chunk ${chunk.index}: ${segRange} | ~${chunk.estimatedTokens.toLocaleString()} tokens | ${chunk.totalChars.toLocaleString()} chars`
    );
  }
  return lines.join('\n');
}
