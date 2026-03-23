/**
 * DualTimeline — Section 25 dual-timeline upgrade for the Production Board.
 *
 * Two horizontal tracks stacked vertically:
 *   Track 1 — Frame Timeline: image thumbnails mapped to GP2 beats
 *   Track 2 — Dialogue Timeline: dialogue cards with speaker + text + audio indicator
 *
 * A shared time bar with draggable scrubber sits above both tracks.
 * A single playhead (green vertical line) spans both tracks in sync.
 *
 * Keyboard: Space = play/pause, Left/Right = scrub, G = generate selected beat.
 */

import { useRef, useState, useCallback, useEffect, useMemo } from 'react';
import {
  Play, Pause, SkipBack, SkipForward,
  AlertTriangle, Image, MessageSquare,
  Film, Volume2,
} from 'lucide-react';
import { ProviderBadge } from './ProviderBadge';

// ── Types ──────────────────────────────────────────────────────────────

export interface DualTimelineBeat {
  id: string;
  beatType: string;
  itemText: string;
  ordinal: number;
  // Frame data
  frameUrl?: string;
  frameStatus?: 'pending' | 'generating' | 'complete';
  // Dialogue data
  speaker?: string;
  dialogueText?: string;
  audioUrl?: string;
  audioStatus?: 'pending' | 'generating' | 'complete';
  // Continuity
  continuityDrift?: boolean;
}

export interface DualTimelineProps {
  beats: DualTimelineBeat[];
  playhead: number; // current position (beat index)
  isPlaying: boolean;
  onPlayheadChange: (position: number) => void;
  onPlay: () => void;
  onPause: () => void;
  onGenerateFrame: (beatId: string) => void;
  onGenerateDialogue: (beatId: string) => void;
  onGenerateVideo: (beatId: string) => void;
  // Provider badges
  imageProvider?: string;
  audioProvider?: string;
  videoProvider?: string;
}

// ── Constants ──────────────────────────────────────────────────────────

const FRAME_CARD_W = 100;
const FRAME_CARD_H = 60;
const DIALOGUE_CARD_W = 100;
const DIALOGUE_CARD_H = 48;
const CARD_GAP = 4;
const TRACK_PADDING_X = 12;

// ── Subcomponents ──────────────────────────────────────────────────────

/** Individual frame thumbnail card */
function FrameCard({
  beat,
  isSelected,
  onClick,
}: {
  beat: DualTimelineBeat;
  isSelected: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`
        relative shrink-0 rounded overflow-hidden transition-all duration-150
        focus:outline-none focus-visible:ring-1 focus-visible:ring-green-500
        ${isSelected ? 'ring-2 ring-green-500 shadow-lg shadow-green-500/20' : 'ring-1 ring-zinc-700 hover:ring-zinc-500'}
      `}
      style={{ width: FRAME_CARD_W, height: FRAME_CARD_H }}
      title={`Beat ${beat.ordinal}: ${beat.itemText}`}
    >
      {/* Thumbnail or placeholder */}
      {beat.frameUrl ? (
        <img
          src={beat.frameUrl}
          alt={`Beat ${beat.ordinal}`}
          className="w-full h-full object-cover"
          draggable={false}
        />
      ) : (
        <div className="w-full h-full bg-zinc-800 flex items-center justify-center">
          {beat.frameStatus === 'generating' ? (
            <div className="w-4 h-4 border-2 border-green-500 border-t-transparent rounded-full animate-spin" />
          ) : (
            <Image className="w-4 h-4 text-zinc-600" />
          )}
        </div>
      )}

      {/* Beat ordinal label */}
      <span className="absolute bottom-0.5 left-1 text-[9px] font-mono text-white/70 bg-black/60 px-1 rounded">
        {beat.ordinal}
      </span>

      {/* Continuity drift warning */}
      {beat.continuityDrift && (
        <span className="absolute top-0.5 right-0.5" title="Visual continuity drift detected">
          <AlertTriangle className="w-3 h-3 text-yellow-400" />
        </span>
      )}

      {/* Generating overlay */}
      {beat.frameStatus === 'generating' && (
        <div className="absolute inset-0 bg-black/40 flex items-center justify-center">
          <div className="w-5 h-5 border-2 border-green-400 border-t-transparent rounded-full animate-spin" />
        </div>
      )}
    </button>
  );
}

/** Individual dialogue card */
function DialogueCard({
  beat,
  isSelected,
  onClick,
}: {
  beat: DualTimelineBeat;
  isSelected: boolean;
  onClick: () => void;
}) {
  const firstLine = beat.dialogueText
    ? beat.dialogueText.length > 30
      ? beat.dialogueText.slice(0, 30) + '...'
      : beat.dialogueText
    : '';

  return (
    <button
      type="button"
      onClick={onClick}
      className={`
        relative shrink-0 rounded px-2 py-1 transition-all duration-150 text-left
        focus:outline-none focus-visible:ring-1 focus-visible:ring-green-500
        ${isSelected ? 'ring-2 ring-green-500 bg-zinc-800 shadow-lg shadow-green-500/20' : 'ring-1 ring-zinc-700 bg-zinc-800/60 hover:ring-zinc-500'}
      `}
      style={{ width: DIALOGUE_CARD_W, height: DIALOGUE_CARD_H }}
      title={beat.dialogueText || `Beat ${beat.ordinal} dialogue`}
    >
      {beat.speaker ? (
        <>
          <div className="text-[9px] font-semibold text-green-400 truncate leading-tight">
            {beat.speaker}
          </div>
          <div className="text-[9px] text-zinc-400 truncate leading-tight mt-0.5">
            {firstLine || '(no dialogue)'}
          </div>
        </>
      ) : (
        <div className="flex items-center justify-center h-full">
          {beat.audioStatus === 'generating' ? (
            <div className="w-3 h-3 border-2 border-green-500 border-t-transparent rounded-full animate-spin" />
          ) : (
            <MessageSquare className="w-3.5 h-3.5 text-zinc-600" />
          )}
        </div>
      )}

      {/* Audio waveform indicator */}
      {beat.audioUrl && (
        <span className="absolute bottom-0.5 right-1">
          <Volume2 className="w-2.5 h-2.5 text-green-400" />
        </span>
      )}

      {/* Generating overlay */}
      {beat.audioStatus === 'generating' && (
        <div className="absolute inset-0 bg-black/40 rounded flex items-center justify-center">
          <div className="w-4 h-4 border-2 border-green-400 border-t-transparent rounded-full animate-spin" />
        </div>
      )}
    </button>
  );
}

/** Simple audio waveform bars (decorative) */
function WaveformBars({ active }: { active: boolean }) {
  return (
    <span className="inline-flex items-end gap-px h-3">
      {[3, 5, 8, 5, 7, 4, 6].map((h, i) => (
        <span
          key={i}
          className={`w-[2px] rounded-full transition-colors ${active ? 'bg-green-400' : 'bg-zinc-600'}`}
          style={{ height: h }}
        />
      ))}
    </span>
  );
}

// ── Main Component ─────────────────────────────────────────────────────

export function DualTimeline({
  beats,
  playhead,
  isPlaying,
  onPlayheadChange,
  onPlay,
  onPause,
  onGenerateFrame,
  onGenerateDialogue,
  onGenerateVideo,
  imageProvider,
  audioProvider,
  videoProvider,
}: DualTimelineProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const timeBarRef = useRef<HTMLDivElement>(null);
  const [isDraggingScrubber, setIsDraggingScrubber] = useState(false);

  const totalBeats = beats.length;
  const totalTrackWidth = TRACK_PADDING_X * 2 + totalBeats * FRAME_CARD_W + Math.max(0, totalBeats - 1) * CARD_GAP;

  // Playhead pixel position
  const playheadX = useMemo(() => {
    if (totalBeats === 0) return 0;
    const beatWidth = FRAME_CARD_W + CARD_GAP;
    return TRACK_PADDING_X + playhead * beatWidth + FRAME_CARD_W / 2;
  }, [playhead, totalBeats]);

  // Scrubber drag logic
  const positionFromClientX = useCallback(
    (clientX: number): number => {
      if (!timeBarRef.current || totalBeats === 0) return 0;
      const rect = timeBarRef.current.getBoundingClientRect();
      const scrollLeft = timeBarRef.current.parentElement?.scrollLeft ?? 0;
      const x = clientX - rect.left + scrollLeft;
      const beatWidth = FRAME_CARD_W + CARD_GAP;
      const beatIndex = Math.round((x - TRACK_PADDING_X - FRAME_CARD_W / 2) / beatWidth);
      return Math.max(0, Math.min(totalBeats - 1, beatIndex));
    },
    [totalBeats],
  );

  const handleScrubberPointerDown = useCallback(
    (e: React.PointerEvent) => {
      e.preventDefault();
      e.stopPropagation();
      setIsDraggingScrubber(true);
      (e.target as HTMLElement).setPointerCapture(e.pointerId);
      onPlayheadChange(positionFromClientX(e.clientX));
    },
    [positionFromClientX, onPlayheadChange],
  );

  const handleScrubberPointerMove = useCallback(
    (e: React.PointerEvent) => {
      if (!isDraggingScrubber) return;
      onPlayheadChange(positionFromClientX(e.clientX));
    },
    [isDraggingScrubber, positionFromClientX, onPlayheadChange],
  );

  const handleScrubberPointerUp = useCallback(
    (e: React.PointerEvent) => {
      setIsDraggingScrubber(false);
      (e.target as HTMLElement).releasePointerCapture(e.pointerId);
    },
    [],
  );

  // Click on time bar to jump
  const handleTimeBarClick = useCallback(
    (e: React.MouseEvent) => {
      const target = e.target as HTMLElement;
      if (target.closest('[data-scrubber-handle]')) return;
      onPlayheadChange(positionFromClientX(e.clientX));
    },
    [positionFromClientX, onPlayheadChange],
  );

  // ── Keyboard shortcuts ──────────────────────────────────────────────
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      const isInput = tag === 'INPUT' || tag === 'TEXTAREA' || (e.target as HTMLElement).isContentEditable;
      if (isInput) return;

      switch (e.key) {
        case ' ':
          e.preventDefault();
          isPlaying ? onPause() : onPlay();
          break;
        case 'ArrowLeft':
          e.preventDefault();
          onPlayheadChange(Math.max(0, playhead - 1));
          break;
        case 'ArrowRight':
          e.preventDefault();
          onPlayheadChange(Math.min(totalBeats - 1, playhead + 1));
          break;
        case 'g':
        case 'G': {
          e.preventDefault();
          const currentBeat = beats[playhead];
          if (currentBeat) {
            if (!currentBeat.frameUrl || currentBeat.frameStatus !== 'complete') {
              onGenerateFrame(currentBeat.id);
            } else if (!currentBeat.audioUrl || currentBeat.audioStatus !== 'complete') {
              onGenerateDialogue(currentBeat.id);
            } else {
              onGenerateVideo(currentBeat.id);
            }
          }
          break;
        }
      }
    };

    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [isPlaying, playhead, totalBeats, beats, onPlay, onPause, onPlayheadChange, onGenerateFrame, onGenerateDialogue, onGenerateVideo]);

  // Auto-scroll to keep playhead visible
  useEffect(() => {
    if (!containerRef.current) return;
    const el = containerRef.current;
    const viewLeft = el.scrollLeft;
    const viewRight = viewLeft + el.clientWidth;
    if (playheadX < viewLeft + 60) {
      el.scrollTo({ left: Math.max(0, playheadX - 80), behavior: 'smooth' });
    } else if (playheadX > viewRight - 60) {
      el.scrollTo({ left: playheadX - el.clientWidth + 80, behavior: 'smooth' });
    }
  }, [playheadX]);

  if (totalBeats === 0) {
    return (
      <div className="bg-[#0a0a0a] border-t border-[#1a1a1a] px-4 py-6 text-center text-zinc-500 text-sm">
        No beats loaded. Generate beats from the script to populate the timeline.
      </div>
    );
  }

  return (
    <div className="bg-[#0a0a0a] border-t border-[#1a1a1a] flex flex-col select-none">
      {/* ── Transport Controls + Time Bar ─────────────────────────────── */}
      <div className="flex items-center gap-2 px-3 py-1.5 border-b border-[#1a1a1a]">
        {/* Transport */}
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => onPlayheadChange(0)}
            className="p-1 rounded hover:bg-zinc-800 text-zinc-400 hover:text-zinc-200 transition-colors"
            title="Jump to start"
          >
            <SkipBack className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={isPlaying ? onPause : onPlay}
            className="p-1.5 rounded-full bg-green-500/20 hover:bg-green-500/30 text-green-400 transition-colors"
            title={isPlaying ? 'Pause (Space)' : 'Play (Space)'}
          >
            {isPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => onPlayheadChange(totalBeats - 1)}
            className="p-1 rounded hover:bg-zinc-800 text-zinc-400 hover:text-zinc-200 transition-colors"
            title="Jump to end"
          >
            <SkipForward className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Beat counter */}
        <span className="text-[10px] font-mono text-zinc-500 shrink-0 w-16 text-center">
          {playhead + 1} / {totalBeats}
        </span>

        {/* Time bar / scrubber */}
        <div className="flex-1 min-w-0 relative h-5 flex items-center">
          <div
            ref={timeBarRef}
            className="relative w-full h-1.5 bg-zinc-800 rounded-full cursor-pointer"
            onClick={handleTimeBarClick}
          >
            {/* Progress fill */}
            <div
              className="absolute top-0 left-0 h-full bg-green-500/40 rounded-full"
              style={{ width: `${((playhead + 1) / totalBeats) * 100}%` }}
            />
            {/* Scrubber handle */}
            <div
              data-scrubber-handle
              className="absolute top-1/2 -translate-y-1/2 w-3 h-3 rounded-full bg-green-500 shadow-md shadow-green-500/30 cursor-ew-resize hover:scale-125 transition-transform"
              style={{ left: `${((playhead + 0.5) / totalBeats) * 100}%`, transform: 'translate(-50%, -50%)' }}
              onPointerDown={handleScrubberPointerDown}
              onPointerMove={handleScrubberPointerMove}
              onPointerUp={handleScrubberPointerUp}
            />
          </div>
        </div>

        {/* Provider badges */}
        <div className="flex items-center gap-1.5 shrink-0">
          {videoProvider && <ProviderBadge provider={videoProvider} icon={<Film className="w-2.5 h-2.5" />} />}
        </div>
      </div>

      {/* ── Dual Track Area ──────────────────────────────────────────── */}
      <div ref={containerRef} className="overflow-x-auto overflow-y-hidden relative" style={{ scrollbarWidth: 'thin' }}>
        <div className="relative" style={{ width: totalTrackWidth, minWidth: '100%' }}>

          {/* ── Track 1: Frame Timeline ─────────────────────────────── */}
          <div className="border-b border-[#1a1a1a]">
            {/* Track header */}
            <div className="flex items-center gap-2 px-3 py-1">
              <Image className="w-3 h-3 text-zinc-500" />
              <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                Frames
              </span>
              {imageProvider && <ProviderBadge provider={imageProvider} />}
            </div>
            {/* Frame cards row */}
            <div
              className="flex items-center gap-1 pb-2"
              style={{ paddingLeft: TRACK_PADDING_X, paddingRight: TRACK_PADDING_X }}
            >
              {beats.map((beat, i) => (
                <FrameCard
                  key={beat.id}
                  beat={beat}
                  isSelected={i === playhead}
                  onClick={() => onPlayheadChange(i)}
                />
              ))}
            </div>
          </div>

          {/* ── Track 2: Dialogue Timeline ──────────────────────────── */}
          <div>
            {/* Track header */}
            <div className="flex items-center gap-2 px-3 py-1">
              <MessageSquare className="w-3 h-3 text-zinc-500" />
              <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                Dialogue
              </span>
              {audioProvider && <ProviderBadge provider={audioProvider} />}
            </div>
            {/* Dialogue cards row */}
            <div
              className="flex items-center gap-1 pb-2"
              style={{ paddingLeft: TRACK_PADDING_X, paddingRight: TRACK_PADDING_X }}
            >
              {beats.map((beat, i) => (
                <DialogueCard
                  key={beat.id}
                  beat={beat}
                  isSelected={i === playhead}
                  onClick={() => onPlayheadChange(i)}
                />
              ))}
            </div>
          </div>

          {/* ── Shared Playhead ─────────────────────────────────────── */}
          <div
            className="absolute top-0 bottom-0 z-30 pointer-events-none flex flex-col items-center"
            style={{ left: playheadX, transform: 'translateX(-50%)' }}
          >
            {/* Top triangle handle */}
            <div
              className="shrink-0 pointer-events-auto cursor-ew-resize hover:scale-110 transition-transform"
              style={{
                width: 14,
                height: 10,
                clipPath: 'polygon(0% 0%, 100% 0%, 50% 100%)',
                backgroundColor: '#22c55e',
              }}
              onPointerDown={handleScrubberPointerDown}
              onPointerMove={handleScrubberPointerMove}
              onPointerUp={handleScrubberPointerUp}
            />
            {/* Green vertical line */}
            <div className="w-px flex-1 bg-green-500/70" />
            {/* Bottom dot */}
            <div className="w-1.5 h-1.5 rounded-full bg-green-500 shrink-0" />
          </div>
        </div>
      </div>
    </div>
  );
}
