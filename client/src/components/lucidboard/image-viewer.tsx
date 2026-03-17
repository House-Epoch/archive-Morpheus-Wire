import { useState, useCallback, useRef, useEffect } from 'react';
import { useLucidboard, cn, beatShotRequest } from '../../lib/lucidboard-store';
import type {
  TimelineCard,
  FormatConfig,
  BeatShotGenerateResponse,
} from '../../lib/lucidboard-types';
import {
  ImageIcon,
  Loader2,
  RefreshCw,
  AlertCircle,
  Sparkles,
  Download,
} from 'lucide-react';
import { PlaybackControls } from './playback-controls';

interface ImageViewerProps {
  card: TimelineCard;
  projectId: string;
  config: FormatConfig;
}

export function ImageViewer({ card, projectId, config }: ImageViewerProps) {
  const {
    lucidboardGenStatus,
    setCardGenStatus,
    updateCardImageUrl,
  } = useLucidboard();

  const genStatus = lucidboardGenStatus[card.id];
  const isGenerating = genStatus?.state === 'generating';
  const isError = genStatus?.state === 'error';

  const aspectStyle =
    config.aspectRatio === '3:4'
      ? { aspectRatio: '3 / 4' }
      : { aspectRatio: '16 / 9' };

  const [imgLoaded, setImgLoaded] = useState(false);
  const prevUrlRef = useRef(card.imageUrl);

  useEffect(() => {
    if (prevUrlRef.current !== card.imageUrl) {
      prevUrlRef.current = card.imageUrl;
      setImgLoaded(false);
    }
  }, [card.imageUrl]);

  const handleImgLoad = useCallback(() => setImgLoaded(true), []);

  /**
   * Generate (or re-generate) the beat shot image via Replicate (◈SBD-BS).
   * Route: POST /beat-shots/generate
   */
  const handleGenerate = useCallback(async () => {
    // Flush any pending prompt edits before generating
    const flushFn = (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
    if (typeof flushFn === 'function') (flushFn as () => void)();
    await new Promise((r) => setTimeout(r, 100));

    try {
      setCardGenStatus(card.id, { state: 'generating' });

      const result = await beatShotRequest<BeatShotGenerateResponse>(
        '/beat-shots/generate',
        {
          method: 'POST',
          body: JSON.stringify({
            point_id: card.pointId,
            prompt: card.imagePrompt,
            project_id: projectId,
            aspect_ratio: config.aspectRatio,
          }),
        }
      );

      if (result.success && result.image_url) {
        // Wait for image to preload before flashing it in
        await new Promise<void>((resolve) => {
          const img = new window.Image();
          img.onload = () => resolve();
          img.onerror = () => resolve();
          img.src = result.image_url!;
        });
        updateCardImageUrl(card.id, result.image_url);
        setCardGenStatus(card.id, {
          state: 'complete',
          generationTimeMs: result.generation_time_ms || 0,
        });
      } else {
        setCardGenStatus(card.id, {
          state: 'error',
          error: result.error || 'Generation failed',
        });
      }
    } catch (err) {
      setCardGenStatus(card.id, {
        state: 'error',
        error: err instanceof Error ? err.message : 'Generation failed',
      });
    }
  }, [card.id, card.pointId, card.imagePrompt, projectId, config.aspectRatio, setCardGenStatus, updateCardImageUrl]);

  // Shared playback bar
  const playbackBar = (
    <div className="absolute bottom-0 left-0 right-0 z-10 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur-sm">
      <PlaybackControls />
    </div>
  );

  // Error state
  if (isError && !card.imageUrl) {
    return (
      <div className="h-full relative flex items-center justify-center bg-destructive/5 border-2 border-destructive/20">
        <div className="text-center space-y-3 px-4">
          <AlertCircle className="h-8 w-8 text-destructive mx-auto" />
          <p className="text-sm text-destructive max-w-[240px]">
            {genStatus?.error || 'Generation failed'}
          </p>
          <button
            onClick={handleGenerate}
            className="inline-flex items-center gap-2 px-4 py-2 bg-destructive text-destructive-foreground rounded-lg hover:bg-destructive/90 transition-colors text-sm font-medium"
          >
            <RefreshCw className="h-4 w-4" />
            Retry
          </button>
        </div>
        {playbackBar}
      </div>
    );
  }

  // No image, idle state
  if (!card.imageUrl && !isGenerating) {
    return (
      <div className="h-full relative flex items-center justify-center bg-secondary/20">
        <div className="text-center space-y-3">
          <ImageIcon className="h-10 w-10 text-muted-foreground/40 mx-auto" />
          <button
            onClick={handleGenerate}
            className="inline-flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
          >
            <Sparkles className="h-4 w-4" />
            Generate Beat Shot
          </button>
        </div>
        {playbackBar}
      </div>
    );
  }

  // Generating state
  if (isGenerating) {
    return (
      <div className="h-full relative flex items-center justify-center bg-secondary/20">
        <div className="text-center space-y-3">
          <Loader2 className="h-8 w-8 animate-spin text-primary mx-auto" />
          <p className="text-sm text-muted-foreground">Generating beat shot...</p>
        </div>
        {playbackBar}
      </div>
    );
  }

  // Has image
  return (
    <div className="h-full relative group bg-black/20">
      {/* Image */}
      <>
        {!imgLoaded && (
          <div className="absolute inset-0 flex items-center justify-center">
            <Loader2 className="h-5 w-5 animate-spin text-muted-foreground/40" />
          </div>
        )}
        <img
          src={card.imageUrl!}
          alt={card.label}
          loading="lazy"
          onLoad={handleImgLoad}
          className={cn(
            'w-full h-full object-contain transition-opacity duration-200',
            imgLoaded ? 'opacity-100' : 'opacity-0'
          )}
          style={aspectStyle}
        />
      </>

      {/* Hover overlay — re-generate */}
      <div
        className={cn(
          'absolute inset-0 bg-background/60 flex flex-col items-center justify-center gap-2',
          'opacity-0 group-hover:opacity-100 transition-opacity'
        )}
      >
        <button
          onClick={handleGenerate}
          disabled={isGenerating}
          className="inline-flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
        >
          <RefreshCw className="h-4 w-4" />
          Re-generate
        </button>
      </div>

      {/* Playback controls + download */}
      <div className="absolute bottom-0 left-0 right-0 z-10 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur-sm">
        <PlaybackControls />
        <div className="flex-1" />
        {/* Download */}
        <button
          onClick={async () => {
            const url = card.imageUrl!;
            try {
              const resp = await fetch(url);
              const blob = await resp.blob();
              const blobUrl = URL.createObjectURL(blob);
              const a = document.createElement('a');
              a.href = blobUrl;
              a.download = `${card.label || 'beat-shot'}.png`;
              a.click();
              URL.revokeObjectURL(blobUrl);
            } catch {
              const a = document.createElement('a');
              a.href = url;
              a.download = `${card.label || 'beat-shot'}.png`;
              a.target = '_blank';
              a.click();
            }
          }}
          className="flex items-center justify-center w-6 h-6 rounded bg-zinc-800/80 text-zinc-400 hover:bg-zinc-700 hover:text-white transition-colors"
          title="Download image"
        >
          <Download className="h-3.5 w-3.5" />
        </button>
        {/* Generation time info */}
        {genStatus?.generationTimeMs && (
          <span className="text-[10px] text-zinc-500 font-mono">
            ({(genStatus.generationTimeMs / 1000).toFixed(1)}s)
          </span>
        )}
      </div>

      {/* Error badge (when re-gen fails but old image exists) */}
      {isError && (
        <div className="absolute top-2 right-2 flex items-center gap-1 bg-destructive/90 text-destructive-foreground rounded px-2 py-1 text-[10px]">
          <AlertCircle className="h-3 w-3" />
          {genStatus?.error || 'Error'}
        </div>
      )}
    </div>
  );
}
