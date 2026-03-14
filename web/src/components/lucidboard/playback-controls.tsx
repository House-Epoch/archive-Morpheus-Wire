"use client";

import { useRef, useEffect, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { parseDurationSeconds } from "./timeline-card";
import { cn } from "@/lib/utils";
import { Play, Pause, Square, Repeat, Repeat1 } from "lucide-react";

/**
 * PlaybackControls — play/pause, stop, and loop toggle for storyboard timeline.
 * Drives the playhead via requestAnimationFrame, auto-selects frames as the
 * playhead crosses their boundaries, and auto-scrolls to keep visible.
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
    timelineScrollRef,
  } = useAppStore();

  const scrollRef = scrollRefProp ?? timelineScrollRef;

  const rafRef = useRef<number>(0);
  const lastTsRef = useRef<number>(0);

  // Compute total duration
  const totalDuration = lucidboardCards.reduce(
    (sum, c) => sum + parseDurationSeconds(c.duration),
    0
  );

  // The animation loop
  const tick = useCallback(
    (timestamp: number) => {
      const state = useAppStore.getState();
      if (!state.isPlaying) return;

      if (lastTsRef.current === 0) {
        lastTsRef.current = timestamp;
        rafRef.current = requestAnimationFrame(tick);
        return;
      }

      const deltaSec = (timestamp - lastTsRef.current) / 1000;
      lastTsRef.current = timestamp;

      const cards = state.lucidboardCards;
      const total = cards.reduce((s, c) => s + parseDurationSeconds(c.duration), 0);
      if (total === 0) return;

      let nextTime = state.playbackTimeSec + deltaSec;
      const currentLoopMode = state.loopMode;

      if (currentLoopMode === "clip") {
        // Loop within the selected clip
        let clipStart = 0;
        let clipEnd = total;
        for (const card of cards) {
          const dur = parseDurationSeconds(card.duration);
          if (card.id === state.lucidboardSelectedId) {
            clipEnd = clipStart + dur;
            break;
          }
          clipStart += dur;
        }
        if (nextTime >= clipEnd) {
          nextTime = clipStart + (nextTime - clipEnd) % (clipEnd - clipStart || 1);
        }
      } else if (currentLoopMode === "all") {
        if (nextTime >= total) {
          nextTime = nextTime % total;
        }
      } else {
        // No loop — stop at end
        if (nextTime >= total) {
          nextTime = total;
          useAppStore.getState().setIsPlaying(false);
          useAppStore.getState().setPlaybackTimeSec(total);
          useAppStore.getState().setPlayheadPosition(1);
          // Select last card
          const lastCard = cards[cards.length - 1];
          if (lastCard) {
            useAppStore.getState().setLucidboardSelectedId(lastCard.id);
          }
          return;
        }
      }

      const pos = Math.min(1, nextTime / total);
      useAppStore.getState().setPlaybackTimeSec(nextTime);
      useAppStore.getState().setPlayheadPosition(pos);

      // Select the card under the current time (only if changed)
      let acc = 0;
      for (const card of cards) {
        const dur = parseDurationSeconds(card.duration);
        if (nextTime < acc + dur) {
          if (card.id !== state.lucidboardSelectedId) {
            useAppStore.getState().setLucidboardSelectedId(card.id);
          }
          break;
        }
        acc += dur;
      }

      // Auto-scroll
      const el = scrollRef?.current;
      if (el) {
        const tw = cards.reduce(
          (sum, c) =>
            sum + Math.max(100, Math.round(parseDurationSeconds(c.duration) * 50)),
          0
        ) + Math.max(0, cards.length) * 8;
        const pxPos = pos * tw;
        const scrollLeft = el.scrollLeft;
        const clientWidth = el.clientWidth;
        const margin = 60;
        if (pxPos < scrollLeft + margin) {
          el.scrollTo({ left: pxPos - margin, behavior: "auto" });
        } else if (pxPos > scrollLeft + clientWidth - margin) {
          el.scrollTo({ left: pxPos - clientWidth + margin, behavior: "auto" });
        }
      }

      rafRef.current = requestAnimationFrame(tick);
    },
    [scrollRef]
  );

  // Start/stop animation loop when isPlaying changes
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
      // If at the end, restart from beginning
      if (playbackTimeSec >= totalDuration) {
        setPlaybackTimeSec(0);
        setPlayheadPosition(0);
        if (lucidboardCards.length > 0) {
          setLucidboardSelectedId(lucidboardCards[0].id);
        }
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
    if (lucidboardCards.length > 0) {
      setLucidboardSelectedId(lucidboardCards[0].id);
    }
  }, [setIsPlaying, setPlaybackTimeSec, setPlayheadPosition, lucidboardCards, setLucidboardSelectedId]);

  // Sync playback time when user manually scrubs while paused
  useEffect(() => {
    if (!isPlaying && totalDuration > 0) {
      setPlaybackTimeSec(playheadPosition * totalDuration);
    }
  }, [playheadPosition, isPlaying, totalDuration, setPlaybackTimeSec]);

  const loopLabel =
    loopMode === "none" ? "No loop" : loopMode === "clip" ? "Loop clip" : "Loop all";

  return (
    <div className="flex items-center gap-1 shrink-0">
      {/* Play / Pause */}
      <button
        onClick={handlePlayPause}
        className={cn(
          "flex items-center justify-center w-6 h-6 rounded transition-colors",
          isPlaying
            ? "bg-[#39FF14]/20 text-[#39FF14] hover:bg-[#39FF14]/30"
            : "bg-zinc-800 text-zinc-300 hover:bg-zinc-700 hover:text-white"
        )}
        title={isPlaying ? "Pause" : "Play"}
      >
        {isPlaying ? (
          <Pause className="h-3.5 w-3.5" />
        ) : (
          <Play className="h-3.5 w-3.5 ml-0.5" />
        )}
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
          "flex items-center justify-center w-6 h-6 rounded transition-colors",
          loopMode === "none"
            ? "bg-zinc-800 text-zinc-500 hover:bg-zinc-700 hover:text-zinc-300"
            : loopMode === "clip"
            ? "bg-[#39FF14]/15 text-[#39FF14] hover:bg-[#39FF14]/25"
            : "bg-[#39FF14]/25 text-[#39FF14] hover:bg-[#39FF14]/35"
        )}
        title={loopLabel}
      >
        {loopMode === "clip" ? (
          <Repeat1 className="h-3.5 w-3.5" />
        ) : (
          <Repeat className="h-3.5 w-3.5" />
        )}
      </button>

      {/* Current time display */}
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
  return m > 0
    ? `${m}:${s.toString().padStart(2, "0")}.${ms}`
    : `${s}.${ms}s`;
}
