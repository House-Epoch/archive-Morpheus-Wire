/**
 * VIDEO PROVIDER — Swappable interface + Replicate implementation
 *
 * Workflow: Beat shot (image) → video generation → audio overlay.
 * For dialogue beats: video generates lip-sync from audio track.
 */

import type { PlugProvider, ProviderConfig, ProviderHealth } from '../../types.js';

export interface VideoGenerationInput {
  /** Source image URL (beat shot) */
  imageUrl: string;
  /** Video prompt / motion description */
  prompt: string;
  /** Duration in seconds */
  durationSec?: number;
  /** Audio track URL for lip-sync (dialogue beats) */
  audioUrl?: string;
}

export interface VideoGenerationOutput {
  videoUrl: string;
  durationSec: number;
  modelId: string;
  processingTimeMs: number;
}

export class ReplicateVideoProvider implements PlugProvider<VideoGenerationInput, VideoGenerationOutput> {
  name = 'Replicate Video';
  private apiToken: string = '';
  private modelId: string = 'minimax/video-01';
  private lastSuccess?: Date;
  private lastError?: string;

  async init(config: ProviderConfig): Promise<void> {
    this.apiToken = config.apiKey || '';
    this.modelId = (config.options?.modelId as string) || 'minimax/video-01';
  }

  async execute(input: VideoGenerationInput): Promise<VideoGenerationOutput> {
    const startTime = Date.now();

    const response = await fetch('https://api.replicate.com/v1/predictions', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${this.apiToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        model: this.modelId,
        input: {
          image: input.imageUrl,
          prompt: input.prompt,
          duration: input.durationSec || 5,
          ...(input.audioUrl ? { audio: input.audioUrl } : {}),
        },
      }),
    });

    if (!response.ok) throw new Error(`Replicate video error: ${response.status}`);

    let result = await response.json();

    while (result.status === 'starting' || result.status === 'processing') {
      await new Promise(resolve => setTimeout(resolve, 5000));
      const pollRes = await fetch(`https://api.replicate.com/v1/predictions/${result.id}`, {
        headers: { Authorization: `Bearer ${this.apiToken}` },
      });
      result = await pollRes.json();
    }

    if (result.status !== 'succeeded') {
      this.lastError = `Video generation failed: ${result.error}`;
      throw new Error(this.lastError);
    }

    this.lastSuccess = new Date();
    return {
      videoUrl: Array.isArray(result.output) ? result.output[0] : result.output,
      durationSec: input.durationSec || 5,
      modelId: this.modelId,
      processingTimeMs: Date.now() - startTime,
    };
  }

  health(): ProviderHealth {
    return { healthy: !!this.apiToken, lastSuccess: this.lastSuccess, lastError: this.lastError };
  }

  async dispose(): Promise<void> {}
}
