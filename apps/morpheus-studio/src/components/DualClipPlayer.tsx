import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react';

export interface DualClipSource {
  src: string;
  poster?: string | null;
}

export interface DualClipPlayerHandle {
  play: () => void;
  getActiveElement: () => HTMLVideoElement | null;
}

interface DualClipPlayerProps {
  current: DualClipSource | null;
  next?: DualClipSource | null;
  autoPlay?: boolean;
  controls?: boolean;
  className?: string;
  playerClassName?: string;
  onEnded?: () => void;
  onPlay?: () => void;
  onPause?: () => void;
}

interface PlayerSlot {
  src: string;
  poster: string | null;
}

const EMPTY_SLOT: PlayerSlot = { src: '', poster: null };

function sameSlot(left: PlayerSlot, right: PlayerSlot): boolean {
  return left.src === right.src && left.poster === right.poster;
}

export const DualClipPlayer = forwardRef<DualClipPlayerHandle, DualClipPlayerProps>(function DualClipPlayer(
  {
    current,
    next,
    autoPlay = false,
    controls = true,
    className,
    playerClassName,
    onEnded,
    onPlay,
    onPause,
  },
  ref,
) {
  const [activeSlot, setActiveSlot] = useState<0 | 1>(0);
  const [slots, setSlots] = useState<[PlayerSlot, PlayerSlot]>([{ ...EMPTY_SLOT }, { ...EMPTY_SLOT }]);
  const playerRefs = useRef<[HTMLVideoElement | null, HTMLVideoElement | null]>([null, null]);
  const slotsRef = useRef(slots);
  const prevCurrentSrcRef = useRef<string | null>(null);
  const pendingPreloadSwapRef = useRef(false);
  const inactiveSlot = activeSlot === 0 ? 1 : 0;

  slotsRef.current = slots;

  const playActive = useCallback(() => {
    const player = playerRefs.current[activeSlot];
    if (!player || !slotsRef.current[activeSlot].src) {
      return;
    }
    if (player.readyState === 0) {
      player.load();
    }
    if (Number.isFinite(player.duration) && player.duration > 0 && player.currentTime >= player.duration - 0.05) {
      player.currentTime = 0;
    }
    void player.play().catch((error) => {
      console.error('Failed to start clip playback:', error);
    });
  }, [activeSlot]);

  useImperativeHandle(ref, () => ({
    play: playActive,
    getActiveElement: () => playerRefs.current[activeSlot],
  }), [activeSlot, playActive]);

  useLayoutEffect(() => {
    const currentSrc = current?.src ?? '';
    const previousSrc = prevCurrentSrcRef.current;
    prevCurrentSrcRef.current = currentSrc || null;
    if (!currentSrc || !previousSrc || currentSrc === previousSrc) {
      return;
    }
    setActiveSlot((previousActive) => {
      const previousInactive = previousActive === 0 ? 1 : 0;
      if (slotsRef.current[previousInactive].src === currentSrc && slotsRef.current[previousActive].src !== currentSrc) {
        pendingPreloadSwapRef.current = true;
        playerRefs.current[previousActive]?.pause();
        return previousInactive;
      }
      return previousActive;
    });
  }, [current?.src]);

  useLayoutEffect(() => {
    const currentSlot: PlayerSlot = current?.src
      ? { src: current.src, poster: current.poster ?? null }
      : { ...EMPTY_SLOT };
    const queuedSlot: PlayerSlot = next?.src
      ? { src: next.src, poster: next.poster ?? null }
      : { ...EMPTY_SLOT };

    setSlots((previous) => {
      const nextSlots: [PlayerSlot, PlayerSlot] = [...previous];
      if (sameSlot(previous[activeSlot], currentSlot) && sameSlot(previous[inactiveSlot], queuedSlot)) {
        return previous;
      }
      nextSlots[activeSlot] = currentSlot;
      nextSlots[inactiveSlot] = queuedSlot;
      return nextSlots;
    });
  }, [activeSlot, current?.poster, current?.src, inactiveSlot, next?.poster, next?.src]);

  useEffect(() => {
    const queuedPlayer = playerRefs.current[inactiveSlot];
    const queuedSource = slots[inactiveSlot];
    if (!queuedPlayer || !queuedSource.src) {
      return;
    }
    queuedPlayer.pause();
    queuedPlayer.currentTime = 0;
    queuedPlayer.load();
  }, [inactiveSlot, slots]);

  useEffect(() => {
    if (pendingPreloadSwapRef.current) {
      pendingPreloadSwapRef.current = false;
      playActive();
      return;
    }
    if (!autoPlay || !current?.src) {
      return;
    }
    const timeoutId = window.setTimeout(playActive, 40);
    return () => window.clearTimeout(timeoutId);
  }, [activeSlot, autoPlay, current?.src, playActive]);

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
            controls={isActiveSlot && controls}
            playsInline
            aria-hidden={!isActiveSlot}
            tabIndex={isActiveSlot ? 0 : -1}
            onPlay={() => {
              if (isActiveSlot) {
                onPlay?.();
              }
            }}
            onPause={() => {
              if (isActiveSlot) {
                onPause?.();
              }
            }}
            onEnded={() => {
              if (isActiveSlot) {
                onEnded?.();
              }
            }}
          />
        );
      })}
    </div>
  );
});
