import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState } from 'react';

export interface DualClipSource {
  src: string;
  poster?: string | null;
  startTime?: number;
  endPadding?: number;
}

export interface DualClipPlayerHandle {
  play: () => void;
  pause: () => void;
  stop: () => void;
  seek: (time: number) => void;
  isPlaying: () => boolean;
  getActiveElement: () => HTMLVideoElement | null;
}

interface DualClipPlayerProps {
  current: DualClipSource | null;
  next?: DualClipSource | null;
  clipKey?: string | null;
  autoPlay?: boolean;
  controls?: boolean;
  className?: string;
  playerClassName?: string;
  onEnded?: () => void;
  onPlay?: () => void;
  onPause?: () => void;
  /** Active-slot media time, for transport clocks and scrubbers. */
  onTimeUpdate?: (currentTime: number, duration: number) => void;
  /** The browser refused autoplay without a gesture; the UI must show paused. */
  onAutoplayBlocked?: () => void;
}

interface PlayerSlot {
  src: string;
  poster: string | null;
  startTime: number;
  endPadding: number;
}

const EMPTY_SLOT: PlayerSlot = { src: '', poster: null, startTime: 0, endPadding: 0 };

function sameSlot(left: PlayerSlot, right: PlayerSlot): boolean {
  return (
    left.src === right.src
    && left.poster === right.poster
    && left.startTime === right.startTime
    && left.endPadding === right.endPadding
  );
}

function isExpectedPlaybackInterruption(error: unknown): boolean {
  return Boolean(error && typeof error === 'object' && 'name' in error && error.name === 'AbortError');
}

function isAutoplayPolicyBlock(error: unknown): boolean {
  return Boolean(error && typeof error === 'object' && 'name' in error && error.name === 'NotAllowedError');
}

function toSlot(source: DualClipSource | null | undefined): PlayerSlot {
  if (!source?.src) {
    return { ...EMPTY_SLOT };
  }
  return {
    src: source.src,
    poster: source.poster ?? null,
    startTime: Number.isFinite(source.startTime) ? Math.max(0, source.startTime ?? 0) : 0,
    endPadding: Number.isFinite(source.endPadding) ? Math.max(0, source.endPadding ?? 0) : 0,
  };
}

export const DualClipPlayer = forwardRef<DualClipPlayerHandle, DualClipPlayerProps>(function DualClipPlayer(
  {
    current,
    next,
    clipKey = null,
    autoPlay = false,
    controls = true,
    className,
    playerClassName,
    onEnded,
    onPlay,
    onPause,
    onTimeUpdate,
    onAutoplayBlocked,
  },
  ref,
) {
  const [activeSlot, setActiveSlot] = useState<0 | 1>(0);
  const [slots, setSlots] = useState<[PlayerSlot, PlayerSlot]>([{ ...EMPTY_SLOT }, { ...EMPTY_SLOT }]);
  const playerRefs = useRef<[HTMLVideoElement | null, HTMLVideoElement | null]>([null, null]);
  const slotsRef = useRef(slots);
  const activeSlotRef = useRef<0 | 1>(0);
  const prevCurrentSrcRef = useRef<string | null>(null);
  const prevClipKeyRef = useRef<string | null>(null);
  const pendingResumeRef = useRef(false);
  const continuePlaybackRef = useRef(false);
  const suppressPauseRef = useRef(false);
  const endingRef = useRef(false);
  const playRequestRef = useRef(0);
  const onTimeUpdateRef = useRef(onTimeUpdate);
  const onAutoplayBlockedRef = useRef(onAutoplayBlocked);
  useEffect(() => {
    onTimeUpdateRef.current = onTimeUpdate;
    onAutoplayBlockedRef.current = onAutoplayBlocked;
  });
  const inactiveSlot = activeSlot === 0 ? 1 : 0;
  const currentSrc = current?.src ?? '';
  const currentPoster = current?.poster ?? null;
  const currentStartTime = current?.startTime;
  const currentEndPadding = current?.endPadding;
  const queuedSrc = next?.src ?? '';
  const queuedPoster = next?.poster ?? null;
  const queuedStartTime = next?.startTime;
  const queuedEndPadding = next?.endPadding;
  const playbackIdentity = `${clipKey ?? ''}::${currentSrc}`;
  const currentSlotValue = useMemo(() => toSlot({
    src: currentSrc,
    poster: currentPoster,
    startTime: currentStartTime,
    endPadding: currentEndPadding,
  }), [currentEndPadding, currentPoster, currentSrc, currentStartTime]);
  const queuedSlotValue = useMemo(() => toSlot({
    src: queuedSrc,
    poster: queuedPoster,
    startTime: queuedStartTime,
    endPadding: queuedEndPadding,
  }), [queuedEndPadding, queuedPoster, queuedSrc, queuedStartTime]);

  useLayoutEffect(() => {
    slotsRef.current = slots;
    activeSlotRef.current = activeSlot;
  }, [activeSlot, slots]);

  const silenceSlot = useCallback((index: 0 | 1) => {
    const player = playerRefs.current[index];
    if (!player) {
      return;
    }
    player.muted = true;
    player.volume = 0;
    if (!player.paused) {
      suppressPauseRef.current = true;
      player.pause();
      suppressPauseRef.current = false;
    }
  }, []);

  const applyWindow = useCallback((player: HTMLVideoElement, slot: PlayerSlot) => {
    const duration = Number.isFinite(player.duration) && player.duration > 0 ? player.duration : null;
    const start = duration !== null
      ? Math.min(Math.max(0, slot.startTime), Math.max(0, duration - 0.05))
      : Math.max(0, slot.startTime);
    // A clip that reached its end (or its trimmed end) restarts from the
    // window start. A clip paused mid-way resumes where it stopped; only a
    // playhead sitting before the trim-in is pulled forward to it.
    const finished = player.ended
      || (duration !== null && player.currentTime >= duration - slot.endPadding - 0.05);
    if (finished || player.currentTime + 0.05 < start) {
      player.currentTime = start;
    }
  }, []);

  const playActive = useCallback(() => {
    const playRequest = ++playRequestRef.current;
    const slot = activeSlotRef.current;
    const player = playerRefs.current[slot];
    const source = slotsRef.current[slot];
    if (!player || !source.src) {
      return;
    }
    silenceSlot(slot === 0 ? 1 : 0);
    endingRef.current = false;
    player.muted = false;
    player.volume = 1;
    if (player.readyState === 0) {
      player.load();
    }
    applyWindow(player, source);
    void player.play().catch((error) => {
      if (playRequest !== playRequestRef.current || isExpectedPlaybackInterruption(error)) {
        return;
      }
      if (isAutoplayPolicyBlock(error)) {
        // The browser wants a gesture first. Report the paused state so the
        // glass play button is the truth instead of an error in the console.
        continuePlaybackRef.current = false;
        onAutoplayBlockedRef.current?.();
        return;
      }
      console.error('Failed to start clip playback:', error);
    });
  }, [applyWindow, silenceSlot]);

  const stopPlayback = useCallback(() => {
    playRequestRef.current += 1;
    continuePlaybackRef.current = false;
    pendingResumeRef.current = false;
    silenceSlot(0);
    silenceSlot(1);
  }, [silenceSlot]);

  const pausePlayback = useCallback(() => {
    const player = playerRefs.current[activeSlotRef.current];
    if (player && !player.paused) {
      player.pause();
    }
  }, []);

  const seekActive = useCallback((time: number) => {
    const player = playerRefs.current[activeSlotRef.current];
    if (!player || !Number.isFinite(time)) {
      return;
    }
    const duration = Number.isFinite(player.duration) && player.duration > 0 ? player.duration : null;
    player.currentTime = duration === null ? Math.max(0, time) : Math.max(0, Math.min(duration - 0.05, time));
  }, []);

  const isPlaying = useCallback(() => {
    const player = playerRefs.current[activeSlotRef.current];
    return Boolean(player && !player.paused && !player.ended);
  }, []);

  useImperativeHandle(ref, () => ({
    play: playActive,
    pause: pausePlayback,
    stop: stopPlayback,
    seek: seekActive,
    isPlaying,
    getActiveElement: () => playerRefs.current[activeSlotRef.current],
  }), [isPlaying, pausePlayback, playActive, seekActive, stopPlayback]);

  useEffect(() => () => {
    playRequestRef.current += 1;
  }, []);

  useLayoutEffect(() => {
    const previousSrc = prevCurrentSrcRef.current;
    const previousKey = prevClipKeyRef.current;
    prevCurrentSrcRef.current = currentSrc || null;
    prevClipKeyRef.current = clipKey;

    const previousActive = activeSlotRef.current;
    const previousInactive = previousActive === 0 ? 1 : 0;
    const identityChanged = previousKey !== clipKey || previousSrc !== currentSrc;
    if (identityChanged) {
      playRequestRef.current += 1;
    }
    const shouldSwap =
      identityChanged
      && Boolean(currentSrc)
      && Boolean(previousSrc)
      && currentSrc !== previousSrc
      && slotsRef.current[previousInactive].src === currentSrc
      && slotsRef.current[previousActive].src !== currentSrc;
    const nextActive = (shouldSwap ? previousInactive : previousActive) as 0 | 1;
    const nextInactive = nextActive === 0 ? 1 : 0;

    if (shouldSwap) {
      silenceSlot(previousActive);
      // The active buffer is deliberately synchronized before paint so a
      // preloaded clip never flashes or becomes briefly interactive.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setActiveSlot(nextActive);
    } else if (identityChanged && previousSrc && currentSrc === previousSrc) {
      const replay = playerRefs.current[previousActive];
      if (replay) {
        replay.currentTime = currentSlotValue.startTime;
      }
    }

    if (identityChanged && (autoPlay || continuePlaybackRef.current)) {
      pendingResumeRef.current = true;
    }

    // Slot state mirrors the two external media sources. Keeping this in the
    // layout effect is required for the swap and preload operations above to
    // commit as one visual update.
    setSlots((previous) => {
      if (sameSlot(previous[nextActive], currentSlotValue) && sameSlot(previous[nextInactive], queuedSlotValue)) {
        return previous;
      }
      const nextSlots: [PlayerSlot, PlayerSlot] = [...previous];
      nextSlots[nextActive] = currentSlotValue;
      nextSlots[nextInactive] = queuedSlotValue;
      return nextSlots;
    });
  }, [
    autoPlay,
    clipKey,
    currentSrc,
    currentSlotValue,
    queuedSlotValue,
    silenceSlot,
  ]);

  useEffect(() => {
    const queuedPlayer = playerRefs.current[inactiveSlot];
    const queuedSource = slots[inactiveSlot];
    silenceSlot(inactiveSlot);
    if (!queuedPlayer || !queuedSource.src) {
      return;
    }
    queuedPlayer.currentTime = queuedSource.startTime;
    queuedPlayer.load();
  }, [inactiveSlot, silenceSlot, slots]);

  useEffect(() => {
    // On a cold open the slot state lands one render after the source props,
    // so wait for the active slot to carry a source before spending the
    // pending resume; `slots` in the dependencies re-runs this once it does.
    if (!slotsRef.current[activeSlotRef.current].src) {
      return;
    }
    if (pendingResumeRef.current) {
      pendingResumeRef.current = false;
      if (autoPlay || continuePlaybackRef.current) {
        playActive();
      }
      return;
    }
    if (!autoPlay || !current?.src) {
      return;
    }
    const timeoutId = window.setTimeout(playActive, 40);
    return () => window.clearTimeout(timeoutId);
  }, [activeSlot, autoPlay, current?.src, playActive, playbackIdentity, slots]);

  const finishActiveClip = useCallback((slotIndex: number) => {
    if (slotIndex !== activeSlotRef.current || endingRef.current) {
      return;
    }
    endingRef.current = true;
    continuePlaybackRef.current = true;
    silenceSlot(slotIndex === 0 ? 1 : 0);
    onEnded?.();
  }, [onEnded, silenceSlot]);

  return (
    <div className={className}>
      {slots.map((slot, slotIndex) => {
        const isActiveSlot = slotIndex === activeSlot;
        return (
          <video
            key={`dual-clip-slot-${slotIndex}`}
            ref={(node) => {
              playerRefs.current[slotIndex] = node;
              if (node) {
                node.muted = !isActiveSlot;
                if (!isActiveSlot) {
                  node.volume = 0;
                }
              }
            }}
            className={`${playerClassName ?? ''} ${isActiveSlot ? 'is-active' : 'is-preloaded'}`.trim()}
            src={slot.src || undefined}
            poster={slot.poster || undefined}
            preload="auto"
            controls={isActiveSlot && controls}
            playsInline
            muted={!isActiveSlot}
            aria-hidden={!isActiveSlot}
            tabIndex={isActiveSlot ? 0 : -1}
            onPlay={() => {
              if (!isActiveSlot) {
                silenceSlot(slotIndex as 0 | 1);
                return;
              }
              continuePlaybackRef.current = true;
              endingRef.current = false;
              onPlay?.();
            }}
            onPause={() => {
              if (suppressPauseRef.current || !isActiveSlot) {
                return;
              }
              const player = playerRefs.current[slotIndex];
              if (player?.ended || endingRef.current) {
                return;
              }
              continuePlaybackRef.current = false;
              onPause?.();
            }}
            onTimeUpdate={() => {
              if (!isActiveSlot) {
                return;
              }
              const player = playerRefs.current[slotIndex];
              const windowed = slotsRef.current[slotIndex];
              if (!player) {
                return;
              }
              onTimeUpdateRef.current?.(player.currentTime, player.duration);
              if (windowed.endPadding <= 0 || !Number.isFinite(player.duration) || player.duration <= 0) {
                return;
              }
              if (player.currentTime >= player.duration - windowed.endPadding - 0.05) {
                suppressPauseRef.current = true;
                player.pause();
                suppressPauseRef.current = false;
                finishActiveClip(slotIndex);
              }
            }}
            onEnded={() => {
              if (isActiveSlot) {
                finishActiveClip(slotIndex);
              }
            }}
          />
        );
      })}
    </div>
  );
});
