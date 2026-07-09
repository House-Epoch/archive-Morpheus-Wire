/**
 * MODULE ARCHITECTURE — Shared Types
 *
 * Every major subsystem is an independent pluggable module.
 * Each has its own error boundary. If one fails, others keep running.
 */

// ============================================================
// PLUG PROVIDER INTERFACE
// ============================================================

/**
 * Generic provider interface for swappable modules.
 * Image, video, audio, and LLM providers all implement this.
 *
 * Swapping a provider = registering a new implementation.
 * Zero board logic changes.
 */
export interface PlugProvider<TIn, TOut> {
  /** Human-readable provider name (e.g., "Replicate Nano Banana 2") */
  name: string;
  /** Initialize the provider with config */
  init(config: ProviderConfig): Promise<void>;
  /** Execute the provider's core function */
  execute(input: TIn): Promise<TOut>;
  /** Check provider health status */
  health(): ProviderHealth;
  /** Clean up resources */
  dispose(): Promise<void>;
}

export interface ProviderConfig {
  /** API key or authentication token */
  apiKey?: string;
  /** Base URL for API calls */
  baseUrl?: string;
  /** Provider-specific configuration */
  options?: Record<string, unknown>;
}

export interface ProviderHealth {
  /** Is the provider operational? */
  healthy: boolean;
  /** Last successful operation timestamp */
  lastSuccess?: Date;
  /** Last error message */
  lastError?: string;
  /** Response latency in ms */
  latencyMs?: number;
}

// ============================================================
// MODULE HEALTH
// ============================================================

export interface ModuleHealth {
  /** Module name */
  module: string;
  /** Is the module operational? */
  healthy: boolean;
  /** Error count since last reset */
  errorCount: number;
  /** Last error details */
  lastError?: {
    message: string;
    timestamp: Date;
    stack?: string;
  };
}

/**
 * Error boundary wrapper for module operations.
 * Catches errors, logs them, and returns a fallback result.
 */
export async function withErrorBoundary<T>(
  moduleName: string,
  operation: () => Promise<T>,
  fallback: T,
  onError?: (error: Error) => void,
): Promise<T> {
  try {
    return await operation();
  } catch (err) {
    const error = err instanceof Error ? err : new Error(String(err));
    console.error(`[${moduleName}] Error:`, error.message);
    onError?.(error);
    return fallback;
  }
}

// ============================================================
// MODEL ROUTING
// ============================================================

/**
 * Model roster — which AI model to use for each task type.
 * All models are accessed via the plug interface and are individually swappable.
 */
export type ModelTier = 'heavy' | 'lite';

export interface ModelConfig {
  tier: ModelTier;
  modelId: string;
  provider: string;
}

/**
 * Default model routing rules from the spec.
 */
export const MODEL_ROUTING: Record<string, ModelTier> = {
  // Always Heavy (Claude Opus 4.6)
  opus_extraction: 'heavy',
  ask_actor: 'heavy',
  prose_generation: 'heavy',
  cp2_summary: 'heavy',
  cp3_summary: 'heavy',
  single_enrichment: 'heavy',

  // Lite by default (DeepSeek V4 Flash)
  gp1_summary: 'lite',
  cp1_summary: 'lite',
  continuity_report: 'lite',
  thread_suggestions: 'lite',
  batch_enrichment: 'lite',
};
