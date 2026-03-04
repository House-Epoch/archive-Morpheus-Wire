/**
 * Emotion Tagger — Dialogue Edge Emotion Classification
 * ======================================================
 * Classifies each dialogue edge (speaker→addressee) with an emotion
 * label using the local Qwen 0.5B model via localClassify().
 *
 * Emotion labels (7-class):
 *   hostile, warm, neutral, tense, playful, fearful, reverent
 *
 * Input: DialogueEdge[] from dialogue-parser.ts
 * Output: Classified edges stored in emotion_edges DB table
 *
 * Performance: ~1-2s per edge, ~50-100 edges per script = 1-3 min total
 * Cost: $0.00 (local model)
 */

import type Database from 'better-sqlite3';
import type { DialogueEdge } from '../graph/types.js';
import { localClassify, isModelReady } from '../inference/local-llm.js';
import { warmUp } from '../inference/model-manager.js';
import { insertEmotionEdge } from '../context/db.js';

// ─── Types ─────────────────────────────────────────────────

export const EMOTION_LABELS = [
  'hostile',   // anger, aggression, confrontation
  'warm',      // affection, care, friendliness
  'neutral',   // informational, transactional, flat
  'tense',     // anxiety, conflict without hostility
  'playful',   // humor, teasing, banter
  'fearful',   // fear, dread, panic
  'reverent',  // respect, awe, deference
] as const;

export type EmotionLabel = typeof EMOTION_LABELS[number];

export interface EmotionTagResult {
  edgesProcessed: number;
  edgesSkipped: number;
  totalDurationMs: number;
  distribution: Record<EmotionLabel, number>;
  errors: Array<{ speaker: string; addressee: string; error: string }>;
}

export interface EmotionTagOptions {
  /** Model cache directory */
  cacheDir?: string;
  /** Skip edges that already have emotion tags in DB */
  skipExisting?: boolean;
}

// ─── Main Tagger ──────────────────────────────────────────

/**
 * Tag all dialogue edges with emotion labels.
 *
 * @param db - SQLite database with emotion_edges table
 * @param edges - Dialogue edges from buildDialogueEdges()
 * @param options - Tagging options
 */
export async function tagDialogueEmotions(
  db: Database.Database,
  edges: DialogueEdge[],
  options: EmotionTagOptions = {}
): Promise<EmotionTagResult> {
  const {
    cacheDir,
    skipExisting = true,
  } = options;

  console.log(`\n${'─'.repeat(50)}`);
  console.log('EMOTION TAGGER — Dialogue Edge Classification');
  console.log(`${'─'.repeat(50)}\n`);

  // Warm up model if needed
  if (!isModelReady()) {
    console.log('  Loading Qwen 0.5B model...');
    await warmUp({ cacheDir });
  }

  // Check existing tags
  const existingTags = new Set<string>();
  if (skipExisting) {
    try {
      const rows = db.prepare('SELECT speaker, addressee FROM emotion_edges').all() as Array<{
        speaker: string; addressee: string;
      }>;
      for (const r of rows) {
        existingTags.add(`${r.speaker}::${r.addressee}`);
      }
    } catch { /* table might not exist */ }
  }

  const result: EmotionTagResult = {
    edgesProcessed: 0,
    edgesSkipped: 0,
    totalDurationMs: 0,
    distribution: {
      hostile: 0, warm: 0, neutral: 0,
      tense: 0, playful: 0, fearful: 0, reverent: 0,
    },
    errors: [],
  };

  console.log(`  Edges to process: ${edges.length}`);

  for (let i = 0; i < edges.length; i++) {
    const edge = edges[i];

    // Skip if already tagged
    const edgeKey = `${edge.speaker}::${edge.addressee}`;
    if (skipExisting && existingTags.has(edgeKey)) {
      result.edgesSkipped++;
      continue;
    }

    try {
      // Build context for classification
      const context = buildEmotionContext(edge);

      // Classify
      const classification = await localClassify(
        context,
        [...EMOTION_LABELS]
      );

      const emotion = classification.label as EmotionLabel;
      const confidence = classification.confidence;

      // Store in DB
      insertEmotionEdge(
        db,
        edge.speaker,
        edge.addressee,
        emotion,
        confidence,
        edge.sampleContext?.slice(0, 200) // cap context length
      );

      result.edgesProcessed++;
      result.totalDurationMs += classification.durationMs;
      result.distribution[emotion] = (result.distribution[emotion] ?? 0) + 1;

      // Progress
      if ((i + 1) % 10 === 0 || i === edges.length - 1) {
        console.log(`  [${i + 1}/${edges.length}] ${edge.speaker}↔${edge.addressee}: ${emotion} (${(confidence * 100).toFixed(0)}%)`);
      }
    } catch (error) {
      const errMsg = error instanceof Error ? error.message : String(error);
      result.errors.push({ speaker: edge.speaker, addressee: edge.addressee, error: errMsg });
    }
  }

  // Summary
  console.log(`\n  Emotion Distribution:`);
  for (const [label, count] of Object.entries(result.distribution)) {
    if (count > 0) {
      const bar = '█'.repeat(Math.min(count, 20));
      console.log(`    ${label.padEnd(10)} ${bar} ${count}`);
    }
  }
  console.log(`  Processed: ${result.edgesProcessed}, Skipped: ${result.edgesSkipped}`);
  console.log(`  Duration: ${(result.totalDurationMs / 1000).toFixed(1)}s`);
  if (result.errors.length > 0) {
    console.log(`  Errors: ${result.errors.length}`);
  }
  console.log(`${'─'.repeat(50)}\n`);

  return result;
}

// ─── Context Builder ──────────────────────────────────────

/**
 * Build a compact text for emotion classification.
 * Uses the speaker, addressee, exchange count, and sample dialogue.
 */
function buildEmotionContext(edge: DialogueEdge): string {
  const parts: string[] = [];

  parts.push(`${edge.speaker} speaking to ${edge.addressee}`);

  if (edge.exchangeCount > 1) {
    parts.push(`(${edge.exchangeCount} exchanges)`);
  }

  if (edge.sampleContext) {
    // Take first ~300 chars of sample context
    const sample = edge.sampleContext.length > 300
      ? edge.sampleContext.slice(0, 300)
      : edge.sampleContext;
    parts.push(`Dialogue: "${sample}"`);
  }

  return parts.join('. ');
}
