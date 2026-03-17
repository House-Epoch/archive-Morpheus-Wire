import { useRef, useEffect, useCallback, useState } from 'react';
import { useLucidboard, cn } from '../../lib/lucidboard-store';
import { parseDurationSeconds } from './timeline-card';
import { Play, Pause, Square, Repeat, Repeat1, SkipBack, SkipForward } from 'lucide-react';

const SPEED_OPTIONS = [0.25, 0.5, 1, 1.5, 2, 4] as const;

/**
 * PlaybackControls — play/pause, stop, loop toggle, frame stepping, speed control.
 * Drives the playhead via requestAnimationFrame.
 * Ported from Project Greenlight — adapted to Lucid Lines store (useLucidboard).
 */
export function PlaybackControls({
  scrollRef: scrollRefProp,
}: {
  scrollRef?: React.RefObject<HTMLDivElement | null>;
} = {}) {
  const {
    lucidboardCards,
    lucidboardSelectedId,
    setLucidboardSelectedId,
    playheadPosition,
    setPlayheadPosition,
    isPlaying,
    setIsPlaying,
    playbackTimeSec,
    setPlaybackTimeSec,
    loopMode,
    cycleLoopMode,
    playbackSpeed,
    setPlaybackSpeed,
    timelineScrollRef,
    stateRef,
  } = useLucidboard();

  const scrollRef = scrollRefProp ?? timelineScrollRef;

  const rafRef = useRef<number>(0);
  const lastTsRef = useRef<number>(0);
  const [speedOpen, setSpeedOpen] = useState(false);

  // Compute total duration
  const totalDuration = lucidboardCards.reduce(
    (sum, c) => sum + parseDurationSeconds(c.duration),
    0
  );

  // Build frame boundary times
  const frameBoundaries = (() => {
    const result: { start: number; end: number; id: string }[] = [];
    let acc = 0;
    for (const card of lucidboardCards) {
      const dur = parseDurationSeconds(card.duration);
      result.push({ start: acc, end: acc + dur, id: card.id });
      acc += dur;
    }
    return result;
  })();

  // Stable action refs for use inside animation loop
  const setIsPlayingRef = useRef(setIsPlaying);
  setIsPlayingRef.current = setIsPlaying;
  const setPlaybackTimeSecRef = useRef(setPlaybackTimeSec);
  setPlaybackTimeSecRef.current = setPlaybackTimeSec;
  const setPlayheadPositionRef = useRef(setPlayheadPosition);
  setPlayheadPositionRef.current = setPlayheadPosition;
  const setLucidboardSelectedIdRef = useRef(setLucidboardSelectedId);
  setLucidboardSelectedIdRef.current = setLucidboardSelectedId;

  // Animation loop — reads from stateRef for non-stale values
  const tick = useCallback(
    (timestamp: number) => {
      const s = stateRef.current;
      if (!s.isPlaying) return;

      if (lastTsRef.current === 0) {
        lastTsRef.current = timestamp;
        rafRef.current = requestAnimationFrame(tick);
        return;
      }

      const rawDelta = (timestamp - lastTsRef.current) / 1000;
      const deltaSec = rawDelta * s.playbackSpeed;
      lastTsRef.current = timestamp;

      const cards = s.lucidboardCards;
      const total = cards.reduce((sum, c) => sum + parseDurationSeconds(c.duration), 0);
      if (total === 0) return;

      let nextTime = s.playbackTimeSec + deltaSec;
      const currentLoopMode = s.loopMode;

      if (currentLoopMode === 'clip') {
        let clipStart = 0;
        let clipEnd = total;
        for (const card of cards) {
          const dur = parseDurationSeconds(card.duration);
          if (card.id === s.lucidboardSelectedId) {
            clipEnd = clipStart + dur;
            break;
          }
          clipStart += dur;
        }
        if (nextTime >= clipEnd) {
          nextTime = clipStart + (nextTime - clipEnd) % (clipEnd - clipStart || 1);
        }
      } else if (currentLoopMode === 'all') {
        if (nextTime >= total) {
          nextTime = nextTime % total;
        }
      } else {
        if (nextTime >= total) {
          nextTime = total;
          setIsPlayingRef.current(false);
          setPlaybackTimeSecRef.current(total);
          setPlayheadPositionRef.current(1);
          const lastCard = cards[cards.length - 1];
          if (lastCard) setLucidboardSelectedIdRef.current(lastCard.id);
          return;
        }
      }

      const pos = Math.min(1, nextTime / total);
      setPlaybackTimeSecRef.current(nextTime);
      setPlayheadPositionRef.current(pos);

      // Select the card under the current time
      let acc = 0;
      for (const card of cards) {
        const dur = parseDurationSeconds(card.duration);
        if (nextTime < acc + dur) {
          if (card.id !== s.lucidboardSelectedId) {
            setLucidboardSelectedIdRef.current(card.id);
          }
          break;
        }
        acc += dur;
      }

      // Auto-scroll
      const el = scrollRef?.current;
      if (el) {
        const tw =
          cards.reduce(
            (sum, c) => sum + Math.max(100, Math.round(parseDurationSeconds(c.duration) * 50)),
            0
          ) +
          Math.max(0, cards.length) * 8;
        const pxPos = pos * tw;
        const scrollLeft = el.scrollLeft;
        const clientWidth = el.clientWidth;
        const margin = 60;
        if (pxPos < scrollLeft + margin) {
          el.scrollTo({ left: pxPos - margin, behavior: 'auto' });
        } else if (pxPos > scrollLeft + clientWidth - margin) {
          el.scrollTo({ left: pxPos - clientWidth + margin, behavior: 'auto' });
        }
      }

      rafRef.current = requestAnimationFrame(tick);
    },
    [scrollRef, stateRef]
  );

  useEffect(() => {
    if (isPlaying) {
      lastTsRef.current = 0;
      rafRef.current = requestAnimationFrame(tick);
    } else {
      if (rafRef.current) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = 0;
      }
    }
    return () => {
      if (rafRef.current) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = 0;
      }
    };
  }, [isPlaying, tick]);

  const handlePlayPause = useCallback(() => {
    if (isPlaying) {
      setIsPlaying(false);
    } else {
      if (totalDuration === 0) return;
      if (playbackTimeSec >= totalDuration) {
        setPlaybackTimeSec(0);
        setPlayheadPosition(0);
        if (lucidboardCards.length > 0) setLucidboardSelectedId(lucidboardCards[0].id);
      }
      setIsPlaying(true);
    }
  }, [
    isPlaying,
    totalDuration,
    playbackTimeSec,
    setIsPlaying,
    setPlaybackTimeSec,
    setPlayheadPosition,
    lucidboardCards,
    setLucidboardSelectedId,
  ]);

  const handleStop = useCallback(() => {
    setIsPlaying(false);
    setPlaybackTimeSec(0);
    setPlayheadPosition(0);
    if (lucidboardCards.length > 0) setLucidboardSelectedId(lucidboardCards[0].id);
  }, [setIsPlaying, setPlaybackTimeSec, setPlayheadPosition, lucidboardCards, setLucidboardSelectedId]);

  const handleStepBack = useCallback(() => {
    if (frameBoundaries.length === 0) return;
    setIsPlaying(false);
    const idx = frameBoundaries.findIndex(
      (f) => playbackTimeSec >= f.start && playbackTimeSec < f.end
    );
    const targetIdx = idx <= 0 ? 0 : idx - 1;
    const target = frameBoundaries[targetIdx];
    setPlaybackTimeSec(target.start);
    setPlayheadPosition(totalDuration > 0 ? target.start / totalDuration : 0);
    setLucidboardSelectedId(target.id);
  }, [frameBoundaries, playbackTimeSec, totalDuration, setIsPlaying, setPlaybackTimeSec, setPlayheadPosition, setLucidboardSelectedId]);

  const handleStepForward = useCallback(() => {
    if (frameBoundaries.length === 0) return;
    setIsPlaying(false);
    const idx = frameBoundaries.findIndex(
      (f) => playbackTimeSec >= f.start && playbackTimeSec < f.end
    );
    const targetIdx = idx < 0 ? 0 : Math.min(idx + 1, frameBoundaries.length - 1);
    const target = frameBoundaries[targetIdx];
    setPlaybackTimeSec(target.start);
    setPlayheadPosition(totalDuration > 0 ? target.start / totalDuration : 0);
    setLucidboardSelectedId(target.id);
  }, [frameBoundaries, playbackTimeSec, totalDuration, setIsPlaying, setPlaybackTimeSec, setPlayheadPosition, setLucidboardSelectedId]);

  // Sync playback time when user manually scrubs while paused
  useEffect(() => {
    if (!isPlaying && totalDuration > 0) {
      setPlaybackTimeSec(playheadPosition * totalDuration);
    }
  }, [playheadPosition, isPlaying, totalDuration, setPlaybackTimeSec]);

  const loopLabel =
    loopMode === 'none' ? 'No loop' : loopMode === 'clip' ? 'Loop clip' : 'Loop all';
  const speedLabel = playbackSpeed === 1 ? '1x' : `${playbackSpeed}x`;

  return (
    <div className="flex items-center gap-1 shrink-0">
      {/* Step back */}
      <button
        onClick={handleStepBack}
        className="flex items-center justify-center w-6 h-6 rounded bg-zinc-800 text-zinc-400 hover:bg-zinc-700 hover:text-white transition-colors"
        title="Previous beat"
      >
        <SkipBack className="h-3 w-3" />
      </button>

      {/* Play / Pause */}
      <button
        onClick={handlePlayPause}
        className={cn(
          'flex items-center justify-center w-6 h-6 rounded transition-colors',
          isPlaying
            ? 'bg-[#39FF14]/20 text-[#39FF14] hover:bg-[#39FF14]/30'
            : 'bg-zinc-800 text-zinc-300 hover:bg-zinc-700 hover:text-white'
        )}
        title={isPlaying ? 'Pause' : 'Play'}
      >
        {isPlaying ? (
          <Pause className="h-3.5 w-3.5" />
        ) : (
          <Play className="h-3.5 w-3.5 ml-0.5" />
        )}
      </button>

      {/* Step forward */}
      <button
        onClick={handleStepForward}
        className="flex items-center justify-center w-6 h-6 rounded bg-zinc-800 text-zinc-400 hover:bg-zinc-700 hover:text-white transition-colors"
        title="Next beat"
      >
        <SkipForward className="h-3 w-3" />
      </button>

      {/* Stop */}
      <button
        onClick={handleStop}
        className="flex items-center justify-center w-6 h-6 rounded bg-zinc-800 text-zinc-400 hover:bg-zinc-700 hover:text-white transition-colors"
        title="Stop (reset to start)"
      >
        <Square className="h-3 w-3" />
      </button>

      {/* Loop toggle */}
      <button
        onClick={cycleLoopMode}
        className={cn(
          'flex items-center justify-center w-6 h-6 rounded transition-colors',
          loopMode === 'none'
            ? 'bg-zinc-800 text-zinc-500 hover:bg-zinc-700 hover:text-zinc-300'
            : loopMode === 'clip'
            ? 'bg-[#39FF14]/15 text-[#39FF14] hover:bg-[#39FF14]/25'
            : 'bg-[#39FF14]/25 text-[#39FF14] hover:bg-[#39FF14]/35'
        )}
        title={loopLabel}
      >
        {loopMode === 'clip' ? (
          <Repeat1 className="h-3.5 w-3.5" />
        ) : (
          <Repeat className="h-3.5 w-3.5" />
        )}
      </button>

      {/* Speed selector */}
      <div className="relative">
        <button
          onClick={() => setSpeedOpen((o) => !o)}
          className={cn(
            'flex items-center justify-center px-1.5 h-5 rounded-full text-[10px] font-mono font-medium transition-colors',
            playbackSpeed !== 1
              ? 'bg-[#39FF14]/20 text-[#39FF14] hover:bg-[#39FF14]/30'
              : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700 hover:text-white'
          )}
          title="Playback speed"
        >
          {speedLabel}
        </button>
        {speedOpen && (
          <div className="absolute bottom-full mb-1 left-1/2 -translate-x-1/2 flex flex-col gap-0.5 bg-zinc-900 border border-zinc-700 rounded p-1 z-50 shadow-lg">
            {SPEED_OPTIONS.map((s) => (
              <button
                key={s}
                onClick={() => {
                  setPlaybackSpeed(s);
                  setSpeedOpen(false);
                }}
                className={cn(
                  'px-2 py-0.5 text-[10px] font-mono rounded transition-colors text-left',
                  playbackSpeed === s
                    ? 'bg-[#39FF14]/20 text-[#39FF14]'
                    : 'text-zinc-400 hover:bg-zinc-700 hover:text-white'
                )}
              >
                {s === 1 ? '1x' : `${s}x`}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Time display */}
      <span className="text-[10px] font-mono text-zinc-500 ml-1 tabular-nums min-w-[60px]">
        {formatTime(playbackTimeSec)} / {formatTime(totalDuration)}
      </span>
    </div>
  );
}

function formatTime(secs: number): string {
  const m = Math.floor(secs / 60);
  const s = Math.floor(secs % 60);
  const ms = Math.floor((secs % 1) * 10);
  return m > 0 ? `${m}:${s.toString().padStart(2, '0')}.${ms}` : `${s}.${ms}s`;
}
