/**
 * Replicate API Client
 *
 * Two model tiers:
 *   - Scene model: Nano Banana 2 (glyph prompts + legend image)
 *   - Reference model: swappable via set_reference_model()
 *
 * Uses `Prefer: wait` for synchronous predictions, falls back to polling.
 */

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

// ═══════════════════════════════════════════════════════════════════════
// REFERENCE MODEL REGISTRY — set_reference_model()
// ═══════════════════════════════════════════════════════════════════════

export interface ReferenceModelConfig {
  /** Display name */
  name: string;
  /** Replicate API URL */
  url: string;
  /** How to build the input payload from prompt + dimensions */
  buildInput: (prompt: string, width: number, height: number) => Record<string, unknown>;
  /** Default width in px */
  defaultWidth: number;
  /** Default height in px */
  defaultHeight: number;
  /** Whether this model uses image_input (legend, refs) */
  usesImageInput: boolean;
  /** Whether this model expects glyph prompts or natural language */
  promptStyle: 'glyph' | 'natural';
}

/** Derive a Nano Banana-compatible aspect_ratio string from pixel dimensions. */
function dimsToAspectRatio(w: number, h: number): string {
  const r = w / h;
  if (r >= 1.65) return '16:9';
  if (r >= 1.15) return '4:3';
  if (r >= 0.9) return '1:1';
  if (r >= 0.65) return '3:4';
  return '2:3';
}

/** Built-in model presets */
export const REFERENCE_MODELS: Record<string, ReferenceModelConfig> = {
  pimage: {
    name: 'PImage',
    url: 'https://api.replicate.com/v1/models/prunaai/p-image/predictions',
    buildInput: (prompt, width, height) => ({
      prompt,
      width,
      height,
      output_format: 'jpg',
    }),
    defaultWidth: 768,
    defaultHeight: 1280,
    usesImageInput: false,
    promptStyle: 'natural',
  },
  nano_banana_2: {
    name: 'Nano Banana Pro',
    url: 'https://api.replicate.com/v1/models/google/nano-banana-pro/predictions',
    buildInput: (prompt, w, h) => ({
      prompt,
      aspect_ratio: dimsToAspectRatio(w, h),
      output_format: 'jpg',
    }),
    defaultWidth: 768,
    defaultHeight: 1152,
    usesImageInput: true,
    promptStyle: 'glyph',
  },
  flux_schnell: {
    name: 'Flux Schnell',
    url: 'https://api.replicate.com/v1/models/black-forest-labs/flux-schnell/predictions',
    buildInput: (prompt, width, height) => ({
      prompt,
      width,
      height,
      output_format: 'jpg',
      num_outputs: 1,
    }),
    defaultWidth: 768,
    defaultHeight: 1280,
    usesImageInput: false,
    promptStyle: 'natural',
  },
  sdxl: {
    name: 'SDXL',
    url: 'https://api.replicate.com/v1/models/stability-ai/sdxl/predictions',
    buildInput: (prompt, width, height) => ({
      prompt,
      width,
      height,
      output_format: 'jpg',
      num_outputs: 1,
    }),
    defaultWidth: 768,
    defaultHeight: 1280,
    usesImageInput: false,
    promptStyle: 'natural',
  },
  flux2pro: {
    name: 'Flux 2 Pro',
    url: 'https://api.replicate.com/v1/models/black-forest-labs/flux-2-pro/predictions',
    buildInput: (prompt, width, height) => ({
      prompt,
      width,
      height,
      output_format: 'png',
      safety_tolerance: 6,
    }),
    defaultWidth: 1344,
    defaultHeight: 768,
    usesImageInput: true,
    promptStyle: 'natural',
  },
  grok_imagine_video: {
    name: 'Grok Imagine Video',
    url: 'https://api.replicate.com/v1/models/xai/grok-imagine-video/predictions',
    buildInput: (prompt, _w, _h) => ({
      prompt,
      resolution: '720p',
      duration: 15,
      aspect_ratio: '16:9',
    }),
    defaultWidth: 1280,
    defaultHeight: 720,
    usesImageInput: false,
    promptStyle: 'natural' as const,
  },
};

/** Active reference model — defaults to pimage */
let _activeRefModel: ReferenceModelConfig = REFERENCE_MODELS.pimage;

/**
 * Swap the reference image model.
 * Pass a preset key ('pimage', 'nano_banana_2', 'flux_schnell', 'sdxl')
 * or a full ReferenceModelConfig for custom models.
 */
export function set_reference_model(modelOrKey: string | ReferenceModelConfig): void {
  if (typeof modelOrKey === 'string') {
    const preset = REFERENCE_MODELS[modelOrKey];
    if (!preset) {
      throw new Error(
        `Unknown reference model "${modelOrKey}". Available: ${Object.keys(REFERENCE_MODELS).join(', ')}`,
      );
    }
    _activeRefModel = preset;
  } else {
    _activeRefModel = modelOrKey;
  }
}

/** Get the current reference model config */
export function get_reference_model(): ReferenceModelConfig {
  return _activeRefModel;
}

/**
 * Call the active reference model.
 * Dispatches through whichever model is set via set_reference_model().
 */
export async function callReferenceModel(
  prompt: string,
  width?: number,
  height?: number,
): Promise<ReplicateResult> {
  const model = _activeRefModel;
  const w = width ?? model.defaultWidth;
  const h = height ?? model.defaultHeight;

  return callReplicateModel(model.url, model.buildInput(prompt, w, h));
}

// ═══════════════════════════════════════════════════════════════════════
// P-IMAGE EDIT — image editing via prunaai/p-image-edit
// ═══════════════════════════════════════════════════════════════════════

const PIMAGE_EDIT_URL = 'https://api.replicate.com/v1/models/prunaai/p-image-edit/predictions';

export interface PImageEditInput {
  /** Text prompt describing the desired edits */
  prompt: string;
  /** 1-5 image URLs (source image + optional entity reference images) */
  images: string[];
  /** Output aspect ratio */
  aspect_ratio?: string;
  /** Reproducibility seed */
  seed?: number;
}

/**
 * Call PImage-Edit on Replicate for image editing.
 * Accepts 1-5 images: first is the source frame, rest are entity references.
 */
export async function callPImageEdit(input: PImageEditInput): Promise<ReplicateResult> {
  return callReplicateModel(PIMAGE_EDIT_URL, {
    prompt: input.prompt,
    images: input.images,
    ...(input.aspect_ratio && { aspect_ratio: input.aspect_ratio }),
    ...(input.seed !== undefined && { seed: input.seed }),
  });
}

// ═══════════════════════════════════════════════════════════════════════
// SCENE MODEL — Nano Banana 2 (fixed, glyph-based)
// ═══════════════════════════════════════════════════════════════════════

const NANO_BANANA_URL = 'https://api.replicate.com/v1/models/google/nano-banana-pro/predictions';

/**
 * Call Nano Banana Pro for scene frames (glyph prompts + legend image).
 * This is NOT swappable — scene generation always uses this model.
 */
export async function callNanoBanana2(
  prompt: string,
  imageInput: string[],
  aspectRatio: string = '16:9',
): Promise<ReplicateResult> {
  return callReplicateModel(NANO_BANANA_URL, {
    prompt,
    image_input: imageInput,
    aspect_ratio: aspectRatio,
    output_format: 'jpg',
  });
}

// ═══════════════════════════════════════════════════════════════════════
// BOARD MODEL — Flux 2 Pro (reference images via input_images param)
// ═══════════════════════════════════════════════════════════════════════

const FLUX2PRO_URL = 'https://api.replicate.com/v1/models/black-forest-labs/flux-2-pro/predictions';

/**
 * Call Flux 2 Pro for board frames (natural language prompts + reference images).
 * Supports up to 8 input_images for entity/scene references.
 */
export async function callFlux2Pro(
  prompt: string,
  inputImages: string[],
  aspectRatio: string = '16:9',
): Promise<ReplicateResult> {
  return callReplicateModel(FLUX2PRO_URL, {
    prompt,
    ...(inputImages.length > 0 && { input_images: inputImages }),
    aspect_ratio: aspectRatio,
    output_format: 'png',
    safety_tolerance: 6,
  });
}

// ═══════════════════════════════════════════════════════════════════════
// SHARED — generic Replicate caller with Prefer:wait + polling
// ═══════════════════════════════════════════════════════════════════════

async function callReplicateModel(
  url: string,
  input: Record<string, unknown>,
): Promise<ReplicateResult> {
  const token = getToken();

  const headers: Record<string, string> = {
    'Authorization': `Bearer ${token}`,
    'Content-Type': 'application/json',
    'Prefer': 'wait',
  };

  try {
    const resp = await fetch(url, {
      method: 'POST',
      headers,
      body: JSON.stringify({ input }),
      signal: AbortSignal.timeout(120_000),
    });

    const data = await resp.json() as Record<string, unknown>;

    if ((resp.status === 200 || resp.status === 201) && data.output) {
      return parseOutput(data);
    }

    if (data.status === 'starting' || data.status === 'processing') {
      const pollUrl = (data.urls as Record<string, string>)?.get;
      if (pollUrl) {
        return await pollPrediction(pollUrl, token);
      }
    }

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
  }

  return {
    success: false,
    outputUrl: null,
    error: 'Prediction timed out after polling',
    rawResponse: null,
  };
}
