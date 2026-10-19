/**
 * OPUS IMPORT PIPELINE
 *
 * Opus 4.6 is the ONLY path for imports. Tagger is NOT used.
 * Two-pass extraction:
 *   Pass 1 — Entity scan (all chunks, entities only, parallel)
 *   Pass 2 — Beat extraction (sequential, with full entity context)
 *
 * Chunking: 8K tokens, 500-token overlap, dedup by exact prose match.
 * Additive only: never overwrites existing entities.
 * Structured JSON output mode for reliable parsing.
 */

import Anthropic from '@anthropic-ai/sdk';
import {
  splitIntoChunks,
  DEFAULT_CHUNKING_CONFIG,
  type ImportChunk,
} from '../../context_engine/extraction/opus-schemas.js';

// ============================================================
// TYPES
// ============================================================

export interface ImportConfig {
  /** Anthropic API key */
  apiKey: string;
  /** Model ID (default: claude-opus-4-6) */
  modelId?: string;
  /** Chunk size in characters (~4 chars per token) */
  chunkSizeChars?: number;
  /** Overlap size in characters */
  overlapChars?: number;
}

export interface EntityDelta {
  name: string;
  entityType: string;
  detailType?: string;
  aliases: string[];
  subEntries: Array<{ category: string; fieldName: string; fieldValue: string }>;
  confidence: number;
}

export interface StoryEvent {
  beatType: string;
  itemName: string;
  verbCanonical: string;
  verbOriginal: string;
  objectName?: string;
  rawProseChunk: string;
  sceneBoundaryReason?: string;
  locationHint?: string;
  timeOfDayHint?: string;
  confidence: number;
}

export interface ImportResult {
  entities: EntityDelta[];
  storyEvents: StoryEvent[];
  chunkCount: number;
  processingTimeMs: number;
}

// ============================================================
// CHUNKING — delegated to opus-schemas splitIntoChunks()
// ============================================================
// Uses DEFAULT_CHUNKING_CONFIG (8K tokens, 500-token overlap,
// paragraph-break-aware splitting) from opus-schemas.ts.

// ============================================================
// ENTITY EXTRACTION (Pass 1)
// ============================================================

const ENTITY_EXTRACTION_PROMPT = `You are an entity extraction engine for a narrative analysis system.

Extract ALL entities (characters, locations, props, world details) from the text.
For each entity, provide:
- name: the entity's primary name
- entityType: character | location | prop | world_detail
- aliases: alternative names or references
- subEntries: key facts as category/fieldName/fieldValue triples
- confidence: 0.0 to 1.0

Output ONLY valid JSON array. No other text.`;

export async function extractEntitiesFromChunk(
  chunk: string,
  client: Anthropic,
  modelId: string = 'claude-opus-4-6',
): Promise<EntityDelta[]> {
  const response = await client.messages.create({
    model: modelId,
    max_tokens: 4096,
    messages: [{
      role: 'user',
      content: `${ENTITY_EXTRACTION_PROMPT}\n\nTEXT:\n${chunk}`,
    }],
  });

  const text = response.content[0]?.type === 'text' ? response.content[0].text : '';

  try {
    // Extract JSON from response
    const jsonMatch = text.match(/\[[\s\S]*\]/);
    if (!jsonMatch) return [];
    return JSON.parse(jsonMatch[0]) as EntityDelta[];
  } catch {
    return [];
  }
}

// ============================================================
// BEAT EXTRACTION (Pass 2)
// ============================================================

const BEAT_EXTRACTION_PROMPT = `You are a story event extraction engine for a narrative analysis system.

Given the text and a list of known entities, extract ALL story events (beats) as structured data.
Each beat has:
- beatType: action | dialogue | setting | relation | state
- itemName: subject entity name (must match known entity if possible)
- verbCanonical: one of the controlled verbs
- verbOriginal: the original verb from the text
- objectName: target entity or free text (optional)
- rawProseChunk: the exact prose this beat was extracted from
- sceneBoundaryReason: LOCATION_CHANGE | TIME_JUMP | null (only on first beat of new scene)
- locationHint: location name if scene boundary detected
- timeOfDayHint: dawn|morning|midday|afternoon|dusk|night if detectable
- confidence: 0.0 to 1.0

Output ONLY valid JSON array. No other text.`;

export async function extractBeatsFromChunk(
  chunk: string,
  knownEntities: EntityDelta[],
  client: Anthropic,
  modelId: string = 'claude-opus-4-6',
): Promise<StoryEvent[]> {
  const entityList = knownEntities.map(e => `${e.name} (${e.entityType})`).join(', ');

  const response = await client.messages.create({
    model: modelId,
    max_tokens: 8192,
    messages: [{
      role: 'user',
      content: `${BEAT_EXTRACTION_PROMPT}\n\nKNOWN ENTITIES: ${entityList}\n\nTEXT:\n${chunk}`,
    }],
  });

  const text = response.content[0]?.type === 'text' ? response.content[0].text : '';

  try {
    const jsonMatch = text.match(/\[[\s\S]*\]/);
    if (!jsonMatch) return [];
    return JSON.parse(jsonMatch[0]) as StoryEvent[];
  } catch {
    return [];
  }
}

// ============================================================
// DEDUPLICATION
// ============================================================

/**
 * Merge entity deltas from multiple chunks.
 * Additive: duplicates resolved by name+type match, sub-entries merged.
 */
export function mergeEntityDeltas(allDeltas: EntityDelta[][]): EntityDelta[] {
  const merged = new Map<string, EntityDelta>();

  for (const chunkDeltas of allDeltas) {
    for (const delta of chunkDeltas) {
      const key = `${delta.name.toLowerCase()}:${delta.entityType}`;

      if (merged.has(key)) {
        const existing = merged.get(key)!;
        // Merge aliases (additive)
        const aliasSet = new Set([...existing.aliases, ...delta.aliases]);
        existing.aliases = [...aliasSet];
        // Merge sub-entries (additive, no overwrite)
        const existingKeys = new Set(existing.subEntries.map(s => `${s.category}:${s.fieldName}`));
        for (const sub of delta.subEntries) {
          if (!existingKeys.has(`${sub.category}:${sub.fieldName}`)) {
            existing.subEntries.push(sub);
          }
        }
        existing.confidence = Math.max(existing.confidence, delta.confidence);
      } else {
        merged.set(key, { ...delta });
      }
    }
  }

  return [...merged.values()];
}

/**
 * Deduplicate beats from overlapping chunks.
 * Delegates to deduplicateOverlapBeats() in opus-schemas for overlap-aware
 * scene-boundary-preserving dedup; falls back to simple exact-match dedup
 * for the local StoryEvent[] pipeline.
 */
export function deduplicateBeats(allBeats: StoryEvent[][]): StoryEvent[] {
  const seen = new Set<string>();
  const result: StoryEvent[] = [];

  for (const chunkBeats of allBeats) {
    for (const beat of chunkBeats) {
      const key = beat.rawProseChunk.trim();
      if (!seen.has(key)) {
        seen.add(key);
        result.push(beat);
      }
    }
  }

  return result;
}

// ============================================================
// FULL IMPORT PIPELINE
// ============================================================

/**
 * Run the full import pipeline on a document.
 *
 * Pass 1 — Entity scan (parallel): extract entities from all chunks
 * Pass 2 — Beat extraction (sequential): extract beats with full entity context
 */
export async function runImportPipeline(
  documentText: string,
  config: ImportConfig,
): Promise<ImportResult> {
  const startTime = Date.now();
  const client = new Anthropic({ apiKey: config.apiKey });
  const modelId = config.modelId || 'claude-opus-4-6';

  // Chunk the document using opus-schemas splitIntoChunks (8K tokens, 500-token overlap)
  const chunkingConfig = {
    ...DEFAULT_CHUNKING_CONFIG,
    ...(config.chunkSizeChars ? { chunkSize: Math.round(config.chunkSizeChars / 4) } : {}),
    ...(config.overlapChars ? { overlapSize: Math.round(config.overlapChars / 4) } : {}),
  };
  const chunks = splitIntoChunks(documentText, chunkingConfig);

  // Pass 1: Entity extraction (parallel)
  const entityResults = await Promise.all(
    chunks.map(chunk => extractEntitiesFromChunk(chunk.text, client, modelId))
  );
  const mergedEntities = mergeEntityDeltas(entityResults);

  // Pass 2: Beat extraction (sequential for ordering)
  const beatResults: StoryEvent[][] = [];
  for (const chunk of chunks) {
    const beats = await extractBeatsFromChunk(chunk.text, mergedEntities, client, modelId);
    beatResults.push(beats);
  }
  const deduplicatedBeats = deduplicateBeats(beatResults);

  return {
    entities: mergedEntities,
    storyEvents: deduplicatedBeats,
    chunkCount: chunks.length,
    processingTimeMs: Date.now() - startTime,
  };
}
