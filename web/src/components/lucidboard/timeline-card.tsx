"use client";

import { useState, useRef, useEffect, memo } from "react";
import { useAppStore } from "@/lib/store";
import { cn, getThumbnailUrl } from "@/lib/utils";
import type { FormatConfig, TimelineCard } from "@/lib/lucidboard-types";
import { Loader2, AlertCircle, Camera } from "lucide-react";

interface TimelineCardItemProps {
  card: TimelineCard;
  config: FormatConfig;
}

export const TimelineCardItem = memo(function TimelineCardItem({ card, config }: TimelineCardItemProps) {
  const {
    lucidboardSelectedId,
    setLucidboardSelectedId,
    lucidboardGenStatus,
  } = useAppStore();

  const isSelected = lucidboardSelectedId === card.id;
  const genStatus = lucidboardGenStatus[card.id];
  const isGenerating = genStatus?.state === "generating";
  const isPrestaging = genStatus?.state === "prestaging";
  const isRefining = genStatus?.state === "refining";
  const isError = genStatus?.state === "error";
  const isWorking = isGenerating || isPrestaging || isRefining;
  const is16x9 = config.aspectRatio === "16:9";

  // Thumbnail pixel dimensions for proxy
  const thumbW = is16x9 ? 320 : 192; // 2x for retina
  const thumbH = is16x9 ? 180 : 256;
  const thumbSrc = card.imageUrl ? getThumbnailUrl(card.imageUrl, thumbW, thumbH) : null;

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
        (isPrestaging || isRefining)
          ? "border-yellow-500 ring-1 ring-yellow-500/30"
          : isSelected
            ? "border-primary ring-1 ring-primary/30"
            : "border-border/50",
      )}
    >
      {/* Content */}
      {thumbSrc ? (
        // Has image — show thumbnail with fade-in (proxy-resized)
        <img
          src={thumbSrc}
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

      {/* Generating / prestaging spinner overlay */}
      {isPrestaging && !card.imageUrl && (
        <div className="absolute inset-0 bg-yellow-500/10 flex items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-yellow-400" />
        </div>
      )}
      {isGenerating && (
        <div className="absolute inset-0 bg-background/60 flex items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-primary" />
        </div>
      )}
      {/* Refining badge overlay */}
      {isRefining && (
        <div className="absolute bottom-0 left-0 right-0 bg-yellow-500/80 px-1 py-0.5 text-center">
          <span className="text-[7px] font-medium text-black">REFINING</span>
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
});
