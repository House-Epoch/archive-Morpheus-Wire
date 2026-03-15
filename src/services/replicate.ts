/**
 * Replicate API Client — Nano Banana 2
 *
 * Minimal fetch()-based client matching the Python reference.
 * Uses the `Prefer: wait` header for synchronous prediction.
 * Falls back to polling if the prediction isn't immediately ready.
 */

const REPLICATE_URL = 'https://api.replicate.com/v1/models/google/nano-banana-2/predictions';
const POLL_INTERVAL_MS = 2_000;
const MAX_POLL_ATTEMPTS = 60; // 2 min max

function getToken(): string {
  const token = process.env.REPLICATE_API_TOKEN;
  if (!token) throw new Error('REPLICATE_API_TOKEN not set');
  return token;
}

export interface ReplicateResult {
  success: boolean;
  outputUrl: string | null;
  error: string | null;
  rawResponse: unknown;
}

/**
 * Call Replicate's google/nano-banana-2 model.
 *
 * Mirrors the Python reference: sends `Prefer: wait` so the response
 * includes the output directly when the prediction completes within
 * the server timeout. If it returns processing status, polls until done.
 */
export async function callNanoBanana2(
  prompt: string,
  imageInput: string[],
  aspectRatio: string = '16:9',
): Promise<ReplicateResult> {
  const token = getToken();

  const headers: Record<string, string> = {
    'Authorization': `Bearer ${token}`,
    'Content-Type': 'application/json',
    'Prefer': 'wait',
  };

  const payload = {
    input: {
      prompt,
      image_input: imageInput,
      aspect_ratio: aspectRatio,
      output_format: 'jpg',
    },
  };

  try {
    const resp = await fetch(REPLICATE_URL, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(120_000),
    });

    const data = await resp.json() as Record<string, unknown>;

    // If output is already present (Prefer: wait succeeded)
    if ((resp.status === 200 || resp.status === 201) && data.output) {
      return parseOutput(data);
    }

    // If prediction is still processing, poll the prediction URL
    if (data.status === 'starting' || data.status === 'processing') {
      const pollUrl = (data.urls as Record<string, string>)?.get;
      if (pollUrl) {
        return await pollPrediction(pollUrl, token);
      }
    }

    // Error case
    const error = (data.error ?? data.detail ?? `HTTP ${resp.status}`) as string;
    return { success: false, outputUrl: null, error: String(error), rawResponse: data };
  } catch (err) {
    return {
      success: false,
      outputUrl: null,
      error: String(err),
      rawResponse: null,
    };
  }
}

function parseOutput(data: Record<string, unknown>): ReplicateResult {
  const output = data.output;
  let outputUrl: string | null = null;

  if (Array.isArray(output)) {
    outputUrl = output[0] ?? null;
  } else if (typeof output === 'string') {
    outputUrl = output;
  }

  return {
    success: !!outputUrl,
    outputUrl,
    error: null,
    rawResponse: data,
  };
}

async function pollPrediction(url: string, token: string): Promise<ReplicateResult> {
  for (let i = 0; i < MAX_POLL_ATTEMPTS; i++) {
    await new Promise(r => setTimeout(r, POLL_INTERVAL_MS));

    const resp = await fetch(url, {
      headers: { 'Authorization': `Bearer ${token}` },
      signal: AbortSignal.timeout(30_000),
    });

    const data = await resp.json() as Record<string, unknown>;

    if (data.status === 'succeeded' && data.output) {
      return parseOutput(data);
    }

    if (data.status === 'failed' || data.status === 'canceled') {
      return {
        success: false,
        outputUrl: null,
        error: String(data.error ?? `Prediction ${data.status}`),
        rawResponse: data,
      };
    }

    // Still processing — continue polling
  }

  return {
    success: false,
    outputUrl: null,
    error: 'Prediction timed out after polling',
    rawResponse: null,
  };
}
