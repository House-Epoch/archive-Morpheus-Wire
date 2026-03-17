import { useCallback } from 'react';
import { useLucidboard, beatShotRequest } from '../../lib/lucidboard-store';
import type { FormatConfig, BeatShotGenerateResponse } from '../../lib/lucidboard-types';
import { Sparkles, Square, ImageIcon, CheckCircle2, Play, Pencil, Hammer } from 'lucide-react';

interface ToolbarProps {
  projectId: string;
  /** Source ID — required to call POST /sources/:sourceId/beats/:beatId/generate-shot */
  sourceId?: string;
  config: FormatConfig;
  onPreview?: () => void;
}

export function Toolbar({ projectId, sourceId, config, onPreview }: ToolbarProps) {
  const {
    lucidboardCards,
    lucidboardGeneratingAll,
    setLucidboardGeneratingAll,
    setCardGenStatus,
    updateCardImageUrl,
    setLucidboardSelectedId,
    boardMode,
    setBoardMode,
  } = useLucidboard();

  const generatedCount = lucidboardCards.filter((c) => c.imageUrl).length;
  const totalCount = lucidboardCards.length;
  const isDraft = boardMode === 'draft';

  /**
   * Generate all beat shots that don't have images yet.
   * Sequential — one at a time, selecting each card as it generates.
   */
  const handleGenerateAll = useCallback(async () => {
    if (lucidboardGeneratingAll) return;
    setLucidboardGeneratingAll(true);

    // Flush any pending prompt edit
    const flushFn = (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
    if (typeof flushFn === 'function') (flushFn as () => void)();
    await new Promise((r) => setTimeout(r, 100));

    const cardsToGenerate = lucidboardCards.filter((c) => !c.imageUrl);

    for (const card of cardsToGenerate) {
      // Check for cancellation
      if (!lucidboardGeneratingAll) break;

      setLucidboardSelectedId(card.id);

      try {
        setCardGenStatus(card.id, { state: 'generating' });

        // Use the correct endpoint: POST /sources/:sourceId/beats/:beatId/generate-shot
        // Falls back to the legacy /beat-shots/generate if sourceId is not available
        const endpoint = sourceId
          ? `/sources/${sourceId}/beats/${card.pointId}/generate-shot`
          : '/beat-shots/generate';
        const body = sourceId
          ? JSON.stringify({ prompt: card.imagePrompt })
          : JSON.stringify({
              point_id: card.pointId,
              prompt: card.imagePrompt,
              project_id: projectId,
              aspect_ratio: config.aspectRatio,
            });

        const result = await beatShotRequest<BeatShotGenerateResponse>(
          endpoint,
          { method: 'POST', body }
        );

        // Normalise — the real endpoint returns { success, data: BeatShot }
        // which beatShotRequest unwraps to BeatShot; map to BeatShotGenerateResponse shape
        const normResult: BeatShotGenerateResponse = result.success !== undefined
          ? result
          : {
              success: true,
              image_url: (result as unknown as { imageUrl?: string }).imageUrl ?? undefined,
            };

        if (normResult.success && normResult.image_url) {
          await new Promise<void>((resolve) => {
            const img = new window.Image();
            img.onload = () => resolve();
            img.onerror = () => resolve();
            img.src = normResult.image_url!;
          });
          updateCardImageUrl(card.id, normResult.image_url);
          setCardGenStatus(card.id, {
            state: 'complete',
            generationTimeMs: normResult.generation_time_ms || 0,
          });
        } else {
          setCardGenStatus(card.id, {
            state: 'error',
            error: normResult.error || 'Generation failed',
          });
        }
      } catch (err) {
        setCardGenStatus(card.id, {
          state: 'error',
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    }

    setLucidboardGeneratingAll(false);
  }, [
    lucidboardCards,
    lucidboardGeneratingAll,
    setLucidboardGeneratingAll,
    setCardGenStatus,
    updateCardImageUrl,
    setLucidboardSelectedId,
    projectId,
    config.aspectRatio,
  ]);

  const handleCancel = () => setLucidboardGeneratingAll(false);

  return (
    <div
      className={`flex items-center justify-between px-4 py-2 border-b bg-background transition-colors ${
        isDraft ? 'border-amber-500/40' : 'border-border'
      }`}
    >
      {/* Left: mode toggle + format badge + counts */}
      <div className="flex items-center gap-3">
        {/* Draft / Build toggle */}
        <div className="flex items-center rounded-lg overflow-hidden border border-zinc-700">
          <button
            onClick={() => setBoardMode('draft')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium transition-colors ${
              isDraft
                ? 'bg-amber-500/20 text-amber-400 border-r border-amber-500/30'
                : 'bg-transparent text-zinc-500 hover:text-zinc-300 border-r border-zinc-700'
            }`}
          >
            <Pencil className="h-3 w-3" />
            Draft
          </button>
          <button
            onClick={() => setBoardMode('build')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium transition-colors ${
              !isDraft
                ? 'bg-primary/20 text-primary'
                : 'bg-transparent text-zinc-500 hover:text-zinc-300'
            }`}
          >
            <Hammer className="h-3 w-3" />
            Build
          </button>
        </div>

        <span
          className={`text-xs font-semibold uppercase tracking-wider px-2 py-0.5 rounded ${
            isDraft ? 'bg-amber-500/15 text-amber-400' : 'bg-primary/15 text-primary'
          }`}
        >
          {config.format}
        </span>

        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <ImageIcon className="h-3.5 w-3.5" />
          <span>
            {totalCount} {config.cardLabel.toLowerCase()}s
          </span>
        </div>

        {generatedCount > 0 && (
          <div className="flex items-center gap-1.5 text-xs text-green-400">
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span>{generatedCount} generated</span>
          </div>
        )}

        {/* Layer pills */}
        <div className="flex items-center gap-1">
          {config.layers.map((layer) => (
            <span
              key={layer}
              className="text-[10px] px-1.5 py-0.5 rounded bg-secondary text-muted-foreground"
            >
              {layer}
            </span>
          ))}
        </div>
      </div>

      {/* Right: Preview + Generate All */}
      <div className="flex items-center gap-2">
        {onPreview && generatedCount > 0 && (
          <button
            onClick={onPreview}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-secondary text-foreground rounded-lg hover:bg-secondary/80 transition-colors text-xs font-medium"
            title="Preview slideshow (Space)"
          >
            <Play className="h-3.5 w-3.5" />
            Preview
          </button>
        )}

        {lucidboardGeneratingAll ? (
          <button
            onClick={handleCancel}
            className="inline-flex items-center gap-2 px-3 py-1.5 bg-destructive/15 text-destructive rounded-lg hover:bg-destructive/25 transition-colors text-xs font-medium"
          >
            <Square className="h-3.5 w-3.5" />
            Stop
          </button>
        ) : (
          <button
            onClick={handleGenerateAll}
            disabled={totalCount === 0 || generatedCount === totalCount}
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg transition-colors text-xs font-medium disabled:opacity-50 disabled:pointer-events-none ${
              isDraft
                ? 'bg-amber-500 text-black hover:bg-amber-400'
                : 'bg-primary text-primary-foreground hover:bg-primary/90'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            {isDraft ? 'Draft' : 'Build'} All ({totalCount - generatedCount})
          </button>
        )}
      </div>
    </div>
  );
}
