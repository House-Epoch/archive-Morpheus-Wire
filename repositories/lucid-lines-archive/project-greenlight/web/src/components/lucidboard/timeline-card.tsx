"use client";

import { useState, useRef, useEffect, memo, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { cn, getThumbnailUrl, fetchAPI } from "@/lib/utils";
import type { FormatConfig, TimelineCard } from "@/lib/lucidboard-types";
import { Loader2, AlertCircle, Trash2 } from "lucide-react";

export const PX_PER_SECOND = 50;
export const MIN_CLIP_WIDTH = 50;
export const CLIP_HEIGHT = 76;
const MIN_ACTIVE_PX = 1 * PX_PER_SECOND;   // 1s minimum
const MAX_ACTIVE_PX = 15 * PX_PER_SECOND;  // 15s maximum

export function parseDurationSeconds(duration?: string): number {
  if (!duration) return 4;
  const match = duration.match(/^(\d+(?:\.\d+)?)/);
  return match ? parseFloat(match[1]) : 4;
}

function TrimHandle({
  side,
  offsetPx,
  onDrag,
  onDragEnd,
}: {
  side: "left" | "right";
  offsetPx: number;
  onDrag: (deltaPx: number) => void;
  onDragEnd?: () => void;
}) {
  const startXRef = useRef<number | null>(null);

  const handlePointerDown = (e: React.PointerEvent) => {
    e.preventDefault();
    e.stopPropagation();
    startXRef.current = e.clientX;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: React.PointerEvent) => {
    if (startXRef.current === null) return;
    const delta = e.clientX - startXRef.current;
    startXRef.current = e.clientX;
    onDrag(delta);
  };

  const handlePointerUp = () => {
    if (startXRef.current !== null) {
      startXRef.current = null;
      onDragEnd?.();
    }
  };

  return (
    <div
      className="absolute top-0 bottom-0 w-3 cursor-ew-resize flex items-center justify-center z-20 group/handle"
      style={side === "left" ? { left: offsetPx - 6 } : { right: offsetPx - 6 }}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
    >
      <div className="w-1.5 h-9 bg-white/60 group-hover/handle:bg-[#39FF14] rounded-full transition-colors shadow-md" />
    </div>
  );
}

interface TimelineClipProps {
  card: TimelineCard;
  config: FormatConfig;
  projectId: string;
  runId: string;
  zoom?: number;
}

export const TimelineClip = memo(function TimelineClip({
  card,
  config,
  projectId,
  runId,
  zoom = 1,
}: TimelineClipProps) {
  const {
    lucidboardSelectedId,
    setLucidboardSelectedId,
    lucidboardGenStatus,
    lucidboardVideoGenStatus,
    deleteCardById,
    updateCardField,
  } = useAppStore();

  const isSelected = lucidboardSelectedId === card.id;
  const genStatus = lucidboardGenStatus[card.id];
  const isGenerating = genStatus?.state === "generating";
  const isError = genStatus?.state === "error";

  // Video generation status
  const videoGenStatus = lucidboardVideoGenStatus[card.id];
  const isGeneratingVideo = videoGenStatus?.state === "generating";
  const isVideoError = videoGenStatus?.state === "error";

  const isWorking = isGenerating || isGeneratingVideo;

  // Brief completion flash when image generation finishes (green)
  const [justCompleted, setJustCompleted] = useState(false);
  const prevGenStateRef = useRef(genStatus?.state);
  useEffect(() => {
    if (prevGenStateRef.current === "generating" && genStatus?.state === "complete") {
      setJustCompleted(true);
      const timer = setTimeout(() => setJustCompleted(false), 2000);
      return () => clearTimeout(timer);
    }
    prevGenStateRef.current = genStatus?.state;
  }, [genStatus?.state]);

  // Brief completion flash when video generation finishes (cyan)
  const [justCompletedVideo, setJustCompletedVideo] = useState(false);
  const prevVideoGenStateRef = useRef(videoGenStatus?.state);
  useEffect(() => {
    if (prevVideoGenStateRef.current === "generating" && videoGenStatus?.state === "complete") {
      setJustCompletedVideo(true);
      const timer = setTimeout(() => setJustCompletedVideo(false), 2000);
      return () => clearTimeout(timer);
    }
    prevVideoGenStateRef.current = videoGenStatus?.state;
  }, [videoGenStatus?.state]);

  const durationSecs = parseDurationSeconds(card.duration);
  const effectivePxPerSec = PX_PER_SECOND * zoom;
  const effectiveMinClip = MIN_CLIP_WIDTH * zoom;
  const fullWidth = Math.max(effectiveMinClip, Math.round(durationSecs * effectivePxPerSec));

  // Trim state (pixels trimmed from each edge)
  const [trimInPx, setTrimInPx] = useState(0);
  const [trimOutPx, setTrimOutPx] = useState(0);

  // Display width after trimming from the right edge
  const displayWidth = fullWidth - trimOutPx;
  const activeSecs = (fullWidth - trimInPx - trimOutPx) / effectivePxPerSec;

  // Commit trimmed duration + start offset to card + save to backend
  const commitTrim = useCallback(() => {
    const newDuration = `${activeSecs.toFixed(1)}s`;
    // Calculate how many seconds each handle trimmed
    const trimInSecs = trimInPx / effectivePxPerSec;
    const trimOutSecs = trimOutPx / effectivePxPerSec;
    // Accumulate with any existing trimIn offset
    const newTrimIn = (card.trimIn || 0) + trimInSecs;
    // Accumulate with any existing trimOut offset
    const newTrimOut = (card.trimOut || 0) + trimOutSecs;

    const durationChanged = newDuration !== card.duration;
    const trimInChanged = trimInSecs > 0.05; // threshold to avoid floating point noise
    const trimOutChanged = trimOutSecs > 0.05; // only track positive trims (not extensions)

    if (durationChanged || trimInChanged || trimOutChanged) {
      updateCardField(card.id, "duration", newDuration);
      if (trimInChanged) {
        updateCardField(card.id, "trimIn", parseFloat(newTrimIn.toFixed(2)));
      }
      if (trimOutChanged) {
        updateCardField(card.id, "trimOut", parseFloat(newTrimOut.toFixed(2)));
      }

      // Build updates for backend
      const updates: Record<string, unknown> = { duration: newDuration };
      if (trimInChanged) {
        updates.trim_in = parseFloat(newTrimIn.toFixed(2));
      }
      if (trimOutChanged) {
        updates.trim_out = parseFloat(newTrimOut.toFixed(2));
      }

      fetchAPI(
        `/api/projects/${projectId}/produce/${runId}/prompts/${card.itemPath}`,
        { method: "PUT", body: JSON.stringify({ updates }) }
      ).catch((err) => console.error("Failed to save trimmed duration:", err));

      // Reset trim pixels since duration is now the trimmed value
      setTrimInPx(0);
      setTrimOutPx(0);
    }
  }, [activeSecs, trimInPx, trimOutPx, effectivePxPerSec, card.trimIn, card.trimOut, card.duration, card.id, card.itemPath, projectId, runId, updateCardField]);

  const thumbSrc = card.imageUrl ? getThumbnailUrl(card.imageUrl, 320, 180) : null;
  const [thumbLoaded, setThumbLoaded] = useState(false);
  const [hovered, setHovered] = useState(false);

  const prevUrlRef = useRef(card.imageUrl);
  useEffect(() => {
    if (prevUrlRef.current !== card.imageUrl) {
      prevUrlRef.current = card.imageUrl;
      setThumbLoaded(false);
    }
  }, [card.imageUrl]);

  const handleLeftDrag = useCallback(
    (deltaPx: number) => {
      const minActivePx = 1 * effectivePxPerSec;
      setTrimInPx((prev) => {
        const next = prev + deltaPx;
        // Clamp: min 0 (can't go before start), max leaves at least 1s active
        const maxTrimIn = fullWidth - trimOutPx - minActivePx;
        return Math.max(0, Math.min(maxTrimIn, next));
      });
    },
    [fullWidth, trimOutPx, effectivePxPerSec]
  );

  const handleRightDrag = useCallback(
    (deltaPx: number) => {
      const minActivePx = 1 * effectivePxPerSec;
      setTrimOutPx((prev) => {
        const next = prev - deltaPx;
        const maxTrimOut = fullWidth - trimInPx - minActivePx;
        // Allow extension: negative trimOutPx extends the clip, capped at 15s total
        const maxExtensionPx = MAX_ACTIVE_PX * zoom;
        const minTrimOut = -(maxExtensionPx - fullWidth + trimInPx);
        return Math.max(minTrimOut, Math.min(maxTrimOut, next));
      });
    },
    [fullWidth, trimInPx, effectivePxPerSec, zoom]
  );

  const handleDelete = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      const result = await fetchAPI<{ success: boolean }>(
        `/api/projects/${projectId}/produce/${runId}/frames/${card.itemPath}`,
        { method: "DELETE" }
      );
      if (result.success) deleteCardById(card.id);
    } catch (err) {
      console.error("Failed to delete frame:", err);
    }
  };

  return (
    <div
      className="relative flex-shrink-0"
      style={{ width: displayWidth }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      {/* Main clip button */}
      <button
        onClick={() => setLucidboardSelectedId(card.id)}
        className={cn(
          "relative w-full overflow-hidden border-2 transition-all rounded-sm focus-visible:outline-none",
          "hover:border-primary/40",
          isSelected
            ? "border-[#39FF14] shadow-[0_0_10px_rgba(57,255,20,0.35)]"
            : isGeneratingVideo
            ? "border-[#06B6D4] animate-pulse shadow-[0_0_8px_rgba(6,182,212,0.3)]"
            : justCompletedVideo
            ? "border-[#06B6D4] shadow-[0_0_14px_rgba(6,182,212,0.5)] transition-shadow duration-500"
            : isGenerating
            ? "border-[#39FF14] animate-pulse shadow-[0_0_8px_rgba(57,255,20,0.25)]"
            : justCompleted
            ? "border-[#39FF14] shadow-[0_0_14px_rgba(57,255,20,0.5)] transition-shadow duration-500"
            : "border-zinc-700/60"
        )}
        style={{ height: CLIP_HEIGHT }}
      >
        {/* Thumbnail */}
        {thumbSrc ? (
          <img
            src={thumbSrc}
            alt={card.label}
            width={320}
            height={180}
            loading="lazy"
            decoding="async"
            onLoad={() => setThumbLoaded(true)}
            className={cn(
              "w-full h-full object-cover transition-opacity duration-150",
              thumbLoaded ? "opacity-100" : "opacity-0"
            )}
          />
        ) : (
          <div className="w-full h-full bg-zinc-900 flex flex-col p-1.5">
            <p className="text-[8px] text-zinc-500 leading-tight line-clamp-4 flex-1">
              {card.imagePrompt?.slice(0, 150) || "No prompt"}
            </p>
          </div>
        )}

        {/* Trim overlays — dark region showing trimmed area */}
        {trimInPx > 0 && (
          <div
            className="absolute top-0 left-0 bottom-0 bg-black/65 border-r border-yellow-500/50 pointer-events-none"
            style={{ width: trimInPx }}
          />
        )}
        {trimOutPx > 0 && (
          <div
            className="absolute top-0 right-0 bottom-0 bg-black/65 border-l border-yellow-500/50 pointer-events-none"
            style={{ width: trimOutPx }}
          />
        )}

        {/* Video overflow overlay — red region beyond actual video content */}
        {(() => {
          if (!card.videoUrl || card.videoDurationSec == null) return null;
          const effectiveTrimInSecs = (card.trimIn || 0) + trimInPx / effectivePxPerSec;
          const availableContentSecs = Math.max(0, card.videoDurationSec - effectiveTrimInSecs);
          const contentEndPx = trimInPx + availableContentSecs * effectivePxPerSec;
          const overflowWidth = displayWidth - contentEndPx;
          if (overflowWidth < 2) return null;
          return (
            <div
              className="absolute top-0 bottom-0 bg-red-500/20 border-l-2 border-red-500/50 pointer-events-none z-[5] flex items-center justify-center"
              style={{ left: contentEndPx, width: overflowWidth }}
            >
              {overflowWidth > 30 && (
                <span className="text-[7px] text-red-400/70 font-mono uppercase tracking-wider">empty</span>
              )}
            </div>
          );
        })()}

        {/* Generation status overlays */}
        {isGenerating && (
          <div className="absolute inset-0 bg-black/55 flex items-center justify-center pointer-events-none">
            <Loader2 className="h-4 w-4 animate-spin text-[#39FF14]" />
          </div>
        )}
        {isGeneratingVideo && (
          <div className="absolute inset-0 bg-black/45 flex items-center justify-center pointer-events-none">
            <Loader2 className="h-4 w-4 animate-spin text-[#06B6D4]" />
          </div>
        )}
        {isError && (
          <div className="absolute top-1 right-1 pointer-events-none">
            <AlertCircle className="h-3 w-3 text-red-400" />
          </div>
        )}
        {isVideoError && !isError && (
          <div className="absolute top-1 right-1 pointer-events-none">
            <AlertCircle className="h-3 w-3 text-red-400" />
          </div>
        )}

        {/* Frame label — hover tooltip above clip */}
        {hovered && card.label && (() => {
          const parts = card.label.split(' ');
          return (
            <div className="absolute -top-1 left-1/2 -translate-x-1/2 -translate-y-full pointer-events-none z-20">
              <div
                className="flex flex-col items-center"
                style={{ animation: 'tooltipIn 150ms ease-out' }}
              >
                <div className="bg-zinc-800/90 rounded-full px-1.5 py-1.5 flex flex-col items-center gap-0.5">
                  {parts.map((p, i) => (
                    <span key={i} className="text-[9px] font-mono text-white/80 leading-none">{p}</span>
                  ))}
                </div>
                <div className="w-0 h-0 border-l-[4px] border-l-transparent border-r-[4px] border-r-transparent border-t-[4px] border-t-zinc-800/90" />
              </div>
            </div>
          );
        })()}

        {/* Duration badge — bottom-right */}
        <div className="absolute bottom-1 right-1 bg-black/75 rounded px-1 py-0.5 pointer-events-none">
          <span className="text-[9px] font-mono text-white/50">{activeSecs.toFixed(1)}s</span>
        </div>

        {/* Delete — top-right on hover */}
        {hovered && !isWorking && (
          <button
            onClick={handleDelete}
            className="absolute top-1 right-1 p-0.5 bg-red-600/80 rounded hover:bg-red-600 transition-colors z-10"
            title="Delete frame"
          >
            <Trash2 className="h-2.5 w-2.5 text-white" />
          </button>
        )}
      </button>

      {/* Trim handles — appear on hover */}
      {hovered && !isWorking && (
        <>
          <TrimHandle side="left" offsetPx={trimInPx} onDrag={handleLeftDrag} onDragEnd={commitTrim} />
          <TrimHandle side="right" offsetPx={trimOutPx} onDrag={handleRightDrag} onDragEnd={commitTrim} />
        </>
      )}
    </div>
  );
}, (prev, next) => {
  // Re-render when card media or identity changes
  return (
    prev.card.id === next.card.id &&
    prev.card.imageUrl === next.card.imageUrl &&
    prev.card.videoUrl === next.card.videoUrl &&
    prev.card.label === next.card.label &&
    prev.card.imagePrompt === next.card.imagePrompt &&
    prev.card.duration === next.card.duration &&
    prev.card.trimIn === next.card.trimIn &&
    prev.card.trimOut === next.card.trimOut &&
    prev.card.videoDurationSec === next.card.videoDurationSec &&
    prev.config === next.config &&
    prev.projectId === next.projectId &&
    prev.runId === next.runId &&
    prev.zoom === next.zoom
  );
});
