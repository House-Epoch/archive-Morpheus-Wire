"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import type { FormatConfig } from "@/lib/lucidboard-types";
import {
  X,
  Play,
  Pause,
  SkipForward,
  SkipBack,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";

interface PreviewPlayerProps {
  config: FormatConfig;
  onClose: () => void;
}

export function PreviewPlayer({ config, onClose }: PreviewPlayerProps) {
  const { lucidboardCards, setLucidboardSelectedId } = useAppStore();

  // Only show cards that have generated images
  const playableCards = lucidboardCards.filter((c) => c.imageUrl);

  const [currentIndex, setCurrentIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [intervalMs, setIntervalMs] = useState(3000);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const currentCard = playableCards[currentIndex];

  const goNext = useCallback(() => {
    setCurrentIndex((i) => (i < playableCards.length - 1 ? i + 1 : 0));
  }, [playableCards.length]);

  const goPrev = useCallback(() => {
    setCurrentIndex((i) => (i > 0 ? i - 1 : playableCards.length - 1));
  }, [playableCards.length]);

  // Auto-play timer
  useEffect(() => {
    if (isPlaying && playableCards.length > 1) {
      timerRef.current = setInterval(goNext, intervalMs);
      return () => {
        if (timerRef.current) clearInterval(timerRef.current);
      };
    }
  }, [isPlaying, intervalMs, goNext, playableCards.length]);

  // Sync selected card in main view
  useEffect(() => {
    if (currentCard) {
      setLucidboardSelectedId(currentCard.id);
    }
  }, [currentCard, setLucidboardSelectedId]);

  // Keyboard controls
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      } else if (e.key === "ArrowRight" || e.key === "ArrowDown") {
        e.preventDefault();
        goNext();
      } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
        e.preventDefault();
        goPrev();
      } else if (e.key === " ") {
        e.preventDefault();
        setIsPlaying((p) => !p);
      }
    };

    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [onClose, goNext, goPrev]);

  if (playableCards.length === 0) {
    return (
      <div className="fixed inset-0 z-50 bg-black/95 flex items-center justify-center">
        <div className="text-center text-white space-y-3">
          <p className="text-lg">No generated images to preview</p>
          <button onClick={onClose} className="px-4 py-2 bg-white/10 rounded-lg hover:bg-white/20 text-sm">
            Close
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="fixed inset-0 z-50 bg-black flex flex-col" onClick={(e) => {
      if (e.target === e.currentTarget) onClose();
    }}>
      {/* Top bar */}
      <div className="flex items-center justify-between px-4 py-2 bg-black/80">
        <div className="flex items-center gap-3">
          <span className="text-white/70 text-sm font-medium">
            {currentCard?.groupLabel}
          </span>
          <span className="text-white/40 text-xs">
            {currentCard?.label}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-white/50 text-xs">
            {currentIndex + 1} / {playableCards.length}
          </span>
          <button
            onClick={onClose}
            className="p-1.5 hover:bg-white/10 rounded transition-colors"
          >
            <X className="h-5 w-5 text-white/70" />
          </button>
        </div>
      </div>

      {/* Image area */}
      <div className="flex-1 flex items-center justify-center relative min-h-0 px-16">
        {/* Prev button */}
        <button
          onClick={goPrev}
          className="absolute left-2 top-1/2 -translate-y-1/2 p-2 bg-white/10 rounded-full hover:bg-white/20 transition-colors z-10"
        >
          <ChevronLeft className="h-6 w-6 text-white" />
        </button>

        {/* Image */}
        {currentCard?.imageUrl && (
          <img
            src={currentCard.imageUrl}
            alt={currentCard.label}
            loading="eager"
            className="max-w-full max-h-full object-contain"
            style={{ aspectRatio: '16 / 9' }}
          />
        )}

        {/* Next button */}
        <button
          onClick={goNext}
          className="absolute right-2 top-1/2 -translate-y-1/2 p-2 bg-white/10 rounded-full hover:bg-white/20 transition-colors z-10"
        >
          <ChevronRight className="h-6 w-6 text-white" />
        </button>
      </div>

      {/* Bottom controls */}
      <div className="flex items-center justify-center gap-4 px-4 py-3 bg-black/80">
        <button
          onClick={goPrev}
          className="p-2 hover:bg-white/10 rounded transition-colors"
        >
          <SkipBack className="h-4 w-4 text-white/70" />
        </button>

        <button
          onClick={() => setIsPlaying(!isPlaying)}
          className="p-3 bg-white/15 rounded-full hover:bg-white/25 transition-colors"
        >
          {isPlaying ? (
            <Pause className="h-5 w-5 text-white" />
          ) : (
            <Play className="h-5 w-5 text-white" />
          )}
        </button>

        <button
          onClick={goNext}
          className="p-2 hover:bg-white/10 rounded transition-colors"
        >
          <SkipForward className="h-4 w-4 text-white/70" />
        </button>

        {/* Speed control */}
        <div className="flex items-center gap-2 ml-6">
          <span className="text-white/40 text-xs">Speed:</span>
          {[1000, 2000, 3000, 5000].map((ms) => (
            <button
              key={ms}
              onClick={() => setIntervalMs(ms)}
              className={cn(
                "px-2 py-0.5 rounded text-xs transition-colors",
                intervalMs === ms
                  ? "bg-primary text-primary-foreground"
                  : "bg-white/10 text-white/50 hover:bg-white/20"
              )}
            >
              {ms / 1000}s
            </button>
          ))}
        </div>
      </div>

      {/* Bottom filmstrip scrubber */}
      <div className="px-4 pb-2 overflow-x-auto">
        <div className="flex gap-1 justify-center">
          {playableCards.map((card, i) => (
            <button
              key={card.id}
              onClick={() => setCurrentIndex(i)}
              className={cn(
                "w-12 h-8 rounded overflow-hidden border-2 transition-all flex-shrink-0",
                i === currentIndex
                  ? "border-primary ring-1 ring-primary/50"
                  : "border-transparent opacity-50 hover:opacity-80"
              )}
            >
              {card.imageUrl && (
                <img
                  src={card.imageUrl}
                  alt={card.label}
                  className="w-full h-full object-cover"
                />
              )}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
