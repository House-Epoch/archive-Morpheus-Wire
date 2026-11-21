import { useState, useEffect, useCallback, useRef } from 'react';
import { useLucidboard } from '../../lib/lucidboard-store';
import { LucidboardProvider } from '../../lib/lucidboard-store';
import { FORMAT_CONFIGS } from '../../lib/lucidboard-types';
import { Toolbar } from './toolbar';
import { Timeline } from './timeline';
import { DetailPanel } from './detail-panel';
import { PreviewPlayer } from './preview-player';
import { AudioTrack } from './audio-track';

interface LucidboardProps {
  projectId: string;
  format: string; // 'storyboard' | 'comic' — derived from project type
  /** Source ID — passed to Toolbar for generate-all to use the correct API endpoint. */
  sourceId?: string;
  /** Pre-loaded cards to seed the board on mount. */
  initialCards?: import('../../lib/lucidboard-types').TimelineCard[];
  /** Called when a card is clicked — used for cross-navigation from Workspace. */
  onCardClick?: (card: import('../../lib/lucidboard-types').TimelineCard) => void;
  /** Called when multi-selection changes — exposes selected point IDs to parent. */
  onSelectionChange?: (selectedIds: string[]) => void;
}

/**
 * Lucidboard — storyboard timeline view for Lucid Lines.
 * Ported from Project Greenlight (◈SBD-BRD).
 * Beat shots land here as visual cards in sequence (◈SBD-BS).
 *
 * Wrap in <LucidboardProvider> to supply store context.
 * Use <LucidboardRoot> for the pre-wrapped version.
 */
function LucidboardInner({ projectId, format, sourceId, initialCards, onCardClick, onSelectionChange }: LucidboardProps) {
  const config = FORMAT_CONFIGS[format] || FORMAT_CONFIGS.storyboard;
  const [previewOpen, setPreviewOpen] = useState(false);
  const [showShortcutSheet, setShowShortcutSheet] = useState(false);

  const {
    selectNextCard,
    selectPrevCard,
    selectAll,
    lucidboardSelectedId,
    lucidboardSelectedIds,
    lucidboardCards,
    deleteCardById,
    setPlaybackSpeed,
    playbackSpeed,
    isPlaying,
    setIsPlaying,
    setPlayheadPosition,
    setPlaybackTimeSec,
    updateCardField,
    timelineZoom,
    setTimelineZoom,
    setLucidboardCards,
    setOnCardClick,
    setOnSelectionChange,
    undo,
    redo,
  } = useLucidboard();

  // Seed store with initialCards when they arrive from parent (Workspace)
  useEffect(() => {
    if (initialCards && initialCards.length > 0) {
      setLucidboardCards(initialCards);
    }
  }, [initialCards, setLucidboardCards]);

  // Register onCardClick callback in the store ref so DetailPanel can call it
  useEffect(() => {
    setOnCardClick(onCardClick ?? null);
    return () => setOnCardClick(null);
  }, [onCardClick, setOnCardClick]);

  // Register onSelectionChange and notify parent when selection changes
  useEffect(() => {
    setOnSelectionChange(onSelectionChange ?? null);
    return () => setOnSelectionChange(null);
  }, [onSelectionChange, setOnSelectionChange]);

  useEffect(() => {
    onSelectionChange?.(lucidboardSelectedIds);
  }, [lucidboardSelectedIds, onSelectionChange]);

  const deleteSelected = useCallback(async () => {
    const card = lucidboardCards.find((c) => c.id === lucidboardSelectedId);
    if (!card) return;
    const { beatShotRequest } = await import('../../lib/lucidboard-store');
    try {
      const result = await beatShotRequest<{ success: boolean }>(
        `/beat-shots/${card.pointId}`,
        { method: 'DELETE' }
      );
      if (result.success) deleteCardById(card.id);
    } catch (err) {
      console.error('Failed to delete beat shot:', err);
    }
  }, [lucidboardCards, lucidboardSelectedId, deleteCardById]);

  const nudgeTrimStart = useCallback(() => {
    const card = lucidboardCards.find((c) => c.id === lucidboardSelectedId);
    if (!card) return;
    const currentDur = card.duration ? parseFloat(card.duration) : 3;
    const newDur = Math.max(0.5, currentDur - 0.5);
    const newDuration = `${newDur.toFixed(1)}s`;
    updateCardField(card.id, 'duration', newDuration);
  }, [lucidboardCards, lucidboardSelectedId, updateCardField]);

  const nudgeTrimEnd = useCallback(() => {
    const card = lucidboardCards.find((c) => c.id === lucidboardSelectedId);
    if (!card) return;
    const currentDur = card.duration ? parseFloat(card.duration) : 3;
    const newDur = Math.max(0.5, currentDur - 0.5);
    const newDuration = `${newDur.toFixed(1)}s`;
    updateCardField(card.id, 'duration', newDuration);
  }, [lucidboardCards, lucidboardSelectedId, updateCardField]);

  // ── Keyboard shortcuts — preserved from Greenlight ──────────────────
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      const isInput =
        tag === 'INPUT' ||
        tag === 'TEXTAREA' ||
        (e.target as HTMLElement).isContentEditable;
      if (isInput) return;

      // Ctrl+A — select all
      if ((e.key === 'a' || e.key === 'A') && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        selectAll();
        return;
      }

      // Ctrl+Z — undo, Ctrl+Shift+Z / Ctrl+Y — redo
      if ((e.key === 'z' || e.key === 'Z') && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        if (e.shiftKey) redo();
        else undo();
        return;
      }
      if ((e.key === 'y' || e.key === 'Y') && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        redo();
        return;
      }

      // Arrow navigation
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
        e.preventDefault();
        selectNextCard();
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
        e.preventDefault();
        selectPrevCard();

      // Space — open full preview
      } else if (e.key === ' ' && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        setPreviewOpen(true);

      // J — reverse playback
      } else if (e.key === 'j' || e.key === 'J') {
        e.preventDefault();
        const next = playbackSpeed > 0 ? -1 : Math.max(-4, playbackSpeed - 1);
        setPlaybackSpeed(next);
        setIsPlaying(true);

      // K — pause / play toggle
      } else if (e.key === 'k' || e.key === 'K') {
        e.preventDefault();
        setIsPlaying(!isPlaying);

      // L — forward playback
      } else if (e.key === 'l' || e.key === 'L') {
        e.preventDefault();
        const next = playbackSpeed < 0 ? 1 : Math.min(4, playbackSpeed + 1);
        setPlaybackSpeed(next);
        setIsPlaying(true);

      // Delete / Backspace — delete selected beat shot
      } else if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault();
        deleteSelected();

      // [ — trim start
      } else if (e.key === '[') {
        e.preventDefault();
        nudgeTrimStart();

      // ] — trim end
      } else if (e.key === ']') {
        e.preventDefault();
        nudgeTrimEnd();

      // Cmd/Ctrl + = : zoom in
      } else if ((e.key === '=' || e.key === '+') && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setTimelineZoom(Math.min(4.0, timelineZoom + 0.25));

      // Cmd/Ctrl + - : zoom out
      } else if (e.key === '-' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setTimelineZoom(Math.max(0.25, timelineZoom - 0.25));

      // Cmd/Ctrl + 0 : reset zoom
      } else if (e.key === '0' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setTimelineZoom(1.0);

      // E — navigate to ScriptView for selected card
      } else if (e.key === 'e' || e.key === 'E') {
        e.preventDefault();
        const selected = lucidboardCards.find((c) => c.id === lucidboardSelectedId);
        if (selected) onCardClick?.(selected);

      // ? — toggle shortcut cheat sheet
      } else if (e.key === '?') {
        e.preventDefault();
        setShowShortcutSheet((v) => !v);

      // Home — jump to start
      } else if (e.key === 'Home') {
        e.preventDefault();
        setPlayheadPosition(0);
        setPlaybackTimeSec(0);

      // End — jump to end
      } else if (e.key === 'End') {
        e.preventDefault();
        setPlayheadPosition(1);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [
    selectNextCard,
    selectPrevCard,
    selectAll,
    isPlaying,
    playbackSpeed,
    setIsPlaying,
    setPlaybackSpeed,
    setPlayheadPosition,
    setPlaybackTimeSec,
    deleteSelected,
    nudgeTrimStart,
    nudgeTrimEnd,
    timelineZoom,
    setTimelineZoom,
    undo,
    redo,
    lucidboardCards,
    lucidboardSelectedId,
    onCardClick,
  ]);

  // Resizable split between DetailPanel and Timeline
  const boardRef = useRef<HTMLDivElement>(null);
  const splitRef = useRef<HTMLDivElement>(null);
  const [timelineHeight, setTimelineHeight] = useState(() =>
    Math.round(Math.max(120, Math.min(300, window.innerHeight * 0.25)))
  );
  const isDraggingSplit = useRef(false);
  const dragStartY = useRef(0);
  const dragStartH = useRef(0);

  // Constrain timeline height to window proportions on resize
  useEffect(() => {
    const onResize = () => {
      setTimelineHeight((h) => {
        const maxH = Math.round(window.innerHeight * 0.55);
        const minH = 80;
        return Math.max(minH, Math.min(maxH, h));
      });
    };
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      if (!isDraggingSplit.current) return;
      const delta = dragStartY.current - e.clientY;
      const maxH = Math.round(window.innerHeight * 0.55);
      const next = Math.max(80, Math.min(maxH, dragStartH.current + delta));
      setTimelineHeight(next);
    };
    const onUp = () => { isDraggingSplit.current = false; document.body.style.cursor = ''; };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    return () => { window.removeEventListener('pointermove', onMove); window.removeEventListener('pointerup', onUp); };
  }, []);

  const handleSplitDown = useCallback((e: React.PointerEvent) => {
    e.preventDefault();
    isDraggingSplit.current = true;
    dragStartY.current = e.clientY;
    dragStartH.current = timelineHeight;
    document.body.style.cursor = 'row-resize';
  }, [timelineHeight]);

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {/* TOP: Toolbar */}
      <Toolbar
        projectId={projectId}
        sourceId={sourceId}
        config={config}
        onPreview={() => setPreviewOpen(true)}
      />

      {/* MIDDLE: Detail panel + image viewer */}
      <div className="flex-1 min-h-0 overflow-hidden">
        <DetailPanel projectId={projectId} sourceId={sourceId} config={config} onCardClick={onCardClick} />
      </div>

      {/* Grab bar divider */}
      <div
        ref={splitRef}
        onPointerDown={handleSplitDown}
        className="shrink-0 h-2 flex items-center justify-center cursor-row-resize group hover:bg-zinc-700/40 transition-colors border-t border-b border-zinc-800"
      >
        <div className="w-10 h-[3px] rounded-full bg-zinc-700 group-hover:bg-zinc-500 transition-colors" />
      </div>

      {/* Audio dialogue track — sits above image filmstrip */}
      <AudioTrack />

      {/* BOTTOM: Timeline strip — resizable */}
      <div className="shrink-0 overflow-hidden" style={{ height: timelineHeight }}>
        <Timeline
          config={config}
          projectId={projectId}
          sourceId={sourceId}
          onCardDoubleClick={(card) => onCardClick?.(card)}
        />
      </div>

      {previewOpen && (
        <PreviewPlayer config={config} onClose={() => setPreviewOpen(false)} />
      )}

      {/* Shortcut reference — inline minimal version */}
      {showShortcutSheet && (
        <div
          className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center"
          onClick={() => setShowShortcutSheet(false)}
        >
          <div className="bg-zinc-900 border border-zinc-700 rounded-xl p-6 max-w-sm w-full space-y-3 text-sm">
            <h3 className="font-semibold text-white mb-3">Keyboard Shortcuts</h3>
            {[
              ['← / →', 'Navigate beats'],
              ['E', 'Edit selected beat'],
              ['Space', 'Preview slideshow'],
              ['K', 'Play / Pause'],
              ['J / L', 'Reverse / Forward'],
              ['Delete', 'Delete selected beat'],
              ['[ / ]', 'Trim duration'],
              ['Cmd + = / -', 'Zoom in / out'],
              ['Cmd + 0', 'Reset zoom'],
              ['Home / End', 'Jump to start / end'],
              ['?', 'Toggle this sheet'],
            ].map(([key, desc]) => (
              <div key={key} className="flex justify-between gap-4">
                <kbd className="font-mono text-[11px] bg-zinc-800 px-2 py-0.5 rounded text-zinc-300">
                  {key}
                </kbd>
                <span className="text-zinc-400 text-xs">{desc}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * LucidboardRoot — Lucidboard with its own LucidboardProvider.
 * Use this as the top-level entry point in Workspace.
 *
 * To inject beat shots from outside (e.g. after Script View generation),
 * use the `useLucidboard().setLucidboardCards(cards)` action from within
 * a child component, or lift state by wrapping a parent in LucidboardProvider
 * and passing the shared store down.
 */
export function LucidboardRoot({ projectId, format, sourceId, initialCards, onCardClick, onSelectionChange }: LucidboardProps) {
  return (
    <LucidboardProvider>
      <LucidboardInner
        projectId={projectId}
        format={format}
        sourceId={sourceId}
        initialCards={initialCards}
        onCardClick={onCardClick}
        onSelectionChange={onSelectionChange}
      />
    </LucidboardProvider>
  );
}

// Named export for use when provider is managed by parent
export { LucidboardInner as Lucidboard };
