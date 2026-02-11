'use client';

import { useState, useEffect, useRef } from 'react';
import { useAppStore } from '@/lib/store';
import type { GenerationJob, ProductionCost } from '@/lib/store';
import { fetchAPI } from '@/lib/utils';
import {
  Video, Image, Film, Music, Mic, AlertCircle, Loader2,
  DollarSign, CheckCircle2, Clock, XCircle, RefreshCw,
  ChevronRight, Maximize2, Play, Download
} from 'lucide-react';
import { cn } from '@/lib/utils';

// Types for production data from backend
interface ProductionStatus {
  id: string;
  status: string;
  progress: number;
  cinepro_session_id: string | null;
  cinepro_status: string;
  cinepro_cost: number;
  lucidboard_storyboard_id: string | null;
  lucidboard_status: string;
  lucidboard_cost: number;
  image_prompts_count: number;
  video_prompts_count: number;
  dialogue_prompts_count: number;
  sound_prompts_count: number;
  images_generated: number;
  videos_generated: number;
  audio_generated: number;
  logs: string[];
  started_at: string;
  completed_at: string | null;
  error: string | null;
}

interface FrameAsset {
  id: string;
  scene: number;
  frame: number;
  camera: string;
  status: string;
  cost: number;
  tags: string[];
  assets: {
    image: { url: string | null; status: string; model: string };
    video: { url: string | null; status: string; model: string };
    dialogue: { url: string | null; status: string; model: string };
    sound: { url: string | null; status: string; model: string };
  };
}

// Asset type badge component
function AssetBadge({ type, status }: { type: string; status: string }) {
  const icons: Record<string, typeof Image> = {
    image: Image,
    video: Film,
    dialogue: Mic,
    sound: Music,
  };
  const Icon = icons[type] || Image;

  const statusColors: Record<string, string> = {
    complete: 'text-green-400',
    generating: 'text-amber-400 animate-pulse',
    pending: 'text-gray-500',
    error: 'text-red-400',
  };

  return (
    <span className={cn('inline-flex items-center gap-0.5', statusColors[status] || 'text-gray-500')}>
      <Icon className="w-3 h-3" />
      {status === 'complete' && <CheckCircle2 className="w-2 h-2" />}
      {status === 'generating' && <Loader2 className="w-2 h-2 animate-spin" />}
      {status === 'error' && <XCircle className="w-2 h-2" />}
      {status === 'pending' && <Clock className="w-2 h-2" />}
    </span>
  );
}

// Scene card in timeline
function SceneCard({
  frame,
  isSelected,
  onClick,
}: {
  frame: FrameAsset;
  isSelected: boolean;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        'flex-shrink-0 w-40 rounded-lg border transition-all overflow-hidden',
        isSelected
          ? 'border-teal-500/60 bg-teal-500/10 ring-1 ring-teal-500/30'
          : 'border-gl-border bg-gl-bg-medium hover:border-gl-border-hover'
      )}
    >
      {/* Frame image preview */}
      <div className="aspect-video bg-black/40 flex items-center justify-center relative">
        {frame.assets.image.url ? (
          <img
            src={frame.assets.image.url}
            alt={`Frame ${frame.id}`}
            className="w-full h-full object-cover"
          />
        ) : (
          <Video className="w-8 h-8 text-gray-600" />
        )}
        {/* Status overlay */}
        {frame.status === 'generating' && (
          <div className="absolute inset-0 bg-black/50 flex items-center justify-center">
            <Loader2 className="w-6 h-6 text-teal-400 animate-spin" />
          </div>
        )}
      </div>

      {/* Frame info */}
      <div className="p-2">
        <div className="text-xs font-mono text-gl-text-secondary mb-1">[{frame.id}]</div>
        <div className="flex items-center gap-1.5">
          <AssetBadge type="image" status={frame.assets.image.status} />
          <AssetBadge type="video" status={frame.assets.video.status} />
          <AssetBadge type="dialogue" status={frame.assets.dialogue.status} />
          <AssetBadge type="sound" status={frame.assets.sound.status} />
        </div>
      </div>
    </button>
  );
}

// Asset detail panel
function AssetPanel({ frame }: { frame: FrameAsset | null }) {
  const [activeTab, setActiveTab] = useState<'image' | 'video' | 'dialogue' | 'sound' | 'cost'>('image');

  if (!frame) {
    return (
      <div className="flex-1 flex items-center justify-center text-gl-text-muted text-sm">
        Select a frame to view assets
      </div>
    );
  }

  const tabs = [
    { key: 'image' as const, label: 'Image', icon: Image },
    { key: 'video' as const, label: 'Video', icon: Film },
    { key: 'dialogue' as const, label: 'Dialogue', icon: Mic },
    { key: 'sound' as const, label: 'Sound', icon: Music },
    { key: 'cost' as const, label: 'Cost', icon: DollarSign },
  ];

  const currentAsset = activeTab !== 'cost' ? frame.assets[activeTab] : null;

  return (
    <div className="flex-1 flex flex-col">
      {/* Tab bar */}
      <div className="flex items-center gap-1 px-4 py-2 border-b border-gl-border">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          return (
            <button
              key={tab.key}
              onClick={() => setActiveTab(tab.key)}
              className={cn(
                'flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium transition-colors',
                activeTab === tab.key
                  ? 'bg-teal-500/20 text-teal-300 border border-teal-500/30'
                  : 'text-gl-text-muted hover:text-gl-text-secondary hover:bg-gl-bg-hover'
              )}
            >
              <Icon className="w-3 h-3" />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Asset content */}
      <div className="flex-1 p-4 overflow-y-auto">
        {activeTab === 'cost' ? (
          <div className="space-y-3">
            <h4 className="text-sm font-medium text-gl-text-secondary">Frame Cost Breakdown</h4>
            <div className="text-2xl font-bold text-teal-300">${frame.cost.toFixed(4)}</div>
            <div className="space-y-1 text-xs text-gl-text-muted">
              {frame.tags.length > 0 && (
                <div className="flex flex-wrap gap-1 mt-2">
                  {frame.tags.map((tag) => (
                    <span key={tag} className="px-1.5 py-0.5 bg-gl-bg-hover rounded text-[10px] font-mono">
                      {tag}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : currentAsset ? (
          <div className="space-y-4">
            {/* Status */}
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className={cn(
                  'text-xs font-medium px-2 py-0.5 rounded-full',
                  currentAsset.status === 'complete' && 'bg-green-500/20 text-green-300',
                  currentAsset.status === 'generating' && 'bg-amber-500/20 text-amber-300',
                  currentAsset.status === 'pending' && 'bg-gray-500/20 text-gray-400',
                  currentAsset.status === 'error' && 'bg-red-500/20 text-red-300',
                )}>
                  {currentAsset.status}
                </span>
                {currentAsset.model && (
                  <span className="text-xs text-gl-text-muted">
                    Model: {currentAsset.model}
                  </span>
                )}
              </div>
              <div className="flex gap-1">
                <button className="p-1.5 rounded hover:bg-gl-bg-hover text-gl-text-muted" title="Regenerate">
                  <RefreshCw className="w-3.5 h-3.5" />
                </button>
                {currentAsset.url && (
                  <button className="p-1.5 rounded hover:bg-gl-bg-hover text-gl-text-muted" title="Download">
                    <Download className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            </div>

            {/* Preview */}
            {currentAsset.url ? (
              <div className="rounded-lg overflow-hidden border border-gl-border bg-black/30">
                {activeTab === 'image' ? (
                  <img
                    src={currentAsset.url}
                    alt={`${activeTab} for ${frame.id}`}
                    className="w-full h-auto"
                  />
                ) : activeTab === 'video' ? (
                  <div className="aspect-video flex items-center justify-center relative">
                    <video src={currentAsset.url} controls className="w-full h-full" />
                  </div>
                ) : (
                  <div className="p-4 flex items-center gap-3">
                    <button className="p-2 rounded-full bg-teal-500/20 hover:bg-teal-500/30 text-teal-300">
                      <Play className="w-4 h-4" />
                    </button>
                    <div className="flex-1 h-8 bg-gl-bg-hover rounded-full" />
                  </div>
                )}
              </div>
            ) : currentAsset.status === 'generating' ? (
              <div className="aspect-video rounded-lg border border-gl-border bg-black/20 flex items-center justify-center">
                <div className="text-center">
                  <Loader2 className="w-8 h-8 text-teal-400 animate-spin mx-auto mb-2" />
                  <span className="text-xs text-gl-text-muted">Generating...</span>
                </div>
              </div>
            ) : (
              <div className="aspect-video rounded-lg border border-gl-border border-dashed bg-black/10 flex items-center justify-center">
                <span className="text-xs text-gl-text-muted">Not yet generated</span>
              </div>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function ProductionView() {
  const { projectId, activeProductionId, setProductionState } = useAppStore();
  const [status, setStatus] = useState<ProductionStatus | null>(null);
  const [frames, setFrames] = useState<FrameAsset[]>([]);
  const [selectedFrame, setSelectedFrame] = useState<FrameAsset | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const pollingRef = useRef<NodeJS.Timeout | null>(null);

  // Poll production status
  useEffect(() => {
    if (!activeProductionId) {
      setIsLoading(false);
      return;
    }

    const poll = async () => {
      try {
        const data = await fetchAPI<ProductionStatus>(`/api/production/${activeProductionId}/status`);
        setStatus(data);

        // Update store with IDs
        if (data.cinepro_session_id || data.lucidboard_storyboard_id) {
          setProductionState({
            cineproSessionId: data.cinepro_session_id,
            lucidboardStoryboardId: data.lucidboard_storyboard_id,
            productionCost: {
              cinepro: Number(data.cinepro_cost) || 0,
              lucidboard: Number(data.lucidboard_cost) || 0,
              total: (Number(data.cinepro_cost) || 0) + (Number(data.lucidboard_cost) || 0),
            },
          });
        }

        // If Lucidboard storyboard is linked, try to fetch frames
        if (data.lucidboard_storyboard_id && data.lucidboard_status !== 'pending') {
          try {
            const sbData = await fetchAPI<{ success: boolean; storyboard: { frames: FrameAsset[] } }>(
              `/api/production/${projectId}/storyboard`
            );
            if (sbData.success && sbData.storyboard?.frames) {
              setFrames(sbData.storyboard.frames);
            }
          } catch {
            // Storyboard not ready yet
          }
        }

        setIsLoading(false);

        // Continue polling if not finished
        if (data.status !== 'complete' && data.status !== 'error' && data.status !== 'cancelled') {
          pollingRef.current = setTimeout(poll, 2000);
        }
      } catch (err) {
        console.error('Failed to poll production status:', err);
        setIsLoading(false);
        pollingRef.current = setTimeout(poll, 5000);
      }
    };

    poll();

    return () => {
      if (pollingRef.current) clearTimeout(pollingRef.current);
    };
  }, [activeProductionId, projectId]);

  // Load previous production runs if no active production
  useEffect(() => {
    if (!activeProductionId && projectId) {
      loadLatestProduction();
    }
  }, [projectId, activeProductionId]);

  const loadLatestProduction = async () => {
    try {
      const data = await fetchAPI<{ sessions: ProductionStatus[]; count: number }>(
        `/api/production/${projectId}/sessions`
      );
      if (data.sessions.length > 0) {
        const latest = data.sessions[0];
        setStatus(latest);
        setProductionState({ activeProductionId: latest.id });
      }
      setIsLoading(false);
    } catch {
      setIsLoading(false);
    }
  };

  // Group frames by scene
  const sceneGroups = frames.reduce<Record<number, FrameAsset[]>>((acc, f) => {
    if (!acc[f.scene]) acc[f.scene] = [];
    acc[f.scene].push(f);
    return acc;
  }, {});

  if (isLoading) {
    return (
      <div className="h-full flex items-center justify-center">
        <Loader2 className="w-8 h-8 text-teal-400 animate-spin" />
      </div>
    );
  }

  if (!status && !activeProductionId) {
    return (
      <div className="h-full flex items-center justify-center text-center p-8">
        <div>
          <Video className="w-12 h-12 text-gray-600 mx-auto mb-3" />
          <h3 className="text-lg font-medium text-gl-text-primary mb-1">No Production Yet</h3>
          <p className="text-sm text-gl-text-muted max-w-md">
            Click the <strong>Produce</strong> button in the header to start the CineProAgent + Lucidboard pipeline.
            This will generate image, video, dialogue, and sound assets for your storyboard.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col">
      {/* Status Bar */}
      {status && (
        <div className="border-b border-gl-border bg-gl-bg-medium px-4 py-3 space-y-2">
          {/* Pipeline status */}
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4 text-xs">
              <div className="flex items-center gap-1.5">
                <span className="text-gl-text-muted">CineProAgent:</span>
                <StatusBadge status={status.cinepro_status} />
              </div>
              <div className="flex items-center gap-1.5">
                <span className="text-gl-text-muted">Lucidboard:</span>
                <StatusBadge status={status.lucidboard_status} />
              </div>
            </div>
            <div className="flex items-center gap-3 text-xs text-gl-text-muted">
              <span>
                <DollarSign className="w-3 h-3 inline" />
                ${(Number(status.cinepro_cost) + Number(status.lucidboard_cost)).toFixed(2)}
              </span>
              {status.status === 'complete' && (
                <span className="text-green-400 flex items-center gap-1">
                  <CheckCircle2 className="w-3 h-3" /> Complete
                </span>
              )}
              {status.error && (
                <span className="text-red-400 flex items-center gap-1">
                  <XCircle className="w-3 h-3" /> Error
                </span>
              )}
            </div>
          </div>

          {/* Progress bar */}
          {status.status !== 'complete' && status.status !== 'error' && (
            <div className="w-full h-1.5 bg-gl-bg-dark rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-green-500 to-teal-500 rounded-full transition-all duration-500"
                style={{ width: `${(status.progress || 0) * 100}%` }}
              />
            </div>
          )}

          {/* Asset counts */}
          <div className="flex items-center gap-4 text-xs text-gl-text-muted">
            <span className="flex items-center gap-1">
              <Image className="w-3 h-3" />
              {status.images_generated}/{status.image_prompts_count} images
            </span>
            <span className="flex items-center gap-1">
              <Film className="w-3 h-3" />
              {status.videos_generated}/{status.video_prompts_count} videos
            </span>
            <span className="flex items-center gap-1">
              <Mic className="w-3 h-3" />
              {status.audio_generated}/{status.dialogue_prompts_count + status.sound_prompts_count} audio
            </span>
          </div>
        </div>
      )}

      {/* Scene Timeline */}
      <div className="border-b border-gl-border bg-gl-bg-dark">
        <div className="px-4 py-3">
          <h3 className="text-xs font-medium text-gl-text-muted mb-2 uppercase tracking-wider">
            Scene Timeline
          </h3>
          <div className="flex gap-4 overflow-x-auto pb-2 scrollbar-thin">
            {Object.entries(sceneGroups).map(([sceneNum, sceneFrames]) => (
              <div key={sceneNum} className="flex-shrink-0">
                <div className="text-[10px] text-gl-text-muted mb-1 font-medium">
                  Scene {sceneNum}
                </div>
                <div className="flex gap-2">
                  {sceneFrames.map((frame) => (
                    <SceneCard
                      key={frame.id}
                      frame={frame}
                      isSelected={selectedFrame?.id === frame.id}
                      onClick={() => setSelectedFrame(frame)}
                    />
                  ))}
                </div>
              </div>
            ))}
            {frames.length === 0 && status && status.lucidboard_status !== 'complete' && (
              <div className="flex items-center gap-2 text-sm text-gl-text-muted py-4">
                <Loader2 className="w-4 h-4 animate-spin" />
                Waiting for frames from Lucidboard...
              </div>
            )}
            {frames.length === 0 && (!status || status.status === 'error') && (
              <div className="text-sm text-gl-text-muted py-4">
                No frames available. Start a production to generate assets.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Asset Panel */}
      <AssetPanel frame={selectedFrame} />
    </div>
  );
}

// Status badge helper
function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    pending: 'text-gray-400',
    staging: 'text-amber-400',
    generating: 'text-blue-400',
    importing: 'text-purple-400',
    complete: 'text-green-400',
    error: 'text-red-400',
  };

  const icons: Record<string, typeof Clock> = {
    pending: Clock,
    staging: Loader2,
    generating: Loader2,
    importing: Loader2,
    complete: CheckCircle2,
    error: XCircle,
  };

  const Icon = icons[status] || Clock;
  const isAnimated = ['staging', 'generating', 'importing'].includes(status);

  return (
    <span className={cn('flex items-center gap-1 font-medium', styles[status] || 'text-gray-400')}>
      <Icon className={cn('w-3 h-3', isAnimated && 'animate-spin')} />
      {status}
    </span>
  );
}
