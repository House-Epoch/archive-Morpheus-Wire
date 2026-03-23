/**
 * IMAGE PROVIDER — Swappable interface + Replicate implementation
 *
 * 4-step image pipeline:
 * 1. Image Prompt editor
 * 2. Entity manager (consistency)
 * 3. Regenerate / Inpaint / Upload
 * 4. Continuity report (Grok)
 *
 * All user-triggered, never auto-generated.
 */

import type { PlugProvider, ProviderConfig, ProviderHealth } from '../../types.js';

// ============================================================
// INTERFACE
// ============================================================

export interface ImageGenerationInput {
  prompt: string;
  negativePrompt?: string;
  width?: number;
  height?: number;
  /** Entity appearance data for consistency */
  entityAppearance?: Record<string, string>;
  /** Reference image URL for img2img */
  referenceImageUrl?: string;
  /** Inpaint mask (base64) */
  inpaintMask?: string;
}

export interface ImageGenerationOutput {
  imageUrl: string;
  modelId: string;
  generationParams: Record<string, unknown>;
  processingTimeMs: number;
}

// ============================================================
// REPLICATE PROVIDER
// ============================================================

export class ReplicateImageProvider implements PlugProvider<ImageGenerationInput, ImageGenerationOutput> {
  name = 'Replicate Nano Banana 2';
  private apiToken: string = '';
  private modelId: string = 'stability-ai/sdxl';
  private lastSuccess?: Date;
  private lastError?: string;

  async init(config: ProviderConfig): Promise<void> {
    this.apiToken = config.apiKey || '';
    this.modelId = (config.options?.modelId as string) || 'stability-ai/sdxl';
  }

  async execute(input: ImageGenerationInput): Promise<ImageGenerationOutput> {
    const startTime = Date.now();

    // Build prompt with entity appearance injection
    let fullPrompt = input.prompt;
    if (input.entityAppearance) {
      const appearanceDesc = Object.entries(input.entityAppearance)
        .map(([key, val]) => `${key}: ${val}`)
        .join(', ');
      fullPrompt = `${fullPrompt}. Character details: ${appearanceDesc}`;
    }

    try {
      const response = await fetch('https://api.replicate.com/v1/predictions', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${this.apiToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          model: this.modelId,
          input: {
            prompt: fullPrompt,
            negative_prompt: input.negativePrompt || 'blurry, low quality, deformed',
            width: input.width || 1024,
            height: input.height || 1024,
            ...(input.referenceImageUrl ? { image: input.referenceImageUrl } : {}),
            ...(input.inpaintMask ? { mask: input.inpaintMask } : {}),
          },
        }),
      });

      if (!response.ok) {
        throw new Error(`Replicate API error: ${response.status}`);
      }

      const prediction = await response.json();

      // Poll for completion
      let result = prediction;
      while (result.status === 'starting' || result.status === 'processing') {
        await new Promise(resolve => setTimeout(resolve, 2000));
        const pollRes = await fetch(`https://api.replicate.com/v1/predictions/${result.id}`, {
          headers: { Authorization: `Bearer ${this.apiToken}` },
        });
        result = await pollRes.json();
      }

      if (result.status !== 'succeeded') {
        throw new Error(`Generation failed: ${result.error || 'Unknown error'}`);
      }

      this.lastSuccess = new Date();
      const imageUrl = Array.isArray(result.output) ? result.output[0] : result.output;

      return {
        imageUrl,
        modelId: this.modelId,
        generationParams: { prompt: fullPrompt, width: input.width, height: input.height },
        processingTimeMs: Date.now() - startTime,
      };
    } catch (err) {
      this.lastError = err instanceof Error ? err.message : 'Unknown error';
      throw err;
    }
  }

  health(): ProviderHealth {
    return {
      healthy: !!this.apiToken,
      lastSuccess: this.lastSuccess,
      lastError: this.lastError,
    };
  }

  async dispose(): Promise<void> {
    // No resources to clean up
  }
}
