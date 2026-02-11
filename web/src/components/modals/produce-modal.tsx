'use client';

import { useState, useEffect } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import * as VisuallyHidden from '@radix-ui/react-visually-hidden';
import { X, Video, Loader2, AlertCircle, DollarSign, Film, Music, Mic, Image } from 'lucide-react';
import { useStore, useAppStore } from '@/lib/store';
import { fetchAPI } from '@/lib/utils';
import { toast } from '@/components/toast';

interface ProduceModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

interface CostEstimate {
  estimated_cost?: number;
  estimated_tokens?: number;
  scene_count?: number;
  frame_count?: number;
  image_prompts?: number;
  video_prompts?: number;
  dialogue_prompts?: number;
  sound_prompts?: number;
}

const IMAGE_MODELS = [
  { key: 'flux_2_pro', label: 'Flux 2 Pro', description: 'High quality, character consistency' },
  { key: 'seedream', label: 'Seedream 4.5', description: 'Fast, great likeness' },
  { key: 'nano_banana_pro', label: 'Nano Banana Pro', description: 'Fast, good quality' },
];

const VIDEO_MODELS = [
  { key: 'veo', label: 'Veo', description: 'Google video generation' },
  { key: 'kling', label: 'Kling', description: 'High quality motion' },
  { key: 'luma', label: 'Luma Dream Machine', description: 'Creative video' },
  { key: 'wan', label: 'Wan', description: 'Cinematic video' },
];

const AUDIO_MODELS = [
  { key: 'elevenlabs', label: 'ElevenLabs', description: 'Premium voice & SFX' },
];

const RESOLUTIONS = [
  { key: '1K', label: '1K (1024px)' },
  { key: '2K', label: '2K (2048px)' },
  { key: '4K', label: '4K (4096px)' },
];

export function ProduceModal({ open, onOpenChange }: ProduceModalProps) {
  const { projectId } = useStore();
  const { setWorkspaceMode, setProductionState } = useAppStore();

  const [imageModel, setImageModel] = useState('flux_2_pro');
  const [videoModel, setVideoModel] = useState('veo');
  const [audioModel, setAudioModel] = useState('elevenlabs');
  const [resolution, setResolution] = useState('2K');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isEstimating, setIsEstimating] = useState(false);
  const [estimate, setEstimate] = useState<CostEstimate | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Get estimate when modal opens
  useEffect(() => {
    if (open && projectId) {
      getEstimate();
    }
  }, [open, projectId]);

  const getEstimate = async () => {
    if (!projectId) return;
    setIsEstimating(true);
    setError(null);

    try {
      const data = await fetchAPI<{ success: boolean; estimate: CostEstimate }>('/api/production/estimate', {
        method: 'POST',
        body: JSON.stringify({ project_id: projectId }),
      });
      setEstimate(data.estimate);
    } catch (err) {
      // Estimate failure is non-blocking - user can still start production
      setEstimate(null);
      console.warn('Cost estimate unavailable:', err);
    } finally {
      setIsEstimating(false);
    }
  };

  const handleStartProduction = async () => {
    if (!projectId) return;
    setIsSubmitting(true);
    setError(null);

    try {
      const data = await fetchAPI<{ success: boolean; production_id: string; message: string }>('/api/production/produce', {
        method: 'POST',
        body: JSON.stringify({
          project_id: projectId,
          image_model: imageModel,
          video_model: videoModel,
          audio_model: audioModel,
          resolution,
        }),
      });

      if (data.success && data.production_id) {
        setProductionState({ activeProductionId: data.production_id });
        toast.success('Production Started', 'CineProAgent + Lucidboard pipeline running');
        onOpenChange(false);
        setWorkspaceMode('production');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start production');
      toast.error('Production Failed', err instanceof Error ? err.message : 'Unknown error');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/60 z-50" />
        <Dialog.Content className="fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[650px] max-h-[85vh] bg-gradient-to-br from-[#0a1f0a] via-[#0d0d0d] to-[#0a0a0a] border border-[#39ff14]/30 rounded-lg shadow-xl shadow-[#39ff14]/10 z-50 flex flex-col">
          <VisuallyHidden.Root>
            <Dialog.Description>
              Configure and start multi-modal production using CineProAgent and Lucidboard.
            </Dialog.Description>
          </VisuallyHidden.Root>

          {/* Header */}
          <div className="flex items-center justify-between px-6 py-4 border-b border-gl-border">
            <Dialog.Title className="text-xl font-semibold text-gl-text-primary flex items-center gap-2">
              <Video className="w-5 h-5 text-teal-400" /> Produce
            </Dialog.Title>
            <Dialog.Close className="p-1 hover:bg-gl-bg-hover rounded">
              <X className="w-5 h-5 text-gl-text-muted" />
            </Dialog.Close>
          </div>

          {/* Content */}
          <div className="flex-1 overflow-y-auto p-6 space-y-5">
            {/* Estimate Banner */}
            {isEstimating ? (
              <div className="flex items-center gap-2 p-3 bg-teal-500/10 border border-teal-500/30 rounded-lg">
                <Loader2 className="w-4 h-4 text-teal-400 animate-spin" />
                <span className="text-sm text-teal-300">Getting cost estimate...</span>
              </div>
            ) : estimate ? (
              <div className="p-4 bg-teal-500/10 border border-teal-500/30 rounded-lg space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-teal-300 flex items-center gap-1.5">
                    <DollarSign className="w-4 h-4" /> Cost Estimate
                  </span>
                  <span className="text-lg font-bold text-teal-200">
                    ~${(estimate.estimated_cost ?? 0).toFixed(2)}
                  </span>
                </div>
                <div className="grid grid-cols-4 gap-3 text-xs text-gl-text-muted">
                  <div className="flex items-center gap-1">
                    <Image className="w-3 h-3" /> {estimate.image_prompts ?? estimate.frame_count ?? 0} images
                  </div>
                  <div className="flex items-center gap-1">
                    <Film className="w-3 h-3" /> {estimate.video_prompts ?? 0} videos
                  </div>
                  <div className="flex items-center gap-1">
                    <Mic className="w-3 h-3" /> {estimate.dialogue_prompts ?? 0} dialogue
                  </div>
                  <div className="flex items-center gap-1">
                    <Music className="w-3 h-3" /> {estimate.sound_prompts ?? 0} sound
                  </div>
                </div>
                <p className="text-xs text-gl-text-muted">
                  {estimate.scene_count ?? 0} scenes, {estimate.frame_count ?? 0} frames
                </p>
              </div>
            ) : null}

            {/* Image Model */}
            <div>
              <label className="block text-sm font-medium text-gl-text-secondary mb-2 flex items-center gap-1.5">
                <Image className="w-4 h-4" /> Image Model
              </label>
              <div className="grid grid-cols-3 gap-2">
                {IMAGE_MODELS.map((m) => (
                  <button
                    key={m.key}
                    onClick={() => setImageModel(m.key)}
                    className={`p-2.5 rounded-md border text-left transition-colors ${
                      imageModel === m.key
                        ? 'border-green-500/60 bg-green-500/10 text-green-300'
                        : 'border-gl-border bg-gl-bg-medium text-gl-text-muted hover:border-gl-border-hover'
                    }`}
                  >
                    <div className="text-xs font-medium">{m.label}</div>
                    <div className="text-[10px] opacity-70 mt-0.5">{m.description}</div>
                  </button>
                ))}
              </div>
            </div>

            {/* Video Model */}
            <div>
              <label className="block text-sm font-medium text-gl-text-secondary mb-2 flex items-center gap-1.5">
                <Film className="w-4 h-4" /> Video Model
              </label>
              <div className="grid grid-cols-4 gap-2">
                {VIDEO_MODELS.map((m) => (
                  <button
                    key={m.key}
                    onClick={() => setVideoModel(m.key)}
                    className={`p-2.5 rounded-md border text-left transition-colors ${
                      videoModel === m.key
                        ? 'border-blue-500/60 bg-blue-500/10 text-blue-300'
                        : 'border-gl-border bg-gl-bg-medium text-gl-text-muted hover:border-gl-border-hover'
                    }`}
                  >
                    <div className="text-xs font-medium">{m.label}</div>
                    <div className="text-[10px] opacity-70 mt-0.5">{m.description}</div>
                  </button>
                ))}
              </div>
            </div>

            {/* Audio Model */}
            <div>
              <label className="block text-sm font-medium text-gl-text-secondary mb-2 flex items-center gap-1.5">
                <Music className="w-4 h-4" /> Audio Model
              </label>
              <div className="grid grid-cols-3 gap-2">
                {AUDIO_MODELS.map((m) => (
                  <button
                    key={m.key}
                    onClick={() => setAudioModel(m.key)}
                    className={`p-2.5 rounded-md border text-left transition-colors ${
                      audioModel === m.key
                        ? 'border-purple-500/60 bg-purple-500/10 text-purple-300'
                        : 'border-gl-border bg-gl-bg-medium text-gl-text-muted hover:border-gl-border-hover'
                    }`}
                  >
                    <div className="text-xs font-medium">{m.label}</div>
                    <div className="text-[10px] opacity-70 mt-0.5">{m.description}</div>
                  </button>
                ))}
              </div>
            </div>

            {/* Resolution */}
            <div>
              <label className="block text-sm font-medium text-gl-text-secondary mb-2">
                Resolution
              </label>
              <div className="flex gap-2">
                {RESOLUTIONS.map((r) => (
                  <button
                    key={r.key}
                    onClick={() => setResolution(r.key)}
                    className={`px-4 py-2 rounded-md border text-sm transition-colors ${
                      resolution === r.key
                        ? 'border-gl-accent/60 bg-gl-accent/10 text-gl-accent'
                        : 'border-gl-border bg-gl-bg-medium text-gl-text-muted hover:border-gl-border-hover'
                    }`}
                  >
                    {r.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Error */}
            {error && (
              <div className="flex items-start gap-2 p-3 bg-red-500/10 border border-red-500/30 rounded-lg">
                <AlertCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                <span className="text-sm text-red-400 whitespace-pre-wrap">{error}</span>
              </div>
            )}
          </div>

          {/* Footer */}
          <div className="flex justify-between items-center gap-3 px-6 py-4 border-t border-gl-border">
            <p className="text-xs text-gl-text-muted">
              CineProAgent generates prompts, Lucidboard creates assets
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => onOpenChange(false)}
                disabled={isSubmitting}
                className="px-4 py-2 text-sm bg-gray-700 hover:bg-gray-600 border border-gray-600 rounded-md font-medium text-white disabled:opacity-50 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleStartProduction}
                disabled={isSubmitting || !projectId}
                className="px-5 py-2 text-sm bg-gradient-to-r from-green-600 to-teal-600 hover:from-green-500 hover:to-teal-500 border border-green-500/40 rounded-md font-medium text-white flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed transition-colors shadow-sm"
              >
                {isSubmitting ? (
                  <><Loader2 className="w-4 h-4 animate-spin" /> Starting...</>
                ) : (
                  <><Video className="w-4 h-4" /> Produce</>
                )}
              </button>
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
