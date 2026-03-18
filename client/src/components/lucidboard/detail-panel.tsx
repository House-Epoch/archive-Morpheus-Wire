import { useState, useRef, useCallback, useEffect, useMemo } from 'react';
import { useLucidboard, beatShotRequest } from '../../lib/lucidboard-store';
import type { FormatConfig, TimelineCard, BeatShotGenerateResponse } from '../../lib/lucidboard-types';
import { ContinuityTable } from './continuity-table';
import { ContinuitySummaryTable } from './continuity-summary-table';
import { ImageViewer } from './image-viewer';
import { PlaybackControls } from './playback-controls';
import {
  MousePointerClick, GripVertical, ExternalLink, ImageIcon,
  MapPin, Users, Package, Clapperboard, RefreshCw, Wand2, Loader2,
  Undo2, Redo2, Trash2,
} from 'lucide-react';

// Entity type colors — matches ProjectInit pattern
const ENTITY_TYPE_COLORS: Record<string, { bg: string; border: string; text: string }> = {
  character: { bg: 'bg-green-500/10', border: 'border-green-500/40', text: 'text-green-400' },
  location:  { bg: 'bg-orange-500/10', border: 'border-orange-500/40', text: 'text-orange-400' },
  prop:      { bg: 'bg-yellow-500/10', border: 'border-yellow-500/40', text: 'text-yellow-400' },
};

interface DetailPanelProps {
  projectId: string;
  sourceId?: string;
  config: FormatConfig;
  /** Called when the user clicks "Go to Beat" — navigates Workspace to Script View. */
  onCardClick?: (card: TimelineCard) => void;
}

export function DetailPanel({ projectId, sourceId, config, onCardClick }: DetailPanelProps) {
  const {
    lucidboardCards,
    lucidboardSelectedId,
    lucidboardSelectedIds,
    lucidboardGenStatus,
    setLucidboardSelectedId,
    setCardGenStatus,
    updateCardImageUrl,
    getContinuityResult,
    deleteCardById,
    undo,
    redo,
    canUndo,
    canRedo,
  } = useLucidboard();
  const containerRef = useRef<HTMLDivElement>(null);
  const [leftPercent, setLeftPercent] = useState(50);
  const isDragging = useRef(false);

  const handlePointerDown = useCallback((e: React.PointerEvent) => {
    e.preventDefault();
    isDragging.current = true;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  }, []);

  const handlePointerMove = useCallback((e: React.PointerEvent) => {
    if (!isDragging.current || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const pct = Math.min(Math.max(((e.clientX - rect.left) / rect.width) * 100, 20), 80);
    setLeftPercent(pct);
  }, []);

  const handlePointerUp = useCallback(() => {
    isDragging.current = false;
  }, []);

  useEffect(() => {
    const onSelectStart = (e: Event) => {
      if (isDragging.current) e.preventDefault();
    };
    document.addEventListener('selectstart', onSelectStart);
    return () => document.removeEventListener('selectstart', onSelectStart);
  }, []);

  const selectedCard = lucidboardCards.find((c) => c.id === lucidboardSelectedId);
  const multiSelected = lucidboardSelectedIds.length > 1;

  // Get all selected cards for grid view
  const selectedCards = useMemo(() => {
    if (!multiSelected) return [];
    return lucidboardCards.filter((c) => lucidboardSelectedIds.includes(c.id));
  }, [lucidboardCards, lucidboardSelectedIds, multiSelected]);

  // Action button state
  const genStatus = selectedCard ? lucidboardGenStatus[selectedCard.id] : undefined;
  const isGenerating = genStatus?.state === 'generating';

  const issueCount = useMemo(() => {
    if (!selectedCard) return 0;
    const result = getContinuityResult();
    const report = result?.reports.find(r => r.pointId === selectedCard.pointId);
    return report?.issues.length ?? 0;
  }, [selectedCard, getContinuityResult]);

  const handleGenerate = useCallback(async () => {
    if (!selectedCard || !sourceId) return;
    const flushFn = (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
    if (typeof flushFn === 'function') (flushFn as () => void)();
    await new Promise((r) => setTimeout(r, 100));

    try {
      setCardGenStatus(selectedCard.id, { state: 'generating' });

      const result = await beatShotRequest<{
        generated: number;
        total: number;
        results: Array<{ pointId: string; beatShotId?: string; imageUrl: string; prompt: string; status: string }>;
        errors?: string[];
      }>(
        `/sources/${sourceId}/generate-frames`,
        {
          method: 'POST',
          body: JSON.stringify({
            pointIds: [selectedCard.pointId],
            mode: 'draft',
          }),
        }
      );

      const frameResult = result.results?.[0];
      if (frameResult?.status === 'complete' && frameResult.imageUrl) {
        await new Promise<void>((resolve) => {
          const img = new window.Image();
          img.onload = () => resolve();
          img.onerror = () => resolve();
          img.src = frameResult.imageUrl;
        });
        // Replace image in-place; only swap card ID for placeholder → real transition
        const newId = frameResult.beatShotId && selectedCard.id.startsWith('placeholder-')
          ? frameResult.beatShotId : undefined;
        updateCardImageUrl(selectedCard.id, frameResult.imageUrl, newId);
        setCardGenStatus(newId ?? selectedCard.id, { state: 'complete' });
      } else {
        setCardGenStatus(selectedCard.id, {
          state: 'error',
          error: result.errors?.[0] || 'Generation failed',
        });
      }
    } catch (err) {
      setCardGenStatus(selectedCard.id, { state: 'error', error: err instanceof Error ? err.message : 'Generation failed' });
    }
  }, [selectedCard, sourceId, setCardGenStatus, updateCardImageUrl]);

  const handleEditFrame = useCallback(async () => {
    if (!selectedCard?.imageUrl) return;
    try {
      setCardGenStatus(selectedCard.id, { state: 'generating' });
      const continuityResult = getContinuityResult();
      const report = continuityResult?.reports.find(r => r.pointId === selectedCard.pointId);
      const editList = report?.issues ?? [];

      const result = await beatShotRequest<{
        editedImageUrl: string;
        newBeatShotId: string;
        prompt: string;
        refinedByGrok: boolean;
      }>(
        `/beat-shots/${selectedCard.id}/edit-frame`,
        {
          method: 'POST',
          body: JSON.stringify({
            editList: editList.length > 0 ? editList : undefined,
          }),
        }
      );

      if (result.editedImageUrl) {
        await new Promise<void>((resolve) => {
          const img = new window.Image();
          img.onload = () => resolve();
          img.onerror = () => resolve();
          img.src = result.editedImageUrl;
        });
        updateCardImageUrl(selectedCard.id, result.editedImageUrl);
        setCardGenStatus(selectedCard.id, { state: 'complete' });
      } else {
        setCardGenStatus(selectedCard.id, { state: 'error', error: 'Edit returned no image' });
      }
    } catch (err) {
      setCardGenStatus(selectedCard.id, { state: 'error', error: err instanceof Error ? err.message : 'Edit failed' });
    }
  }, [selectedCard, getContinuityResult, setCardGenStatus, updateCardImageUrl]);

  // No selection
  if (!selectedCard) {
    return (
      <div className="h-full relative flex items-center justify-center text-muted-foreground">
        <div className="text-center space-y-2">
          <MousePointerClick className="h-8 w-8 mx-auto opacity-50" />
          <p className="text-sm">Select a beat from the timeline below</p>
        </div>
        <div className="absolute bottom-0 left-0 right-0 z-10 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur-sm">
          <PlaybackControls />
        </div>
      </div>
    );
  }

  // ── Multi-select: Grid view ──────────────────────────────────────────
  if (multiSelected) {
    return (
      <div className="h-full flex flex-col overflow-hidden">
        {/* Grid header */}
        <div className="shrink-0 flex items-center gap-2 px-4 py-2 border-b border-zinc-800">
          <Clapperboard className="h-3.5 w-3.5 text-cyan-400" />
          <span className="text-xs font-medium text-zinc-200">
            {selectedCards.length} frames selected
          </span>
        </div>

        {/* Grid */}
        <div className="flex-1 overflow-y-auto p-3">
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2">
            {selectedCards.map((card) => (
              <button
                key={card.id}
                onClick={() => setLucidboardSelectedId(card.id)}
                className={`group relative rounded-lg overflow-hidden border-2 transition-all ${
                  card.id === lucidboardSelectedId
                    ? 'border-[#39FF14] shadow-[0_0_8px_rgba(57,255,20,0.2)]'
                    : 'border-zinc-700/50 hover:border-zinc-500'
                }`}
              >
                {card.imageUrl ? (
                  <img
                    src={card.imageUrl}
                    alt={card.label}
                    className="w-full aspect-video object-cover"
                  />
                ) : (
                  <div className="w-full aspect-video bg-zinc-900 flex items-center justify-center">
                    <ImageIcon className="h-6 w-6 text-zinc-700" />
                  </div>
                )}
                {/* Label overlay */}
                <div className="absolute bottom-0 left-0 right-0 px-2 py-1 bg-gradient-to-t from-black/80 to-transparent">
                  <span className="text-[10px] text-zinc-300 font-medium truncate block">
                    {card.label}
                  </span>
                  {card.location && (
                    <span className="text-[9px] text-zinc-500 truncate block">
                      {card.location}
                    </span>
                  )}
                </div>
                {/* Entity dots */}
                {card.characters.length > 0 && (
                  <div className="absolute top-1 right-1 flex gap-0.5">
                    {card.characters.slice(0, 3).map((ch, i) => (
                      <span
                        key={i}
                        className="w-2 h-2 rounded-full bg-green-500/60"
                        title={ch}
                      />
                    ))}
                    {card.characters.length > 3 && (
                      <span className="text-[8px] text-green-400">+{card.characters.length - 3}</span>
                    )}
                  </div>
                )}
              </button>
            ))}
          </div>
        </div>

        {/* Playback controls */}
        <div className="shrink-0 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur-sm border-t border-zinc-800">
          <PlaybackControls />
        </div>
      </div>
    );
  }

  // ── Single selection: continuity + image viewer ────────────────────────
  return (
    <div
      ref={containerRef}
      className="h-full flex overflow-hidden"
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
    >
      {/* Left: Continuity Table + Media Manager */}
      <div
        className="min-w-[200px] border-r border-border overflow-y-auto flex flex-col"
        style={{ width: `${leftPercent}%` }}
      >
        <ContinuityTable card={selectedCard} />

        {/* Action buttons — always visible */}
        <div className="shrink-0 border-t border-zinc-800 px-3 py-2 flex items-center gap-2">
          {/* Undo / Redo */}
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

          <div className="w-px h-5 bg-zinc-700 mx-0.5" />

          <button
            onClick={handleGenerate}
            disabled={isGenerating}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-[11px] font-medium disabled:opacity-50"
          >
            {isGenerating ? <Loader2 className="h-3 w-3 animate-spin" /> : <RefreshCw className="h-3 w-3" />}
            {selectedCard.imageUrl ? 'Re-generate' : 'Generate'}
          </button>
          {selectedCard.imageUrl && (
            <button
              onClick={handleEditFrame}
              disabled={isGenerating}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg transition-colors text-[11px] font-medium disabled:opacity-50 ${
                issueCount > 0
                  ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30 hover:bg-cyan-500/30'
                  : 'bg-zinc-700 text-zinc-300 hover:bg-zinc-600'
              }`}
            >
              <Wand2 className="h-3 w-3" />
              Edit Frame{issueCount > 0 ? ` (${issueCount} fixes)` : ''}
            </button>
          )}

          {/* Spacer pushes delete to the right */}
          <div className="flex-1" />

          {/* Delete image */}
          {selectedCard.imageUrl && (
            <button
              onClick={() => {
                updateCardImageUrl(selectedCard.id, '');
              }}
              disabled={isGenerating}
              className="inline-flex items-center justify-center w-7 h-7 rounded-md text-zinc-500 hover:text-red-400 hover:bg-red-500/10 transition-colors disabled:opacity-30 disabled:pointer-events-none"
              title="Delete image"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        {/* Media Manager — entity presence */}
        <div className="border-t border-zinc-800 p-3 space-y-2">
          <span className="text-[9px] font-semibold text-zinc-500 uppercase tracking-wider">
            Present Entities
          </span>

          {/* Location — every beat must have one */}
          <div className="flex items-center gap-1.5">
            <MapPin className={`h-3 w-3 ${ENTITY_TYPE_COLORS.location.text}`} />
            <span className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${ENTITY_TYPE_COLORS.location.bg} ${ENTITY_TYPE_COLORS.location.border} ${ENTITY_TYPE_COLORS.location.text}`}>
              {selectedCard.location || selectedCard.groupLabel || 'Unknown Location'}
            </span>
          </div>

          {/* Characters */}
          {selectedCard.characters.length > 0 && (
            <div className="space-y-1">
              <div className="flex items-center gap-1">
                <Users className={`h-3 w-3 ${ENTITY_TYPE_COLORS.character.text}`} />
                <span className="text-[9px] text-zinc-500">Characters</span>
              </div>
              <div className="flex flex-wrap gap-1">
                {selectedCard.characters.map((ch, i) => (
                  <span
                    key={i}
                    className={`text-[10px] font-medium px-2 py-0.5 rounded-full border ${ENTITY_TYPE_COLORS.character.bg} ${ENTITY_TYPE_COLORS.character.border} ${ENTITY_TYPE_COLORS.character.text}`}
                  >
                    {ch}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Props */}
          {selectedCard.props && selectedCard.props.length > 0 && (
            <div className="space-y-1">
              <div className="flex items-center gap-1">
                <Package className={`h-3 w-3 ${ENTITY_TYPE_COLORS.prop.text}`} />
                <span className="text-[9px] text-zinc-500">Props</span>
              </div>
              <div className="flex flex-wrap gap-1">
                {selectedCard.props.map((p, i) => (
                  <span
                    key={i}
                    className={`text-[10px] font-medium px-2 py-0.5 rounded-full border ${ENTITY_TYPE_COLORS.prop.bg} ${ENTITY_TYPE_COLORS.prop.border} ${ENTITY_TYPE_COLORS.prop.text}`}
                  >
                    {p}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* No entities */}
          {selectedCard.characters.length === 0 && (!selectedCard.props || selectedCard.props.length === 0) && (
            <p className="text-[10px] text-zinc-600 italic">No characters or props tagged</p>
          )}
        </div>

        {/* Continuity Edits Summary — all beats at a glance */}
        <ContinuitySummaryTable
          selectedPointId={selectedCard.pointId}
          onBeatClick={(pointId) => {
            const card = lucidboardCards.find(c => c.pointId === pointId);
            if (card) setLucidboardSelectedId(card.id);
          }}
        />
      </div>

      {/* Drag handle */}
      <div
        onPointerDown={handlePointerDown}
        className="w-2 flex items-center justify-center cursor-col-resize bg-background hover:bg-muted/50 transition-colors shrink-0 group select-none"
      >
        <GripVertical className="h-5 w-5 text-muted-foreground/40 group-hover:text-muted-foreground transition-colors" />
      </div>

      {/* Right: Image Viewer */}
      <div className="flex-1 min-w-[200px] overflow-hidden relative">
        <ImageViewer card={selectedCard} projectId={projectId} sourceId={sourceId} config={config} />
        {/* Cross-navigation: jump to this beat in Script View */}
        {onCardClick && (
          <button
            onClick={() => onCardClick(selectedCard)}
            className="absolute top-2 right-2 flex items-center gap-1.5 px-2.5 py-1 bg-zinc-900/80 border border-zinc-700 rounded-lg text-xs text-zinc-300 hover:text-white hover:border-zinc-500 transition-colors z-10"
            title="Go to this beat in Script View"
          >
            <ExternalLink className="h-3 w-3" />
            Go to Beat
          </button>
        )}
      </div>
    </div>
  );
}
