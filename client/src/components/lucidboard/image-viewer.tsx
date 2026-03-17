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
  Maximize2,
  ChevronLeft,
  ChevronRight,
  X,
  Wand2,
} from 'lucide-react';
import { PlaybackControls } from './playback-controls';

interface ImageViewerProps {
  card: TimelineCard;
  projectId: string;
  config: FormatConfig;
}

export function ImageViewer({ card, projectId, config }: ImageViewerProps) {
  const {
    lucidboardCards,
    lucidboardGenStatus,
    setCardGenStatus,
    updateCardImageUrl,
    setLucidboardSelectedId,
    getContinuityResult,
  } = useLucidboard();

  const genStatus = lucidboardGenStatus[card.id];
  const isGenerating = genStatus?.state === 'generating';
  const isError = genStatus?.state === 'error';
  const [modalOpen, setModalOpen] = useState(false);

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

  const handleGenerate = useCallback(async () => {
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

  /**
   * Edit frame via PImage-Edit — sends continuity issues + entity refs to the backend.
   * 3-part request: master instructions, prompt + entity refs, Grok-refined edit list.
   */
  const handleEditFrame = useCallback(async () => {
    if (!card.imageUrl) return;

    try {
      setCardGenStatus(card.id, { state: 'generating' });

      // Gather continuity issues for this beat if available
      const continuityResult = getContinuityResult();
      const report = continuityResult?.reports.find(r => r.pointId === card.pointId);
      const editList = report?.issues ?? [];

      const result = await beatShotRequest<{
        editedImageUrl: string;
        newBeatShotId: string;
        prompt: string;
        refinedByGrok: boolean;
      }>(
        `/beat-shots/${card.id}/edit-frame`,
        {
          method: 'POST',
          body: JSON.stringify({
            editList: editList.length > 0 ? editList : undefined,
          }),
        }
      );

      if (result.editedImageUrl) {
        // Preload
        await new Promise<void>((resolve) => {
          const img = new window.Image();
          img.onload = () => resolve();
          img.onerror = () => resolve();
          img.src = result.editedImageUrl;
        });
        updateCardImageUrl(card.id, result.editedImageUrl);
        setCardGenStatus(card.id, { state: 'complete' });
      } else {
        setCardGenStatus(card.id, { state: 'error', error: 'Edit returned no image' });
      }
    } catch (err) {
      setCardGenStatus(card.id, {
        state: 'error',
        error: err instanceof Error ? err.message : 'Edit failed',
      });
    }
  }, [card.id, card.pointId, card.imageUrl, getContinuityResult, setCardGenStatus, updateCardImageUrl]);

  const hasIssues = (() => {
    const result = getContinuityResult();
    const report = result?.reports.find(r => r.pointId === card.pointId);
    return (report?.issues.length ?? 0) > 0;
  })();

  // Navigate to prev/next card
  const currentIdx = lucidboardCards.findIndex((c) => c.id === card.id);
  const prevCard = currentIdx > 0 ? lucidboardCards[currentIdx - 1] : null;
  const nextCard = currentIdx < lucidboardCards.length - 1 ? lucidboardCards[currentIdx + 1] : null;

  const goToPrev = useCallback(() => {
    if (prevCard) setLucidboardSelectedId(prevCard.id);
  }, [prevCard, setLucidboardSelectedId]);

  const goToNext = useCallback(() => {
    if (nextCard) setLucidboardSelectedId(nextCard.id);
  }, [nextCard, setLucidboardSelectedId]);

  // Keyboard nav in modal
  useEffect(() => {
    if (!modalOpen) return;
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setModalOpen(false);
      else if (e.key === 'ArrowLeft') goToPrev();
      else if (e.key === 'ArrowRight') goToNext();
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [modalOpen, goToPrev, goToNext]);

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

  // No image, idle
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

  // Generating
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
    <>
      <div className="h-full relative group bg-black/20">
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

        {/* Hover overlay — re-generate + expand */}
        <div
          className={cn(
            'absolute inset-0 bg-background/60 flex flex-col items-center justify-center gap-3',
            'opacity-0 group-hover:opacity-100 transition-opacity'
          )}
        >
          <button
            onClick={() => setModalOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 bg-zinc-800 text-white rounded-lg hover:bg-zinc-700 transition-colors text-sm font-medium"
          >
            <Maximize2 className="h-4 w-4" />
            Expand
          </button>
          <button
            onClick={handleGenerate}
            disabled={isGenerating}
            className="inline-flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
          >
            <RefreshCw className="h-4 w-4" />
            Re-generate
          </button>
          <button
            onClick={handleEditFrame}
            disabled={isGenerating}
            className={cn(
              'inline-flex items-center gap-2 px-4 py-2 rounded-lg transition-colors text-sm font-medium',
              hasIssues
                ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30 hover:bg-cyan-500/30'
                : 'bg-zinc-700 text-zinc-300 hover:bg-zinc-600'
            )}
            title={hasIssues ? 'Edit frame using continuity issues + Grok refinement' : 'Edit frame via PImage-Edit'}
          >
            <Wand2 className="h-4 w-4" />
            Edit Frame{hasIssues ? ' (fixes)' : ''}
          </button>
        </div>

        {/* Playback controls + download */}
        <div className="absolute bottom-0 left-0 right-0 z-10 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur-sm">
          <PlaybackControls />
          <div className="flex-1" />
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
          {genStatus?.generationTimeMs && (
            <span className="text-[10px] text-zinc-500 font-mono">
              ({(genStatus.generationTimeMs / 1000).toFixed(1)}s)
            </span>
          )}
        </div>

        {isError && (
          <div className="absolute top-2 right-2 flex items-center gap-1 bg-destructive/90 text-destructive-foreground rounded px-2 py-1 text-[10px]">
            <AlertCircle className="h-3 w-3" />
            {genStatus?.error || 'Error'}
          </div>
        )}
      </div>

      {/* ── Full-screen Modal Overlay ──────────────────────────────────── */}
      {modalOpen && (
        <div
          className="fixed inset-0 z-[100] bg-black/90 backdrop-blur-sm flex flex-col"
          onClick={(e) => { if (e.target === e.currentTarget) setModalOpen(false); }}
        >
          {/* Top bar */}
          <div className="shrink-0 flex items-center justify-between px-6 py-3">
            <div className="flex items-center gap-3">
              <span className="text-sm font-medium text-white">{card.label}</span>
              <span className="text-xs text-zinc-500">{currentIdx + 1} / {lucidboardCards.length}</span>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={handleGenerate}
                disabled={isGenerating}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-xs font-medium"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Re-generate
              </button>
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
                    window.open(url, '_blank');
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-zinc-800 text-zinc-300 rounded-lg hover:bg-zinc-700 hover:text-white transition-colors text-xs font-medium"
              >
                <Download className="h-3.5 w-3.5" />
                Download
              </button>
              <button
                onClick={() => setModalOpen(false)}
                className="w-8 h-8 flex items-center justify-center rounded-lg bg-zinc-800 text-zinc-400 hover:text-white hover:bg-zinc-700 transition-colors"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* Main image area with before/after nav */}
          <div className="flex-1 min-h-0 flex items-center justify-center relative px-16">
            {/* Before (prev) button */}
            <button
              onClick={goToPrev}
              disabled={!prevCard}
              className="absolute left-2 top-1/2 -translate-y-1/2 z-10 flex flex-col items-center gap-2 group disabled:opacity-20"
            >
              {prevCard?.imageUrl && (
                <div className="w-20 h-12 rounded-md overflow-hidden border border-zinc-700 opacity-60 group-hover:opacity-100 transition-opacity shadow-lg">
                  <img src={prevCard.imageUrl} alt="" className="w-full h-full object-cover" />
                </div>
              )}
              <div className="w-10 h-10 rounded-full bg-zinc-800/80 border border-zinc-600 flex items-center justify-center text-zinc-400 group-hover:text-white group-hover:bg-zinc-700 group-hover:border-zinc-500 transition-all">
                <ChevronLeft className="h-5 w-5" />
              </div>
              {prevCard && (
                <span className="text-[10px] text-zinc-600 group-hover:text-zinc-400 transition-colors">{prevCard.label}</span>
              )}
            </button>

            {/* Center image */}
            <img
              src={card.imageUrl!}
              alt={card.label}
              className="max-w-full max-h-full object-contain rounded-lg shadow-2xl"
              style={aspectStyle}
            />

            {/* After (next) button */}
            <button
              onClick={goToNext}
              disabled={!nextCard}
              className="absolute right-2 top-1/2 -translate-y-1/2 z-10 flex flex-col items-center gap-2 group disabled:opacity-20"
            >
              {nextCard?.imageUrl && (
                <div className="w-20 h-12 rounded-md overflow-hidden border border-zinc-700 opacity-60 group-hover:opacity-100 transition-opacity shadow-lg">
                  <img src={nextCard.imageUrl} alt="" className="w-full h-full object-cover" />
                </div>
              )}
              <div className="w-10 h-10 rounded-full bg-zinc-800/80 border border-zinc-600 flex items-center justify-center text-zinc-400 group-hover:text-white group-hover:bg-zinc-700 group-hover:border-zinc-500 transition-all">
                <ChevronRight className="h-5 w-5" />
              </div>
              {nextCard && (
                <span className="text-[10px] text-zinc-600 group-hover:text-zinc-400 transition-colors">{nextCard.label}</span>
              )}
            </button>
          </div>

          {/* Bottom: dial strip — radial carousel of neighboring cards */}
          <div className="shrink-0 py-3 flex items-center justify-center gap-1 overflow-hidden">
            {(() => {
              const VISIBLE = 9; // show 9 cards centered on current
              const half = Math.floor(VISIBLE / 2);
              const start = Math.max(0, currentIdx - half);
              const end = Math.min(lucidboardCards.length, start + VISIBLE);
              const slice = lucidboardCards.slice(start, end);
              return slice.map((c, i) => {
                const realIdx = start + i;
                const offset = realIdx - currentIdx; // -4..+4
                const isCurrent = offset === 0;
                const absOff = Math.abs(offset);
                const scale = isCurrent ? 1 : Math.max(0.5, 1 - absOff * 0.1);
                const opacity = isCurrent ? 1 : Math.max(0.3, 1 - absOff * 0.15);
                const rotateY = offset * 12; // degrees — fan out
                return (
                  <button
                    key={c.id}
                    onClick={() => setLucidboardSelectedId(c.id)}
                    className={cn(
                      'shrink-0 rounded-md overflow-hidden border-2 transition-all duration-200',
                      isCurrent
                        ? 'border-[#39FF14] shadow-[0_0_12px_rgba(57,255,20,0.3)]'
                        : 'border-zinc-700/50 hover:border-zinc-500'
                    )}
                    style={{
                      width: isCurrent ? 80 : 60,
                      height: isCurrent ? 50 : 38,
                      transform: `perspective(600px) rotateY(${rotateY}deg) scale(${scale})`,
                      opacity,
                      zIndex: isCurrent ? 10 : 10 - absOff,
                    }}
                  >
                    {c.imageUrl ? (
                      <img src={c.imageUrl} alt="" className="w-full h-full object-cover" />
                    ) : (
                      <div className="w-full h-full bg-zinc-900 flex items-center justify-center">
                        <ImageIcon className="h-3 w-3 text-zinc-700" />
                      </div>
                    )}
                  </button>
                );
              });
            })()}
          </div>
        </div>
      )}
    </>
  );
}
