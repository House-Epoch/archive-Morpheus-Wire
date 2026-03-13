"use client";

import { useState, useRef, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { cn, fetchAPI } from "@/lib/utils";
import type { FormatConfig, TimelineCard, GenerateFrameResponse } from "@/lib/lucidboard-types";
import { X, Sparkles, Loader2, ChevronDown } from "lucide-react";

interface InsertFrameModalProps {
  prevCard: TimelineCard;
  nextCard: TimelineCard | null;
  config: FormatConfig;
  projectId: string;
  runId: string;
  onClose: () => void;
}

export function InsertFrameModal({
  prevCard,
  nextCard,
  config,
  projectId,
  runId,
  onClose,
}: InsertFrameModalProps) {
  const {
    insertCardAfter,
    setLucidboardSelectedId,
    setCardGenStatus,
    updateCardImageUrl,
  } = useAppStore();

  const [direction, setDirection] = useState("");
  const [generatedPrompt, setGeneratedPrompt] = useState("");
  const [isGeneratingPrompt, setIsGeneratingPrompt] = useState(false);
  const [isInserting, setIsInserting] = useState(false);
  const [showContext, setShowContext] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const generateBridgePrompt = async () => {
    setIsGeneratingPrompt(true);
    try {
      const result = await fetchAPI<{ prompt: string }>(
        `/api/projects/${projectId}/produce/${runId}/frames/bridge`,
        {
          method: "POST",
          body: JSON.stringify({
            prev_prompt: prevCard.imagePrompt,
            user_direction: direction,
            next_prompt: nextCard?.imagePrompt || "",
          }),
        }
      );
      setGeneratedPrompt(result.prompt || direction);
    } catch {
      // Fallback: use direction as prompt
      setGeneratedPrompt(
        direction ||
          `Transitional frame between ${prevCard.label}${nextCard ? ` and ${nextCard.label}` : ""}`
      );
    } finally {
      setIsGeneratingPrompt(false);
    }
  };

  const handleInsert = async () => {
    const finalPrompt = generatedPrompt || direction;
    setIsInserting(true);
    try {
      const result = await fetchAPI<{ success: boolean; inserted_path: string }>(
        `/api/projects/${projectId}/produce/${runId}/frames/insert`,
        {
          method: "POST",
          body: JSON.stringify({
            after_item_path: prevCard.itemPath,
            new_item: { image_prompt: finalPrompt },
          }),
        }
      );

      if (result.success) {
        const newCardId = `inserted-${Date.now()}`;
        const newCard: TimelineCard = {
          id: newCardId,
          itemPath: result.inserted_path,
          label: `New ${config.cardLabel}`,
          groupLabel: prevCard.groupLabel,
          groupNumber: prevCard.groupNumber,
          imagePrompt: finalPrompt,
          imageUrl: null,
          generatedAt: null,
          modelUsed: null,
          aspectRatio: config.aspectRatio,
          camera: "MS",
          characters: [],
          location: "",
        };

        insertCardAfter(prevCard.id, newCard);
        setLucidboardSelectedId(newCardId);
        onClose();

        // Auto-trigger image generation if we have a prompt
        if (finalPrompt) {
          setCardGenStatus(newCardId, { state: "generating" });
          try {
            const genResult = await fetchAPI<GenerateFrameResponse>(
              `/api/projects/${projectId}/produce/${runId}/frames/${encodeURIComponent(result.inserted_path)}/generate`,
              { method: "POST" }
            );
            if (genResult.success && genResult.image_url) {
              updateCardImageUrl(newCardId, genResult.image_url, genResult.model_used);
              setCardGenStatus(newCardId, {
                state: "complete",
                generationTimeMs: genResult.generation_time_ms,
              });
            } else {
              setCardGenStatus(newCardId, { state: "error", error: genResult.error });
            }
          } catch {
            setCardGenStatus(newCardId, { state: "error", error: "Generation failed" });
          }
        }
      }
    } catch (err) {
      console.error("Failed to insert frame:", err);
    } finally {
      setIsInserting(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") onClose();
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!generatedPrompt && direction) {
        generateBridgePrompt();
      } else {
        handleInsert();
      }
    }
  };

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm"
        onClick={onClose}
      />

      {/* Modal */}
      <div className="fixed left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 z-50 w-full max-w-md px-4">
        <div className="bg-zinc-900 border border-zinc-700 rounded-lg shadow-2xl p-5">
          {/* Header */}
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-semibold text-white">
                Insert {config.cardLabel}
              </h3>
              <p className="text-[11px] text-zinc-400 mt-0.5">
                After {prevCard.label}
                {nextCard ? ` · before ${nextCard.label}` : ""}
              </p>
            </div>
            <button
              onClick={onClose}
              className="p-1 rounded hover:bg-zinc-800 text-zinc-500 hover:text-zinc-300 transition-colors"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {/* Context accordion */}
          {(prevCard.imagePrompt || nextCard?.imagePrompt) && (
            <div className="mb-4">
              <button
                className="flex items-center gap-1.5 text-[11px] text-zinc-500 hover:text-zinc-400 transition-colors"
                onClick={() => setShowContext(!showContext)}
              >
                <ChevronDown
                  className={cn(
                    "h-3 w-3 transition-transform",
                    showContext && "rotate-180"
                  )}
                />
                View adjacent frame context
              </button>
              {showContext && (
                <div className="mt-2 space-y-2">
                  {prevCard.imagePrompt && (
                    <div className="bg-zinc-800/60 rounded p-2">
                      <p className="text-[10px] text-zinc-500 mb-1">← {prevCard.label}</p>
                      <p className="text-[11px] text-zinc-300 line-clamp-2">
                        {prevCard.imagePrompt}
                      </p>
                    </div>
                  )}
                  {nextCard?.imagePrompt && (
                    <div className="bg-zinc-800/60 rounded p-2">
                      <p className="text-[10px] text-zinc-500 mb-1">→ {nextCard.label}</p>
                      <p className="text-[11px] text-zinc-300 line-clamp-2">
                        {nextCard.imagePrompt}
                      </p>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Direction input */}
          <div className="mb-4">
            <label className="text-[11px] text-zinc-400 mb-1.5 block">
              Direction{" "}
              <span className="text-zinc-600">(optional — describe what this frame shows)</span>
            </label>
            <input
              ref={inputRef}
              type="text"
              value={direction}
              onChange={(e) => setDirection(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={`e.g. "close-up reaction shot, dramatic lighting"`}
              className="w-full bg-zinc-800 border border-zinc-700 rounded px-3 py-2 text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-[#39FF14]/60 focus:ring-1 focus:ring-[#39FF14]/20"
            />
          </div>

          {/* Generated prompt preview */}
          {generatedPrompt && (
            <div className="mb-4">
              <label className="text-[11px] text-zinc-400 mb-1.5 flex items-center gap-1.5">
                <Sparkles className="h-3 w-3 text-[#39FF14]" />
                Generated prompt — edit if needed
              </label>
              <textarea
                value={generatedPrompt}
                onChange={(e) => setGeneratedPrompt(e.target.value)}
                rows={3}
                className="w-full bg-zinc-800 border border-[#39FF14]/40 rounded px-3 py-2 text-sm text-white focus:outline-none focus:border-[#39FF14]/60 resize-none"
              />
            </div>
          )}

          {/* Actions */}
          <div className="flex items-center gap-2">
            {!generatedPrompt && (
              <button
                onClick={generateBridgePrompt}
                disabled={isGeneratingPrompt}
                className="flex-1 flex items-center justify-center gap-2 bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 rounded px-3 py-2 text-sm text-white transition-colors disabled:opacity-50"
              >
                {isGeneratingPrompt ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5 text-[#39FF14]" />
                )}
                {isGeneratingPrompt ? "Generating…" : "Generate with AI"}
              </button>
            )}
            <button
              onClick={handleInsert}
              disabled={isInserting}
              className={cn(
                "flex items-center justify-center gap-2 rounded px-4 py-2 text-sm font-medium transition-colors disabled:opacity-50",
                generatedPrompt
                  ? "flex-1 bg-[#39FF14] hover:bg-[#39FF14]/90 text-black"
                  : "bg-zinc-700 hover:bg-zinc-600 text-white"
              )}
            >
              {isInserting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {generatedPrompt ? "Insert & Generate" : "Insert Empty"}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
