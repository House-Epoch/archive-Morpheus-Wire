"use client";

import { useState, useRef, useEffect } from "react";
import { fetchAPI } from "@/lib/utils";
import { useAppStore } from "@/lib/store";
import type { TimelineCard } from "@/lib/lucidboard-types";
import { X, Film, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

interface ExtendVideoModalProps {
  card: TimelineCard;
  projectId: string;
  runId: string;
  onClose: () => void;
}

const DURATION_OPTIONS = [3, 5, 7, 10] as const;

export function ExtendVideoModal({ card, projectId, runId, onClose }: ExtendVideoModalProps) {
  const { updateCardVideoUrl, addPipelineProcess, updatePipelineProcess } = useAppStore();
  const [direction, setDirection] = useState("");
  const [durationSecs, setDurationSecs] = useState<number>(5);
  const [isExtending, setIsExtending] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const buildExtensionPrompt = () => {
    const imageContext = card.imagePrompt?.slice(0, 200) || "";
    const videoContext = card.videoPrompt || "";
    const parts = [
      videoContext && `Continuing from the previous shot: ${videoContext}.`,
      direction && `${direction}.`,
      imageContext && `Maintain visual continuity with the established scene: ${imageContext}`,
    ].filter(Boolean);
    return parts.join(" ");
  };

  const handleExtend = async () => {
    if (!card.imageUrl) return;

    const processId = `video-extend-${card.id}-${Date.now()}`;
    addPipelineProcess({
      id: processId,
      name: `Extend: ${card.label}`,
      status: "running",
      progress: 0,
      startTime: new Date(),
      totalItems: 1,
      completedItems: 0,
      currentStage: "Extending video",
      currentItem: `+${durationSecs}s`,
    });

    setIsExtending(true);
    try {
      const extensionPrompt = buildExtensionPrompt();
      const result = await fetchAPI<{ success: boolean; video_url?: string; error?: string }>(
        `/api/projects/${projectId}/produce/${runId}/generate-video`,
        {
          method: "POST",
          body: JSON.stringify({
            item_path: card.itemPath,
            image_context: card.imagePrompt,
            motion_direction: extensionPrompt,
            audio_direction: card.soundPrompt || "",
            source_frame: card.imageUrl,
            duration_seconds: durationSecs,
          }),
        }
      );

      if (result.success && result.video_url) {
        updateCardVideoUrl(card.id, result.video_url);
        updatePipelineProcess(processId, {
          status: "complete",
          progress: 1,
          completedItems: 1,
          endTime: new Date(),
        });
      } else {
        updatePipelineProcess(processId, {
          status: "error",
          progress: 1,
          endTime: new Date(),
          error: result.error || "Video extension failed",
        });
      }
      onClose();
    } catch (err) {
      const errorMsg = err instanceof Error ? err.message : "Video extension failed";
      console.error("Extend video failed:", err);
      updatePipelineProcess(processId, {
        status: "error",
        progress: 1,
        endTime: new Date(),
        error: errorMsg,
      });
    } finally {
      setIsExtending(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70"
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="relative w-full max-w-lg bg-zinc-900 border border-zinc-700 rounded-xl shadow-2xl p-6 space-y-5">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Film className="h-4 w-4" style={{ color: "#39FF14" }} />
            <h2 className="text-sm font-semibold text-white">Extend Video</h2>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded hover:bg-zinc-800 text-zinc-400 hover:text-white transition-colors"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Context summary */}
        <div className="rounded-lg bg-zinc-800 border border-zinc-700 p-3 space-y-1.5 text-xs text-zinc-400">
          <p className="font-medium text-zinc-300 text-[11px] uppercase tracking-wider mb-1">Current frame context</p>
          {card.videoPrompt && (
            <p><span className="text-zinc-500">Motion:</span> {card.videoPrompt.slice(0, 120)}{card.videoPrompt.length > 120 ? "…" : ""}</p>
          )}
          {card.imagePrompt && (
            <p><span className="text-zinc-500">Scene:</span> {card.imagePrompt.slice(0, 120)}{card.imagePrompt.length > 120 ? "…" : ""}</p>
          )}
          {card.duration && (
            <p><span className="text-zinc-500">Duration:</span> {card.duration}</p>
          )}
        </div>

        {/* Direction input */}
        <div className="space-y-2">
          <label className="text-xs font-medium text-zinc-300">What happens next?</label>
          <textarea
            ref={inputRef}
            value={direction}
            onChange={(e) => setDirection(e.target.value)}
            placeholder="she turns around slowly&#10;camera pulls back to reveal the room&#10;the door opens"
            rows={3}
            className="w-full bg-zinc-800 border border-zinc-700 rounded-lg px-3 py-2.5 text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-zinc-500 resize-none"
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) handleExtend();
            }}
          />
        </div>

        {/* Duration selector */}
        <div className="space-y-2">
          <label className="text-xs font-medium text-zinc-300">Extend by</label>
          <div className="flex gap-2">
            {DURATION_OPTIONS.map((s) => (
              <button
                key={s}
                onClick={() => setDurationSecs(s)}
                className={cn(
                  "flex-1 py-1.5 rounded-lg text-sm font-medium transition-colors border",
                  durationSecs === s
                    ? "border-transparent text-black"
                    : "border-zinc-700 bg-zinc-800 text-zinc-400 hover:bg-zinc-700 hover:text-white"
                )}
                style={durationSecs === s ? { backgroundColor: "#39FF14" } : undefined}
              >
                {s}s
              </button>
            ))}
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center justify-end gap-2 pt-1">
          <button
            onClick={onClose}
            className="px-4 py-2 text-sm text-zinc-400 hover:text-white transition-colors rounded-lg hover:bg-zinc-800"
          >
            Cancel
          </button>
          <button
            onClick={handleExtend}
            disabled={isExtending}
            className="inline-flex items-center gap-2 px-5 py-2 rounded-lg text-sm font-semibold transition-colors disabled:opacity-60"
            style={{ backgroundColor: "#39FF14", color: "#000" }}
          >
            {isExtending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Film className="h-4 w-4" />
            )}
            {isExtending ? "Extending..." : "Extend"}
          </button>
        </div>
      </div>
    </div>
  );
}
