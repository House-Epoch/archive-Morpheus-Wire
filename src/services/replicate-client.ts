/**
 * replicate-client.ts — Generic Replicate API client
 *
 * Provides a single `runPrediction(model, input)` helper consumed by:
 *   - Beat shot generation  (◈SBD-BS / ◈WL)
 *   - Frame cut variants    (◈SBD-FC / ◈WN)
 *   - Action video          (◈SBD-VP / ◈WP)
 *
 * Reference images (◈IMG) are NOT routed through this client —
 * they stay in image-generator.ts / replicate.ts.
 *
 * DO NOT modify src/services/image-generator.ts.
 * DO NOT touch /src/context_engine/ (◈OTC-2).
 */

import Replicate from 'replicate';

// ─── Types ───────────────────────────────────────────────────────────────────

export type ReplicateInput = Record<string, unknown>;

export interface ReplicatePrediction {
  id: string;
  status: 'starting' | 'processing' | 'succeeded' | 'failed' | 'canceled';
  /** Output URLs (images/video) or raw string output. null when not yet ready or on failure. */
  output: string[] | string | null;
  error: string | null;
  metrics: {
    predict_time?: number;
    total_time?: number;
    [key: string]: number | undefined;
  } | null;
}

// ─── Constants ───────────────────────────────────────────────────────────────

const POLL_INTERVAL_MS = 2_500; // 2.5 s between polls
const DEFAULT_TIMEOUT_MS = 5 * 60 * 1_000; // 5-minute default hard cap

// ─── Internal helpers ────────────────────────────────────────────────────────

function buildClient(): Replicate {
  const auth = process.env.REPLICATE_API_TOKEN;
  if (!auth) throw new Error('REPLICATE_API_TOKEN is not set');
  return new Replicate({ auth });
}

/**
 * Parse a model string into the form expected by the Replicate SDK.
 *
 *   "owner/name"           → { model: "owner/name" }
 *   "owner/name:versionhex" → { version: "versionhex" }
 */
function parseModelArg(model: string): { model: string } | { version: string } {
  const colonIdx = model.lastIndexOf(':');
  if (colonIdx > 0) {
    const maybeVersion = model.slice(colonIdx + 1);
    // Version hashes are 64-char hex strings OR v4 UUIDs (8-4-4-4-12)
    if (/^[0-9a-f]{40,}$/i.test(maybeVersion) || /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(maybeVersion)) {
      return { version: maybeVersion };
    }
  }
  return { model };
}

function normaliseOutput(raw: unknown): string[] | string | null {
  if (Array.isArray(raw)) return raw as string[];
  if (typeof raw === 'string') return raw;
  return null;
}

// ─── Core ────────────────────────────────────────────────────────────────────

/**
 * Create a Replicate prediction and poll until it completes.
 *
 * @param model  "owner/name" or "owner/name:versionhash"
 * @param input  Model input payload
 * @returns      Resolved ReplicatePrediction with id, status, output, error, metrics
 * @throws       If REPLICATE_API_TOKEN is missing, the model is not found,
 *               or a non-recoverable API error occurs
 */
export async function runPrediction(
  model: string,
  input: ReplicateInput,
  timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<ReplicatePrediction> {
  const client = buildClient();
  const modelArg = parseModelArg(model);

  // ── Create prediction ──────────────────────────────────────────────────────
  let prediction: Awaited<ReturnType<typeof client.predictions.create>>;
  try {
    prediction = await client.predictions.create({ ...modelArg, input });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    if (msg.includes('404') || /not found/i.test(msg)) {
      throw new Error(`Replicate model not found: "${model}"`);
    }
    throw new Error(`Replicate API error (create): ${msg}`);
  }

  // ── Poll until terminal state ──────────────────────────────────────────────
  const deadline = Date.now() + timeoutMs;

  while (true) {
    if (Date.now() > deadline) {
      const timeoutMin = Math.round(timeoutMs / 60_000);
      return {
        id: prediction.id,
        status: 'failed',
        output: null,
        error: `Prediction timed out after ${timeoutMin} minutes (id: ${prediction.id})`,
        metrics: null,
      };
    }

    await new Promise(r => setTimeout(r, POLL_INTERVAL_MS));

    let current: typeof prediction;
    try {
      current = await client.predictions.get(prediction.id);
    } catch (err: unknown) {
      throw new Error(
        `Replicate API error (poll ${prediction.id}): ${err instanceof Error ? err.message : String(err)}`,
      );
    }

    if (current.status === 'succeeded') {
      return {
        id: current.id,
        status: 'succeeded',
        output: normaliseOutput(current.output),
        error: null,
        metrics: (current.metrics as ReplicatePrediction['metrics']) ?? null,
      };
    }

    if (current.status === 'failed' || current.status === 'canceled') {
      return {
        id: current.id,
        status: current.status,
        output: null,
        error: String(current.error ?? `Prediction ${current.status}`),
        metrics: (current.metrics as ReplicatePrediction['metrics']) ?? null,
      };
    }

    // still 'starting' | 'processing' — keep polling
  }
}

// ─── Singleton factory ────────────────────────────────────────────────────────

export interface ReplicateClient {
  runPrediction: (model: string, input: ReplicateInput) => Promise<ReplicatePrediction>;
}

let _singleton: ReplicateClient | null = null;

/**
 * Returns the shared ReplicateClient singleton.
 * Lazily instantiated on first call.
 */
export function getReplicateClient(): ReplicateClient {
  if (!_singleton) {
    _singleton = { runPrediction };
  }
  return _singleton;
}
