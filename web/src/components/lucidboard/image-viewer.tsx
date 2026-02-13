"use client";

import { useState, useCallback, useRef, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import type { TimelineCard, GenerateFrameResponse } from "@/lib/lucidboard-types";
import { cn } from "@/lib/utils";
import { ImageIcon, Loader2, RefreshCw, AlertCircle, Sparkles } from "lucide-react";

interface ImageViewerProps {
  card: TimelineCard;
  projectId: string;
  runId: string;
}

export function ImageViewer({ card, projectId, runId }: ImageViewerProps) {
  const {
    lucidboardGenStatus,
    setCardGenStatus,
    updateCardImageUrl,
  } = useAppStore();

  const genStatus = lucidboardGenStatus[card.id];
  const isGenerating = genStatus?.state === "generating";
  const isError = genStatus?.state === "error";
  const [imgLoaded, setImgLoaded] = useState(false);
  const prevUrlRef = useRef(card.imageUrl);

  // Reset loaded state when URL changes (switching cards or new generation)
  useEffect(() => {
    if (prevUrlRef.current !== card.imageUrl) {
      prevUrlRef.current = card.imageUrl;
      setImgLoaded(false);
    }
  }, [card.imageUrl]);

  const handleImgLoad = useCallback(() => setImgLoaded(true), []);

  const handleGenerate = async () => {
    // Flush pending prompt edit
    const flushFn = (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
    if (typeof flushFn === "function") {
      (flushFn as () => void)();
    }

    // Small delay to let flush complete
    await new Promise((r) => setTimeout(r, 100));

    setCardGenStatus(card.id, { state: "generating" });

    try {
      const result = await fetchAPI<GenerateFrameResponse>(
        `/api/projects/${projectId}/produce/${runId}/generate`,
        {
          method: "POST",
          body: JSON.stringify({
            item_path: card.itemPath,
            model: "z_image_turbo",
          }),
        }
      );

      if (result.success && result.image_url) {
        // Preload image into browser cache before updating state.
        // This prevents the flash where spinner disappears but image
        // hasn't loaded yet — the swap is now atomic.
        await new Promise<void>((resolve) => {
          const img = new window.Image();
          img.onload = () => resolve();
          img.onerror = () => resolve(); // still swap on error — fallback to broken img
          img.src = result.image_url!;
        });
        updateCardImageUrl(card.id, result.image_url, result.model_used);
        setCardGenStatus(card.id, {
          state: "complete",
          generationTimeMs: result.generation_time_ms,
        });
      } else {
        setCardGenStatus(card.id, {
          state: "error",
          error: result.error || "Generation failed",
        });
      }
    } catch (err) {
      setCardGenStatus(card.id, {
        state: "error",
        error: err instanceof Error ? err.message : "Generation failed",
      });
    }
  };

  // State 1: No image, not generating — show Generate button
  if (!card.imageUrl && !isGenerating) {
    return (
      <div className="h-full flex items-center justify-center bg-secondary/20">
        <div className="text-center space-y-3">
          <ImageIcon className="h-10 w-10 text-muted-foreground/40 mx-auto" />
          <button
            onClick={handleGenerate}
            disabled={isGenerating}
            className="inline-flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
          >
            <Sparkles className="h-4 w-4" />
            Generate Image
          </button>
          {isError && genStatus?.error && (
            <p className="text-xs text-destructive max-w-[200px]">{genStatus.error}</p>
          )}
        </div>
      </div>
    );
  }

  // State 2: Generating — show spinner
  if (isGenerating) {
    return (
      <div className="h-full flex items-center justify-center bg-secondary/20">
        <div className="text-center space-y-3">
          <Loader2 className="h-8 w-8 animate-spin text-primary mx-auto" />
          <p className="text-sm text-muted-foreground">Generating image...</p>
        </div>
      </div>
    );
  }

  // State 3: Has image — show it with re-generate overlay on hover
  return (
    <div className="h-full relative group bg-black/20">
      {/* Subtle loading pulse until image bytes arrive */}
      {!imgLoaded && (
        <div className="absolute inset-0 flex items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-muted-foreground/40" />
        </div>
      )}
      <img
        src={card.imageUrl!}
        alt={card.label}
        onLoad={handleImgLoad}
        className={cn(
          "w-full h-full object-contain transition-opacity duration-200",
          imgLoaded ? "opacity-100" : "opacity-0"
        )}
      />

      {/* Hover overlay with re-generate */}
      <div className={cn(
        "absolute inset-0 bg-background/60 flex items-center justify-center",
        "opacity-0 group-hover:opacity-100 transition-opacity"
      )}>
        <button
          onClick={handleGenerate}
          disabled={isGenerating}
          className="inline-flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
        >
          <RefreshCw className="h-4 w-4" />
          Re-generate
        </button>
      </div>

      {/* Model + time info */}
      {card.modelUsed && (
        <div className="absolute bottom-2 left-2 bg-background/80 rounded px-2 py-1 text-[10px] text-muted-foreground">
          {card.modelUsed}
          {genStatus?.generationTimeMs && (
            <span className="ml-1">({(genStatus.generationTimeMs / 1000).toFixed(1)}s)</span>
          )}
        </div>
      )}

      {/* Error badge */}
      {isError && (
        <div className="absolute top-2 right-2 flex items-center gap-1 bg-destructive/90 text-destructive-foreground rounded px-2 py-1 text-[10px]">
          <AlertCircle className="h-3 w-3" />
          {genStatus?.error || "Error"}
        </div>
      )}
    </div>
  );
}
