"use client";

import { useRef, useCallback, useEffect } from "react";
import { useAppStore } from "@/lib/store";

interface PlayheadProps {
  totalWidthPx: number;
  containerRef: React.RefObject<HTMLDivElement | null>;
  onScrubToFrame?: (position: number) => void;
}

export function Playhead({ totalWidthPx, containerRef, onScrubToFrame }: PlayheadProps) {
  const { playheadPosition, setPlayheadPosition, isPlaying, setIsPlaying } = useAppStore();
  const isDragging = useRef(false);
  const lineRef = useRef<HTMLDivElement>(null);

  const posX = Math.round(playheadPosition * totalWidthPx);

  const updatePosition = useCallback(
    (clientX: number) => {
      if (!containerRef.current) return;
      // Pause playback when user scrubs
      if (useAppStore.getState().isPlaying) {
        useAppStore.getState().setIsPlaying(false);
      }
      const rect = containerRef.current.getBoundingClientRect();
      const scrollLeft = containerRef.current.scrollLeft;
      const x = clientX - rect.left + scrollLeft;
      const pos = Math.max(0, Math.min(1, x / totalWidthPx));
      setPlayheadPosition(pos);
      onScrubToFrame?.(pos);
    },
    [totalWidthPx, setPlayheadPosition, containerRef, onScrubToFrame]
  );

  // Pointer down on handle — start dragging
  const handlePointerDown = useCallback(
    (e: React.PointerEvent) => {
      e.preventDefault();
      e.stopPropagation();
      isDragging.current = true;
      (e.target as HTMLElement).setPointerCapture(e.pointerId);
      updatePosition(e.clientX);
    },
    [updatePosition]
  );

  const handlePointerMove = useCallback(
    (e: React.PointerEvent) => {
      if (!isDragging.current) return;
      updatePosition(e.clientX);
    },
    [updatePosition]
  );

  const handlePointerUp = useCallback(
    (e: React.PointerEvent) => {
      isDragging.current = false;
      (e.target as HTMLElement).releasePointerCapture(e.pointerId);
    },
    []
  );

  // Click anywhere on the timeline track to jump playhead
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const handleTrackClick = (e: MouseEvent) => {
      // Don't hijack clicks on clips or buttons
      const target = e.target as HTMLElement;
      if (target.closest("[data-timeline-clip]") || target.closest("button")) return;

      const rect = container.getBoundingClientRect();
      const scrollLeft = container.scrollLeft;
      const x = e.clientX - rect.left + scrollLeft;
      const pos = Math.max(0, Math.min(1, x / totalWidthPx));
      setPlayheadPosition(pos);
      onScrubToFrame?.(pos);
    };

    container.addEventListener("click", handleTrackClick);
    return () => container.removeEventListener("click", handleTrackClick);
  }, [containerRef, totalWidthPx, setPlayheadPosition, onScrubToFrame]);

  return (
    <div
      ref={lineRef}
      className="absolute top-0 bottom-0 z-30 flex flex-col items-center pointer-events-none"
      style={{ left: posX, transform: "translateX(-50%)" }}
    >
      {/* Drag handle — inverted triangle, wider hit area */}
      <div
        className="flex-shrink-0 cursor-ew-resize pointer-events-auto hover:scale-110 transition-transform"
        style={{
          width: 16,
          height: 12,
          clipPath: "polygon(0% 0%, 100% 0%, 50% 100%)",
          backgroundColor: "#39FF14",
        }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
      />
      {/* Vertical line */}
      <div className="w-px flex-1 bg-[#39FF14]/70" />
      {/* Bottom dot */}
      <div
        className="w-2 h-2 rounded-full flex-shrink-0"
        style={{ backgroundColor: "#39FF14" }}
      />
    </div>
  );
}
