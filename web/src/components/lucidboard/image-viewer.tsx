"use client";

import { useState, useCallback, useRef, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import type { TimelineCard, FormatConfig, GenerateFrameResponse, DialoguePrompt, DialogueVoice } from "@/lib/lucidboard-types";
import { cn } from "@/lib/utils";
import { ImageIcon, Loader2, RefreshCw, AlertCircle, Sparkles, Film, Volume2, VolumeX, Download } from "lucide-react";
import { ExtendVideoModal } from "./extend-video-modal";
import { PlaybackControls } from "./playback-controls";
import { parseDurationSeconds } from "./timeline-card";

/**
 * Serialize dialoguePrompt into a concise direction string for video generation.
 * Includes speaker, on/off screen status, line, and voice description.
 */
export function buildDialogueDirection(dp: TimelineCard["dialoguePrompt"]): string {
  if (!dp || typeof dp === "string") return typeof dp === "string" ? dp : "";
  const prompt = dp as DialoguePrompt;
  const voices: DialogueVoice[] = Array.isArray(prompt.voices) && prompt.voices.length > 0
    ? prompt.voices
    : prompt.character && prompt.line
      ? [{ speaker: prompt.character, presence: "on_screen" as const, line: prompt.line, tagged: "", voice_description: "", psychology: "", voice_settings: {} }]
      : [];
  if (voices.length === 0) return "";
  return voices.map((v) => {
    const parts = [`${v.speaker} (${v.presence === "on_screen" ? "on screen" : "off screen"}): "${v.line}"`];
    if (v.voice_description) parts.push(`Voice: ${v.voice_description}`);
    return parts.join(" — ");
  }).join("; ");
}

interface ImageViewerProps {
  card: TimelineCard;
  projectId: string;
  runId: string;
  config: FormatConfig;
}

const ACTIVE_STYLE = { backgroundColor: "#39FF14" } as const;
const GREEN_BORDER_STYLE = { borderColor: "#39FF14", color: "#39FF14" } as const;
const GREEN_BG_STYLE = { backgroundColor: "#39FF14", color: "#000" } as const;

export function ImageViewer({ card, projectId, runId, config }: ImageViewerProps) {
  const {
    lucidboardGenStatus,
    setCardGenStatus,
    updateCardImageUrl,
    updateCardVideoUrl,
    addPipelineProcess,
    updatePipelineProcess,
    lucidboardVideoGenStatus,
    setCardVideoGenStatus,
    isPlaying,
    playbackTimeSec,
    lucidboardCards,
    updateCardField,
  } = useAppStore();

  const genStatus = lucidboardGenStatus[card.id];
  const isGenerating = genStatus?.state === "generating";
  const isError = genStatus?.state === "error";
  const isWorking = isGenerating;
  const isComic = config.format === "comic";
  const isVideo = config.format === "video";

  const hasVideo = !!card.videoUrl;
  const hasImage = !!card.imageUrl;
  const hasBoth = hasVideo && hasImage;

  // Default to video when videoUrl exists
  const [viewMode, setViewMode] = useState<"image" | "video">(hasVideo ? "video" : "image");
  const videoGenStatus = lucidboardVideoGenStatus[card.id];
  const isGeneratingVideo = videoGenStatus?.state === "generating";
  const [showExtendModal, setShowExtendModal] = useState(false);

  const [imgLoaded, setImgLoaded] = useState(false);
  const [isMuted, setIsMuted] = useState(true);
  const [volume, setVolume] = useState(0.7);
  const [showVolumeSlider, setShowVolumeSlider] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null);
  const prevUrlRef = useRef(card.imageUrl);

  // Reset loaded state when URL changes
  useEffect(() => {
    if (prevUrlRef.current !== card.imageUrl) {
      prevUrlRef.current = card.imageUrl;
      setImgLoaded(false);
    }
  }, [card.imageUrl]);

  // Auto-switch to video view when videoUrl appears
  useEffect(() => {
    if (card.videoUrl) setViewMode("video");
  }, [card.videoUrl]);

  // Sync volume/mute state to video element
  useEffect(() => {
    if (videoRef.current) {
      videoRef.current.muted = isMuted;
      videoRef.current.volume = volume;
    }
  }, [isMuted, volume]);

  // The trimmed duration and start offset for this card
  const trimmedDuration = parseDurationSeconds(card.duration);
  const trimIn = card.trimIn || 0; // seconds to skip from video start

  // Compute this frame's time window within the full timeline
  const frameTiming = useCallback(() => {
    let start = 0;
    for (const c of lucidboardCards) {
      const dur = parseDurationSeconds(c.duration);
      if (c.id === card.id) return { start, duration: dur };
      start += dur;
    }
    return { start: 0, duration: trimmedDuration };
  }, [lucidboardCards, card.id, trimmedDuration]);

  // Always enforce trim window — video plays from trimIn to trimIn+trimmedDuration
  useEffect(() => {
    const vid = videoRef.current;
    if (!vid) return;

    // Disable native loop — we handle looping manually to respect trim
    vid.loop = false;

    const trimEnd = trimIn + trimmedDuration;

    const onTimeUpdate = () => {
      // If before trim start, seek forward
      if (vid.currentTime < trimIn - 0.05) {
        vid.currentTime = trimIn;
        return;
      }
      // If past trim end, loop or pause
      if (vid.currentTime >= trimEnd) {
        if (isPlaying) {
          // During timeline playback, just pause — tick() advances to next frame
          vid.pause();
        } else {
          // During normal viewing, loop back to trim start
          vid.currentTime = trimIn;
          vid.play().catch(() => {});
        }
      }
    };

    vid.addEventListener("timeupdate", onTimeUpdate);
    return () => vid.removeEventListener("timeupdate", onTimeUpdate);
  }, [trimIn, trimmedDuration, isPlaying]);

  // Sync video position with timeline playhead during playback
  useEffect(() => {
    const vid = videoRef.current;
    if (!vid || !isPlaying) return;

    const { start, duration } = frameTiming();
    const frameElapsed = playbackTimeSec - start;
    // Map timeline elapsed → video time (offset by trimIn)
    const targetTime = trimIn + Math.max(0, Math.min(frameElapsed, duration));

    // Seek if drift > 0.3s to avoid jitter
    if (Math.abs(vid.currentTime - targetTime) > 0.3) {
      vid.currentTime = targetTime;
    }

    if (frameElapsed < duration && vid.paused) {
      vid.play().catch(() => {});
    }
  }, [isPlaying, playbackTimeSec, frameTiming, trimIn]);

  // Reset video to trim start when card changes
  const prevCardIdRef = useRef(card.id);
  useEffect(() => {
    if (prevCardIdRef.current !== card.id) {
      prevCardIdRef.current = card.id;
      const vid = videoRef.current;
      if (vid) {
        vid.currentTime = trimIn;
        if (!vid.paused) vid.play().catch(() => {});
      }
    }
  }, [card.id, trimIn]);

  // Detect video natural duration and store on the card
  useEffect(() => {
    const vid = videoRef.current;
    if (!vid) return;

    const onMetadata = () => {
      if (vid.duration && isFinite(vid.duration) && card.videoDurationSec == null) {
        updateCardField(card.id, "videoDurationSec", parseFloat(vid.duration.toFixed(2)));
      }
    };

    vid.addEventListener("loadedmetadata", onMetadata);
    // Handle already-loaded case
    if (vid.readyState >= 1 && vid.duration && isFinite(vid.duration)) {
      onMetadata();
    }

    return () => vid.removeEventListener("loadedmetadata", onMetadata);
  }, [card.id, card.videoUrl, card.videoDurationSec, updateCardField]);

  // Compute whether playback is in the overflow region (beyond actual video content)
  const frameTimingResult = frameTiming();
  const frameElapsed = playbackTimeSec - frameTimingResult.start;
  const availableVideoContent = card.videoDurationSec != null
    ? Math.max(0, card.videoDurationSec - trimIn)
    : Infinity;
  const inOverflowRegion = isPlaying && !!card.videoUrl && card.videoDurationSec != null
    && frameElapsed > availableVideoContent;

  const toggleMute = useCallback(() => {
    setIsMuted(prev => !prev);
  }, []);

  const handleVolumeChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const val = parseFloat(e.target.value);
    setVolume(val);
    if (val === 0) {
      setIsMuted(true);
    } else if (isMuted) {
      setIsMuted(false);
    }
  }, [isMuted]);

  const handleImgLoad = useCallback(() => setImgLoaded(true), []);

  const handleGenerate = useCallback(async () => {
    const flushFn = (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
    if (typeof flushFn === "function") (flushFn as () => void)();
    await new Promise((r) => setTimeout(r, 100));

    try {
      setCardGenStatus(card.id, { state: "generating" });
      const result = await fetchAPI<GenerateFrameResponse>(
        `/api/projects/${projectId}/produce/${runId}/generate`,
        {
          method: "POST",
          body: JSON.stringify({
            item_path: card.itemPath,
            model: "flux_2_pro",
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
  }, [card.id, card.itemPath, projectId, runId, isComic, setCardGenStatus, updateCardImageUrl]);

  const handleGenerateVideo = useCallback(async () => {
    if (!card.imageUrl) return;

    const processId = `video-gen-${card.id}-${Date.now()}`;
    const durationSecs = card.duration
      ? parseFloat(card.duration.match(/^(\d+(?:\.\d+)?)/)?.[1] || "4")
      : 4;

    addPipelineProcess({
      id: processId,
      name: `Video: ${card.label}`,
      status: "running",
      progress: 0,
      startTime: new Date(),
      totalItems: 1,
      completedItems: 0,
      currentStage: "Generating video",
      currentItem: `${durationSecs}s clip`,
    });

    try {
      setCardVideoGenStatus(card.id, { state: "generating" });

      const result = await fetchAPI<{ success: boolean; video_url?: string; error?: string; generation_time_ms?: number; model_used?: string }>(
        `/api/projects/${projectId}/produce/${runId}/generate-video`,
        {
          method: "POST",
          body: JSON.stringify({
            item_path: card.itemPath,
            image_context: card.imagePrompt,
            motion_direction: card.videoPrompt || "",
            audio_direction: card.soundPrompt || "",
            dialogue_direction: buildDialogueDirection(card.dialoguePrompt),
            source_frame: card.imageUrl,
            duration_seconds: durationSecs,
          }),
        }
      );

      if (result.success && result.video_url) {
        updateCardVideoUrl(card.id, result.video_url);
        setCardVideoGenStatus(card.id, {
          state: "complete",
          generationTimeMs: result.generation_time_ms || 0,
        });
        updatePipelineProcess(processId, {
          status: "complete",
          progress: 1,
          completedItems: 1,
          endTime: new Date(),
        });
      } else {
        setCardVideoGenStatus(card.id, {
          state: "error",
          error: result.error || "Video generation failed",
        });
        updatePipelineProcess(processId, {
          status: "error",
          progress: 1,
          endTime: new Date(),
          error: result.error || "Video generation failed",
        });
      }
    } catch (err) {
      const errorMsg = err instanceof Error ? err.message : "Video generation failed";
      console.error("Video generation failed:", err);
      setCardVideoGenStatus(card.id, {
        state: "error",
        error: errorMsg,
      });
      updatePipelineProcess(processId, {
        status: "error",
        progress: 1,
        endTime: new Date(),
        error: errorMsg,
      });
    }
  }, [card.id, card.imageUrl, card.itemPath, card.label, card.duration, card.imagePrompt, card.videoPrompt, card.soundPrompt, projectId, runId, addPipelineProcess, updatePipelineProcess, updateCardVideoUrl, setCardVideoGenStatus]);

  // Shared playback bar for all states
  const playbackBar = (
    <div className="absolute bottom-0 left-0 right-0 z-10 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur-sm" data-tutorial="playback-controls">
      <PlaybackControls />
    </div>
  );

  // ── Error: no image ──
  if (isError && !card.imageUrl) {
    return (
      <div className="h-full relative flex items-center justify-center bg-destructive/5 border-2 border-destructive/20">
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
        {playbackBar}
      </div>
    );
  }

  // ── No image, not working ──
  if (!card.imageUrl && !isWorking) {
    return (
      <div className="h-full relative flex items-center justify-center bg-secondary/20">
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
        {playbackBar}
      </div>
    );
  }



  // ── Generating ──
  if (isGenerating) {
    return (
      <div className="h-full relative flex items-center justify-center bg-secondary/20">
        <div className="text-center space-y-3">
          <Loader2 className="h-8 w-8 animate-spin text-primary mx-auto" />
          <p className="text-sm text-muted-foreground">Generating image...</p>
        </div>
        {playbackBar}
      </div>
    );
  }

  // ── Has image (and maybe video) ──
  const showingVideo = viewMode === "video" && hasVideo;

  return (
    <>
      <div className={cn(
        "h-full relative group bg-black/20",
      )}>
        {/* Image/Video toggle — only when both exist */}
        {hasBoth && (
          <div className="absolute top-2 left-2 z-20 flex rounded-full overflow-hidden border border-zinc-700 bg-zinc-900/80 backdrop-blur-sm">
            <button
              onClick={() => setViewMode("image")}
              className={cn(
                "flex items-center gap-1 px-2.5 py-1 text-[11px] font-medium transition-colors",
                viewMode === "image" ? "text-black" : "text-zinc-400 hover:text-white"
              )}
              style={viewMode === "image" ? ACTIVE_STYLE : undefined}
            >
              <ImageIcon className="h-3 w-3" />
              Image
            </button>
            <button
              onClick={() => setViewMode("video")}
              className={cn(
                "flex items-center gap-1 px-2.5 py-1 text-[11px] font-medium transition-colors",
                viewMode === "video" ? "text-black" : "text-zinc-400 hover:text-white"
              )}
              style={viewMode === "video" ? ACTIVE_STYLE : undefined}
            >
              <Film className="h-3 w-3" />
              Video
            </button>
          </div>
        )}

        {/* Media content */}
        {showingVideo ? (
          <div className="relative w-full h-full">
            <video
              ref={videoRef}
              key={card.videoUrl!}
              src={card.videoUrl!}
              poster={card.imageUrl || undefined}
              autoPlay
              loop
              muted={isMuted}
              controls
              className="w-full h-full object-contain"
              style={{ aspectRatio: '16 / 9' }}
            />
            {/* Black overlay when playback is past the video's actual content */}
            {inOverflowRegion && (
              <div className="absolute inset-0 bg-black z-[5] flex items-center justify-center">
                <p className="text-xs text-zinc-600 font-mono">Regenerate video to fill</p>
              </div>
            )}
            {/* Volume control */}
            <div
              className="absolute bottom-12 right-2 z-20 flex items-center gap-1"
              onMouseEnter={() => setShowVolumeSlider(true)}
              onMouseLeave={() => setShowVolumeSlider(false)}
            >
              {showVolumeSlider && (
                <div className="flex items-center bg-zinc-900/90 backdrop-blur-sm rounded-full px-2 py-1">
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step="0.05"
                    value={isMuted ? 0 : volume}
                    onChange={handleVolumeChange}
                    className="w-20 h-1 accent-[#39FF14] cursor-pointer"
                  />
                </div>
              )}
              <button
                onClick={toggleMute}
                className="flex items-center justify-center w-7 h-7 rounded-full bg-zinc-900/90 backdrop-blur-sm text-zinc-300 hover:text-white transition-colors"
                title={isMuted ? "Unmute" : "Mute"}
              >
                {isMuted ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>
        ) : (
          <>
            {!imgLoaded && (
              <div className="absolute inset-0 flex items-center justify-center">
                <Loader2 className="h-5 w-5 animate-spin text-muted-foreground/40" />
              </div>
            )}
            <img
              src={card.imageUrl!}
              alt={card.label}
              loading="lazy"
              onLoad={handleImgLoad}
              className={cn(
                "w-full h-full object-contain transition-opacity duration-200",
                imgLoaded ? "opacity-100" : "opacity-0"
              )}
              style={{ aspectRatio: '16 / 9' }}
            />
          </>
        )}

        {/* Hover overlay */}
        {!isWorking && (
          <div className={cn(
            "absolute inset-0 bg-background/60 flex flex-col items-center justify-center gap-2",
            "opacity-0 group-hover:opacity-100 transition-opacity",
            // Don't cover native video controls area
            showingVideo && "pb-10"
          )}>
            {showingVideo ? (
              <>
                <button
                  onClick={handleGenerateVideo}
                  disabled={isGeneratingVideo}
                  className="inline-flex items-center gap-2 px-4 py-2 bg-secondary text-secondary-foreground rounded-lg hover:bg-secondary/80 transition-colors text-sm font-medium"
                >
                  {isGeneratingVideo ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
                  {isGeneratingVideo ? "Regenerating..." : "Re-generate Video"}
                </button>
                <button
                  onClick={() => setShowExtendModal(true)}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors border"
                  style={GREEN_BORDER_STYLE}
                >
                  <Film className="h-4 w-4" />
                  Extend Video
                </button>
              </>
            ) : (
              <>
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
                    style={GREEN_BG_STYLE}
                  >
                    {isGeneratingVideo ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Film className="h-4 w-4" />
                    )}
                    {isGeneratingVideo ? "Generating..." : "Generate Video"}
                  </button>
                )}
              </>
            )}
          </div>
        )}

        {/* Playback controls bar — bottom of image viewer */}
        <div className="absolute bottom-0 left-0 right-0 z-10 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur-sm" data-tutorial="playback-controls">
          <PlaybackControls />
          <div className="flex-1" />
          {/* Download button */}
          <button
            onClick={async () => {
              const url = showingVideo ? card.videoUrl! : card.imageUrl!;
              const ext = showingVideo ? "mp4" : "png";
              try {
                const resp = await fetch(url);
                const blob = await resp.blob();
                const blobUrl = URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = blobUrl;
                a.download = `${card.label || "frame"}.${ext}`;
                a.click();
                URL.revokeObjectURL(blobUrl);
              } catch {
                const a = document.createElement("a");
                a.href = url;
                a.download = `${card.label || "frame"}.${ext}`;
                a.target = "_blank";
                a.click();
              }
            }}
            className="flex items-center justify-center w-6 h-6 rounded bg-zinc-800/80 text-zinc-400 hover:bg-zinc-700 hover:text-white transition-colors"
            title={`Download ${showingVideo ? "video" : "image"}`}
          >
            <Download className="h-3.5 w-3.5" />
          </button>
          {/* Model + time info */}
          {card.modelUsed && !showingVideo && (
            <span className="text-[10px] text-zinc-500 font-mono">
              {card.modelUsed}
              {genStatus?.generationTimeMs && (
                <span className="ml-1">({(genStatus.generationTimeMs / 1000).toFixed(1)}s)</span>
              )}
            </span>
          )}
        </div>

        {/* Error badge */}
        {isError && (
          <div className="absolute top-2 right-2 flex items-center gap-1 bg-destructive/90 text-destructive-foreground rounded px-2 py-1 text-[10px]">
            <AlertCircle className="h-3 w-3" />
            {genStatus?.error || "Error"}
          </div>
        )}
      </div>

      {showExtendModal && (
        <ExtendVideoModal
          card={card}
          projectId={projectId}
          runId={runId}
          onClose={() => setShowExtendModal(false)}
        />
      )}
    </>
  );
}
