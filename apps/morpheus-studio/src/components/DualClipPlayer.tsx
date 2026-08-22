import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react';

import {
  CLIP_HANDOFF_LEAD_SECONDS,
  nextPlaybackIndex,
  shouldHandoffToNextClip,
} from '../lib/videoPlayback';

export interface DualClipSource {
  id?: string;
  src: string;
  poster?: string | null;
}

export interface DualClipPlayerHandle {
  play: () => void;
  getActiveElement: () => HTMLVideoElement | null;
}

interface DualClipPlayerProps {
  sources: DualClipSource[];
  activeIndex: number;
  onActiveIndexChange?: (index: number) => void;
  autoPlay?: boolean;
  autoAdvance?: boolean;
  controls?: boolean;
  className?: string;
  playerClassName?: string;
  onPlay?: () => void;
  onPause?: () => void;
  onQueueEnded?: () => void;
}

interface PlayerSlot {
  src: string;
  poster: string | null;
}

const EMPTY_SLOT: PlayerSlot = { src: '', poster: null };
const HAVE_CURRENT_DATA = 2;

function toSlot(source: DualClipSource | null | undefined): PlayerSlot {
  return source?.src ? { src: source.src, poster: source.poster ?? null } : { ...EMPTY_SLOT };
}

function sameSlot(left: PlayerSlot, right: PlayerSlot): boolean {
  return left.src === right.src && left.poster === right.poster;
}

function slotsForIndex(sources: DualClipSource[], index: number, activeSlot: 0 | 1): [PlayerSlot, PlayerSlot] {
  const current = toSlot(sources[index]);
  const queued = toSlot(sources[index + 1]);
  return activeSlot === 0 ? [current, queued] : [queued, current];
}

export const DualClipPlayer = forwardRef<DualClipPlayerHandle, DualClipPlayerProps>(function DualClipPlayer(
  {
    sources,
    activeIndex,
    onActiveIndexChange,
    autoPlay = false,
    autoAdvance = true,
    controls = true,
    className,
    playerClassName,
    onPlay,
    onPause,
    onQueueEnded,
  },
  ref,
) {
  const [activeSlot, setActiveSlot] = useState<0 | 1>(0);
  const [slots, setSlots] = useState<[PlayerSlot, PlayerSlot]>(() => slotsForIndex(sources, activeIndex, 0));
  const playerRefs = useRef<[HTMLVideoElement | null, HTMLVideoElement | null]>([null, null]);
  const slotsRef = useRef(slots);
  const sourcesRef = useRef(sources);
  const activeSlotRef = useRef<0 | 1>(0);
  const indexRef = useRef(Math.max(0, activeIndex));
  const advancingRef = useRef(false);
  const playingRef = useRef(false);
  const primedSrcRef = useRef<string | null>(null);
  const onActiveIndexChangeRef = useRef(onActiveIndexChange);
  const onPlayRef = useRef(onPlay);
  const onPauseRef = useRef(onPause);
  const onQueueEndedRef = useRef(onQueueEnded);
  const inactiveSlot = activeSlot === 0 ? 1 : 0;

  slotsRef.current = slots;
  sourcesRef.current = sources;
  activeSlotRef.current = activeSlot;
  onActiveIndexChangeRef.current = onActiveIndexChange;
  onPlayRef.current = onPlay;
  onPauseRef.current = onPause;
  onQueueEndedRef.current = onQueueEnded;

  const assignSlots = useCallback((index: number, slot: 0 | 1) => {
    const nextSlots = slotsForIndex(sourcesRef.current, index, slot);
    setSlots((previous) => (
      sameSlot(previous[0], nextSlots[0]) && sameSlot(previous[1], nextSlots[1])
        ? previous
        : nextSlots
    ));
  }, []);

  const playSlot = useCallback((slot: 0 | 1) => {
    const player = playerRefs.current[slot];
    if (!player || !slotsRef.current[slot].src) {
      return;
    }
    player.muted = false;
    if (player.readyState === 0) {
      player.load();
    }
    if (Number.isFinite(player.duration) && player.duration > 0 && player.currentTime >= player.duration - 0.05) {
      player.currentTime = 0;
    }
    void player.play().catch((error) => {
      console.error('Failed to start clip playback:', error);
    });
  }, []);

  const playActive = useCallback(() => {
    playingRef.current = true;
    playSlot(activeSlotRef.current);
  }, [playSlot]);

  useImperativeHandle(ref, () => ({
    play: playActive,
    getActiveElement: () => playerRefs.current[activeSlotRef.current],
  }), [playActive]);

  const handoffToNext = useCallback(() => {
    if (!autoAdvance || advancingRef.current) {
      return false;
    }
    const nextIndex = nextPlaybackIndex(indexRef.current, sourcesRef.current.length);
    if (nextIndex === null) {
      return false;
    }
    const currentSlot = activeSlotRef.current;
    const nextSlot = currentSlot === 0 ? 1 : 0;
    const nextPlayer = playerRefs.current[nextSlot];
    if (!nextPlayer || !slotsRef.current[nextSlot].src) {
      return false;
    }

    advancingRef.current = true;
    playingRef.current = true;
    nextPlayer.muted = false;
    if (nextPlayer.readyState < HAVE_CURRENT_DATA) {
      nextPlayer.load();
    }
    if (nextPlayer.currentTime > 0.05) {
      nextPlayer.currentTime = 0;
    }
    void nextPlayer.play().catch((error) => {
      console.error('Failed to start next clip:', error);
    });

    indexRef.current = nextIndex;
    setActiveSlot(nextSlot);
    assignSlots(nextIndex, nextSlot);
    onActiveIndexChangeRef.current?.(nextIndex);

    const outgoing = playerRefs.current[currentSlot];
    window.requestAnimationFrame(() => {
      outgoing?.pause();
      if (outgoing && Number.isFinite(outgoing.currentTime)) {
        outgoing.currentTime = 0;
      }
      advancingRef.current = false;
    });
    return true;
  }, [assignSlots, autoAdvance]);

  useLayoutEffect(() => {
    if (advancingRef.current) {
      return;
    }
    const nextIndex = Math.max(0, Math.min(activeIndex, Math.max(sources.length - 1, 0)));
    if (nextIndex === indexRef.current) {
      assignSlots(nextIndex, activeSlotRef.current);
      return;
    }
    indexRef.current = nextIndex;
    assignSlots(nextIndex, activeSlotRef.current);
    if (playingRef.current || autoPlay) {
      playSlot(activeSlotRef.current);
    }
  }, [activeIndex, assignSlots, autoPlay, playSlot, sources]);

  useEffect(() => {
    const queuedPlayer = playerRefs.current[inactiveSlot];
    const queuedSource = slots[inactiveSlot];
    if (!queuedPlayer || !queuedSource.src) {
      primedSrcRef.current = null;
      return;
    }
    if (queuedPlayer.getAttribute('src') !== queuedSource.src && queuedPlayer.currentSrc !== queuedSource.src) {
      queuedPlayer.load();
    }
    const prime = () => {
      if (primedSrcRef.current === queuedSource.src || queuedPlayer.readyState < HAVE_CURRENT_DATA) {
        return;
      }
      primedSrcRef.current = queuedSource.src;
      queuedPlayer.muted = true;
      queuedPlayer.currentTime = 0;
      void queuedPlayer.play().then(() => {
        if (activeSlotRef.current === inactiveSlot) {
          queuedPlayer.muted = false;
          return;
        }
        queuedPlayer.pause();
        queuedPlayer.currentTime = 0;
        queuedPlayer.muted = false;
      }).catch(() => {
        queuedPlayer.muted = false;
      });
    };
    queuedPlayer.addEventListener('canplay', prime);
    queuedPlayer.addEventListener('canplaythrough', prime);
    if (queuedPlayer.readyState >= HAVE_CURRENT_DATA) {
      prime();
    }
    return () => {
      queuedPlayer.removeEventListener('canplay', prime);
      queuedPlayer.removeEventListener('canplaythrough', prime);
    };
  }, [inactiveSlot, slots]);

  const activeSource = slots[activeSlot].src;
  useEffect(() => {
    if (!autoPlay || !activeSource) {
      return;
    }
    const timeoutId = window.setTimeout(playActive, 20);
    return () => window.clearTimeout(timeoutId);
  }, [activeSource, autoPlay, playActive]);

  useEffect(() => {
    const player = playerRefs.current[activeSlot];
    if (!player || !autoAdvance) {
      return;
    }
    const watch = () => {
      if (player !== playerRefs.current[activeSlotRef.current]) {
        return;
      }
      if (shouldHandoffToNextClip(player.currentTime, player.duration, CLIP_HANDOFF_LEAD_SECONDS)) {
        if (!handoffToNext()) {
          return;
        }
      }
    };
    const onTimeUpdate = () => watch();
    const onEnded = () => {
      if (player !== playerRefs.current[activeSlotRef.current]) {
        return;
      }
      if (!handoffToNext()) {
        playingRef.current = false;
        onQueueEndedRef.current?.();
      }
    };
    player.addEventListener('timeupdate', onTimeUpdate);
    player.addEventListener('ended', onEnded);
    const videoWithFrameCallback = player as HTMLVideoElement & {
      requestVideoFrameCallback?: (callback: (now: number, metadata: { mediaTime: number }) => void) => number;
      cancelVideoFrameCallback?: (handle: number) => void;
    };
    let frameHandle: number | null = null;
    const onFrame = (_now: number, metadata: { mediaTime: number }) => {
      if (shouldHandoffToNextClip(metadata.mediaTime, player.duration, CLIP_HANDOFF_LEAD_SECONDS)) {
        handoffToNext();
        return;
      }
      frameHandle = videoWithFrameCallback.requestVideoFrameCallback?.(onFrame) ?? null;
    };
    frameHandle = videoWithFrameCallback.requestVideoFrameCallback?.(onFrame) ?? null;
    return () => {
      player.removeEventListener('timeupdate', onTimeUpdate);
      player.removeEventListener('ended', onEnded);
      if (frameHandle !== null) {
        videoWithFrameCallback.cancelVideoFrameCallback?.(frameHandle);
      }
    };
  }, [activeSlot, autoAdvance, handoffToNext, slots]);

  return (
    <div className={className}>
      {slots.map((slot, slotIndex) => {
        const isActiveSlot = slotIndex === activeSlot;
        return (
          <video
            key={`dual-clip-slot-${slotIndex}`}
            ref={(node) => {
              playerRefs.current[slotIndex] = node;
            }}
            className={`${playerClassName ?? ''} ${isActiveSlot ? 'is-active' : 'is-preloaded'}`.trim()}
            src={slot.src || undefined}
            poster={slot.poster || undefined}
            preload="auto"
            controls={controls}
            playsInline
            aria-hidden={!isActiveSlot}
            tabIndex={isActiveSlot ? 0 : -1}
            onPlay={() => {
              if (slotIndex === activeSlotRef.current) {
                playingRef.current = true;
                onPlayRef.current?.();
              }
            }}
            onPause={() => {
              if (slotIndex !== activeSlotRef.current || advancingRef.current) {
                return;
              }
              const player = playerRefs.current[slotIndex];
              if (player?.ended) {
                return;
              }
              playingRef.current = false;
              onPauseRef.current?.();
            }}
          />
        );
      })}
    </div>
  );
});
