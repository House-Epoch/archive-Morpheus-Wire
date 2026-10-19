/**
 * AUDIO PROVIDER — Swappable interface + ElevenLabs implementation
 *
 * Speaker matching: entity.voice_description + entity.eleven_labs_voice_id
 * drives voice selection. Each character entity can have a unique voice.
 * Audio mapped to dialogue beats by speaker entity.
 */

import type { PlugProvider, ProviderConfig, ProviderHealth } from '../../types.js';

export interface AudioGenerationInput {
  text: string;
  voiceId: string;
  voiceDescription?: string;
  modelId?: string;
  stability?: number;
  similarityBoost?: number;
}

export interface AudioGenerationOutput {
  audioUrl: string;
  durationMs: number;
  modelId: string;
}

export class ElevenLabsAudioProvider implements PlugProvider<AudioGenerationInput, AudioGenerationOutput> {
  name = 'ElevenLabs';
  private apiKey: string = '';
  private lastSuccess?: Date;
  private lastError?: string;

  async init(config: ProviderConfig): Promise<void> {
    this.apiKey = config.apiKey || '';
  }

  async execute(input: AudioGenerationInput): Promise<AudioGenerationOutput> {
    const modelId = input.modelId || 'eleven_multilingual_v2';

    const response = await fetch(
      `https://api.elevenlabs.io/v1/text-to-speech/${input.voiceId}`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'xi-api-key': this.apiKey,
        },
        body: JSON.stringify({
          text: input.text,
          model_id: modelId,
          voice_settings: {
            stability: input.stability ?? 0.5,
            similarity_boost: input.similarityBoost ?? 0.75,
          },
        }),
      }
    );

    if (!response.ok) {
      this.lastError = `ElevenLabs error: ${response.status}`;
      throw new Error(this.lastError);
    }

    const audioBlob = await response.blob();
    // In production, upload to Supabase storage and return URL
    const audioUrl = URL.createObjectURL(audioBlob);

    this.lastSuccess = new Date();
    return { audioUrl, durationMs: 0, modelId };
  }

  health(): ProviderHealth {
    return { healthy: !!this.apiKey, lastSuccess: this.lastSuccess, lastError: this.lastError };
  }

  async dispose(): Promise<void> {}
}
