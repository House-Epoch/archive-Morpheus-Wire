"use client";

import { useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import type { FormatConfig, GenerateFrameResponse } from "@/lib/lucidboard-types";
import { Sparkles, Square, ImageIcon, CheckCircle2, Play } from "lucide-react";

interface ToolbarProps {
  projectId: string;
  runId: string;
  config: FormatConfig;
  onPreview?: () => void;
}

export function Toolbar({ projectId, runId, config, onPreview }: ToolbarProps) {
  const {
    lucidboardCards,
    lucidboardGeneratingAll,
    setLucidboardGeneratingAll,
    setCardGenStatus,
    updateCardImageUrl,
    setLucidboardSelectedId,
    lucidboardGenStatus,
    addPipelineProcess,
    updatePipelineProcess,
  } = useAppStore();

  const generatedCount = lucidboardCards.filter((c) => c.imageUrl).length;
  const totalCount = lucidboardCards.length;
  const isComic = config.format === "comic";

  const handleGenerateAll = useCallback(async () => {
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
    const total = cardsToGenerate.length;

    // Register with sidebar job system
    const processId = `generate-all-${Date.now()}`;
    addPipelineProcess({
      id: processId,
      name: 'Generate All',
      status: 'running',
      progress: 0,
      startTime: new Date(),
      totalItems: total,
      completedItems: 0,
    });

    let completed = 0;
    let errors = 0;

    for (const card of cardsToGenerate) {
      if (!useAppStore.getState().lucidboardGeneratingAll) {
        updatePipelineProcess(processId, { status: 'cancelled', endTime: new Date() });
        break;
      }

      setLucidboardSelectedId(card.id);

      try {
        setCardGenStatus(card.id, { state: "generating" });
        updatePipelineProcess(processId, {
          currentStage: `Generating ${config.cardLabel.toLowerCase()}`,
          currentItem: `${completed + 1}/${total}`,
        });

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
          errors++;
        }
      } catch (err) {
        setCardGenStatus(card.id, {
          state: "error",
          error: err instanceof Error ? err.message : "Generation failed",
        });
        errors++;
      }

      completed++;
      updatePipelineProcess(processId, {
        progress: completed / total,
        completedItems: completed,
      });
    }

    setLucidboardGeneratingAll(false);

    const proc = useAppStore.getState().pipelineProcesses.find((p) => p.id === processId);
    if (proc?.status === 'running') {
      updatePipelineProcess(processId, {
        status: errors > 0 ? 'error' : 'complete',
        progress: 1,
        endTime: new Date(),
        ...(errors > 0 ? { error: `${errors} of ${total} failed` } : {}),
      });
    }
  }, [lucidboardCards, lucidboardGeneratingAll, setLucidboardGeneratingAll, setCardGenStatus, updateCardImageUrl, setLucidboardSelectedId, addPipelineProcess, updatePipelineProcess, projectId, runId, isComic, config.cardLabel]);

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

      {/* Right: Preview + Generate All */}
      <div className="flex items-center gap-2">
        {onPreview && generatedCount > 0 && (
          <button
            onClick={onPreview}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-secondary text-foreground rounded-lg hover:bg-secondary/80 transition-colors text-xs font-medium"
            title="Preview slideshow (Space)"
          >
            <Play className="h-3.5 w-3.5" />
            Preview
          </button>
        )}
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
