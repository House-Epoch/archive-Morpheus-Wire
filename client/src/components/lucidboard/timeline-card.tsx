import { useState, useRef, useEffect, memo, useCallback } from 'react';
import { useLucidboard, cn, beatShotRequest } from '../../lib/lucidboard-store';
import type { FormatConfig, TimelineCard, BeatShotDeleteResponse } from '../../lib/lucidboard-types';
import { Loader2, AlertCircle } from 'lucide-react';
import { getEntityColor, getEntityDisplayName } from '../../lib/entity-colors';

// Layout constants — preserved from Greenlight
// px = sec × PX_PER_SECOND × zoom  (◈SBD-BRD layout requirement)
export const PX_PER_SECOND = 50;
export const MIN_CLIP_WIDTH = 50;
export const CLIP_HEIGHT = 76;
const MIN_ACTIVE_PX = 1 * PX_PER_SECOND;   // 1s minimum
const MAX_ACTIVE_PX = 15 * PX_PER_SECOND;  // 15s maximum

export function parseDurationSeconds(duration?: string): number {
  if (!duration) return 4;
  const match = duration.match(/^(\d+(?:\.\d+)?)/);
  return match ? parseFloat(match[1]) : 4;
}

function TrimHandle({
  side,
  offsetPx,
  onDrag,
  onDragEnd,
}: {
  side: 'left' | 'right';
  offsetPx: number;
  onDrag: (deltaPx: number) => void;
  onDragEnd?: () => void;
}) {
  const startXRef = useRef<number | null>(null);

  const handlePointerDown = (e: React.PointerEvent) => {
    e.preventDefault();
    e.stopPropagation();
    startXRef.current = e.clientX;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: React.PointerEvent) => {
    if (startXRef.current === null) return;
    const delta = e.clientX - startXRef.current;
    startXRef.current = e.clientX;
    onDrag(delta);
  };

  const handlePointerUp = () => {
    if (startXRef.current !== null) {
      startXRef.current = null;
      onDragEnd?.();
    }
  };

  return (
    <div
      className="absolute top-0 bottom-0 w-3 cursor-ew-resize flex items-center justify-center z-20 group/handle"
      style={side === 'left' ? { left: offsetPx - 6 } : { right: offsetPx - 6 }}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
    >
      <div className="w-1.5 h-9 bg-white/60 group-hover/handle:bg-[#39FF14] rounded-full transition-colors shadow-md" />
    </div>
  );
}

interface TimelineClipProps {
  card: TimelineCard;
  config: FormatConfig;
  projectId: string;
  zoom?: number;
  clipHeight?: number;
  onDoubleClick?: (card: TimelineCard) => void;
}

export const TimelineClip = memo(function TimelineClip({
  card,
  config,
  projectId,
  zoom = 1,
  clipHeight,
  onDoubleClick,
}: TimelineClipProps) {
  const {
    lucidboardSelectedId,
    lucidboardSelectedIds,
    setLucidboardSelectedId,
    multiSelect,
    multiSelectMode,
    lucidboardGenStatus,
    deleteCardById,
    updateCardField,
    boardMode,
  } = useLucidboard();

  const isDraft = boardMode === 'draft';
  const isSelected = lucidboardSelectedId === card.id;
  const isMultiSelected = lucidboardSelectedIds.includes(card.id);
  const genStatus = lucidboardGenStatus[card.id];
  const isGenerating = genStatus?.state === 'generating';
  const isError = genStatus?.state === 'error';

  // Brief completion flash
  const [justCompleted, setJustCompleted] = useState(false);
  const prevGenStateRef = useRef(genStatus?.state);
  useEffect(() => {
    if (prevGenStateRef.current === 'generating' && genStatus?.state === 'complete') {
      setJustCompleted(true);
      const timer = setTimeout(() => setJustCompleted(false), 2000);
      return () => clearTimeout(timer);
    }
    prevGenStateRef.current = genStatus?.state;
  }, [genStatus?.state]);

  const durationSecs = parseDurationSeconds(card.duration);
  const effectivePxPerSec = PX_PER_SECOND * zoom;
  const effectiveMinClip = MIN_CLIP_WIDTH * zoom;
  const fullWidth = Math.max(effectiveMinClip, Math.round(durationSecs * effectivePxPerSec));

  // Trim state (pixels trimmed from each edge)
  const [trimInPx, setTrimInPx] = useState(0);
  const [trimOutPx, setTrimOutPx] = useState(0);
  const displayWidth = fullWidth - trimOutPx;
  const activeSecs = (fullWidth - trimInPx - trimOutPx) / effectivePxPerSec;

  // Commit trimmed duration to card + backend
  const commitTrim = useCallback(() => {
    const newDuration = `${activeSecs.toFixed(1)}s`;
    const trimInSecs = trimInPx / effectivePxPerSec;
    const trimOutSecs = trimOutPx / effectivePxPerSec;
    const newTrimIn = (card.trimIn || 0) + trimInSecs;
    const newTrimOut = (card.trimOut || 0) + trimOutSecs;

    const durationChanged = newDuration !== card.duration;
    const trimInChanged = trimInSecs > 0.05;
    const trimOutChanged = trimOutSecs > 0.05;

    if (durationChanged || trimInChanged || trimOutChanged) {
      updateCardField(card.id, 'duration', newDuration);
      if (trimInChanged) updateCardField(card.id, 'trimIn', parseFloat(newTrimIn.toFixed(2)));
      if (trimOutChanged) updateCardField(card.id, 'trimOut', parseFloat(newTrimOut.toFixed(2)));

      const updates: Record<string, unknown> = { duration: newDuration };
      if (trimInChanged) updates.trim_in = parseFloat(newTrimIn.toFixed(2));
      if (trimOutChanged) updates.trim_out = parseFloat(newTrimOut.toFixed(2));

      beatShotRequest(`/beat-shots/${card.pointId}`, {
        method: 'PUT',
        body: JSON.stringify({ updates }),
      }).catch((err: unknown) => console.error('Failed to save trimmed duration:', err));

      setTrimInPx(0);
      setTrimOutPx(0);
    }
  }, [activeSecs, trimInPx, trimOutPx, effectivePxPerSec, card, updateCardField]);

  const [thumbLoaded, setThumbLoaded] = useState(false);
  const [hovered, setHovered] = useState(false);

  const prevUrlRef = useRef(card.imageUrl);
  useEffect(() => {
    if (prevUrlRef.current !== card.imageUrl) {
      prevUrlRef.current = card.imageUrl;
      setThumbLoaded(false);
    }
  }, [card.imageUrl]);

  const handleLeftDrag = useCallback(
    (deltaPx: number) => {
      const minActivePx = 1 * effectivePxPerSec;
      setTrimInPx((prev) => {
        const next = prev + deltaPx;
        const maxTrimIn = fullWidth - trimOutPx - minActivePx;
        return Math.max(0, Math.min(maxTrimIn, next));
      });
    },
    [fullWidth, trimOutPx, effectivePxPerSec]
  );

  const handleRightDrag = useCallback(
    (deltaPx: number) => {
      const minActivePx = 1 * effectivePxPerSec;
      setTrimOutPx((prev) => {
        const next = prev - deltaPx;
        const maxTrimOut = fullWidth - trimInPx - minActivePx;
        const maxExtensionPx = MAX_ACTIVE_PX * zoom;
        const minTrimOut = -(maxExtensionPx - fullWidth + trimInPx);
        return Math.max(minTrimOut, Math.min(maxTrimOut, next));
      });
    },
    [fullWidth, trimInPx, effectivePxPerSec, zoom]
  );

  const handleDelete = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      const result = await beatShotRequest<BeatShotDeleteResponse>(
        `/beat-shots/${card.pointId}`,
        { method: 'DELETE' }
      );
      if (result.success) deleteCardById(card.id);
    } catch (err) {
      console.error('Failed to delete beat shot:', err);
    }
  };

  return (
    <div
      className="relative flex-shrink-0"
      style={{ width: displayWidth }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <div
        role="button"
        tabIndex={0}
        onClick={(e) => {
          if (e.shiftKey) {
            multiSelect(card.id, 'range');
          } else if (e.ctrlKey || e.metaKey || multiSelectMode) {
            // Don't toggle off the last remaining selection
            const isOnlySelected = lucidboardSelectedIds.length === 1 && lucidboardSelectedIds.includes(card.id);
            if (!isOnlySelected) {
              multiSelect(card.id, 'toggle');
            }
          } else {
            setLucidboardSelectedId(card.id);
          }
        }}
        onDoubleClick={() => onDoubleClick?.(card)}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setLucidboardSelectedId(card.id); } }}
        className={cn(
          'relative w-full overflow-hidden border-2 transition-all rounded-sm focus-visible:outline-none cursor-pointer',
          isDraft ? 'hover:border-amber-400/40' : 'hover:border-primary/40',
          isSelected
            ? isDraft
              ? 'border-amber-400 shadow-[0_0_10px_rgba(245,158,11,0.35)]'
              : 'border-[#39FF14] shadow-[0_0_10px_rgba(57,255,20,0.35)]'
            : isMultiSelected
            ? isDraft
              ? 'border-amber-400/70 shadow-[0_0_6px_rgba(245,158,11,0.2)]'
              : 'border-[#39FF14]/70 shadow-[0_0_6px_rgba(57,255,20,0.2)]'
            : isGenerating
            ? isDraft
              ? 'border-amber-400 animate-pulse shadow-[0_0_8px_rgba(245,158,11,0.25)]'
              : 'border-[#39FF14] animate-pulse shadow-[0_0_8px_rgba(57,255,20,0.25)]'
            : justCompleted
            ? isDraft
              ? 'border-amber-400 shadow-[0_0_14px_rgba(245,158,11,0.5)] transition-shadow duration-500'
              : 'border-[#39FF14] shadow-[0_0_14px_rgba(57,255,20,0.5)] transition-shadow duration-500'
            : 'border-zinc-700/60'
        )}
        style={{ height: clipHeight ?? CLIP_HEIGHT }}
      >
        {/* Thumbnail */}
        {card.imageUrl ? (
          <img
            src={card.imageUrl}
            alt={card.label}
            width={320}
            height={180}
            loading="lazy"
            decoding="async"
            onLoad={() => setThumbLoaded(true)}
            className={cn(
              'w-full h-full object-cover transition-opacity duration-150',
              thumbLoaded ? 'opacity-100' : 'opacity-0'
            )}
          />
        ) : (
          <div className="w-full h-full bg-zinc-900 flex flex-col p-1.5">
            <p className="text-[8px] text-zinc-500 leading-tight line-clamp-4 flex-1">
              {card.imagePrompt?.slice(0, 150) || 'No prompt'}
            </p>
          </div>
        )}

        {/* Trim overlays */}
        {trimInPx > 0 && (
          <div
            className="absolute top-0 left-0 bottom-0 bg-black/65 border-r border-yellow-500/50 pointer-events-none"
            style={{ width: trimInPx }}
          />
        )}
        {trimOutPx > 0 && (
          <div
            className="absolute top-0 right-0 bottom-0 bg-black/65 border-l border-yellow-500/50 pointer-events-none"
            style={{ width: trimOutPx }}
          />
        )}

        {/* Generation overlay */}
        {isGenerating && (
          <div className="absolute inset-0 bg-black/55 flex items-center justify-center pointer-events-none">
            <Loader2 className="h-4 w-4 animate-spin text-[#39FF14]" />
          </div>
        )}
        {isError && (
          <div className="absolute top-1 right-1 pointer-events-none">
            <AlertCircle className="h-3 w-3 text-red-400" />
          </div>
        )}

        {/* Frame label tooltip */}
        {hovered && card.label && (() => {
          const parts = card.label.split(' ');
          return (
            <div className="absolute -top-1 left-1/2 -translate-x-1/2 -translate-y-full pointer-events-none z-20">
              <div className="flex flex-col items-center">
                <div className="bg-zinc-800/90 rounded-full px-1.5 py-1.5 flex flex-col items-center gap-0.5">
                  {parts.map((p, i) => (
                    <span key={i} className="text-[9px] font-mono text-white/80 leading-none">{p}</span>
                  ))}
                </div>
                <div className="w-0 h-0 border-l-[4px] border-l-transparent border-r-[4px] border-r-transparent border-t-[4px] border-t-zinc-800/90" />
              </div>
            </div>
          );
        })()}

        {/* Entity tag pills — visible on hover */}
        {hovered && card.characters.length > 0 && (
          <div className="absolute top-1 left-1 flex flex-wrap gap-0.5 max-w-[80%] pointer-events-none z-10">
            {card.characters.slice(0, 2).map((ch, i) => {
              const colors = getEntityColor(`CHAR_${ch}`);
              return (
                <span
                  key={i}
                  className="text-[7px] font-semibold uppercase tracking-wide rounded-full px-1.5 py-px leading-tight"
                  style={{
                    backgroundColor: colors.bg,
                    color: colors.text,
                    border: `1px solid ${colors.border}`,
                  }}
                >
                  {ch}
                </span>
              );
            })}
            {card.characters.length > 2 && (
              <span className="text-[7px] text-white/50">+{card.characters.length - 2}</span>
            )}
          </div>
        )}

        {/* Duration badge */}
        <div className="absolute bottom-1 right-1 bg-black/75 rounded px-1 py-0.5 pointer-events-none">
          <span className="text-[9px] font-mono text-white/50">{activeSecs.toFixed(1)}s</span>
        </div>

        {/* Delete button removed — use undo/redo instead */}
      </div>

      {/* Trim handles */}
      {hovered && !isGenerating && (
        <>
          <TrimHandle side="left" offsetPx={trimInPx} onDrag={handleLeftDrag} onDragEnd={commitTrim} />
          <TrimHandle side="right" offsetPx={trimOutPx} onDrag={handleRightDrag} onDragEnd={commitTrim} />
        </>
      )}
    </div>
  );
}, (prev, next) => {
  // Intentionally exclude onDoubleClick from comparison — it's a callback ref, treat as stable
  return (
    prev.card.id === next.card.id &&
    prev.card.imageUrl === next.card.imageUrl &&
    prev.card.label === next.card.label &&
    prev.card.imagePrompt === next.card.imagePrompt &&
    prev.card.duration === next.card.duration &&
    prev.card.trimIn === next.card.trimIn &&
    prev.card.trimOut === next.card.trimOut &&
    prev.config === next.config &&
    prev.projectId === next.projectId &&
    prev.zoom === next.zoom
  );
});
