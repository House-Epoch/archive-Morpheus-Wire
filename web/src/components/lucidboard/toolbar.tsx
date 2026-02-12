"use client";

import { useAppStore } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import type { FormatConfig, GenerateFrameResponse } from "@/lib/lucidboard-types";
import { Sparkles, Square, ImageIcon, CheckCircle2, ChevronDown } from "lucide-react";

interface ToolbarProps {
  projectId: string;
  runId: string;
  config: FormatConfig;
}

export function Toolbar({ projectId, runId, config }: ToolbarProps) {
  const {
    lucidboardCards,
    lucidboardGeneratingAll,
    setLucidboardGeneratingAll,
    setCardGenStatus,
    updateCardImageUrl,
    setLucidboardSelectedId,
    lucidboardGenStatus,
    lucidboardModel,
    setLucidboardModel,
  } = useAppStore();

  const generatedCount = lucidboardCards.filter((c) => c.imageUrl).length;
  const totalCount = lucidboardCards.length;

  const handleGenerateAll = async () => {
    if (lucidboardGeneratingAll) return;
    setLucidboardGeneratingAll(true);

    // Flush pending prompt edit
    const flushFn = (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
    if (typeof flushFn === "function") {
      (flushFn as () => void)();
    }
    await new Promise((r) => setTimeout(r, 100));

    // Filter to cards that don't have images yet
    const cardsToGenerate = lucidboardCards.filter((c) => !c.imageUrl);

    for (const card of cardsToGenerate) {
      // Check if cancelled
      if (!useAppStore.getState().lucidboardGeneratingAll) break;

      setLucidboardSelectedId(card.id);
      setCardGenStatus(card.id, { state: "generating" });

      try {
        const result = await fetchAPI<GenerateFrameResponse>(
          `/api/projects/${projectId}/produce/${runId}/generate`,
          {
            method: "POST",
            body: JSON.stringify({
              item_path: card.itemPath,
              model: useAppStore.getState().lucidboardModel,
            }),
          }
        );

        if (result.success && result.image_url) {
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
    }

    setLucidboardGeneratingAll(false);
  };

  const handleCancel = () => {
    setLucidboardGeneratingAll(false);
  };

  return (
    <div className="flex items-center justify-between px-4 py-2 border-b border-border bg-background">
      {/* Left: format badge + counts */}
      <div className="flex items-center gap-3">
        <span className="text-xs font-semibold uppercase tracking-wider px-2 py-0.5 rounded bg-primary/15 text-primary">
          {config.format}
        </span>

        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <ImageIcon className="h-3.5 w-3.5" />
          <span>{totalCount} {config.cardLabel.toLowerCase()}s</span>
        </div>

        {generatedCount > 0 && (
          <div className="flex items-center gap-1.5 text-xs text-green-400">
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span>{generatedCount} generated</span>
          </div>
        )}

        {/* Layer pills */}
        <div className="flex items-center gap-1">
          {config.layers.map((layer) => (
            <span
              key={layer}
              className="text-[10px] px-1.5 py-0.5 rounded bg-secondary text-muted-foreground"
            >
              {layer}
            </span>
          ))}
        </div>
      </div>

      {/* Right: Model selector + Generate All */}
      <div className="flex items-center gap-2">
        <div className="relative">
          <select
            value={lucidboardModel}
            onChange={(e) => setLucidboardModel(e.target.value as "flux_2_pro" | "nano_banana_pro")}
            disabled={lucidboardGeneratingAll}
            className="appearance-none bg-secondary text-foreground text-xs font-medium pl-2 pr-6 py-1.5 rounded-lg border border-border cursor-pointer disabled:opacity-50 disabled:pointer-events-none"
          >
            <option value="flux_2_pro">FLUX 2 Pro</option>
            <option value="nano_banana_pro">Nano Banana Pro</option>
          </select>
          <ChevronDown className="absolute right-1.5 top-1/2 -translate-y-1/2 h-3 w-3 text-muted-foreground pointer-events-none" />
        </div>

        {lucidboardGeneratingAll ? (
          <button
            onClick={handleCancel}
            className="inline-flex items-center gap-2 px-3 py-1.5 bg-destructive/15 text-destructive rounded-lg hover:bg-destructive/25 transition-colors text-xs font-medium"
          >
            <Square className="h-3.5 w-3.5" />
            Stop
          </button>
        ) : (
          <button
            onClick={handleGenerateAll}
            disabled={totalCount === 0 || generatedCount === totalCount}
            className="inline-flex items-center gap-2 px-3 py-1.5 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-xs font-medium disabled:opacity-50 disabled:pointer-events-none"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Generate All ({totalCount - generatedCount})
          </button>
        )}
      </div>
    </div>
  );
}
