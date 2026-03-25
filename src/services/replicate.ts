/**
 * Replicate API Client — V1 REST API
 *
 * Image generation models:
 *   - pimage: Fast text-to-image (< 1s), for reference/entity images
 *   - nano_banana_2: Glyph-prompted scene/board generation with image inputs
 *
 * Uses `Prefer: wait` for synchronous predictions, falls back to polling.
 */

const POLL_INTERVAL_MS = 2_000;
const MAX_POLL_ATTEMPTS = 60;
const PREDICTIONS_URL = 'https://api.replicate.com/v1/predictions';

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

// ═══════════════════════════════════════════════════════════════════════
// MODEL VERSIONS
// ═══════════════════════════════════════════════════════════════════════

// pimage: Fast text-to-image (< 1s), for reference images
const PIMAGE_MODEL = 'prunaai/p-image:8527975e894984ac13c83a6ba96533dbe666cd1093b0dc4ba3632c0baa5f3ca2';

// nano_banana_2: Glyph-prompted scene/board generation with image inputs
const NANO_BANANA_MODEL = 'google/nano-banana-pro:712e06a8e122fb7c8dae55dcf7ad6a8e717afb7b1c41c889fc8c5132fd42f374';

// ═══════════════════════════════════════════════════════════════════════
// REFERENCE MODEL REGISTRY — for API compatibility
// ═══════════════════════════════════════════════════════════════════════

export const REFERENCE_MODELS: Record<string, { name: string; promptStyle: 'natural' }> = {
  pimage: { name: 'PImage', promptStyle: 'natural' },
};

export function set_reference_model(_model: string): void {
  // Only pimage is supported for reference images
}

export function get_reference_model(): { name: string; promptStyle: 'natural' } {
  return REFERENCE_MODELS.pimage;
}

export async function callReferenceModel(prompt: string, width: number, height: number): Promise<ReplicateResult> {
  return callPImage({ prompt, width, height });
}

// ═══════════════════════════════════════════════════════════════════════
// PIMAGE — fast text-to-image for reference images
// ═══════════════════════════════════════════════════════════════════════

export interface PImageInput {
  prompt: string;
  width?: number;
  height?: number;
  aspect_ratio?: string;
  seed?: number;
  disable_safety_checker?: boolean;
}

/**
 * Generate a reference image using pimage.
 * Fast (<1s), good for entity/reference image generation.
 */
export async function callPImage(input: PImageInput): Promise<ReplicateResult> {
  const payload: Record<string, unknown> = {
    prompt: input.prompt,
    output_format: 'jpg',
  };
  if (input.width) payload.width = input.width;
  if (input.height) payload.height = input.height;
  if (input.aspect_ratio) payload.aspect_ratio = input.aspect_ratio;
  if (input.seed !== undefined) payload.seed = input.seed;
  if (input.disable_safety_checker) payload.disable_safety_checker = true;

  return callReplicateModel(PIMAGE_MODEL, payload);
}

/**
 * @deprecated Use callPImage instead. For image editing with reference images.
 */
export async function callPImageEdit(input: {
  prompt: string;
  images: string[];
  aspect_ratio?: string;
  seed?: number;
}): Promise<ReplicateResult> {
  const payload: Record<string, unknown> = {
    prompt: input.prompt,
    images: input.images,
    output_format: 'jpg',
  };
  if (input.aspect_ratio) payload.aspect_ratio = input.aspect_ratio;
  if (input.seed !== undefined) payload.seed = input.seed;

  return callReplicateModel(PIMAGE_MODEL, payload);
}

// ═══════════════════════════════════════════════════════════════════════
// FLUX 2 PRO — alternative scene/board generation (stubbed)
// ═══════════════════════════════════════════════════════════════════════

export async function callFlux2Pro(
  prompt: string,
  imageInputs: string[] = [],
  aspectRatio: string = '16:9',
): Promise<ReplicateResult> {
  // Stub: Flux 2 Pro not available in this environment
  return { success: false, outputUrl: null, error: 'Flux2Pro not available', rawResponse: null };
}

// ═══════════════════════════════════════════════════════════════════════
// NANO BANANA 2 — glyph-prompted scene/board generation
// ═══════════════════════════════════════════════════════════════════════

/**
 * Call Nano Banana Pro for scene frames (glyph prompts + image inputs).
 * Default model for board/storyboard generation.
 */
export async function callNanoBanana2(
  prompt: string,
  imageInputs: string[] = [],
  aspectRatio: string = '16:9',
): Promise<ReplicateResult> {
  const input: Record<string, unknown> = {
    prompt,
    aspect_ratio: aspectRatio,
    output_format: 'jpg',
    resolution: '1024x1024',
  };
  if (imageInputs.length > 0) {
    input.image_input = imageInputs;
  }
  return callReplicateModel(NANO_BANANA_MODEL, input);
}

// ═══════════════════════════════════════════════════════════════════════
// SHARED — generic Replicate caller with Prefer:wait + polling
// ═══════════════════════════════════════════════════════════════════════

async function callReplicateModel(
  model: string,
  input: Record<string, unknown>,
): Promise<ReplicateResult> {
  const token = getToken();

  const [ownerName, versionId] = model.split(':');
  if (!ownerName || !versionId) {
    return {
      success: false,
      outputUrl: null,
      error: `Invalid model format: ${model}. Expected "owner/name:versionId"`,
      rawResponse: null,
    };
  }

  try {
    const resp = await fetch(PREDICTIONS_URL, {
      method: 'POST',
      headers: {
        'Authorization': `Bearer ${token}`,
        'Content-Type': 'application/json',
        'Prefer': 'wait',
      },
      body: JSON.stringify({ version: `${ownerName}:${versionId}`, input }),
      signal: AbortSignal.timeout(120_000),
    });

    const data = await resp.json() as Record<string, unknown>;

    if ((resp.status === 200 || resp.status === 201) && data.output) {
      return parseOutput(data);
    }

    if (data.status === 'starting' || data.status === 'processing') {
      const pollUrl = (data.urls as Record<string, string>)?.get;
      if (pollUrl) return await pollPrediction(pollUrl, token);
    }

    const error = (data.error ?? data.detail ?? `HTTP ${resp.status}`) as string;
    return { success: false, outputUrl: null, error: String(error), rawResponse: data };
  } catch (err) {
    return { success: false, outputUrl: null, error: String(err), rawResponse: null };
  }
}

function parseOutput(data: Record<string, unknown>): ReplicateResult {
  const output = data.output;
  let outputUrl: string | null = null;
  if (Array.isArray(output)) outputUrl = output[0] ?? null;
  else if (typeof output === 'string') outputUrl = output;

  return { success: !!outputUrl, outputUrl, error: null, rawResponse: data };
}

async function pollPrediction(url: string, token: string): Promise<ReplicateResult> {
  for (let i = 0; i < MAX_POLL_ATTEMPTS; i++) {
    await new Promise(r => setTimeout(r, POLL_INTERVAL_MS));

    const resp = await fetch(url, {
      headers: { 'Authorization': `Bearer ${token}` },
      signal: AbortSignal.timeout(30_000),
    });

    const data = await resp.json() as Record<string, unknown>;

    if (data.status === 'succeeded' && data.output) return parseOutput(data);
    if (data.status === 'failed' || data.status === 'canceled') {
      return { success: false, outputUrl: null, error: String(data.error ?? `Prediction ${data.status}`), rawResponse: data };
    }
  }

  return { success: false, outputUrl: null, error: 'Prediction timed out after polling', rawResponse: null };
}
