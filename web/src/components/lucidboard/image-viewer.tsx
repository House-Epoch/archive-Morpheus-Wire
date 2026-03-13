"use client";

import { useState, useCallback, useRef, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import type { TimelineCard, FormatConfig, GenerateFrameResponse } from "@/lib/lucidboard-types";
import { cn } from "@/lib/utils";
import { ImageIcon, Loader2, RefreshCw, AlertCircle, Sparkles, Film } from "lucide-react";

interface ImageViewerProps {
  card: TimelineCard;
  projectId: string;
  runId: string;
  config: FormatConfig;
}

export function ImageViewer({ card, projectId, runId, config }: ImageViewerProps) {
  const {
    lucidboardGenStatus,
    setCardGenStatus,
    updateCardImageUrl,
    updateCardVideoUrl,
  } = useAppStore();

  const genStatus = lucidboardGenStatus[card.id];
  const isGenerating = genStatus?.state === "generating";
  const isPrestaging = genStatus?.state === "prestaging";
  const isRefining = genStatus?.state === "refining";
  const isError = genStatus?.state === "error";
  const isWorking = isGenerating || isPrestaging || isRefining;
  const isComic = config.format === "comic";
  const isVideo = config.format === "video";

  const [isGeneratingVideo, setIsGeneratingVideo] = useState(false);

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
    await new Promise((r) => setTimeout(r, 100));

    try {
      setCardGenStatus(card.id, { state: "generating" });

      const result = await fetchAPI<GenerateFrameResponse>(
        `/api/projects/${projectId}/produce/${runId}/generate`,
        {
          method: "POST",
          body: JSON.stringify({
            item_path: card.itemPath,
            model: "nano_banana",
            comic_prefix: isComic,
          }),
        }
      );

      if (result.success && result.image_url) {
        await new Promise<void>((resolve) => {
          const img = new window.Image();
          img.onload = () => resolve();
          img.onerror = () => resolve();
          img.src = result.image_url!;
        });
        updateCardImageUrl(card.id, result.image_url, result.model_used);
        setCardGenStatus(card.id, {
          state: "complete",
          generationTimeMs: result.generation_time_ms || 0,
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

  const handleGenerateVideo = async () => {
    if (!card.imageUrl) return;
    try {
      setIsGeneratingVideo(true);
      const durationSecs = card.duration
        ? parseFloat(card.duration.match(/^(\d+(?:\.\d+)?)/)?.[1] || "4")
        : 4;
      await fetchAPI(
        `/api/projects/${projectId}/produce/${runId}/generate-video`,
        {
          method: "POST",
          body: JSON.stringify({
            item_path: card.itemPath,
            image_context: card.imagePrompt,
            motion_direction: card.videoPrompt || "",
            audio_direction: card.soundPrompt || "",
            source_frame: card.imageUrl,
            duration_seconds: durationSecs,
          }),
        }
      );
      updateCardVideoUrl(card.id, card.imageUrl); // placeholder until API returns video_url
    } catch (err) {
      console.error("Video generation failed:", err);
    } finally {
      setIsGeneratingVideo(false);
    }
  };

  // State 1a: Error with no image — show error message and Retry button
  if (isError && !card.imageUrl) {
    return (
      <div className="h-full flex items-center justify-center bg-destructive/5 border-2 border-destructive/20">
        <div className="text-center space-y-3 px-4">
          <AlertCircle className="h-8 w-8 text-destructive mx-auto" />
          <p className="text-sm text-destructive max-w-[240px]">{genStatus?.error || "Generation failed"}</p>
          <button
            onClick={handleGenerate}
            className="inline-flex items-center gap-2 px-4 py-2 bg-destructive text-destructive-foreground rounded-lg hover:bg-destructive/90 transition-colors text-sm font-medium"
          >
            <RefreshCw className="h-4 w-4" />
            Retry
          </button>
        </div>
      </div>
    );
  }

  // State 1b: No image, not working — show Generate button
  if (!card.imageUrl && !isWorking) {
    return (
      <div className="h-full flex items-center justify-center bg-secondary/20">
        <div className="text-center space-y-3">
          <ImageIcon className="h-10 w-10 text-muted-foreground/40 mx-auto" />
          <button
            onClick={handleGenerate}
            disabled={isWorking}
            className="inline-flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
          >
            <Sparkles className="h-4 w-4" />
            Generate Image
          </button>
        </div>
      </div>
    );
  }

  // State 2: Prestaging — show spinner with yellow theme
  if (isPrestaging && !card.imageUrl) {
    return (
      <div className="h-full flex items-center justify-center bg-yellow-500/5 border-2 border-yellow-500/30">
        <div className="text-center space-y-3">
          <Loader2 className="h-8 w-8 animate-spin text-yellow-400 mx-auto" />
          <p className="text-sm text-yellow-300">Prestaging...</p>
        </div>
      </div>
    );
  }

  // State 3: Generating (fallback) — show spinner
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

  // State 4: Has image — show it (with yellow highlight if refining)
  return (
    <div className={cn(
      "h-full relative group bg-black/20",
      isRefining && "ring-2 ring-yellow-500/50 ring-inset",
    )}>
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

      {/* Refining overlay — yellow pulse banner */}
      {isRefining && (
        <div className="absolute top-0 left-0 right-0 bg-yellow-500/90 text-black px-3 py-1.5 flex items-center justify-center gap-2">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          <span className="text-xs font-medium">Refining with references...</span>
        </div>
      )}

      {/* Hover overlay with re-generate (only when not working) */}
      {!isWorking && (
        <div className={cn(
          "absolute inset-0 bg-background/60 flex flex-col items-center justify-center gap-2",
          "opacity-0 group-hover:opacity-100 transition-opacity"
        )}>
          <button
            onClick={handleGenerate}
            disabled={isWorking}
            className="inline-flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
          >
            <RefreshCw className="h-4 w-4" />
            Re-generate
          </button>
          {isVideo && (
            <button
              onClick={handleGenerateVideo}
              disabled={isGeneratingVideo}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors disabled:opacity-60"
              style={{ backgroundColor: "#39FF14", color: "#000" }}
            >
              {isGeneratingVideo ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Film className="h-4 w-4" />
              )}
              {isGeneratingVideo ? "Generating..." : "Generate Video"}
            </button>
          )}
        </div>
      )}

      {/* Model + time info */}
      {card.modelUsed && !isRefining && (
        <div className="absolute bottom-2 left-2 bg-background/80 rounded px-2 py-1 text-[10px] text-muted-foreground">
          {card.modelUsed}
          {genStatus?.generationTimeMs && (
            <span className="ml-1">({(genStatus.generationTimeMs / 1000).toFixed(1)}s)</span>
          )}
        </div>
      )}

      {/* Prestage badge when refining */}
      {isRefining && card.modelUsed && (
        <div className="absolute bottom-2 left-2 bg-yellow-500/20 border border-yellow-500/30 rounded px-2 py-1 text-[10px] text-yellow-300">
          prestage • z_image_turbo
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
