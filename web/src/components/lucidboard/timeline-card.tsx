"use client";

import { useState, useRef, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import type { FormatConfig, TimelineCard } from "@/lib/lucidboard-types";
import { Loader2, AlertCircle, Camera } from "lucide-react";

interface TimelineCardItemProps {
  card: TimelineCard;
  config: FormatConfig;
}

export function TimelineCardItem({ card, config }: TimelineCardItemProps) {
  const {
    lucidboardSelectedId,
    setLucidboardSelectedId,
    lucidboardGenStatus,
  } = useAppStore();

  const isSelected = lucidboardSelectedId === card.id;
  const genStatus = lucidboardGenStatus[card.id];
  const isGenerating = genStatus?.state === "generating";
  const isError = genStatus?.state === "error";
  const is16x9 = config.aspectRatio === "16:9";

  const [thumbLoaded, setThumbLoaded] = useState(false);
  const prevUrlRef = useRef(card.imageUrl);

  useEffect(() => {
    if (prevUrlRef.current !== card.imageUrl) {
      prevUrlRef.current = card.imageUrl;
      setThumbLoaded(false);
    }
  }, [card.imageUrl]);

  return (
    <button
      onClick={() => setLucidboardSelectedId(card.id)}
      className={cn(
        "relative rounded-md overflow-hidden border-2 transition-all flex-shrink-0",
        "hover:border-primary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        is16x9 ? "w-[160px] h-[90px]" : "w-[96px] h-[128px]",
        isSelected
          ? "border-primary ring-1 ring-primary/30"
          : "border-border/50",
      )}
    >
      {/* Content */}
      {card.imageUrl ? (
        // Has image — show thumbnail with fade-in
        <img
          src={card.imageUrl}
          alt={card.label}
          onLoad={() => setThumbLoaded(true)}
          className={cn(
            "w-full h-full object-cover transition-opacity duration-150",
            thumbLoaded ? "opacity-100" : "opacity-0"
          )}
        />
      ) : (
        // No image — show prompt preview
        <div className="w-full h-full bg-secondary/50 p-1.5 flex flex-col">
          <span className="text-[9px] font-medium text-foreground/70 truncate">
            {card.label}
          </span>
          <p className="text-[8px] text-muted-foreground leading-tight line-clamp-3 mt-0.5 flex-1">
            {card.imagePrompt.slice(0, 120)}
          </p>
        </div>
      )}

      {/* Generating spinner overlay */}
      {isGenerating && (
        <div className="absolute inset-0 bg-background/60 flex items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-primary" />
        </div>
      )}

      {/* Error indicator */}
      {isError && (
        <div className="absolute top-1 right-1">
          <AlertCircle className="h-3.5 w-3.5 text-destructive" />
        </div>
      )}

      {/* Camera badge */}
      {card.camera && card.camera !== "MS" && (
        <div className="absolute bottom-0.5 left-0.5 flex items-center gap-0.5 bg-background/80 rounded px-1 py-0.5">
          <Camera className="h-2.5 w-2.5 text-muted-foreground" />
          <span className="text-[8px] text-muted-foreground font-mono">{card.camera}</span>
        </div>
      )}

      {/* Card number badge */}
      <div className="absolute top-0.5 left-0.5 bg-background/80 rounded px-1 py-0.5">
        <span className="text-[8px] font-mono text-muted-foreground">{card.label}</span>
      </div>
    </button>
  );
}
