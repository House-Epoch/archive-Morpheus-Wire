"use client";

import { useState, useEffect, useCallback, useRef, useTransition } from "react";
import { useAppStore } from "@/lib/store";
import { useShallow } from "zustand/react/shallow";
import type { Project } from "@/lib/store";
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
  X,
  AlertTriangle,
  Sparkles,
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
  const currentProject = useAppStore(s => s.currentProject);
  const productionRunId = useAppStore(s => s.productionRunId);
  const productionFormat = useAppStore(s => s.productionFormat);
  const setProductionRunId = useAppStore(s => s.setProductionRunId);
  const setProductionFormat = useAppStore(s => s.setProductionFormat);
  const setCurrentProject = useAppStore(s => s.setCurrentProject);
  const lucidboardCards = useAppStore(useShallow(s => s.lucidboardCards));
  const setLucidboardCards = useAppStore(s => s.setLucidboardCards);
  const setLucidboardSelectedId = useAppStore(s => s.setLucidboardSelectedId);
  const setLucidboardReferenceUrls = useAppStore(s => s.setLucidboardReferenceUrls);
  const clearGenStatuses = useAppStore(s => s.clearGenStatuses);
  const clearVideoGenStatuses = useAppStore(s => s.clearVideoGenStatuses);

  const [status, setStatus] = useState<StagingStatus | null>(null);
  const [isPolling, setIsPolling] = useState(false);
  const [formatPickerOpen, setFormatPickerOpen] = useState(false);
  const [lucidboardReady, setLucidboardReady] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [, startTransition] = useTransition();
  const [isCheckingRuns, setIsCheckingRuns] = useState(false);
  const [showCheckHint, setShowCheckHint] = useState(false);
  const [stagingError, setStagingError] = useState<string | null>(null);
  const [pipelineStuck, setPipelineStuck] = useState(false);
  const pollAttemptsRef = useRef(0);
  const pollingIntervalRef = useRef(2000);
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Clear lucidboard state when project changes to prevent stale cards
  const prevProjectRef = useRef(currentProject?.id);
  useEffect(() => {
    if (currentProject?.id && currentProject.id !== prevProjectRef.current) {
      prevProjectRef.current = currentProject.id;
      setLucidboardCards([]);
      clearGenStatuses();
      clearVideoGenStatuses();
      setLucidboardReady(false);
      setLoadError(null);
    }
  }, [currentProject?.id, setLucidboardCards, clearGenStatuses, clearVideoGenStatuses]);

  // Refresh project metadata on mount to ensure has_pitch / has_world_config are current
  useEffect(() => {
    if (!currentProject) return;
    let cancelled = false;
    fetchAPI<Project>(`/api/projects/${currentProject.id}`)
      .then((fresh) => {
        if (!cancelled) setCurrentProject({ ...currentProject, ...fresh });
      })
      .catch(() => { /* non-critical */ });
    return () => { cancelled = true; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentProject?.id]);

  // Auto-restore: check backend for existing production runs when arriving with no active run
  const [hasCheckedRuns, setHasCheckedRuns] = useState(false);
  useEffect(() => {
    if (productionRunId || !currentProject || hasCheckedRuns || stagingError) return;

    let cancelled = false;

    async function checkExistingRuns() {
      setIsCheckingRuns(true);
      try {
        const data = await fetchAPI<{ runs: Array<{
          id: string;
          status: string;
          generation_config?: { format?: string };
        }> }>(
          `/api/projects/${currentProject!.id}/produce/runs`
        );

        if (cancelled) return;

        // Find the most recent usable run (not errored)
        const usableRun = (data.runs || []).find(
          (r) => r.status === "staged" || r.status === "complete" ||
                 r.status === "staging" || r.status === "initializing"
        );

        if (usableRun) {
          setProductionRunId(usableRun.id);
          setProductionFormat(usableRun.generation_config?.format || null);
        }
      } catch {
        // No runs found or API error — stay on onboarding screen
      } finally {
        if (!cancelled) {
          setIsCheckingRuns(false);
          setHasCheckedRuns(true);
        }
      }
    }

    checkExistingRuns();
    return () => { cancelled = true; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentProject?.id, productionRunId, stagingError]);

  const pollStatus = useCallback(async () => {
    if (!currentProject || !productionRunId) return;

    // Track attempts: slow down after 2 min (60 polls @ 2s), stop after 450 attempts
    pollAttemptsRef.current += 1;
    if (pollAttemptsRef.current === 60) {
      pollingIntervalRef.current = 5000;
    }
    if (pollAttemptsRef.current >= 450) {
      setIsPolling(false);
      setPipelineStuck(true);
      return;
    }

    try {
      const data = await fetchAPI<StagingStatus>(
        `/api/projects/${currentProject.id}/produce/${productionRunId}/status`
      );
      setStatus(data);

      // Stop polling if complete or errored
      if (data.status === "staged" || data.status === "complete" || data.status === "error") {
        setIsPolling(false);
        if (data.status === "error") {
          // Clear from store so orphaned run ID doesn't linger; track error locally
          setStagingError(data.error || "Production staging failed");
          setProductionRunId(null);
          setProductionFormat(null);
        }
      }
    } catch {
      setIsPolling(false);
    }
  }, [currentProject, productionRunId]);

  // Reset poll state when a new run is started; clear any pending timer
  useEffect(() => {
    pollAttemptsRef.current = 0;
    pollingIntervalRef.current = 2000;
    setPipelineStuck(false);
    return () => {
      if (timeoutRef.current) clearTimeout(timeoutRef.current);
    };
  }, [productionRunId]);

  // Start polling when we have a run_id — uses recursive setTimeout so each
  // poll picks up the current pollingIntervalRef value without re-mounting.
  useEffect(() => {
    if (!productionRunId || !currentProject) return;
    setIsPolling(true);
    let active = true;

    const poll = async () => {
      if (!active) return;
      await pollStatus();
      if (active) {
        timeoutRef.current = setTimeout(poll, pollingIntervalRef.current);
      }
    };

    poll();
    return () => {
      active = false;
      if (timeoutRef.current) clearTimeout(timeoutRef.current);
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [productionRunId, currentProject?.id, pollStatus]);

  const cancelRun = useCallback(async () => {
    if (!currentProject || !productionRunId) return;
    try {
      await fetchAPI(`/api/projects/${currentProject.id}/produce/${productionRunId}/cancel`, {
        method: "POST",
      });
    } catch {
      // ignore cancel errors — we clear the run client-side regardless
    }
    setProductionRunId(null);
    setProductionFormat(null);
    setPipelineStuck(false);
    pollAttemptsRef.current = 0;
    pollingIntervalRef.current = 2000;
  }, [currentProject, productionRunId, setProductionRunId, setProductionFormat]);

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
    const abortController = new AbortController();
    const timeoutId = setTimeout(() => abortController.abort(), 30_000);

    async function loadPrompts() {
      try {
        const data = await fetchAPI<StagedPromptsResponse>(
          `/api/projects/${currentProject!.id}/produce/${productionRunId}/prompts`,
          { signal: abortController.signal },
        );

        clearTimeout(timeoutId);
        if (cancelled) return;

        const cards = normalizePackage(
          data.package as Record<string, unknown>,
          data.format,
        );

        // Store reference URLs if present
        const pkg = data.package as Record<string, unknown>;
        const refUrls = (pkg.reference_urls || {}) as Record<string, string>;
        setLucidboardReferenceUrls(refUrls);

        // Use startTransition so the page shell stays responsive while
        // React processes the heavy card list update
        startTransition(() => {
          setLucidboardCards(cards);
          clearGenStatuses();
          clearVideoGenStatuses();

          // Auto-select first card
          if (cards.length > 0) {
            setLucidboardSelectedId(cards[0].id);
          }

          setLucidboardReady(true);
        });
      } catch (err) {
        clearTimeout(timeoutId);
        if (!cancelled) {
          if (err instanceof DOMException && err.name === "AbortError") {
            setLoadError("Request timed out after 30 seconds. The server may be overloaded.");
          } else {
            setLoadError(err instanceof Error ? err.message : "Failed to load prompts");
          }
        }
      }
    }

    loadPrompts();
    return () => { cancelled = true; clearTimeout(timeoutId); abortController.abort(); };
  }, [isComplete, currentProject, productionRunId, lucidboardReady, lucidboardCards.length, setLucidboardCards, setLucidboardSelectedId, setLucidboardReferenceUrls, clearGenStatuses, clearVideoGenStatuses]);

  const formatIcon = productionFormat === "comic"
    ? BookOpen
    : productionFormat === "video"
    ? Video
    : ImageIcon;

  const FormatIcon = formatIcon;

  // Staging failed — show error recovery screen (productionRunId already cleared)
  if (!productionRunId && stagingError) {
    return (
      <div className="flex-1 flex items-center justify-center h-full animate-view-fade-in">
        <div className="max-w-md mx-auto text-center space-y-5 px-6">
          <div className="w-16 h-16 bg-red-500/15 rounded-2xl flex items-center justify-center mx-auto">
            <XCircle className="h-8 w-8 text-red-400" />
          </div>
          <div>
            <h3 className="text-lg font-semibold">Production Failed</h3>
            <p className="text-muted-foreground mt-1">Something went wrong during staging</p>
          </div>
          <div className="p-3 bg-destructive/10 border border-destructive/30 rounded-lg text-sm text-destructive text-left">
            {stagingError}
          </div>
          <button
            onClick={() => {
              setStagingError(null);
              setFormatPickerOpen(true);
            }}
            className="flex items-center gap-2 px-4 py-2.5 bg-secondary rounded-lg hover:bg-secondary/80 transition-colors text-sm mx-auto"
          >
            <RefreshCw className="h-4 w-4" />
            Try Again
          </button>
        </div>
        <FormatPickerModal
          open={formatPickerOpen}
          onOpenChange={setFormatPickerOpen}
        />
      </div>
    );
  }

  // Check for missing reference images
  const [missingRefs, setMissingRefs] = useState<{ name: string; tag: string; type: string }[]>([]);
  const [checkingRefs, setCheckingRefs] = useState(false);
  const [generatingMissing, setGeneratingMissing] = useState(false);
  const [genProgress, setGenProgress] = useState({ done: 0, total: 0 });

  useEffect(() => {
    if (!currentProject?.has_world_config || productionRunId) return;
    let cancelled = false;
    setCheckingRefs(true);
    fetchAPI<any>(`/api/projects/${currentProject.id}/world`)
      .then((world) => {
        if (cancelled) return;
        const missing: { name: string; tag: string; type: string }[] = [];
        for (const c of world.characters || []) {
          if (!c.imagePath) missing.push({ name: c.name, tag: c.tag, type: "character" });
        }
        for (const l of world.locations || []) {
          if (!l.imagePath) missing.push({ name: l.name, tag: l.tag, type: "location" });
        }
        for (const p of world.props || []) {
          if (!p.imagePath) missing.push({ name: p.name, tag: p.tag, type: "prop" });
        }
        setMissingRefs(missing);
      })
      .catch(() => {})
      .finally(() => { if (!cancelled) setCheckingRefs(false); });
    return () => { cancelled = true; };
  }, [currentProject?.id, currentProject?.has_world_config, productionRunId]);

  const handleGenerateMissing = async () => {
    if (!currentProject || generatingMissing) return;
    setGeneratingMissing(true);
    setGenProgress({ done: 0, total: missingRefs.length });
    let done = 0;
    for (const entity of missingRefs) {
      try {
        await fetchAPI(`/api/projects/${currentProject.id}/references/generate`, {
          method: "POST",
          body: JSON.stringify({ tag: entity.tag, overwrite: false }),
        });
      } catch {}
      done++;
      setGenProgress({ done, total: missingRefs.length });
    }
    setMissingRefs([]);
    setGeneratingMissing(false);
  };

  // Show a refresh hint if the initial check spinner persists
  useEffect(() => {
    if (isCheckingRuns || checkingRefs) {
      setShowCheckHint(false);
      const timer = setTimeout(() => setShowCheckHint(true), 4000);
      return () => clearTimeout(timer);
    }
    setShowCheckHint(false);
  }, [isCheckingRuns, checkingRefs]);

  // No active production run — show loading spinner or onboarding
  if (!productionRunId) {
    // Still checking backend for existing runs — show spinner to prevent flash
    if (isCheckingRuns || checkingRefs) {
      return (
        <div className="flex-1 flex items-center justify-center h-full animate-view-fade-in">
          <div className="text-center">
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground mx-auto" />
            {showCheckHint && (
              <p className="text-xs text-zinc-500 mt-3 animate-fadeIn">
                If you run into a long spinner, hit refresh — we&apos;re figuring it out still
              </p>
            )}
          </div>
        </div>
      );
    }

    const hasWorld = currentProject?.has_world_config ?? false;

    // World not built yet — redirect to world tab
    if (!hasWorld) {
      return (
        <div className="flex-1 flex items-center justify-center h-full animate-view-fade-in">
          <div className="max-w-md mx-auto text-center space-y-5 px-6">
            <div className="w-16 h-16 bg-purple-500/15 rounded-2xl flex items-center justify-center mx-auto">
              <Clapperboard className="h-8 w-8 text-purple-400" />
            </div>
            <div>
              <h3 className="text-lg font-semibold">Produce</h3>
              <p className="text-muted-foreground mt-1">
                Build your world bible first to start producing.
              </p>
            </div>
            <button
              onClick={() => useAppStore.getState().setWorkspaceMode("world")}
              className="px-5 py-2.5 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
            >
              Go to World
            </button>
          </div>
        </div>
      );
    }

    // World is ready — show format picker (with optional missing refs warning)
    return (
      <div className="flex-1 flex items-center justify-center h-full animate-view-fade-in">
        <div className="max-w-md mx-auto text-center space-y-5 px-6">
          <div className="w-16 h-16 bg-purple-500/15 rounded-2xl flex items-center justify-center mx-auto">
            <Clapperboard className="h-8 w-8 text-purple-400" />
          </div>
          <div>
            <h3 className="text-lg font-semibold">Produce</h3>
            <p className="text-muted-foreground mt-1">
              Choose an output format to start generating visual prompts from your world bible.
            </p>
          </div>

          {/* Missing references warning */}
          {missingRefs.length > 0 && !generatingMissing && (
            <div className="bg-orange-500/10 border border-orange-500/30 rounded-lg p-4 text-left space-y-3">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 text-orange-400 shrink-0" />
                <span className="text-sm font-medium text-orange-400">
                  {missingRefs.length} {missingRefs.length === 1 ? "entity" : "entities"} missing reference images
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {missingRefs.map((e) => (
                  <button
                    key={e.tag}
                    onClick={() => useAppStore.getState().setWorkspaceMode("world")}
                    className="px-2 py-0.5 text-xs rounded border border-orange-500/30 text-orange-300 hover:bg-orange-500/15 transition-colors"
                  >
                    {e.name}
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={handleGenerateMissing}
                  className="flex items-center gap-1.5 px-3 py-1.5 bg-orange-500/20 text-orange-300 rounded-md text-xs font-medium hover:bg-orange-500/30 transition-colors"
                >
                  <Sparkles className="h-3 w-3" />
                  Auto-generate missing
                </button>
                <button
                  onClick={() => setMissingRefs([])}
                  className="px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors"
                >
                  Skip
                </button>
              </div>
            </div>
          )}

          {/* Generating missing refs progress */}
          {generatingMissing && (
            <div className="bg-card/50 border border-border rounded-lg p-4 space-y-2">
              <div className="flex items-center gap-2">
                <Loader2 className="h-4 w-4 animate-spin text-primary" />
                <span className="text-sm font-medium">
                  Generating references... {genProgress.done}/{genProgress.total}
                </span>
              </div>
              <div className="h-1.5 bg-secondary rounded-full overflow-hidden">
                <div
                  className="h-full bg-primary rounded-full transition-all"
                  style={{ width: `${genProgress.total ? (genProgress.done / genProgress.total) * 100 : 0}%` }}
                />
              </div>
            </div>
          )}

          {!generatingMissing && (
            <button
              onClick={() => setFormatPickerOpen(true)}
              className="px-5 py-2.5 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium"
            >
              Choose Format
            </button>
          )}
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
          <div className="p-4 bg-destructive/10 border border-destructive/30 rounded-lg space-y-3">
            <div className="flex items-center gap-2">
              <XCircle className="h-4 w-4 text-destructive shrink-0" />
              <span className="text-sm text-destructive font-medium">Failed to load prompts</span>
            </div>
            <p className="text-sm text-destructive/80">{loadError}</p>
            <button
              onClick={() => {
                setLoadError(null);
                setLucidboardReady(false);
              }}
              className="flex items-center gap-2 px-4 py-2 bg-secondary rounded-lg hover:bg-secondary/80 transition-colors text-sm"
            >
              <RefreshCw className="h-4 w-4" />
              Retry
            </button>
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

        {/* Pipeline stuck warning */}
        {pipelineStuck && (
          <div className="p-3 bg-yellow-500/10 border border-yellow-500/30 rounded-lg text-sm text-yellow-400">
            Pipeline appears stuck. You can cancel and retry.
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
          {(isRunning || pipelineStuck) && (
            <button
              onClick={cancelRun}
              className="flex items-center gap-2 px-4 py-2 bg-destructive/10 border border-destructive/30 text-destructive rounded-lg hover:bg-destructive/20 transition-colors text-sm"
            >
              <X className="h-4 w-4" />
              Cancel Run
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
