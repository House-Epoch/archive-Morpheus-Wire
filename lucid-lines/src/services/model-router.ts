// model-router.ts — Deterministic LLM routing (Master Spec §24)

// ── Operation types ────────────────────────────────────────────────

export const Operation = {
  OPUS_EXTRACTION:       'opus-extraction',
  ASK_ACTOR:             'ask-actor',
  PROSE_FROM_OUTLINE:    'prose-from-outline',
  PROSE_FREEFORM:        'prose-freeform',
  STALE_DRIFT_DETECTION: 'stale-drift-detection',
  GP1_CP1_SUMMARY:       'gp1-cp1-summary',
  CP2_CP3_SUMMARY:       'cp2-cp3-summary',
  CONTINUITY_REPORT:     'continuity-report',
  THREAD_SUGGESTIONS:    'thread-suggestions',
  ENTITY_ENRICHMENT_BATCH:  'entity-enrichment-batch',
  ENTITY_ENRICHMENT_SINGLE: 'entity-enrichment-single',

  // Section 26 — World Projection Loop
  WORLD_RESYNTHESIS:      'world-resynthesis',
  ENTITY_ARC_INFERENCE:   'entity-arc-inference',
  OUTLINE_SEEDING:        'outline-seeding',
} as const;

export type Operation = (typeof Operation)[keyof typeof Operation];

// ── Routing result ─────────────────────────────────────────────────

export interface ModelRoute {
  provider: 'anthropic' | 'deepseek' | 'xai';
  model: string;
}

export interface RouteOptions {
  /** Shift+Click override — forces Heavy model regardless of default. */
  forceHeavy?: boolean;
}

// ── Constants ──────────────────────────────────────────────────────

const HEAVY: ModelRoute = { provider: 'anthropic', model: 'claude-opus-4-6' } as const;
/** Lightweight tier — DeepSeek V4 Flash (replaces grok-4-1-fast). */
const LITE: ModelRoute = { provider: 'deepseek', model: 'deepseek-v4-flash' } as const;

// ── Router ─────────────────────────────────────────────────────────

/**
 * Determine which LLM to use for a given operation.
 *
 * Rules are purely deterministic — no DB lookup required.
 * Pass `{ forceHeavy: true }` (Shift+Click) to override any
 * Lite-default operation to Heavy.
 */
export function routeModel(
  operation: Operation,
  options: RouteOptions = {},
): ModelRoute {
  const { forceHeavy = false } = options;

  switch (operation) {
    // ── Always Heavy ───────────────────────────────────────────
    case Operation.OPUS_EXTRACTION:
    case Operation.ASK_ACTOR:
    case Operation.PROSE_FREEFORM:
    case Operation.CP2_CP3_SUMMARY:
    case Operation.ENTITY_ENRICHMENT_SINGLE:
      return HEAVY;

    // ── Lite by default, Heavy on forceHeavy ───────────────────
    case Operation.PROSE_FROM_OUTLINE:
    case Operation.GP1_CP1_SUMMARY:
      return forceHeavy ? HEAVY : LITE;

    // ── Always Lite ────────────────────────────────────────────
    case Operation.STALE_DRIFT_DETECTION:
    case Operation.CONTINUITY_REPORT:
    case Operation.THREAD_SUGGESTIONS:
    case Operation.ENTITY_ENRICHMENT_BATCH:
    case Operation.WORLD_RESYNTHESIS:
    case Operation.ENTITY_ARC_INFERENCE:
    case Operation.OUTLINE_SEEDING:
      return LITE;

    default: {
      // Exhaustiveness check — TypeScript will error if a case is missing.
      const _exhaustive: never = operation;
      throw new Error(`Unknown operation: ${_exhaustive}`);
    }
  }
}
