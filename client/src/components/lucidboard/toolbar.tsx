import { useCallback, useRef, useEffect, useState } from 'react';
import { useLucidboard } from '../../lib/lucidboard-store';
import { generateFrames } from '../../lib/api';
import type { FormatConfig } from '../../lib/lucidboard-types';
import {
  Sparkles, Square, ImageIcon, CheckCircle2, Play, Pencil, Hammer, ScanEye, Undo2, Redo2,
} from 'lucide-react';
import { ContinuityPanel } from './continuity-panel';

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
    lucidboardSelectedIds,
    boardMode,
    setBoardMode,
    undo,
    redo,
    canUndo,
    canRedo,
  } = useLucidboard();

  // Use refs for values needed inside async callback to avoid stale closures
  const sourceIdRef = useRef(sourceId);
  const boardModeRef = useRef(boardMode);
  const generatingAllRef = useRef(false);
  useEffect(() => { sourceIdRef.current = sourceId; }, [sourceId]);
  useEffect(() => { boardModeRef.current = boardMode; }, [boardMode]);

  const [continuityOpen, setContinuityOpen] = useState(false);

  const generatedCount = lucidboardCards.filter((c) => c.imageUrl).length;
  const totalCount = lucidboardCards.length;
  const isDraft = boardMode === 'draft';
  const multiSelected = lucidboardSelectedIds.length > 1;
  const selectedCount = lucidboardSelectedIds.length;

  // Keep cards ref in sync so async callback always sees latest
  const cardsRef = useRef(lucidboardCards);
  const selectedIdsRef = useRef(lucidboardSelectedIds);
  useEffect(() => { cardsRef.current = lucidboardCards; }, [lucidboardCards]);
  useEffect(() => { selectedIdsRef.current = lucidboardSelectedIds; }, [lucidboardSelectedIds]);

  /**
   * Generate beat shots sequentially.
   * Draft mode: only cards without images (or multi-selected cards).
   * Build mode: all cards (or multi-selected cards) — overwrites with nano-banana builds.
   */
  const handleGenerateAll = useCallback(async () => {
    const sid = sourceIdRef.current;
    const mode = boardModeRef.current;
    if (generatingAllRef.current || !sid) return;
    generatingAllRef.current = true;
    setLucidboardGeneratingAll(true);

    // Flush any pending prompt edit
    const flushFn = (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
    if (typeof flushFn === 'function') (flushFn as () => void)();
    await new Promise((r) => setTimeout(r, 100));

    // Read latest cards from ref to avoid stale closure
    const allCards = cardsRef.current;
    const selIds = selectedIdsRef.current;
    const hasMultiSelect = selIds.length > 1;

    // Determine which cards to generate:
    // - Multi-select: only selected cards (both modes)
    // - Build mode (no multi-select): all cards (overwrite with nano-banana)
    // - Draft mode (no multi-select): only cards missing images
    let cardsToGenerate: typeof allCards;
    if (hasMultiSelect) {
      const selSet = new Set(selIds);
      const selected = allCards.filter((c) => selSet.has(c.id));
      cardsToGenerate = mode === 'draft'
        ? selected.filter((c) => !c.imageUrl)
        : selected;
    } else {
      cardsToGenerate = mode === 'build'
        ? allCards
        : allCards.filter((c) => !c.imageUrl);
    }

    for (const card of cardsToGenerate) {
      if (!generatingAllRef.current) break;

      setLucidboardSelectedId(card.id);
      setCardGenStatus(card.id, { state: 'generating' });

      try {
        const t0 = Date.now();
        const res = await generateFrames(sid, [card.pointId], mode);

        const frameResult = res.results?.[0];
        if (frameResult?.status === 'complete' && frameResult.imageUrl) {
          let finalUrl = frameResult.imageUrl;
          if (!finalUrl.includes('?t=')) {
            finalUrl = `${finalUrl}${finalUrl.includes('?') ? '&' : '?'}t=${Date.now()}`;
          }
          // Preload image
          await new Promise<void>((resolve) => {
            const img = new window.Image();
            img.onload = () => resolve();
            img.onerror = () => resolve();
            img.src = finalUrl;
          });
          const newId = frameResult.beatShotId && card.id.startsWith('placeholder-')
            ? frameResult.beatShotId : undefined;
          updateCardImageUrl(card.id, finalUrl, newId);
          setCardGenStatus(newId ?? card.id, {
            state: 'complete',
            generationTimeMs: Date.now() - t0,
          });
        } else {
          setCardGenStatus(card.id, {
            state: 'error',
            error: res.errors?.[0] || 'Generation failed',
          });
        }
      } catch (err) {
        setCardGenStatus(card.id, {
          state: 'error',
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    }

    generatingAllRef.current = false;
    setLucidboardGeneratingAll(false);
  }, [
    setLucidboardGeneratingAll,
    setCardGenStatus,
    updateCardImageUrl,
    setLucidboardSelectedId,
  ]);

  const handleCancel = () => {
    generatingAllRef.current = false;
    setLucidboardGeneratingAll(false);
  };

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
            Draft{multiSelected && isDraft ? ` (${selectedCount})` : ''}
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

        {/* Undo / Redo */}
        <div className="flex items-center gap-0.5 border-l border-zinc-700 pl-2 ml-1">
          <button
            onClick={undo}
            disabled={!canUndo}
            className="inline-flex items-center justify-center w-7 h-7 rounded-md text-zinc-400 hover:text-white hover:bg-zinc-700 transition-colors disabled:opacity-30 disabled:pointer-events-none"
            title="Undo (Ctrl+Z)"
          >
            <Undo2 className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={redo}
            disabled={!canRedo}
            className="inline-flex items-center justify-center w-7 h-7 rounded-md text-zinc-400 hover:text-white hover:bg-zinc-700 transition-colors disabled:opacity-30 disabled:pointer-events-none"
            title="Redo (Ctrl+Shift+Z)"
          >
            <Redo2 className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Right: Continuity + Preview + Generate All */}
      <div className="flex items-center gap-2">
        {sourceId && generatedCount > 1 && (
          <button
            onClick={() => setContinuityOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-cyan-500/10 text-cyan-400 rounded-lg hover:bg-cyan-500/20 transition-colors text-xs font-medium border border-cyan-500/20"
            title="Run continuity sweep (Isaac 0.1)"
          >
            <ScanEye className="h-3.5 w-3.5" />
            Continuity
          </button>
        )}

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
            disabled={totalCount === 0}
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg transition-colors text-xs font-medium disabled:opacity-50 disabled:pointer-events-none ${
              isDraft
                ? 'bg-amber-500 text-black hover:bg-amber-400'
                : 'bg-primary text-primary-foreground hover:bg-primary/90'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            {isDraft ? 'Draft' : 'Build'}{multiSelected ? ` (${selectedCount})` : ` All (${isDraft ? totalCount - generatedCount : totalCount})`}
          </button>
        )}
      </div>

      {continuityOpen && sourceId && (
        <ContinuityPanel sourceId={sourceId} onClose={() => setContinuityOpen(false)} />
      )}
    </div>
  );
}
