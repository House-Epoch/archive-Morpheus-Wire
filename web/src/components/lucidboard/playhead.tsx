"use client";

import { useRef, useCallback } from "react";
import { useAppStore } from "@/lib/store";

interface PlayheadProps {
  totalWidthPx: number;
  containerRef: React.RefObject<HTMLDivElement | null>;
}

export function Playhead({ totalWidthPx, containerRef }: PlayheadProps) {
  const { playheadPosition, setPlayheadPosition } = useAppStore();
  const isDragging = useRef(false);

  const posX = Math.round(playheadPosition * totalWidthPx);

  const updatePosition = useCallback(
    (clientX: number) => {
      if (!containerRef.current) return;
      const rect = containerRef.current.getBoundingClientRect();
      const scrollLeft = containerRef.current.scrollLeft;
      const x = clientX - rect.left + scrollLeft;
      const pos = Math.max(0, Math.min(1, x / totalWidthPx));
      setPlayheadPosition(pos);
    },
    [totalWidthPx, setPlayheadPosition, containerRef]
  );

  const handlePointerDown = useCallback(
    (e: React.PointerEvent) => {
      e.preventDefault();
      e.stopPropagation();
      isDragging.current = true;
      (e.target as HTMLElement).setPointerCapture(e.pointerId);
    },
    []
  );

  const handlePointerMove = useCallback(
    (e: React.PointerEvent) => {
      if (!isDragging.current) return;
      updatePosition(e.clientX);
    },
    [updatePosition]
  );

  const handlePointerUp = useCallback(() => {
    isDragging.current = false;
  }, []);

  return (
    <div
      className="absolute top-0 bottom-0 z-30 flex flex-col items-center pointer-events-none"
      style={{ left: posX, transform: "translateX(-50%)" }}
    >
      {/* Drag handle — inverted triangle */}
      <div
        className="w-4 h-3 flex-shrink-0 cursor-ew-resize pointer-events-auto hover:scale-110 transition-transform"
        style={{
          clipPath: "polygon(0% 0%, 100% 0%, 50% 100%)",
          backgroundColor: "#39FF14",
        }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
      />
      {/* Vertical line */}
      <div className="w-px flex-1 bg-[#39FF14]/70" />
    </div>
  );
}
