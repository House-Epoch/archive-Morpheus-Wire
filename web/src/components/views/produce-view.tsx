"use client";

import { useState, useEffect, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import { cn } from "@/lib/utils";
import { normalizePackage } from "@/lib/normalize-package";
import type { StagedPromptsResponse } from "@/lib/lucidboard-types";
import {
  Clapperboard,
  Loader2,
  CheckCircle2,
  XCircle,
  BookOpen,
  Video,
  Image as ImageIcon,
  RefreshCw,
} from "lucide-react";
import { FormatPickerModal } from "@/components/modals/format-picker-modal";
import { Lucidboard } from "@/components/lucidboard/lucidboard";

interface StagingStatus {
  run_id: string;
  status: string;
  progress: number;
  cinepro_status: string;
  image_prompts_count: number;
  video_prompts_count: number;
  dialogue_prompts_count: number;
  sound_prompts_count: number;
  error: string | null;
  logs: string[];
}

export function ProduceView() {
  const {
    currentProject,
    productionRunId,
    productionFormat,
    setProductionRunId,
    setProductionFormat,
    lucidboardCards,
    setLucidboardCards,
    setLucidboardSelectedId,
    setLucidboardReferenceUrls,
    clearGenStatuses,
  } = useAppStore();

  const [status, setStatus] = useState<StagingStatus | null>(null);
  const [isPolling, setIsPolling] = useState(false);
  const [formatPickerOpen, setFormatPickerOpen] = useState(false);
  const [lucidboardReady, setLucidboardReady] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const pollStatus = useCallback(async () => {
    if (!currentProject || !productionRunId) return;

    try {
      const data = await fetchAPI<StagingStatus>(
        `/api/projects/${currentProject.id}/produce/${productionRunId}/status`
      );
      setStatus(data);

      // Stop polling if complete or errored
      if (data.status === "staged" || data.status === "complete" || data.status === "error") {
        setIsPolling(false);
      }
    } catch {
      setIsPolling(false);
    }
  }, [currentProject, productionRunId]);

  // Start polling when we have a run_id
  useEffect(() => {
    if (!productionRunId || !currentProject) return;

    setIsPolling(true);
    pollStatus();

    const interval = setInterval(() => {
      pollStatus();
    }, 2000);

    return () => clearInterval(interval);
  }, [productionRunId, currentProject, pollStatus]);

  // When staging completes, fetch prompts and normalize into cards
  const isComplete = status?.status === "staged" || status?.status === "complete";

  useEffect(() => {
    if (!isComplete || !currentProject || !productionRunId || lucidboardReady) return;

    // If we already have cards (e.g. from a previous load), just mark ready
    if (lucidboardCards.length > 0) {
      setLucidboardReady(true);
      return;
    }

    let cancelled = false;

    async function loadPrompts() {
      try {
        const data = await fetchAPI<StagedPromptsResponse>(
          `/api/projects/${currentProject!.id}/produce/${productionRunId}/prompts`
        );

        if (cancelled) return;

        const cards = normalizePackage(
          data.package as Record<string, unknown>,
          data.format,
        );

        // Store reference URLs if present
        const pkg = data.package as Record<string, unknown>;
        const refUrls = (pkg.reference_urls || {}) as Record<string, string>;
        setLucidboardReferenceUrls(refUrls);

        setLucidboardCards(cards);
        clearGenStatuses();

        // Auto-select first card
        if (cards.length > 0) {
          setLucidboardSelectedId(cards[0].id);
        }

        setLucidboardReady(true);
      } catch (err) {
        if (!cancelled) {
          setLoadError(err instanceof Error ? err.message : "Failed to load prompts");
        }
      }
    }

    loadPrompts();
    return () => { cancelled = true; };
  }, [isComplete, currentProject, productionRunId, lucidboardReady, lucidboardCards.length, setLucidboardCards, setLucidboardSelectedId, setLucidboardReferenceUrls, clearGenStatuses]);

  const formatIcon = productionFormat === "comic"
    ? BookOpen
    : productionFormat === "video"
    ? Video
    : ImageIcon;

  const FormatIcon = formatIcon;

  // No active production run — show start state
  if (!productionRunId) {
    return (
      <div className="flex-1 flex items-center justify-center">
        <div className="text-center space-y-4">
          <Clapperboard className="h-12 w-12 text-muted-foreground mx-auto" />
          <div>
            <h3 className="font-medium text-lg">Produce</h3>
            <p className="text-sm text-muted-foreground mt-1">
              Choose an output format to start generating prompts
            </p>
          </div>
          <button
            onClick={() => setFormatPickerOpen(true)}
            className="px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
          >
            Choose Format
          </button>
        </div>
        <FormatPickerModal
          open={formatPickerOpen}
          onOpenChange={setFormatPickerOpen}
        />
      </div>
    );
  }

  // Lucidboard is ready — show it
  if (lucidboardReady && lucidboardCards.length > 0) {
    return (
      <Lucidboard
        projectId={currentProject!.id}
        runId={productionRunId}
        format={productionFormat || "storyboard"}
      />
    );
  }

  // Active production run — show staging status
  const isRunning = status?.status === "staging" || status?.status === "initializing";
  const isError = status?.status === "error";
  const progress = status?.progress ?? 0;

  return (
    <div className="flex-1 flex flex-col p-6 overflow-auto">
      <div className="max-w-2xl mx-auto w-full space-y-6">
        {/* Header */}
        <div className="flex items-center gap-3">
          <div className={cn(
            "p-2.5 rounded-lg",
            isComplete ? "bg-green-500/20 text-green-400"
              : isError ? "bg-red-500/20 text-red-400"
              : "bg-primary/20 text-primary"
          )}>
            <FormatIcon className="h-5 w-5" />
          </div>
          <div>
            <h2 className="font-semibold">
              {productionFormat ? productionFormat.charAt(0).toUpperCase() + productionFormat.slice(1) : "Production"} Staging
            </h2>
            <p className="text-sm text-muted-foreground">
              CineProAgent is generating prompts for your project
            </p>
          </div>
        </div>

        {/* Progress Bar */}
        <div className="space-y-2">
          <div className="flex items-center justify-between text-sm">
            <span className="text-muted-foreground">
              {isComplete ? "Loading Lucidboard..." : isError ? "Error" : "Generating prompts..."}
            </span>
            <span className="font-mono text-muted-foreground">
              {Math.round(progress * 100)}%
            </span>
          </div>
          <div className="h-2 bg-secondary rounded-full overflow-hidden">
            <div
              className={cn(
                "h-full rounded-full transition-all duration-500",
                isComplete ? "bg-green-500"
                  : isError ? "bg-red-500"
                  : "bg-primary"
              )}
              style={{ width: `${Math.round(progress * 100)}%` }}
            />
          </div>
        </div>

        {/* Status Icon */}
        <div className="flex items-center gap-2 text-sm">
          {isRunning && <Loader2 className="h-4 w-4 animate-spin text-primary" />}
          {isComplete && <Loader2 className="h-4 w-4 animate-spin text-green-400" />}
          {isError && <XCircle className="h-4 w-4 text-red-400" />}
          <span className={cn(
            isComplete ? "text-green-400"
              : isError ? "text-red-400"
              : "text-muted-foreground"
          )}>
            {isComplete && !loadError ? "Loading prompts into Lucidboard..."
              : status?.cinepro_status === "running" ? "CineProAgent processing..."
              : status?.cinepro_status === "complete" ? "Prompts generated successfully"
              : status?.status || "Initializing..."}
          </span>
        </div>

        {/* Prompt Counts */}
        {(status?.image_prompts_count ?? 0) > 0 && (
          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 bg-secondary/50 rounded-lg">
              <div className="text-2xl font-bold">{status?.image_prompts_count ?? 0}</div>
              <div className="text-xs text-muted-foreground">Image Prompts</div>
            </div>
            {productionFormat === "video" && (
              <>
                <div className="p-3 bg-secondary/50 rounded-lg">
                  <div className="text-2xl font-bold">{status?.video_prompts_count ?? 0}</div>
                  <div className="text-xs text-muted-foreground">Video Prompts</div>
                </div>
                <div className="p-3 bg-secondary/50 rounded-lg">
                  <div className="text-2xl font-bold">{status?.dialogue_prompts_count ?? 0}</div>
                  <div className="text-xs text-muted-foreground">Dialogue Prompts</div>
                </div>
                <div className="p-3 bg-secondary/50 rounded-lg">
                  <div className="text-2xl font-bold">{status?.sound_prompts_count ?? 0}</div>
                  <div className="text-xs text-muted-foreground">Sound Prompts</div>
                </div>
              </>
            )}
          </div>
        )}

        {/* Load Error */}
        {loadError && (
          <div className="p-3 bg-destructive/10 border border-destructive/30 rounded-lg text-sm text-destructive">
            {loadError}
          </div>
        )}

        {/* Error */}
        {isError && status?.error && (
          <div className="p-3 bg-destructive/10 border border-destructive/30 rounded-lg text-sm text-destructive">
            {status.error}
          </div>
        )}

        {/* Logs */}
        {status?.logs && status.logs.length > 0 && (
          <div className="space-y-1">
            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
              Logs
            </div>
            <div className="bg-secondary/30 rounded-lg p-3 max-h-48 overflow-y-auto font-mono text-xs space-y-0.5">
              {status.logs.map((log, i) => (
                <div key={i} className="text-muted-foreground">{log}</div>
              ))}
            </div>
          </div>
        )}

        {/* Actions */}
        <div className="flex gap-3">
          {isError && (
            <button
              onClick={() => {
                setProductionRunId(null);
                setProductionFormat(null);
                setFormatPickerOpen(true);
              }}
              className="flex items-center gap-2 px-4 py-2 bg-secondary rounded-lg hover:bg-secondary/80 transition-colors text-sm"
            >
              <RefreshCw className="h-4 w-4" />
              Try Again
            </button>
          )}
        </div>
      </div>

      <FormatPickerModal
        open={formatPickerOpen}
        onOpenChange={setFormatPickerOpen}
      />
    </div>
  );
}
