/**
 * Model Router — maps task intents to Claude model tiers.
 * Based on CLR-004B model selection table.
 *
 * | Task                              | Tier    |
 * |-----------------------------------|---------|
 * | Phase 1 context selection (Index) | Haiku   |
 * | ANSWER (user question)            | Sonnet  |
 * | SUGGEST (continuity fix)          | Haiku   |
 * | SUGGEST (prompt generation)       | Sonnet  |
 * | Ingestion (project init)          | Opus    |
 */

export type ModelTier = 'haiku' | 'sonnet' | 'opus';

export type TaskIntent =
  | 'INDEX_SELECT'       // Phase 1: Table Index analysis
  | 'ANSWER'             // User question (via Morpheus or Input Judge)
  | 'SUGGEST_CONTINUITY' // Continuity fix suggestions
  | 'SUGGEST_PROMPT'     // Prompt generation
  | 'GENERATE'           // Content generation (Sonnet default)
  | 'INGEST'             // Full project ingestion (Opus)
  | 'EXTRACT'            // Field extraction
  | 'RESOLVE'            // Entity resolution / polish
  | 'PROFILE'            // Entity profile enrichment
  | 'WORLD_SYNTHESIS'    // World parameter synthesis
  | 'NARRATIVE'          // Narrative analysis
  | 'VERIFY';            // Lint verification / entity confirmation

const TASK_MODEL_MAP: Record<TaskIntent, ModelTier> = {
  INDEX_SELECT:       'haiku',
  ANSWER:             'sonnet',
  SUGGEST_CONTINUITY: 'haiku',
  SUGGEST_PROMPT:     'sonnet',
  GENERATE:           'sonnet',
  INGEST:             'opus',
  EXTRACT:            'sonnet',
  RESOLVE:            'sonnet',
  PROFILE:            'sonnet',
  WORLD_SYNTHESIS:    'sonnet',
  NARRATIVE:          'sonnet',
  VERIFY:             'haiku',
};

const MODEL_IDS: Record<ModelTier, string> = {
  haiku:  'claude-haiku-4-5-20251001',
  sonnet: 'claude-sonnet-4-6',
  opus:   'claude-opus-4-6',
};

/**
 * Get the model ID string for a given tier.
 */
export function getModelId(tier: ModelTier): string {
  return MODEL_IDS[tier];
}

/**
 * Get the recommended model tier for a given task intent.
 */
export function getModelForTask(task: TaskIntent): ModelTier {
  return TASK_MODEL_MAP[task];
}

/**
 * Get the model ID string for a given task intent.
 */
export function getModelIdForTask(task: TaskIntent): string {
  return MODEL_IDS[TASK_MODEL_MAP[task]];
}
